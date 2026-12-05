import multiprocessing
import sys


def selftest(audio: str, out_pdf: str) -> None:
    """Tryb diagnostyczny: Transkrypter.exe --selftest nagranie.wav wynik.pdf"""
    import threading
    import traceback
    from pathlib import Path

    log = Path(out_pdf).with_suffix(".log")
    try:
        from transkrypter.engine import Transcriber
        from transkrypter.pdf_export import export_pdf

        t = Transcriber()
        tr = t.transcribe(Path(audio), "large-v3-turbo", "pl", lambda s: None, lambda f, s: None,
                          threading.Event(), speakers=0, lecture=True)
        export_pdf(tr, Path(out_pdf), "Selftest")
        log.write_text(f"OK device={t._model_key} segments={len(tr.segments)} speakers={tr.speaker_names}\n"
                       f"{tr.text[:300]}", encoding="utf-8")
    except Exception:
        log.write_text(traceback.format_exc(), encoding="utf-8")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest":
        selftest(sys.argv[2], sys.argv[3])
    else:
        from transkrypter.gui import main

        main()
