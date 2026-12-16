import wave

import numpy as np

from transkrypter.waveform import compute_peaks, load_peaks


def _wav(path, data, rate=16000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.astype(np.int16).tobytes())


def test_peaks_follow_loudness(tmp_path):
    rate = 16000
    data = np.concatenate([np.zeros(2 * rate), np.full(2 * rate, 12000)])  # cisza, potem głośno
    _wav(tmp_path / "a.wav", data)
    peaks = compute_peaks(tmp_path / "a.wav", bars=40)
    assert len(peaks) == 40
    assert max(peaks) == 1.0
    assert max(peaks[:18]) < 0.05 and min(peaks[22:]) > 0.9


def test_load_peaks_caches_to_file(tmp_path):
    _wav(tmp_path / "a.wav", np.full(16000, 5000))
    cache = tmp_path / "peaks.json"
    first = load_peaks(tmp_path / "a.wav", cache, bars=10)
    assert cache.exists()
    (tmp_path / "a.wav").unlink()  # drugi raz czytamy już z pliku
    assert load_peaks(tmp_path / "a.wav", cache, bars=10) == first


def test_broken_file_gives_empty_peaks(tmp_path):
    (tmp_path / "x.mp3").write_bytes(b"to nie jest dzwiek")
    assert compute_peaks(tmp_path / "x.mp3") == []
