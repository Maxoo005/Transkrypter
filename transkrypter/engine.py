"""Silnik transkrypcji oparty o faster-whisper (lokalnie, GPU z fallbackiem na CPU)
+ rozpoznawanie mówców (sherpa-onnx, CPU) liczone równolegle."""
from __future__ import annotations

import os
import string
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path


def _register_cuda_dlls() -> None:
    """Dodaje katalogi z DLL-kami CUDA (cuBLAS, cuDNN) do ścieżki wyszukiwania."""
    if os.name != "nt":
        return
    roots: list[Path] = []
    if getattr(sys, "frozen", False):
        roots.append(Path(sys._MEIPASS) / "nvidia")  # type: ignore[attr-defined]
    try:
        import nvidia  # type: ignore

        roots.extend(Path(p) for p in nvidia.__path__)
    except Exception:
        pass
    for root in roots:
        for bin_dir in root.glob("*/bin"):
            if any(bin_dir.glob("*.dll")):
                try:
                    os.add_dll_directory(str(bin_dir))
                except OSError:
                    pass
                os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


_register_cuda_dlls()

from faster_whisper import WhisperModel  # noqa: E402
from faster_whisper.audio import decode_audio  # noqa: E402

from .diarize import DiarizationCancelled, SpeakerLookup, diarize_isolated  # noqa: E402

# folder danych zostaje pod starą nazwą – po zmianie nazwy aplikacji nic się nie gubi
APP_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Transkrypter"
MODELS_DIR = APP_DIR / "models"

MODELS = {
    "Szybki (large-v3-turbo)": "large-v3-turbo",
    "Najdokładniejszy (large-v3)": "large-v3",
    "Lekki (small)": "small",
}

LANGUAGES = {
    "Polski": "pl",
    "Wykryj automatycznie": None,
    "Angielski": "en",
    "Niemiecki": "de",
    "Ukraiński": "uk",
    "Rosyjski": "ru",
    "Hiszpański": "es",
    "Francuski": "fr",
}

# None = bez rozpoznawania mówców, 0 = wykryj liczbę osób automatycznie
SPEAKER_MODES = {
    "Rozpoznaj automatycznie": 0,
    "Wyłączone": None,
    "2 osoby": 2,
    "3 osoby": 3,
    "4 osoby": 4,
    "5 osób": 5,
    "6 osób": 6,
}


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: int | None = None


@dataclass
class Word:
    start: float
    end: float
    text: str


@dataclass
class Transcript:
    source: Path
    language: str
    duration: float
    model: str
    segments: list[Segment] = field(default_factory=list)
    turns: list[Segment] = field(default_factory=list)  # wypowiedzi (z mówcą, jeśli rozpoznano)
    speaker_names: dict[int, str] = field(default_factory=dict)

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments).strip()

    @property
    def has_speakers(self) -> bool:
        return bool(self.speaker_names)

    def speaker_stats(self) -> dict[int, float]:
        """Łączny czas mówienia każdej osoby (s)."""
        stats: dict[int, float] = {}
        for t in self.turns:
            if t.speaker is not None:
                stats[t.speaker] = stats.get(t.speaker, 0.0) + (t.end - t.start)
        return stats

    def name(self, speaker: int | None) -> str:
        return self.speaker_names.get(speaker, "?") if speaker is not None else ""

    def people(self) -> list[tuple[str, float]]:
        """Uczestnicy wg nazwy (ta sama nazwa = ta sama osoba) z łącznym czasem mówienia."""
        out: dict[str, float] = {}
        stats = self.speaker_stats()
        for spk, nm in self.speaker_names.items():
            out[nm] = out.get(nm, 0.0) + stats.get(spk, 0.0)
        return list(out.items())

    def named_turns(self) -> list[tuple[str, Segment]]:
        """Wypowiedzi z nazwą osoby; sąsiednie wypowiedzi tej samej nazwy są scalane
        (pozwala połączyć osobę, którą program omyłkowo rozdzielił na dwie)."""
        out: list[tuple[str, Segment]] = []
        for t in self.turns:
            nm = self.name(t.speaker)
            if out and out[-1][0] == nm:
                prev = out[-1][1]
                out[-1] = (nm, Segment(prev.start, t.end, f"{prev.text} {t.text}", prev.speaker))
            else:
                out.append((nm, t))
        return out


class Cancelled(Exception):
    pass


# przybliżone zapotrzebowanie na VRAM (float16, z zapasem na obliczenia)
MODEL_VRAM_MB = {"large-v3-turbo": 3000, "large-v3": 5000, "small": 1200}


def free_vram_mb() -> int | None:
    """Wolna pamięć karty NVIDIA w MB (None, jeśli nie da się sprawdzić)."""
    import subprocess

    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return int(out.stdout.strip().splitlines()[0])
    except Exception:
        return None


def letter(i: int) -> str:
    letters = string.ascii_uppercase
    return letters[i] if i < len(letters) else f"{letters[i // 26 - 1]}{letters[i % 26]}"


def default_names(tr: Transcript, lecture: bool) -> dict[int, str]:
    """Osoba A/B/C wg kolejności pojawienia się; w trybie wykładu osoba mówiąca
    najdłużej to 'Prowadzący', pozostali to 'Student A/B/...'."""
    order: list[int] = []
    for t in tr.turns:
        if t.speaker is not None and t.speaker not in order:
            order.append(t.speaker)
    if not lecture or len(order) < 2:
        return {spk: f"Osoba {letter(i)}" for i, spk in enumerate(order)}
    stats = tr.speaker_stats()
    host = max(stats, key=stats.get)
    names = {host: "Prowadzący"}
    for i, spk in enumerate(s for s in order if s != host):
        names[spk] = f"Student {letter(i)}"
    return names


def _sentences(words: list[Word], max_gap: float = 1.5) -> list[list[Word]]:
    """Dzieli słowa na zdania (kropka/pytajnik/wykrzyknik albo dłuższa pauza)."""
    out: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        if cur and w.start - cur[-1].end > max_gap:
            out.append(cur)
            cur = []
        cur.append(w)
        if w.text.strip().endswith((".", "?", "!", "…")):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def build_turns(words: list[Word], lookup: SpeakerLookup, max_gap: float = 2.5) -> list[Segment]:
    """Każde zdanie dostaje mówcę, który mówi przez większość jego słów (głosowanie
    ważone długością słów - odporne na nieostre granice), a kolejne zdania tej samej
    osoby łączymy w wypowiedź."""
    turns: list[Segment] = []
    for sent in _sentences(words):
        votes: dict[int | None, float] = {}
        for w in sent:
            spk = lookup.at((w.start + w.end) / 2)
            votes[spk] = votes.get(spk, 0.0) + max(w.end - w.start, 0.05)
        spk = max(votes, key=votes.get)
        text = "".join(w.text for w in sent)
        start, end = sent[0].start, sent[-1].end
        last = turns[-1] if turns else None
        if last and last.speaker == spk and start - last.end <= max_gap:
            last.text += text
            last.end = end
        else:
            turns.append(Segment(start, end, text, spk))
    # wygładzenie: pojedyncze 1-2 słowa przypisane innej osobie w środku cudzej wypowiedzi
    # to zwykle błąd na granicy – doklejamy je do sąsiada
    i = 1
    while i < len(turns) - 1:
        t, prev, nxt = turns[i], turns[i - 1], turns[i + 1]
        if prev.speaker == nxt.speaker != t.speaker and len(t.text.split()) <= 2 and t.end - t.start < 1.0:
            prev.text += t.text + nxt.text
            prev.end = nxt.end
            del turns[i : i + 2]
        else:
            i += 1
    for t in turns:
        t.text = t.text.strip()
    return [t for t in turns if t.text]


class Transcriber:
    def __init__(self) -> None:
        self._model: WhisperModel | None = None
        self._model_key: tuple[str, str] | None = None
        self.device = "?"

    def load(self, model_name: str, status: Callable[[str], None]) -> WhisperModel:
        free = free_vram_mb()
        need = MODEL_VRAM_MB.get(model_name, 4000)
        if free is None or free >= need:
            attempts = [("cuda", "float16"), ("cpu", "int8")]
        elif free >= need * 0.6:
            # mało wolnej pamięci (np. włączona gra) - wersja int8 zajmuje ok. połowę
            attempts = [("cuda", "int8_float16"), ("cpu", "int8")]
        else:
            status(f"Karta graficzna ma tylko {free} MB wolnej pamięci – liczę na procesorze (wolniej). "
                   "Zamknij gry/programy graficzne, żeby było szybciej.")
            attempts = [("cpu", "int8")]
        last_err: Exception | None = None
        for device, compute in attempts:
            key = (model_name, f"{device}/{compute}")
            if self._model is not None and self._model_key == key:
                return self._model
            try:
                status(
                    f"Ładowanie modelu {model_name} ({'GPU' if device == 'cuda' else 'CPU'})… "
                    "Za pierwszym razem model jest pobierany, to może potrwać kilka minut."
                )
                MODELS_DIR.mkdir(parents=True, exist_ok=True)
                model = WhisperModel(
                    model_name,
                    device=device,
                    compute_type=compute,
                    download_root=str(MODELS_DIR),
                )
                self._model, self._model_key, self.device = model, key, device
                return model
            except Exception as e:  # brak CUDA / sterowników -> próbujemy CPU
                last_err = e
        raise RuntimeError(f"Nie udało się załadować modelu: {last_err}")

    def unload(self) -> None:
        """Zwalnia model Whisper z pamięci (np. przed uruchomieniem modelu AI na tej samej karcie)."""
        import gc

        self._model, self._model_key, self.device = None, None, "?"
        gc.collect()

    def transcribe(
        self,
        path: Path,
        model_name: str,
        language: str | None,
        on_status: Callable[[str], None],
        on_progress: Callable[[float, Segment], None],
        cancel: threading.Event,
        speakers: int | None = None,
        lecture: bool = False,
        on_diar_progress: Callable[[float], None] = lambda f: None,
    ) -> Transcript:
        diar_result: dict = {}
        diar_thread: threading.Thread | None = None
        if speakers is not None:
            on_status("Wczytywanie nagrania…")
            audio = decode_audio(str(path), sampling_rate=16000)

            def run_diar() -> None:
                try:
                    # osobny proces: sherpa-onnx trzyma GIL i zamrażał okno na długich nagraniach
                    diar_result["spans"] = diarize_isolated(audio, speakers or None, on_diar_progress, cancel)
                except DiarizationCancelled:
                    pass
                except Exception as e:  # noqa: BLE001
                    diar_result["error"] = e

            diar_thread = threading.Thread(target=run_diar, daemon=True)
            diar_thread.start()
            source = audio  # nie dekodujemy pliku drugi raz
        else:
            source = str(path)

        model = self.load(model_name, on_status)
        on_status("Analiza nagrania…")
        segments, info = model.transcribe(
            source,
            language=language,
            beam_size=5,
            vad_filter=True,  # pomija ciszę - kluczowe przy bardzo długich nagraniach
            vad_parameters={"min_silence_duration_ms": 700},
            condition_on_previous_text=False,  # mniej "zapętleń" w długich plikach
            word_timestamps=speakers is not None,
        )
        tr = Transcript(source=path, language=info.language, duration=info.duration, model=model_name)
        on_status(f"Transkrypcja ({'GPU' if self.device == 'cuda' else 'CPU'}, język: {info.language})…")
        words: list[Word] = []
        for s in segments:  # generator - segmenty przychodzą na bieżąco
            if cancel.is_set():
                raise Cancelled()
            seg = Segment(s.start, s.end, s.text.strip())
            if seg.text:
                tr.segments.append(seg)
                if s.words:
                    words.extend(Word(w.start, w.end, w.word) for w in s.words)
            frac = min(s.end / info.duration, 1.0) if info.duration else 0.0
            on_progress(frac, seg)

        if diar_thread is None:
            tr.turns = [Segment(s.start, s.end, s.text) for s in tr.segments]
            return tr

        if diar_thread.is_alive():
            on_status("Transkrypcja gotowa – kończę rozpoznawanie mówców…")
        diar_thread.join()
        if cancel.is_set():
            raise Cancelled()
        if "error" in diar_result:
            raise RuntimeError(f"Rozpoznawanie mówców nie powiodło się: {diar_result['error']}")
        tr.turns = build_turns(words, SpeakerLookup(diar_result["spans"]))
        tr.speaker_names = default_names(tr, lecture)
        return tr


def fmt_time(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
