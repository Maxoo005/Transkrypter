"""Silnik transkrypcji oparty o faster-whisper (lokalnie, GPU z fallbackiem na CPU)."""
from __future__ import annotations

import os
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


@dataclass
class Segment:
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

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments).strip()


class Cancelled(Exception):
    pass


class Transcriber:
    def __init__(self) -> None:
        self._model: WhisperModel | None = None
        self._model_key: tuple[str, str] | None = None
        self.device = "?"

    def load(self, model_name: str, status: Callable[[str], None]) -> WhisperModel:
        last_err: Exception | None = None
        for device, compute in (("cuda", "float16"), ("cpu", "int8")):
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

    def transcribe(
        self,
        path: Path,
        model_name: str,
        language: str | None,
        on_status: Callable[[str], None],
        on_progress: Callable[[float, Segment], None],
        cancel: threading.Event,
    ) -> Transcript:
        model = self.load(model_name, on_status)
        on_status("Analiza nagrania…")
        segments, info = model.transcribe(
            str(path),
            language=language,
            beam_size=5,
            vad_filter=True,  # pomija ciszę - kluczowe przy bardzo długich nagraniach
            vad_parameters={"min_silence_duration_ms": 700},
            condition_on_previous_text=False,  # mniej "zapętleń" w długich plikach
        )
        tr = Transcript(source=path, language=info.language, duration=info.duration, model=model_name)
        on_status(f"Transkrypcja ({'GPU' if self.device == 'cuda' else 'CPU'}, język: {info.language})…")
        for s in segments:  # generator - segmenty przychodzą na bieżąco
            if cancel.is_set():
                raise Cancelled()
            seg = Segment(s.start, s.end, s.text.strip())
            if seg.text:
                tr.segments.append(seg)
            frac = min(s.end / info.duration, 1.0) if info.duration else 0.0
            on_progress(frac, seg)
        return tr


def fmt_time(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
