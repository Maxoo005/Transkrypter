"""Kształt fali do odtwarzacza: głośność nagrania w N „słupkach” (0–1), liczona raz i zapisywana obok wpisu."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

BARS = 600
RATE = 4000  # do kształtu fali wystarczy bardzo niska częstotliwość – dekodowanie jest szybkie


def compute_peaks(path: Path, bars: int = BARS) -> list[float]:
    """Średnia głośność (RMS) w równych odcinkach nagrania, znormalizowana do 0–1. Błąd -> []."""
    import av

    try:
        chunks = []
        with av.open(str(path)) as container:
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            for frame in container.decode(container.streams.audio[0]):
                for out in resampler.resample(frame):
                    chunks.append(out.to_ndarray().reshape(-1))
    except Exception:
        return []
    if not chunks:
        return []
    pcm = np.concatenate(chunks).astype(np.float32)
    edges = np.linspace(0, len(pcm), bars + 1).astype(int)
    rms = np.array([np.sqrt(np.mean(pcm[a:b] ** 2)) if b > a else 0.0 for a, b in zip(edges, edges[1:], strict=False)])
    top = rms.max()
    return [round(float(v), 3) for v in (rms / top if top > 0 else rms)]


def load_peaks(path: Path, cache: Path, bars: int = BARS) -> list[float]:
    """Kształt fali z pliku podręcznego albo policzony na nowo (i zapisany)."""
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
        if isinstance(data, list) and len(data) == bars:
            return [float(v) for v in data]
    except (OSError, ValueError):
        pass
    peaks = compute_peaks(path, bars)
    if peaks:
        try:
            cache.write_text(json.dumps(peaks), encoding="utf-8")
        except OSError:
            pass
    return peaks
