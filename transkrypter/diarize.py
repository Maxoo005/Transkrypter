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
            threshold=0.5,  # wyżej = mniej osób (0.7 skleja wszystkich w jedną osobę)
        ),
        min_duration_on=0.3,
        min_duration_off=0.5,
    )
    if not config.validate():
        raise RuntimeError("Błędna konfiguracja modeli rozpoznawania mówców.")
    sd = sherpa_onnx.OfflineSpeakerDiarization(config)

    def cb(done: int, total: int) -> int:
        on_progress(done / total if total else 0.0)
        return 1 if cancel.is_set() else 0

    result = sd.process(samples, callback=cb).sort_by_start_time()
    return [SpeakerSpan(r.start, r.end, r.speaker) for r in result]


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
