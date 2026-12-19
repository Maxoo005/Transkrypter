"""Odtwarzanie nagrania od wybranego momentu (np. po kliknięciu znacznika czasu), z regulacją tempa.
Dekodowanie przez PyAV (każdy format, który obsługuje transkrypcja), dźwięk przez sounddevice.
Przyspieszenie robi filtr ffmpeg „atempo” – szybciej, ale bez „głosu wiewiórki”."""
from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

RATE = 44_100
CHANNELS = 2
SPEEDS = (1.0, 1.25, 1.5, 2.0, 0.75)


def _tempo_graph(speed: float):
    import av.filter

    graph = av.filter.Graph()
    src = graph.add("abuffer", sample_rate=str(RATE), sample_fmt="s16", channel_layout="stereo",
                    time_base=f"1/{RATE}")
    tempo = graph.add("atempo", f"{speed:g}")  # atempo przyjmuje 0.5–2.0, nam wystarcza
    sink = graph.add("abuffersink")
    src.link_to(tempo)
    tempo.link_to(sink)
    graph.configure()
    return graph


class AudioPlayer:
    def __init__(self, on_position: Callable[[float], None] = lambda t: None,
                 on_stop: Callable[[], None] = lambda: None,
                 on_error: Callable[[str], None] = lambda msg: None) -> None:
        self.on_position = on_position
        self.on_stop = on_stop
        self.on_error = on_error
        self.position = 0.0  # ostatnie miejsce w nagraniu (sekundy) – do wznawiania po pauzie
        self.path: Path | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def playing(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def play(self, path: Path, start: float = 0.0, speed: float = 1.0) -> None:
        self.stop()
        self.path = path
        self.position = max(0.0, start)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(path, self.position, speed, self._stop),
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None

    def _run(self, path: Path, start: float, speed: float, stop: threading.Event) -> None:
        try:
            # importy w środku try: brak sounddevice/PortAudio też ma trafić do on_error i on_stop,
            # inaczej wątek ginie po cichu, a interfejs czeka na koniec odtwarzania w nieskończoność
            import av
            import sounddevice as sd

            with av.open(str(path)) as container:
                stream = container.streams.audio[0]
                if start > 0 and stream.time_base:
                    # przeskok trafia w najbliższą wcześniejszą ramkę kluczową; resztę pomijamy niżej
                    container.seek(int(start / stream.time_base), stream=stream, backward=True)
                resampler = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
                graph = _tempo_graph(speed) if abs(speed - 1.0) > 1e-3 else None
                with sd.OutputStream(samplerate=RATE, channels=CHANNELS, dtype="int16") as out:
                    last_report = -1.0
                    for frame in container.decode(stream):
                        if stop.is_set():
                            return
                        t = float(frame.time) if frame.time is not None else start
                        if t + frame.samples / frame.sample_rate < start:
                            continue
                        for chunk in resampler.resample(frame):
                            pcm = chunk.to_ndarray().reshape(-1, CHANNELS)
                            if t < start:  # przycinamy ramkę zaczynającą się przed punktem startu
                                pcm = pcm[int((start - t) * RATE):]
                            if not len(pcm):  # pusta ramka wywraca filtr tempa („Cannot allocate memory”)
                                continue
                            if graph is None:
                                out.write(pcm)
                                continue
                            piece = av.AudioFrame.from_ndarray(pcm.reshape(1, -1).copy(), format="s16",
                                                               layout="stereo")
                            piece.sample_rate = RATE
                            graph.push(piece)
                            while True:
                                try:
                                    done = graph.pull()
                                except (av.BlockingIOError, av.EOFError):
                                    break
                                out.write(done.to_ndarray().reshape(-1, CHANNELS))
                        self.position = max(t, start)
                        if abs(t - last_report) >= 0.25:
                            self.on_position(self.position)
                            last_report = t
                    self.position = 0.0  # dograne do końca – następne „odtwórz” zaczyna od początku
        except Exception as e:  # brak urządzenia audio, uszkodzony plik – nie wywracamy aplikacji
            self.on_error(f"Nie można odtworzyć nagrania: {e}")
        finally:
            if not stop.is_set():
                self.on_stop()
