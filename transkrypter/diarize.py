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
