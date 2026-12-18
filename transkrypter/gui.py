"""Okno aplikacji Transkrypt: pasek boczny z nagraniami + panel (nowa transkrypcja albo wybrane nagranie).
Transkrypcja i notatki AI działają w tle (jedno zadanie naraz – karta graficzna), a w tym czasie można
przeglądać bibliotekę."""
from __future__ import annotations

import queue
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk
from tkinterdnd2 import DND_FILES, TkinterDnD

from . import theme as T
from .ai import AIError, Notes, OllamaProvider, friendly_name, list_ollama_models, make_notes, role_names
from .engine import Cancelled, Transcriber, Transcript
from .gui_common import Exporter, OllamaHelpDialog
from .gui_entry import EntryView
from .gui_sidebar import AUDIO_EXT, NewPage, Sidebar
from .library import Library
from .player import AudioPlayer
from .share import ShareServer


@dataclass
class Job:
    kind: str  # "transcribe" | "notes"
    title: str
    file: Path | None = None
    entry_id: str | None = None
    duration: float = 0.0
    progress: float = 0.0
    status: str = ""
    started: float = field(default_factory=time.time)
    eta: float = 0.0
    t_frac: float = 0.0
    d_frac: float | None = None
    ai_model: str | None = None  # notatki po transkrypcji
    participants: str = ""


def _probe_duration(path: Path) -> float:
    try:
        import av

        with av.open(str(path)) as c:
            return float(c.duration or 0) / 1_000_000
    except Exception:
        return 0.0


class App(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self, library: Library | None = None) -> None:
        T.load_fonts()
        super().__init__(fg_color=T.MIST)
        self.TkdndVersion = TkinterDnD._require(self)
        ctk.set_appearance_mode("light")
        self.title(T.APP_NAME)
        self.geometry("1360x900")
        self.minsize(1100, 760)
        icon = T.base_dir() / "assets" / "icon.ico"
        if icon.exists():
            self.iconbitmap(str(icon))

        self.transcriber = Transcriber()
        self.events: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.worker: threading.Thread | None = None
        self.job: Job | None = None
        self.library = library or Library()
        self.share_server = ShareServer()
        self.player = AudioPlayer(
            on_position=lambda t: self.events.put(("play_pos", t)),
            on_stop=lambda: self.events.put(("play_stop",)),
            on_error=lambda m: self.events.put(("play_error", m)),
        )
        self.exporter = Exporter(self.toast)
        self.ai_models: dict[str, str] = {}  # nazwa wyświetlana -> nazwa modelu w Ollamie
        self.view = "new"
        self.current_id: str | None = None
        self.ollama_running = False

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.sidebar = Sidebar(self, self)
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        self.main = ctk.CTkFrame(self, fg_color=T.MIST, corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_columnconfigure(0, weight=1)
        self.main.grid_rowconfigure(0, weight=1)
        self.new_page = NewPage(self.main, self)
        self.entry_view = EntryView(self.main, self)
        self._toast = ctk.CTkLabel(self.main, text="", fg_color=T.INK, text_color=T.WHITE, corner_radius=8,
                                   font=T.font(T.SANS, 14))
        self._toast_job = None

        self._register_drop(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind_all("<space>", self._space, add="+")

        first = self.library.entries()
        if first:
            self.show_entry(first[0].id)
        else:
            self.show_new()
        self.after(100, self._poll)
        self.check_ollama()

    def check_ollama(self) -> None:
        threading.Thread(target=lambda: self.events.put(("ai_models", list_ollama_models())), daemon=True).start()

    def ollama_help(self) -> None:
        OllamaHelpDialog(self, missing_program=not self.ollama_running, on_recheck=self.check_ollama)

    # ================= nawigacja =================
    def show_new(self) -> None:
        self.view = "new"
        self.entry_view.grid_remove()
        self.new_page.grid(row=0, column=0, sticky="nsew")
        if self.job is not None and self.job.kind == "transcribe":
            self.new_page.show_progress(self.job)
        else:
            self.new_page.show_form()
        self.sidebar.refresh()

    def show_entry(self, entry_id: str, mode: str | None = None) -> None:
        try:
            entry = self.library.load(entry_id)
        except (OSError, ValueError, KeyError):
            messagebox.showerror("Biblioteka", "Nie można otworzyć tego nagrania – plik wpisu jest uszkodzony.")
            return
        if self.current_id != entry_id:
            self.player.stop()
        q = self.sidebar.query
        words = " ".join(w for w in q.split() if not w.startswith("#"))
        self.view = "entry"
        self.current_id = entry_id
        self.new_page.grid_remove()
        self.entry_view.grid(row=0, column=0, sticky="nsew")
        self.entry_view.open(entry, mode=mode, query=words)
        self.sidebar.refresh()

    def filter_sidebar(self, query: str) -> None:
        self.sidebar.search.delete(0, "end")
        self.sidebar.search.insert(0, query)
        self.sidebar.refresh()

    def delete_entry(self, entry_id: str) -> None:
        self.player.stop()
        self.library.delete(entry_id)
        self.current_id = None
        rest = self.library.entries()
        if rest:
            self.show_entry(rest[0].id)
        else:
            self.show_new()
        self.toast("Usunięto z biblioteki.")

    def toast(self, text: str) -> None:
        self._toast.configure(text=f"  {text}  ")
        self._toast.place(relx=0.5, rely=1.0, y=-132, anchor="s")
        self._toast.lift()
        if self._toast_job:
            self.after_cancel(self._toast_job)
        self._toast_job = self.after(4500, self._toast.place_forget)

    # ================= przeciąganie plików =================
    def _register_drop(self, widget) -> None:
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<DropEnter>>", self._drop_enter)
            widget.dnd_bind("<<DropLeave>>", self._drop_leave)
            widget.dnd_bind("<<Drop>>", self._on_drop)
        except Exception:
            pass
        for child in widget.winfo_children():
            self._register_drop(child)

    def _drop_enter(self, event):
        self.new_page.drop.configure(border_color=T.BLUE)
        return event.action

    def _drop_leave(self, event):
        self.new_page.drop.configure(border_color=T.BLUE if self.new_page.file else T.SKY)
        return event.action

    def _on_drop(self, event):
        self._drop_leave(event)
        files = [p for p in (Path(x) for x in self.tk.splitlist(event.data)) if p.is_file()]
        if not files:
            return event.action
        if self.job is not None and self.job.kind == "transcribe":
            messagebox.showinfo("Trwa transkrypcja", "Poczekaj na koniec bieżącej transkrypcji albo ją anuluj.")
            return event.action
        audio = [p for p in files if p.suffix.lower() in AUDIO_EXT]
        self.show_new()
        self.new_page.set_file(audio[0] if audio else files[0])
        if len(files) > 1:
            self.toast(f"Upuszczono {len(files)} plików – wzięto pierwszy: {self.new_page.file.name}")
        return event.action

    def _space(self, event):
        focus = self.focus_get()
        if self.view != "entry" or (focus is not None and focus.winfo_class() in ("Entry", "Text")
                                    and focus is not self.entry_view.text):
            return None
        self.entry_view.toggle_play()
        return "break"

    # ================= zadania w tle =================
    def start_transcription(self, file: Path, model: str, lang: str | None, speakers: int | None, lecture: bool,
                            ai_model: str | None, participants: str) -> None:
        if self.job is not None:
            return
        self.cancel.clear()
        job = Job("transcribe", file.stem, file=file, duration=_probe_duration(file), ai_model=ai_model,
                  participants=participants, d_frac=0.0 if speakers is not None else None,
                  status="Przygotowuję…")
        self.job = job
        self.new_page.begin(job)
        self.sidebar.refresh()
        self.worker = threading.Thread(target=self._work, args=(file, model, lang, speakers, lecture), daemon=True)
        self.worker.start()

    def _work(self, path: Path, model: str, lang: str | None, speakers: int | None, lecture: bool) -> None:
        try:
            tr = self.transcriber.transcribe(
                path, model, lang,
                on_status=lambda s: self.events.put(("status", s)),
                on_progress=lambda f, seg: self.events.put(("progress", f, seg)),
                cancel=self.cancel,
                speakers=speakers,
                lecture=lecture,
                on_diar_progress=lambda f: self.events.put(("diar", f)),
            )
            self.events.put(("done", tr))
        except Cancelled:
            self.events.put(("cancelled",))
        except Exception as e:
            traceback.print_exc()
            self.events.put(("error", str(e)))

    def start_notes(self, entry_id: str, model: str, participants: str) -> None:
        if self.job is not None:
            return
        entry = self.library.load(entry_id)
        self.cancel.clear()
        self.job = Job("notes", entry.title, entry_id=entry_id, duration=entry.transcript.duration,
                       status=f"Notatki AI: uruchamiam {friendly_name(model)}…")
        self.sidebar.refresh()
        if self.view == "entry" and self.current_id == entry_id:
            self.entry_view.update_banner()
            self.entry_view.render()
        self.new_page._update_start()
        self.worker = threading.Thread(target=self._ai_work, args=(entry.transcript, model, participants),
                                       daemon=True)
        self.worker.start()

    def _ai_work(self, tr: Transcript, model: str, participants: str) -> None:
        provider = OllamaProvider(model)
        try:
            self.transcriber.unload()  # zwalniamy kartę dla modelu AI
            notes = make_notes(tr, provider, on_progress=lambda f, s: self.events.put(("ai_progress", f, s)),
                               cancel=self.cancel, participants=participants)
            self.events.put(("ai_done", notes))
        except Cancelled:
            self.events.put(("cancelled",))
        except AIError as e:
            self.events.put(("ai_error", str(e)))
        except Exception as e:
            traceback.print_exc()
            self.events.put(("ai_error", f"Nieoczekiwany błąd: {e}"))
        finally:
            provider.release()

    def cancel_job(self) -> None:
        if self.job is not None:
            self.cancel.set()
            self.job.status = "Anulowanie…"
            self._job_changed()

    def _job_changed(self) -> None:
        job = self.job
        if job is None:
            return
        self.sidebar.update_job(job)
        if job.kind == "transcribe":
            self.new_page.update_progress(job)
        elif self.view == "entry" and self.current_id == job.entry_id:
            self.entry_view.update_banner()

    def _end_job(self) -> Job | None:
        job, self.job = self.job, None
        self.new_page._update_start()
        if self.view == "entry":
            self.entry_view.update_banner()
        return job

    def _transcribed(self, tr: Transcript) -> None:
        job = self._end_job()
        entry = self.library.add(tr, None, job.file, title=job.file.stem)
        took = time.time() - job.started
        self.new_page.reset_form()
        if self.view == "new":
            self.show_entry(entry.id)
        else:
            self.new_page.show_form()
            self.sidebar.refresh()
        self.toast(f"Gotowe: {entry.title} – {len(tr.turns)} wypowiedzi w {_mmss(took)}.")
        if job.ai_model:
            self.start_notes(entry.id, job.ai_model, job.participants)

    def _notes_done(self, notes: Notes) -> None:
        job = self._end_job()
        try:
            entry = self.library.load(job.entry_id)
        except OSError:  # wpis usunięto w trakcie
            self.sidebar.refresh()
            return
        entry.notes = notes
        tr = entry.transcript
        if tr.has_speakers and notes.roles:
            tr.speaker_names = role_names(notes.roles, tr.speaker_names)
        if notes.title and entry.title == tr.source.stem:
            entry.title = notes.title  # tytuł z notatek jest czytelniejszy niż nazwa pliku
        self.library.save(entry)
        if self.view == "entry" and self.current_id == entry.id:
            self.show_entry(entry.id, mode="Notatki AI")
        else:
            self.sidebar.refresh()
        self.toast(f"✦ Notatki AI gotowe w {_mmss(notes.seconds)} – {entry.title}")

    # ================= pętla zdarzeń =================
    def _poll(self) -> None:
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _handle(self, ev: tuple) -> None:
        kind = ev[0]
        job = self.job
        if kind == "status" and job:
            job.status = ev[1]
            self._job_changed()
        elif kind in ("progress", "diar") and job:
            if kind == "progress":
                job.t_frac, seg = ev[1], ev[2]
                self.new_page.append_live(seg)
            else:
                job.d_frac = ev[1]
            job.progress = job.t_frac if job.d_frac is None else 0.75 * job.t_frac + 0.25 * job.d_frac
            elapsed = time.time() - job.started
            job.eta = elapsed / job.progress - elapsed if job.progress > 0.03 else 0.0
            parts = [f"tekst {job.t_frac * 100:.0f}%"]
            if job.d_frac is not None:
                parts.append(f"rozpoznawanie osób {job.d_frac * 100:.0f}%")
            job.status = "Pracuję…  " + "  ·  ".join(parts)
            self._job_changed()
        elif kind == "done":
            self._transcribed(ev[1])
        elif kind == "ai_progress" and job:
            job.progress = ev[1]
            job.status = f"{ev[2]}  ({_mmss(time.time() - job.started)})"
            self._job_changed()
        elif kind == "ai_done":
            self._notes_done(ev[1])
        elif kind == "ai_error":
            self._end_job()
            self.sidebar.refresh()
            if self.view == "entry":
                self.entry_view.render()
            messagebox.showerror("Notatki AI", ev[1] + "\n\nTranskrypcja jest zachowana.")
        elif kind == "cancelled":
            ended = self._end_job()
            if ended and ended.kind == "transcribe":
                self.new_page.show_form()
                if self.view == "new":
                    self.new_page.set_file(ended.file)
            self.sidebar.refresh()
            if self.view == "entry":
                self.entry_view.render()
            self.toast("Anulowano.")
        elif kind == "error":
            ended = self._end_job()
            self.new_page.show_form()
            if ended and ended.file:
                self.new_page.set_file(ended.file)
            self.sidebar.refresh()
            messagebox.showerror("Błąd transkrypcji", ev[1])
        elif kind == "ai_models":
            models = ev[1]
            self.ollama_running = models is not None
            self.ai_models = {friendly_name(m): m for m in models} if models else {}
            self.new_page.set_ai_models(self.ai_models if models is not None else None)
        elif kind == "play_pos":
            if self.view == "entry" and self.entry_view._is_current_audio():
                self.entry_view.on_play_pos(ev[1])
        elif kind == "play_stop":
            self.entry_view.on_play_stop()
        elif kind == "play_error":
            self.entry_view.on_play_stop()
            messagebox.showerror("Odtwarzanie", ev[1])
        elif kind == "peaks":
            self.entry_view.set_peaks(ev[1], ev[2])

    def _on_close(self) -> None:
        if self.job is not None and not messagebox.askyesno(
                "Zamknąć?", "Trwa praca w tle – zamknięcie ją przerwie. Zamknąć mimo to?"):
            return
        self.cancel.set()
        self.share_server.stop()
        self.player.stop()
        self.destroy()


def _mmss(seconds: float) -> str:
    from .engine import fmt_time

    return fmt_time(seconds)


def main() -> None:
    App().mainloop()
