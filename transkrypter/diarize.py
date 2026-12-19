"""Rozpoznawanie mówców (kto mówi kiedy) – sherpa-onnx, działa lokalnie na CPU."""
from __future__ import annotations

import bisect
import os
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np


def _assets_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "diarization"


@dataclass
class SpeakerSpan:
    start: float
    end: float
    speaker: int


def diarize(
    samples: np.ndarray,
    num_speakers: int | None,
    on_progress: Callable[[float], None],
    cancel: threading.Event,
) -> list[SpeakerSpan]:
    """samples: mono float32, 16 kHz. num_speakers=None -> wykryj liczbę osób automatycznie."""
    import sherpa_onnx

    d = _assets_dir()
    threads = max(1, (os.cpu_count() or 4) // 2)
    config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(d / "segmentation.onnx")
            ),
            num_threads=threads,
        ),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(d / "embedding.onnx"), num_threads=threads
        ),
        clustering=sherpa_onnx.FastClusteringConfig(
            num_clusters=num_speakers or -1,
            # wyżej = mniej osób. 0.5 dzieliło na prawdziwych nagraniach jednego mówcę na 10+ osób;
            # 0.8 trzyma główne osoby w całości (sprawdzone na wykładzie i rozmowie dwóch osób)
            threshold=CLUSTER_THRESHOLD,
        ),
        min_duration_on=0.3,
        min_duration_off=0.5,
    )
    if not config.validate():
        raise RuntimeError("Błędna konfiguracja modeli rozpoznawania mówców.")
    sd = sherpa_onnx.OfflineSpeakerDiarization(config)

    auto = not num_speakers
    share = 0.85 if auto else 1.0  # przy trybie automatycznym ostatnie 15% postępu to drugie przejście

    def cb(done: int, total: int) -> int:
        on_progress(share * done / total if total else 0.0)
        return 1 if cancel.is_set() else 0

    result = sd.process(samples, callback=cb).sort_by_start_time()
    spans = [SpeakerSpan(r.start, r.end, r.speaker) for r in result]
    if not auto:  # podanej liczby osób nie ruszamy
        return spans
    # drugie przejście: łączymy osoby o tym samym głosie, potem usuwamy „okruchy”
    embeddings = _span_embeddings(samples, spans, d / "embedding.onnx", threads, on_progress, share, cancel)
    on_progress(1.0)
    return absorb_small_speakers(merge_similar_speakers(spans, embeddings))


def _span_embeddings(samples, spans, model: Path, threads: int, on_progress, start: float, cancel):
    """Znormalizowany odcisk głosu każdego fragmentu dłuższego niż MIN_EMBED_SECONDS (krótsze: None)."""
    import sherpa_onnx

    ex = sherpa_onnx.SpeakerEmbeddingExtractor(
        sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=threads))
    out: list[np.ndarray | None] = []
    for i, s in enumerate(spans):
        if cancel.is_set():
            return [None] * len(spans)
        if s.end - s.start < MIN_EMBED_SECONDS:
            out.append(None)
            continue
        stream = ex.create_stream()
        stream.accept_waveform(16000, samples[int(s.start * 16000):int(s.end * 16000)])
        stream.input_finished()
        v = np.asarray(ex.compute(stream), dtype=np.float32)
        n = float(np.linalg.norm(v))
        out.append(v / n if n else None)
        if i % 20 == 0:
            on_progress(start + (1 - start) * i / max(1, len(spans)))
    return out


def _child(audio_file: str, num_speakers: int | None, out, stop) -> None:
    """Proces potomny: sherpa-onnx nie zwalnia blokady GIL, więc liczymy poza procesem okna."""
    try:
        samples = np.load(audio_file)
        last = [-1.0]

        def progress(f: float) -> None:
            if f - last[0] >= 0.01 or f >= 1.0:
                last[0] = f
                out.put(("progress", f))

        spans = diarize(samples, num_speakers, progress, stop)
        out.put(("done", [(s.start, s.end, s.speaker) for s in spans]))
    except BaseException as e:  # noqa: BLE001 – każdy błąd ma wrócić do aplikacji, a nie zniknąć z procesem
        out.put(("error", f"{type(e).__name__}: {e}"))


class DiarizationCancelled(Exception):
    pass


def diarize_isolated(
    samples: np.ndarray,
    num_speakers: int | None,
    on_progress: Callable[[float], None],
    cancel: threading.Event,
) -> list[SpeakerSpan]:
    """To samo co diarize(), ale w osobnym procesie – okno aplikacji nie zamarza na długich nagraniach."""
    import multiprocessing as mp
    import queue
    import tempfile

    ctx = mp.get_context("spawn")
    out, stop = ctx.Queue(), ctx.Event()
    with tempfile.TemporaryDirectory(prefix="transkrypt-") as tmp:
        audio_file = os.path.join(tmp, "audio.npy")
        np.save(audio_file, samples.astype(np.float32, copy=False))
        proc = ctx.Process(target=_child, args=(audio_file, num_speakers, out, stop), daemon=True)
        proc.start()
        try:
            while True:
                if cancel.is_set():
                    stop.set()
                try:
                    kind, value = out.get(timeout=0.2)
                except queue.Empty:
                    if not proc.is_alive():
                        if cancel.is_set():
                            raise DiarizationCancelled() from None
                        raise RuntimeError(f"proces rozpoznawania osób zakończył się nieoczekiwanie "
                                           f"(kod {proc.exitcode})") from None
                    continue
                if kind == "progress":
                    on_progress(value)
                elif kind == "done":
                    if cancel.is_set():
                        raise DiarizationCancelled()
                    return [SpeakerSpan(a, b, c) for a, b, c in value]
                else:
                    if cancel.is_set():
                        raise DiarizationCancelled()
                    raise RuntimeError(value)
        finally:
            stop.set()
            proc.join(timeout=5)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=5)


CLUSTER_THRESHOLD = 0.8
# odciski głosu podobniejsze niż próg = ta sama osoba. 0.65 dobrane na 4 nagraniach: czyste (wykład, rozmowa)
# bez zmian, a zaszumione nagrania z zajęć z 7 -> 2 i z 24 -> ~7 osób, zgodnie z tym, ile osób naprawdę mówiło
MERGE_THRESHOLD = 0.65
REASSIGN_MARGIN = 0.10
MIN_EMBED_SECONDS = 1.0
MIN_SPEAKER_SECONDS = 10.0


def absorb_small_speakers(spans: list[SpeakerSpan], min_total: float = MIN_SPEAKER_SECONDS) -> list[SpeakerSpan]:
    """Osoby mówiące łącznie krócej niż min_total sekund to zwykle okruchy z błędów grupowania.
    Ich fragmenty dostają mówcę najbliższego w czasie fragmentu "prawdziwej" osoby."""
    totals: dict[int, float] = {}
    for s in spans:
        totals[s.speaker] = totals.get(s.speaker, 0.0) + (s.end - s.start)
    small = {spk for spk, t in totals.items() if t < min_total}
    big = [s for s in spans if s.speaker not in small]
    if not small or not big:
        return spans

    def gap(a: SpeakerSpan, b: SpeakerSpan) -> float:
        return max(0.0, a.start - b.end, b.start - a.end)

    out = []
    for s in spans:
        if s.speaker in small:
            nearest = min(big, key=lambda b: gap(s, b))
            s = SpeakerSpan(s.start, s.end, nearest.speaker)
        out.append(s)
    return out


def merge_similar_speakers(
    spans: list[SpeakerSpan],
    embeddings: list[np.ndarray | None],
    threshold: float = MERGE_THRESHOLD,
    margin: float = REASSIGN_MARGIN,
) -> list[SpeakerSpan]:
    """Drugie przejście po głosach. Pierwsze grupowanie przy szumie rozbija jedną osobę na kilka
    („A” po przerwie wraca jako „C”). Tu każda osoba dostaje uśredniony odcisk głosu (ze wszystkich jej
    dłuższych fragmentów, ważony długością) i łączymy osoby, których odciski są podobniejsze niż próg.
    Potem pojedynczy fragment, który wyraźnie (o `margin`) bardziej pasuje do innej osoby, trafia do niej.
    embeddings[i] to znormalizowany odcisk fragmentu i albo None (fragment za krótki, by go ocenić)."""
    sums: dict[int, np.ndarray] = {}
    for sp, e in zip(spans, embeddings, strict=True):
        if e is not None:
            sums[sp.speaker] = sums.get(sp.speaker, 0.0) + e * (sp.end - sp.start)
    group = {spk: spk for spk in {sp.speaker for sp in spans}}  # osoba -> grupa po łączeniu
    clusters = {spk: v for spk, v in sums.items()}

    def unit(v: np.ndarray) -> np.ndarray:
        n = np.linalg.norm(v)
        return v / n if n else v

    while len(clusters) > 1:  # łączenie od najpodobniejszej pary, aż nic nie przekracza progu
        ids = list(clusters)
        units = np.array([unit(clusters[i]) for i in ids])
        sim = units @ units.T
        np.fill_diagonal(sim, -1.0)
        a, b = np.unravel_index(int(np.argmax(sim)), sim.shape)
        if sim[a, b] < threshold:
            break
        keep, gone = ids[a], ids[b]
        clusters[keep] = clusters[keep] + clusters.pop(gone)
        for spk, g in group.items():
            if g == gone:
                group[spk] = keep

    cent = {g: unit(v) for g, v in clusters.items()}
    out = []
    for sp, e in zip(spans, embeddings, strict=True):
        g = group[sp.speaker]
        if e is not None and g in cent and len(cent) > 1:
            scores = {k: float(e @ c) for k, c in cent.items()}
            best = max(scores, key=scores.get)
            if best != g and scores[best] - scores[g] >= margin and scores[best] >= threshold - 0.15:
                g = best
        out.append(SpeakerSpan(sp.start, sp.end, g))

    totals: dict[int, float] = {}  # numeracja od najdłużej mówiącej osoby: 0, 1, 2…
    for sp in out:
        totals[sp.speaker] = totals.get(sp.speaker, 0.0) + (sp.end - sp.start)
    order = {g: i for i, g in enumerate(sorted(totals, key=lambda g: -totals[g]))}
    return [SpeakerSpan(sp.start, sp.end, order[sp.speaker]) for sp in out]


class SpeakerLookup:
    """Szybkie przypisanie chwili w nagraniu do mówcy (najbliższy fragment)."""

    def __init__(self, spans: list[SpeakerSpan]) -> None:
        self.spans = sorted(spans, key=lambda s: s.start)
        self.starts = [s.start for s in self.spans]

    def at(self, t: float) -> int | None:
        if not self.spans:
            return None
        i = bisect.bisect_right(self.starts, t) - 1
        best, best_dist = None, float("inf")
        # sprawdzamy kilka sąsiednich fragmentów (mogą na siebie nachodzić)
        for j in range(max(0, i - 3), min(len(self.spans), i + 2)):
            s = self.spans[j]
            dist = 0.0 if s.start <= t <= s.end else min(abs(t - s.start), abs(t - s.end))
            if dist < best_dist:
                best, best_dist = s.speaker, dist
        return best
