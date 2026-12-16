import sys
import threading
import types
import wave

import numpy as np

from transkrypter.player import RATE, AudioPlayer


class FakeStream:
    written: list = []

    def __init__(self, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def write(self, pcm):
        FakeStream.written.append(pcm.copy())


def test_play_from_offset_skips_audio_before_start(tmp_path, monkeypatch):
    # 4 s nagrania: sekunda 0-2 cisza, 2-4 sygnał; start od 2.0 s -> nie powinno być ciszy na początku
    rate = 16000
    data = np.concatenate([np.zeros(2 * rate), np.full(2 * rate, 8000)]).astype(np.int16)
    path = tmp_path / "t.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())
    FakeStream.written = []
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=FakeStream))
    done = threading.Event()
    player = AudioPlayer(on_stop=done.set, on_error=lambda m: (_ for _ in ()).throw(AssertionError(m)))
    player.play(path, start=2.0)
    assert done.wait(10)
    pcm = np.concatenate(FakeStream.written)
    assert abs(len(pcm) - 2 * RATE) < RATE * 0.1  # zagrane ok. 2 s, a nie 4
    assert np.abs(pcm[: RATE // 10]).mean() > 1000  # od razu sygnał, nie cisza


def test_missing_file_reports_error(tmp_path):
    errors, done = [], threading.Event()
    player = AudioPlayer(on_stop=done.set, on_error=errors.append)
    player.play(tmp_path / "brak.mp3")
    assert done.wait(5)
    assert errors and "Nie można odtworzyć" in errors[0]


def test_double_speed_plays_half_the_samples(tmp_path, monkeypatch):
    rate = 16000
    data = (np.sin(np.arange(4 * rate) * 2 * np.pi * 440 / rate) * 8000).astype(np.int16)
    path = tmp_path / "t.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())
    FakeStream.written = []
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=FakeStream))
    done = threading.Event()
    player = AudioPlayer(on_stop=done.set, on_error=lambda m: (_ for _ in ()).throw(AssertionError(m)))
    player.play(path, start=0.0, speed=2.0)
    assert done.wait(10)
    pcm = np.concatenate(FakeStream.written)
    assert abs(len(pcm) - 2 * RATE) < RATE * 0.15  # 4 s nagrania w 2x -> ok. 2 s
