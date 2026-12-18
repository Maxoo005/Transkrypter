"""Pasek boczny (logo, „Nowa transkrypcja”, lista nagrań z postępem) i formularz nowej transkrypcji."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from typing import TYPE_CHECKING

import customtkinter as ctk

from . import theme as T
from .engine import LANGUAGES, MODELS, SPEAKER_MODES, Segment, fmt_time
from .gui_common import blue_button, checkbox, entry, option_menu, outline_button

if TYPE_CHECKING:
    from .gui import App, Job

LIST_LIMIT = 200
AUDIO_EXT = {
    ".mp3", ".m4a", ".ogg", ".opus", ".oga", ".wav", ".aac", ".flac", ".wma", ".amr",
    ".webm", ".mp4", ".mkv", ".mov", ".3gp", ".mpga", ".m4b", ".caf",
}


def spaced(text: str) -> str:
    return "\u2009".join(text)  # rozstrzelone kapitaliki jak w projekcie


def clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def minutes(seconds: float) -> str:
    return f"{max(1, round(seconds / 60))} min"


class Sidebar(ctk.CTkFrame):
    def __init__(self, master, app: App) -> None:
        super().__init__(master, fg_color=T.INK, corner_radius=0, width=310)
        self.app = app
        self.grid_propagate(False)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)
        self._job_widgets: tuple[ctk.CTkLabel, ctk.CTkProgressBar | None] | None = None
        self._search_job = None

        head = tk.Frame(self, bg=T.INK)
        head.grid(row=0, column=0, sticky="ew", padx=30, pady=(30, 22))
        T.logo(head, size=22).pack(side="left", pady=(8, 0))
        ctk.CTkLabel(head, text=T.APP_NAME, font=T.font(T.SERIF, 32), text_color=T.SIDE_TEXT).pack(
            side="left", padx=(12, 0))

        self.new_btn = blue_button(self, "+    Nowa transkrypcja", app.show_new, height=52)
        self.new_btn.grid(row=1, column=0, sticky="ew", padx=26)

        ctk.CTkLabel(self, text=spaced("NAGRANIA"), font=T.font(T.SANS, 12), text_color=T.SIDE_MUTED,
                     anchor="w").grid(row=2, column=0, sticky="ew", padx=34, pady=(28, 6))
        self.search = ctk.CTkEntry(
            self, placeholder_text="Szukaj we wszystkich…  (#tag)", height=34, corner_radius=6, border_width=1,
            fg_color=T.SIDE_HOVER, border_color=T.SIDE_LINE, text_color=T.SIDE_TEXT,
            placeholder_text_color=T.SIDE_MUTED, font=T.font(T.SANS, 13),
        )
        self.search.grid(row=3, column=0, sticky="ew", padx=26, pady=(0, 10))
        self.search.bind("<KeyRelease>", lambda _e: self._schedule())

        self.list = ctk.CTkScrollableFrame(self, fg_color=T.INK, corner_radius=0,
                                           scrollbar_button_color=T.SIDE_LINE,
                                           scrollbar_button_hover_color=T.SLATE)
        self.list.grid(row=4, column=0, sticky="nsew", padx=(18, 6))
        self.list.grid_columnconfigure(0, weight=1)

        ctk.CTkFrame(self, height=1, fg_color=T.SIDE_LINE, corner_radius=0).grid(
            row=5, column=0, sticky="ew", padx=26)
        foot = tk.Frame(self, bg=T.INK)
        foot.grid(row=6, column=0, sticky="ew", padx=26, pady=(14, 22))
        foot.grid_columnconfigure(1, weight=1)
        self.f_model = self._foot_row(foot, 0, "Model")
        self.f_lang = self._foot_row(foot, 1, "Język")

    def _foot_row(self, foot, row: int, label: str) -> ctk.CTkLabel:
        ctk.CTkLabel(foot, text=label, font=T.font(T.SANS, 15), text_color=T.SIDE_MUTED, anchor="w").grid(
            row=row, column=0, sticky="w", pady=1)
        value = ctk.CTkLabel(foot, text="", font=T.font(T.MONO_BOLD, 15), text_color=T.SIDE_TEXT, anchor="e")
        value.grid(row=row, column=1, sticky="e", pady=1)
        return value

    def set_footer(self, model: str, lang: str) -> None:
        self.f_model.configure(text=model)
        self.f_lang.configure(text=lang)

    # ---------- lista ----------
    def _schedule(self) -> None:
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(250, self.refresh)

    @property
    def query(self) -> str:
        return self.search.get().strip()

    def refresh(self) -> None:
        app = self.app
        for w in self.list.winfo_children():
            w.destroy()
        self._job_widgets = None
        row = 0
        job = app.job
        if job is not None and job.kind == "transcribe":
            sub = f"{minutes(job.duration)} · trwa {job.progress * 100:.0f}%" if job.duration else \
                f"trwa {job.progress * 100:.0f}%"
            self._job_widgets = self._item(row, job.title, sub, app.view == "new", app.show_new, job.progress)
            row += 1
        q = self.query
        entries = app.library.search(q) if q else app.library.entries()
        for e in entries[:LIST_LIMIT]:
            notes_job = job is not None and job.kind == "notes" and job.entry_id == e.id
            if notes_job:
                sub = f"{minutes(e.transcript.duration)} · notatki {job.progress * 100:.0f}%"
            else:
                sub = f"{minutes(e.transcript.duration)} · {'notatki AI' if e.notes else 'gotowe'}"
            title = ("★ " if e.favorite else "") + e.title
            selected = app.view == "entry" and app.current_id == e.id
            widgets = self._item(row, title, sub, selected, lambda i=e.id: app.show_entry(i),
                                 job.progress if notes_job else None)
            if notes_job:
                self._job_widgets = widgets
            row += 1
        if row == 0:
            msg = "Nic nie znaleziono." if q else "Tu pojawią się Twoje nagrania."
            ctk.CTkLabel(self.list, text=msg, font=T.font(T.SANS, 14), text_color=T.SIDE_MUTED).grid(
                row=0, column=0, pady=16, padx=14, sticky="w")
        elif len(entries) > LIST_LIMIT:
            ctk.CTkLabel(self.list, text=f"…i {len(entries) - LIST_LIMIT} więcej – użyj wyszukiwania",
                         font=T.font(T.SANS, 12), text_color=T.SIDE_MUTED).grid(row=row, column=0, pady=8)

    def _item(self, row: int, title: str, sub: str, selected: bool, command, progress: float | None = None):
        bg = T.SIDE_SELECTED if selected else T.INK
        f = ctk.CTkFrame(self.list, fg_color=bg, corner_radius=8)
        f.grid(row=row, column=0, sticky="ew", pady=2)
        t = ctk.CTkLabel(f, text=clip(title, 30), font=T.font(T.SANS_BOLD, 16), text_color=T.SIDE_TEXT, anchor="w")
        t.pack(fill="x", padx=18, pady=(12, 0))
        s = ctk.CTkLabel(f, text=sub, font=T.font(T.MONO, 13), text_color=T.SIDE_MUTED, anchor="w")
        s.pack(fill="x", padx=18, pady=(0, 12 if progress is None else 4))
        bar = None
        if progress is not None:
            bar = ctk.CTkProgressBar(f, height=4, corner_radius=2, fg_color=T.SIDE_LINE, progress_color=T.PERIWINKLE)
            bar.set(progress)
            bar.pack(fill="x", padx=18, pady=(0, 14))
        for w in (f, t, s):
            w.bind("<Button-1>", lambda _e: command())
            if not selected:
                w.bind("<Enter>", lambda _e: f.configure(fg_color=T.SIDE_HOVER))
                w.bind("<Leave>", lambda _e: f.configure(fg_color=T.INK))
            w.configure(cursor="hand2")
        return s, bar

    def update_job(self, job: Job) -> None:
        """Odświeża tylko pozycję z postępem (bez przebudowy całej listy)."""
        if self._job_widgets is None:
            return
        label, bar = self._job_widgets
        pct = f"{job.progress * 100:.0f}%"
        if job.kind == "transcribe":
            label.configure(text=f"{minutes(job.duration)} · trwa {pct}" if job.duration else f"trwa {pct}")
        else:
            label.configure(text=f"{minutes(job.duration)} · notatki {pct}")
        if bar is not None:
            bar.set(job.progress)


class NewPage(ctk.CTkFrame):
    """Formularz nowej transkrypcji, a w trakcie pracy – postęp z tekstem na żywo."""

    def __init__(self, master, app: App) -> None:
        super().__init__(master, fg_color=T.MIST, corner_radius=0)
        self.app = app
        self.file: Path | None = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.form = ctk.CTkFrame(self, fg_color=T.MIST, corner_radius=0)
        self.progress_view = ctk.CTkFrame(self, fg_color=T.MIST, corner_radius=0)
        self._build_form()
        self._build_progress()
        self.show_form()

    # ---------- formularz ----------
    def _build_form(self) -> None:
        f = self.form
        f.grid_columnconfigure(0, weight=1)
        px = 56
        ctk.CTkLabel(f, text="Nowa transkrypcja", font=T.font(T.SERIF, 42), text_color=T.INK, anchor="w").grid(
            row=0, column=0, sticky="ew", padx=px, pady=(44, 0))
        ctk.CTkLabel(f, text="Wszystko dzieje się na tym komputerze – nagranie nigdzie nie jest wysyłane.",
                     font=T.font(T.SANS, 15), text_color=T.SLATE, anchor="w").grid(
            row=1, column=0, sticky="ew", padx=px, pady=(0, 22))

        self.drop = ctk.CTkFrame(f, fg_color=T.PAPER, border_width=2, border_color=T.SKY, corner_radius=14)
        self.drop.grid(row=2, column=0, sticky="ew", padx=px)
        inner = tk.Frame(self.drop, bg=T.PAPER)
        inner.pack(pady=26)
        T.logo(inner, bg=T.PAPER, light=T.BLUE, accent=T.INK, size=24).pack()
        self.drop_lbl = ctk.CTkLabel(inner, text="Przeciągnij tutaj nagranie", font=T.font(T.SERIF, 26),
                                     text_color=T.INK)
        self.drop_lbl.pack(pady=(10, 0))
        self.drop_sub = ctk.CTkLabel(inner, text="MP3, M4A, WAV, OGG, FLAC, a nawet wideo – dowolnie długie",
                                     font=T.font(T.SANS, 14), text_color=T.SLATE)
        self.drop_sub.pack()
        outline_button(inner, "Wybierz z dysku…", self.pick_file, width=170).pack(pady=(12, 0))

        card = ctk.CTkFrame(f, fg_color=T.WHITE, corner_radius=14)
        card.grid(row=3, column=0, sticky="ew", padx=px, pady=18)
        for c in range(3):
            card.grid_columnconfigure(c, weight=1, uniform="opt")

        def label(text, r, c, span=1):
            ctk.CTkLabel(card, text=text, font=T.font(T.MONO, 12), text_color=T.SLATE, anchor="w").grid(
                row=r, column=c, columnspan=span, sticky="w", padx=22, pady=(18 if r == 0 else 10, 4))

        label("JĘZYK", 0, 0)
        label("MODEL", 0, 1)
        label("MÓWCY", 0, 2)
        self.lang = option_menu(card, list(LANGUAGES), command=lambda _v: self._footer())
        self.lang.grid(row=1, column=0, sticky="ew", padx=22)
        self.model = option_menu(card, list(MODELS), command=lambda _v: self._footer())
        self.model.grid(row=1, column=1, sticky="ew", padx=22)
        self.speakers = option_menu(card, list(SPEAKER_MODES))
        self.speakers.grid(row=1, column=2, sticky="ew", padx=22)

        self.lecture = checkbox(card, "Wykład – rozpoznaj prowadzącego i studentów")
        self.lecture.grid(row=2, column=0, columnspan=3, sticky="w", padx=22, pady=(18, 0))
        ai = tk.Frame(card, bg=T.WHITE)
        ai.grid(row=3, column=0, columnspan=3, sticky="ew", padx=22, pady=(12, 0))
        self.ai_on = checkbox(ai, "Notatki AI po transkrypcji", state="disabled")
        self.ai_on.pack(side="left")
        self.ai_model = option_menu(ai, ["(sprawdzam Ollamę…)"], width=260, state="disabled")
        self.ai_model.pack(side="left", padx=(16, 10))
        self.ai_info = ctk.CTkLabel(ai, text="", font=T.font(T.SANS, 13), text_color=T.SLATE)
        self.ai_info.pack(side="left")
        self.ai_info.bind("<Button-1>", lambda _e: self.app.ollama_help() if not self.app.ai_models else None)
        label("UCZESTNICY  ·  OPCJONALNIE, POMAGA NOTATKOM AI NAZWAĆ OSOBY", 4, 0, 3)
        self.participants = entry(card, "np. Tomasz Chabinka – prelegent; Anna – moderatorka")
        self.participants.grid(row=5, column=0, columnspan=3, sticky="ew", padx=22, pady=(0, 22))

        run = tk.Frame(f, bg=T.MIST)
        run.grid(row=4, column=0, sticky="ew", padx=px)
        self.start_btn = blue_button(run, "Transkrybuj", self.start, width=200, height=52, state="disabled")
        self.start_btn.pack(side="left")
        self.hint = ctk.CTkLabel(run, text="Najpierw wybierz nagranie.", font=T.font(T.SANS, 14),
                                 text_color=T.SLATE)
        self.hint.pack(side="left", padx=18)
        self._footer()

    def _footer(self) -> None:
        self.app.sidebar.set_footer(MODELS[self.model.get()], self.lang.get().lower()
                                    if LANGUAGES[self.lang.get()] else "auto")

    def pick_file(self) -> None:
        from tkinter import filedialog

        types = [("Nagrania audio/wideo", " ".join(f"*{e}" for e in sorted(AUDIO_EXT))), ("Wszystkie pliki", "*.*")]
        p = filedialog.askopenfilename(title="Wybierz nagranie", filetypes=types)
        if p:
            self.set_file(Path(p))

    def set_file(self, path: Path) -> None:
        self.file = path
        size_mb = path.stat().st_size / 1_048_576
        self.drop_lbl.configure(text=clip(path.name, 60))
        warn = "  ·  nietypowe rozszerzenie – spróbuję mimo to" if path.suffix.lower() not in AUDIO_EXT else ""
        self.drop_sub.configure(text=f"{size_mb:.1f} MB{warn}  ·  możesz przeciągnąć inny plik")
        self.drop.configure(border_color=T.BLUE)
        self._update_start()

    def _update_start(self) -> None:
        busy = self.app.job is not None
        ok = self.file is not None and not busy
        self.start_btn.configure(state="normal" if ok else "disabled")
        if busy:
            self.hint.configure(text="Poczekaj, aż skończą się Notatki AI – karta graficzna jest zajęta.")
        elif self.file is None:
            self.hint.configure(text="Najpierw wybierz nagranie.")
        else:
            self.hint.configure(text="Gotowe do startu. Możesz w tym czasie przeglądać inne nagrania.")

    def set_ai_models(self, models: dict[str, str] | None) -> None:
        if models is None:
            self.ai_model.configure(values=["Ollama niedostępna"])
            self.ai_model.set("Ollama niedostępna")
            self.ai_info.configure(text="Jak włączyć notatki AI? →", text_color=T.BLUE, cursor="hand2")
            return
        if not models:
            self.ai_model.configure(values=["brak modeli"])
            self.ai_model.set("brak modeli")
            self.ai_info.configure(text="Pobierz model Bielik →", text_color=T.BLUE, cursor="hand2")
            return
        self.ai_model.configure(values=list(models), state="normal")
        self.ai_model.set(next(iter(models)))
        self.ai_on.configure(state="normal")
        self.ai_info.configure(text="lokalnie i za darmo", text_color=T.SLATE, cursor="arrow")

    def start(self) -> None:
        if not self.file or self.app.job is not None:
            return
        ai_model = None
        if self.app.ai_models and self.ai_on.get():
            ai_model = self.app.ai_models.get(self.ai_model.get())
        self.app.start_transcription(
            self.file, MODELS[self.model.get()], LANGUAGES[self.lang.get()], SPEAKER_MODES[self.speakers.get()],
            bool(self.lecture.get()), ai_model, self.participants.get().strip(),
        )

    def reset_form(self) -> None:
        self.file = None
        self.drop_lbl.configure(text="Przeciągnij tutaj nagranie")
        self.drop_sub.configure(text="MP3, M4A, WAV, OGG, FLAC, a nawet wideo – dowolnie długie")
        self.drop.configure(border_color=T.SKY)
        self._update_start()

    # ---------- postęp ----------
    def _build_progress(self) -> None:
        p = self.progress_view
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(5, weight=1)
        px = 56
        self.p_title = ctk.CTkLabel(p, text="", font=T.font(T.SERIF, 42), text_color=T.INK, anchor="w")
        self.p_title.grid(row=0, column=0, sticky="ew", padx=px, pady=(44, 0))
        self.p_meta = ctk.CTkLabel(p, text="", font=T.font(T.MONO, 14), text_color=T.SLATE, anchor="w")
        self.p_meta.grid(row=1, column=0, sticky="ew", padx=px)
        bar_row = tk.Frame(p, bg=T.MIST)
        bar_row.grid(row=2, column=0, sticky="ew", padx=px, pady=(22, 6))
        self.p_bar = ctk.CTkProgressBar(bar_row, height=8, corner_radius=4, fg_color=T.SKY, progress_color=T.BLUE)
        self.p_bar.set(0)
        self.p_bar.pack(side="left", fill="x", expand=True)
        self.p_cancel = outline_button(bar_row, "Anuluj", self.app.cancel_job, width=100)
        self.p_cancel.pack(side="left", padx=(18, 0))
        self.p_status = ctk.CTkLabel(p, text="", font=T.font(T.SANS, 14), text_color=T.SLATE, anchor="w")
        self.p_status.grid(row=3, column=0, sticky="ew", padx=px)
        ctk.CTkFrame(p, height=1, fg_color=T.LINE, corner_radius=0).grid(row=4, column=0, sticky="ew", padx=px,
                                                                          pady=(18, 0))
        self.live = tk.Text(p, bg=T.MIST, fg=T.INK, bd=0, highlightthickness=0, wrap="word", cursor="arrow",
                            font=T.tkfont(T.SANS, 14), spacing1=6, spacing3=6, padx=0, pady=8,
                            tabs=(96,), selectbackground=T.SKY, inactiveselectbackground=T.SKY)
        self.live.tag_configure("ts", font=T.tkfont(T.MONO, 12), foreground=T.SLATE)
        self.live.tag_configure("row", lmargin2=96)
        self.live.grid(row=5, column=0, sticky="nsew", padx=px, pady=(0, 24))
        self.live.configure(state="disabled")

    def show_form(self) -> None:
        self.progress_view.grid_remove()
        self.form.grid(row=0, column=0, sticky="nsew")
        self._update_start()

    def show_progress(self, job: Job) -> None:
        self.form.grid_remove()
        self.progress_view.grid(row=0, column=0, sticky="nsew")
        self.p_title.configure(text=clip(job.title, 48))
        self.update_progress(job)

    def begin(self, job: Job) -> None:
        self.live.configure(state="normal")
        self.live.delete("1.0", "end")
        self.live.configure(state="disabled")
        self.p_bar.set(0)
        self.show_progress(job)

    def update_progress(self, job: Job) -> None:
        self.p_bar.set(job.progress)
        parts = [f"{job.progress * 100:.0f}%"]
        if job.duration:
            parts.insert(0, fmt_time(job.duration))
        if job.eta:
            parts.append(f"zostało ok. {fmt_time(job.eta)}")
        self.p_meta.configure(text="  ·  ".join(parts))
        self.p_status.configure(text=job.status)

    def append_live(self, seg: Segment) -> None:
        if not seg.text:
            return
        at_end = self.live.yview()[1] > 0.98
        self.live.configure(state="normal")
        self.live.insert("end", fmt_time(seg.start), ("ts", "row"))
        self.live.insert("end", f"\t{seg.text.strip()}\n", ("row",))
        self.live.configure(state="disabled")
        if at_end:
            self.live.see("end")
