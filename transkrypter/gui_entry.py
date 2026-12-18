"""Widok nagrania z biblioteki: nagłówek z eksportem, osoby i tagi, wyszukiwarka, transkrypcja w wierszach
(klik w czas = odtwarzanie, klik w tekst = poprawa), notatki AI i odtwarzacz z kształtem fali."""
from __future__ import annotations

import bisect
import re
import threading
import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk

from . import theme as T
from .engine import fmt_time
from .gui_common import (
    EditTurnDialog, NotesDialog, ask_text, copy_text, dark_button, outline_button, popup_menu, share_wifi,
)
from .library import Entry, search_pattern
from .player import SPEEDS
from .waveform import load_peaks

if TYPE_CHECKING:
    from .gui import App

TIME_COL = 96  # szerokość kolumny z czasem (px)
PAD = 16  # wcięcie wiersza
PLAYER_BG = "#D3DDEA"


class EntryView(ctk.CTkFrame):
    def __init__(self, master, app: App) -> None:
        super().__init__(master, fg_color=T.MIST, corner_radius=0)
        self.app = app
        self.entry: Entry | None = None
        self.mode = "Transkrypcja"
        self.starts: list[float] = []
        self.active = -1
        self.matches: list[tuple[str, str]] = []
        self.match_i = -1
        self.peaks: list[float] = []
        self.speed_i = 0
        self._pos = 0.0
        self._search_job = None
        self._seps: list[tk.Frame] = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)
        self._build_header()
        self._build_toolbar()
        self._build_text()
        self._build_player()

    # ================= budowa =================
    def _build_header(self) -> None:
        px = 56
        head = tk.Frame(self, bg=T.MIST)
        head.grid(row=0, column=0, sticky="ew", padx=px, pady=(40, 0))
        head.grid_columnconfigure(0, weight=1)
        self.title_lbl = ctk.CTkLabel(head, text="", font=T.font(T.SERIF, 40), text_color=T.INK, anchor="w",
                                      justify="left", cursor="hand2")
        self.title_lbl.grid(row=0, column=0, sticky="ew")
        self.title_lbl.bind("<Button-1>", lambda _e: self.rename())
        head.bind("<Configure>", lambda e: self.title_lbl.configure(wraplength=max(200, e.width - 470)))
        self.meta_lbl = ctk.CTkLabel(head, text="", font=T.font(T.MONO, 15), text_color=T.SLATE, anchor="w")
        self.meta_lbl.grid(row=1, column=0, sticky="ew")

        btns = tk.Frame(head, bg=T.MIST)
        btns.grid(row=0, column=1, rowspan=2, sticky="ne", padx=(16, 0), pady=(8, 0))
        outline_button(btns, "Kopiuj tekst", lambda: copy_text(self, self.data, self.app.toast), width=120).pack(
            side="left", padx=(0, 10))
        for label, fmt in ((".pdf", "PDF"), (".docx", "Word (DOCX)"), (".srt", "Napisy SRT"), (".txt", "TXT")):
            dark_button(btns, label, lambda f=fmt: self.app.exporter.save(f, self.data),
                        width=56 + 8 * (len(label) - 4)).pack(side="left", padx=(0, 8))
        self.more_btn = dark_button(btns, "⋯", width=44, mono=False)
        self.more_btn.configure(font=T.font(T.SANS_BOLD, 22))
        self.more_btn.configure(command=lambda: popup_menu(self.more_btn, self._more_items()))
        self.more_btn.pack(side="left")

        self.chips = tk.Frame(self, bg=T.MIST)
        self.chips.grid(row=1, column=0, sticky="ew", padx=px, pady=(14, 0))

    def _build_toolbar(self) -> None:
        bar = tk.Frame(self, bg=T.MIST)
        bar.grid(row=2, column=0, sticky="ew", padx=56, pady=(20, 0))
        bar.grid_columnconfigure(0, weight=1)
        box = tk.Frame(bar, bg=T.MIST)
        box.grid(row=0, column=0, sticky="ew")
        self.search = ctk.CTkEntry(box, placeholder_text="Szukaj w transkrypcji", height=46, corner_radius=6,
                                   border_width=1, fg_color=T.PAPER, border_color=T.SLATE, text_color=T.INK,
                                   placeholder_text_color=T.SLATE, font=T.font(T.SANS, 16))
        self.search.pack(fill="x")
        try:  # miejsce na lupę po lewej
            self.search._entry.grid_configure(padx=(44, 12))
        except (AttributeError, tk.TclError):
            pass
        icon = tk.Canvas(box, width=18, height=18, bg=T.PAPER, highlightthickness=0)
        icon.create_oval(2, 2, 13, 13, outline=T.INK, width=2)
        icon.create_line(11.5, 11.5, 17, 17, fill=T.INK, width=2)
        icon.place(x=16, rely=0.5, anchor="w")
        self.count_lbl = ctk.CTkLabel(box, text="", font=T.font(T.MONO, 13), text_color=T.SLATE,
                                      fg_color=T.PAPER)
        self.count_lbl.place(relx=1.0, x=-14, rely=0.5, anchor="e")
        self.search.bind("<KeyRelease>", self._search_key)
        self.search.bind("<Return>", lambda _e: self.next_match(1))
        self.search.bind("<Shift-Return>", lambda _e: self.next_match(-1))

        self.ts = ctk.CTkCheckBox(bar, text="Pokaż znaczniki czasu", command=self.render, corner_radius=4,
                                  border_width=2, fg_color=T.BLUE, hover_color=T.BLUE_HOVER, border_color=T.SLATE,
                                  text_color=T.INK, font=T.font(T.SANS, 16), checkbox_width=26, checkbox_height=26)
        self.ts.select()
        self.ts.grid(row=0, column=1, padx=(26, 0))
        self.tabs = ctk.CTkSegmentedButton(
            bar, values=["Transkrypcja", "Notatki AI"], command=self._set_mode, height=40, corner_radius=6,
            fg_color=T.PAPER, selected_color=T.SKY, selected_hover_color=T.SKY, unselected_color=T.PAPER,
            unselected_hover_color="#D0DCF2", text_color=T.INK, font=T.font(T.SANS_BOLD, 14),
        )
        self.tabs.set("Transkrypcja")
        self.tabs.grid(row=0, column=2, padx=(24, 0))

        self.banner = ctk.CTkFrame(self, fg_color=T.PAPER, corner_radius=8)
        self.b_lbl = ctk.CTkLabel(self.banner, text="", font=T.font(T.SANS, 14), text_color=T.INK, anchor="w")
        self.b_lbl.pack(side="left", padx=16, pady=10)
        outline_button(self.banner, "Anuluj", self.app.cancel_job, width=90).pack(side="right", padx=10, pady=8)
        self.b_bar = ctk.CTkProgressBar(self.banner, height=6, fg_color=T.SKY, progress_color=T.BLUE, width=220)
        self.b_bar.pack(side="right", padx=10)

    def _build_text(self) -> None:
        wrap = tk.Frame(self, bg=T.MIST)
        wrap.grid(row=4, column=0, sticky="nsew", padx=(56, 20), pady=(18, 0))
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(1, weight=1)
        ctk.CTkFrame(wrap, height=1, fg_color=T.LINE, corner_radius=0).grid(row=0, column=0, sticky="ew",
                                                                             padx=(0, 36))
        tb = tk.Text(wrap, bg=T.MIST, fg=T.INK, bd=0, highlightthickness=0, wrap="word", cursor="arrow",
                     font=T.tkfont(T.SANS, 16), padx=0, pady=0, spacing2=5, insertwidth=0,
                     selectbackground=T.SKY, inactiveselectbackground=T.SKY, selectforeground=T.INK)
        tb.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        sb = ctk.CTkScrollbar(wrap, command=tb.yview, button_color=T.LINE, button_hover_color=T.SLATE,
                              fg_color="transparent")
        sb.grid(row=1, column=1, sticky="ns")
        tb.configure(yscrollcommand=sb.set)
        self.text = tb
        tb.bind("<Configure>", self._resize_seps)

        mono, sans = T.tkfont(T.MONO, 14), T.tkfont(T.SANS, 17)
        tb.tag_configure("ts", font=mono, foreground=T.SLATE)
        tb.tag_configure("ts_on", font=T.tkfont(T.MONO_BOLD, 14), foreground=T.INK)
        tb.tag_configure("body", font=sans, foreground=T.INK)
        tb.tag_configure("first", spacing1=20)
        tb.tag_configure("cont", spacing1=2)
        tb.tag_configure("last", spacing3=20)
        tb.tag_configure("sep", font=(T.family(T.SANS), 1), spacing1=0, spacing3=0)
        tb.tag_configure("hl", background=T.MARK)
        tb.tag_configure("hl_on", background="#F4B740")
        # notatki
        tb.tag_configure("n_title", font=T.tkfont(T.SERIF, 28), foreground=T.INK, spacing1=18, spacing3=2)
        tb.tag_configure("n_meta", font=T.tkfont(T.SANS, 13), foreground=T.SLATE, spacing3=8)
        tb.tag_configure("n_h", font=T.tkfont(T.SERIF, 21), foreground=T.INK, spacing1=22, spacing3=6)
        tb.tag_configure("n_p", font=sans, foreground=T.INK, lmargin1=0, lmargin2=0, spacing1=4)
        tb.tag_configure("n_row", font=sans, lmargin1=PAD, lmargin2=PAD + TIME_COL, tabs=(PAD + TIME_COL,),
                         spacing1=5, spacing3=5)
        tb.tag_configure("n_term", font=T.tkfont(T.SANS_BOLD, 17), foreground=T.INK)
        tb.tag_configure("n_dim", foreground=T.SLATE)
        tb.tag_configure("n_center", justify="center", font=T.tkfont(T.SANS, 16), foreground=T.SLATE,
                         spacing1=60, spacing3=14)
        for tag in ("ts", "body", "who"):
            tb.tag_bind(tag, "<Enter>", lambda _e: tb.configure(cursor="hand2"))
            tb.tag_bind(tag, "<Leave>", lambda _e: tb.configure(cursor="arrow"))
        tb.tag_bind("ts", "<Button-1>", self._on_time_click)
        tb.tag_bind("body", "<Button-1>", self._on_body_click)
        tb.tag_bind("who", "<Button-1>", self._on_name_click)
        tb.configure(state="disabled")

    def _build_player(self) -> None:
        bar = ctk.CTkFrame(self, fg_color=PLAYER_BG, corner_radius=0, height=112)
        bar.grid(row=5, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)
        bar.grid_rowconfigure(0, weight=1)
        ctk.CTkFrame(self, height=1, fg_color=T.LINE, corner_radius=0).grid(row=5, column=0, sticky="new")
        self.play_btn = ctk.CTkButton(bar, text="▶", width=64, height=64, corner_radius=6, fg_color=T.BLUE,
                                      hover_color=T.BLUE_HOVER, text_color=T.WHITE, font=T.font(T.SANS, 24),
                                      command=self.toggle_play)
        self.play_btn.grid(row=0, column=0, padx=(56, 24))
        self.wave = tk.Canvas(bar, bg=PLAYER_BG, height=64, highlightthickness=0, cursor="hand2")
        self.wave.grid(row=0, column=1, sticky="ew")
        self.wave.bind("<Configure>", lambda _e: self.draw_wave())
        self.wave.bind("<Button-1>", self._seek_click)
        self.wave.bind("<B1-Motion>", self._seek_drag)
        self.wave.bind("<ButtonRelease-1>", self._seek_release)
        self.time_lbl = ctk.CTkLabel(bar, text="", font=T.font(T.MONO_BOLD, 16), text_color=T.INK)
        self.time_lbl.grid(row=0, column=2, padx=(24, 20))
        self.speed_btn = outline_button(bar, "1×", self.cycle_speed, width=64)
        self.speed_btn.configure(font=T.font(T.MONO_BOLD, 15), height=46)
        self.speed_btn.grid(row=0, column=3, padx=(0, 56))
        self._dragging = False
        self._drag_pos = 0.0

    # ================= dane =================
    def data(self):
        e = self.entry
        return None if e is None else (e.transcript, e.notes, e.title, bool(self.ts.get()))

    def _save(self) -> None:
        if self.entry is not None:
            self.app.library.save(self.entry)

    def open(self, entry: Entry, mode: str | None = None, query: str = "") -> None:
        same = self.entry is not None and self.entry.id == entry.id
        self.entry = entry
        if not same:
            self.active = -1
            self.peaks = []
            self.speed_i = 0
            self.speed_btn.configure(text="1×")
            if self.search.get():
                self.search.delete(0, "end")
            if query:
                self.search.insert(0, query)
            elif self.focus_get() is not self.search._entry:
                self.search._activate_placeholder()
            self._load_peaks()
        self.mode = mode or (self.mode if same else "Transkrypcja")
        self.tabs.set(self.mode)
        self.refresh_header()
        self.render()
        self.update_banner()
        self.on_play_pos(self.app.player.position if self._is_current_audio() else 0.0)
        self.play_btn.configure(text="❚❚" if self.app.player.playing and self._is_current_audio() else "▶")
        has_audio = entry.audio_path is not None and entry.audio_path.exists()
        self.play_btn.configure(state="normal" if has_audio else "disabled",
                                fg_color=T.BLUE if has_audio else T.SKY)
        self.speed_btn.configure(state="normal" if has_audio else "disabled")

    def refresh_header(self) -> None:
        e = self.entry
        if e is None:
            return
        tr = e.transcript
        self.title_lbl.configure(text=e.title, font=T.font(T.SERIF, 40 if len(e.title) <= 32 else 30))
        lang = {"pl": "polski", "en": "angielski", "de": "niemiecki", "uk": "ukraiński", "ru": "rosyjski",
                "es": "hiszpański", "fr": "francuski"}.get(tr.language, tr.language or "?")
        meta = [fmt_time(tr.duration), lang, f"model {tr.model}"]
        if tr.has_speakers:
            n = len(tr.people())
            few = 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14
            meta.append(f"{n} {'osoba' if n == 1 else 'osoby' if few else 'osób'}")
        meta.append(e.created_label.split(" ")[0])
        self.meta_lbl.configure(text="  ·  ".join(meta))
        self._build_chips()

    def _build_chips(self) -> None:
        for w in self.chips.winfo_children():
            w.destroy()
        e = self.entry
        tr = e.transcript
        if tr.has_speakers:
            people = tr.people()
            total = sum(s for _, s in people) or 1
            colors = {name: T.speaker_color(i) for i, (name, _) in enumerate(people)}
            ranked = sorted(people, key=lambda p: -p[1])
            for name, secs in ranked[:5]:
                chip = ctk.CTkButton(self.chips, text=f"●  {name}   {secs / total * 100:.0f}%", height=30, width=10,
                                     corner_radius=15, fg_color=T.PAPER, hover_color=T.SKY,
                                     text_color=colors[name], font=T.font(T.SANS_BOLD, 13),
                                     command=lambda n=name: self.rename_person(n))
                chip.pack(side="left", padx=(0, 8))
            if len(ranked) > 5:
                more = ctk.CTkButton(self.chips, text=f"+{len(ranked) - 5}", height=30, width=10, corner_radius=15,
                                     fg_color=T.PAPER, hover_color=T.SKY, text_color=T.SLATE,
                                     font=T.font(T.SANS_BOLD, 13))
                more.configure(command=lambda b=more, r=ranked[5:], tot=total: popup_menu(
                    b, [(f"{n}  ·  {s / tot * 100:.0f}%  – zmień nazwę", lambda n=n: self.rename_person(n))
                        for n, s in r]))
                more.pack(side="left", padx=(0, 8))
        star = ctk.CTkButton(self.chips, text="★ ulubione" if e.favorite else "☆ do ulubionych", height=30,
                             width=10, corner_radius=15, fg_color="transparent", hover_color=T.PAPER,
                             text_color=T.BLUE if e.favorite else T.SLATE, font=T.font(T.SANS, 13),
                             command=self.toggle_favorite)
        star.pack(side="left", padx=(8 if tr.has_speakers else 0, 4))
        for tag in e.tags:
            ctk.CTkButton(self.chips, text=f"#{tag}", height=30, width=10, corner_radius=15, fg_color="transparent",
                          hover_color=T.PAPER, text_color=T.BLUE, font=T.font(T.SANS_BOLD, 13),
                          command=lambda t=tag: self.app.filter_sidebar(f"#{t}")).pack(side="left", padx=2)
        ctk.CTkButton(self.chips, text="+ tag" if not e.tags else "✎ tagi", height=30, width=10, corner_radius=15,
                      fg_color="transparent", hover_color=T.PAPER, text_color=T.SLATE, font=T.font(T.SANS, 13),
                      command=self.edit_tags).pack(side="left", padx=2)

    def _more_items(self):
        e = self.entry
        if e is None:
            return []
        ex = self.app.exporter
        return [
            ("Zapisz jako Markdown (Notion, Obsidian)…", lambda: ex.save("Markdown (Notion, Obsidian)", self.data)),
            ("Zapisz jako stronę HTML (do wysłania)…", lambda: ex.save("HTML (przeglądarka, telefon)", self.data)),
            ("Zapisz napisy VTT…", lambda: ex.save("Napisy VTT", self.data)),
            None,
            ("Pokaż na telefonie (Wi-Fi + kod QR)", lambda: share_wifi(self.app, self.data)),
            ("Pokaż ostatni zapisany plik", ex.show_last),
            None,
            ("✦ Utwórz notatki AI ponownie" if e.notes else "✦ Utwórz notatki AI", self.ask_notes),
            ("Zmień nazwę…", self.rename),
            ("Usuń z biblioteki…", self.delete),
        ]

    # ================= akcje =================
    def rename(self) -> None:
        if self.entry is None:
            return
        new = ask_text(self.app, "Zmień nazwę", "Nazwa nagrania", self.entry.title)
        if new:
            self.entry.title = new
            self._save()
            self.refresh_header()
            self.app.sidebar.refresh()

    def rename_person(self, old: str) -> None:
        tr = self.entry.transcript
        new = ask_text(self.app, "Osoba", "Jak nazwać tę osobę? (ta sama nazwa co inna osoba = połączenie)", old)
        if not new or new == old:
            return
        for spk, name in list(tr.speaker_names.items()):
            if name == old:
                tr.speaker_names[spk] = new
        self._save()
        self.refresh_header()
        self.render()

    def toggle_favorite(self) -> None:
        self.entry.favorite = not self.entry.favorite
        self._save()
        self._build_chips()
        self.app.sidebar.refresh()

    def edit_tags(self) -> None:
        cur = ", ".join(self.entry.tags)
        new = ask_text(self.app, "Tagi", "Tagi oddzielone przecinkami", cur, "np. ekonomia, wykład, semestr 3")
        if new is None:
            return
        self.entry.tags = [t.strip().lstrip("#") for t in new.split(",") if t.strip().lstrip("#")]
        self._save()
        self._build_chips()
        self.app.sidebar.refresh()

    def delete(self) -> None:
        e = self.entry
        if not messagebox.askyesno("Usuń z biblioteki",
                                   f"Usunąć „{e.title}” razem z kopią nagrania z biblioteki?\n"
                                   "Oryginalny plik na dysku zostaje. Tego nie da się cofnąć."):
            return
        self.app.delete_entry(e.id)

    def ask_notes(self) -> None:
        if not self.app.ai_models:
            self.app.ollama_help()
            return
        if self.app.job is not None:
            messagebox.showinfo("Notatki AI", "Poczekaj, aż skończy się bieżące zadanie.")
            return
        e = self.entry
        NotesDialog(self.app, self.app.ai_models, lambda model, people: self.app.start_notes(e.id, model, people))

    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self.render()

    def update_banner(self) -> None:
        job = self.app.job
        if job is not None and job.kind == "notes" and self.entry is not None and job.entry_id == self.entry.id:
            self.b_lbl.configure(text=f"✦  {job.status or 'Notatki AI…'}")
            self.b_bar.set(job.progress)
            self.banner.grid(row=3, column=0, sticky="ew", padx=56, pady=(14, 0))
        else:
            self.banner.grid_remove()

    # ================= tekst =================
    def render(self) -> None:
        if self.entry is None:
            return
        tb = self.text
        tb.configure(state="normal")
        tb.delete("1.0", "end")
        for s in self._seps:
            s.destroy()
        self._seps = []
        self.active = -1
        stale = [t for t in tb.tag_names() if re.fullmatch(r"[rtxn]\d+|who:.*|at:.*", t)]
        if stale:
            tb.tag_delete(*stale)
        tb.tag_remove("ts_on", "1.0", "end")
        if self.mode == "Notatki AI":
            self._render_notes()
        else:
            self._render_transcript()
        tb.configure(state="disabled")
        self._highlight(scroll=False)

    def _row_tags(self, ts: bool) -> None:
        tb = self.text
        indent = PAD + (TIME_COL if ts else 0)
        tb.tag_configure("l1", lmargin1=PAD, lmargin2=indent, tabs=(PAD + TIME_COL,))
        tb.tag_configure("l2", lmargin1=indent, lmargin2=indent)
        tb.tag_raise("first")
        tb.tag_raise("cont")
        tb.tag_raise("last")

    def _sep(self) -> None:
        tb = self.text
        f = tk.Frame(tb, height=1, width=max(10, tb.winfo_width() - 4), bg=T.LINE)
        tb.window_create("end", window=f)
        tb.insert("end", "\n", ("sep",))
        self._seps.append(f)

    def _resize_seps(self, e) -> None:
        for s in self._seps:
            s.configure(width=max(10, e.width - 4))

    def _render_transcript(self) -> None:
        tb = self.text
        tr = self.entry.transcript
        ts = bool(self.ts.get())
        self._row_tags(ts)
        colors = {name: T.speaker_color(i) for i, (name, _) in enumerate(tr.people())}
        for name, col in colors.items():
            tb.tag_configure(f"who:{name}", foreground=col, font=T.tkfont(T.SANS_BOLD, 13))
        self.starts = [t.start for t in tr.turns]
        prev = None
        for i, t in enumerate(tr.turns):
            if i:
                self._sep()
            row = f"r{i}"
            start = tb.index("end-1c")
            name = tr.name(t.speaker) if tr.has_speakers else ""
            if ts:
                tb.insert("end", fmt_time(t.start), ("ts", f"t{i}", f"at:{t.start}"))
                tb.insert("end", "\t")
            if name and name != prev:
                tb.insert("end", name, ("who", f"who:{name}", f"n{i}"))
                tb.insert("end", "\n")
                tb.tag_add("l1", start, "end-1c")
                tb.tag_add("first", start, "end-1c")
                mid = tb.index("end-1c")
                tb.insert("end", t.text.strip(), ("body", f"x{i}"))
                tb.insert("end", "\n")
                tb.tag_add("l2", mid, "end-1c")
                tb.tag_add("cont", mid, "end-1c")
                tb.tag_add("last", mid, "end-1c")
            else:
                tb.insert("end", t.text.strip(), ("body", f"x{i}"))
                tb.insert("end", "\n")
                tb.tag_add("l1", start, "end-1c")
                tb.tag_add("first", start, "end-1c")
                tb.tag_add("last", start, "end-1c")
            prev = name
            tb.tag_add(row, start, "end-1c")
        if not tr.turns:
            tb.insert("end", "W nagraniu nie rozpoznano mowy.", ("n_center",))

    def _render_notes(self) -> None:
        tb = self.text
        e = self.entry
        n = e.notes
        job = self.app.job
        if n is None:
            running = job is not None and job.kind == "notes" and job.entry_id == e.id
            tb.insert("end", "Notatki AI są w trakcie tworzenia…" if running else
                      "To nagranie nie ma jeszcze notatek AI.\nStreszczenie, plan z czasami, pojęcia i role osób – "
                      "lokalnie i za darmo.\n", ("n_center",))
            if not running:
                tb.insert("end", "\n", ("n_center",))
                btn = ctk.CTkButton(tb, text="✦  Utwórz notatki AI", command=self.ask_notes, width=200, height=46,
                                    corner_radius=8, fg_color=T.BLUE, hover_color=T.BLUE_HOVER,
                                    font=T.font(T.SANS_BOLD, 15))
                tb.window_create("end-1c", window=btn)
                tb.tag_add("n_center", "end-2c", "end-1c")
            return
        tb.insert("end", (n.title or e.title) + "\n", ("n_title",))
        tb.insert("end", f"Wygenerowane lokalnie przez {n.model} w {fmt_time(n.seconds)} · mogą zawierać błędy – "
                         "kliknij czas, żeby odsłuchać\n", ("n_meta",))
        if n.summary:
            tb.insert("end", "Streszczenie\n", ("n_h",))
            tb.insert("end", n.summary.strip() + "\n", ("n_p",))

        def timed(t: float, parts: list[tuple[str, tuple[str, ...]]]) -> None:
            tb.insert("end", fmt_time(t), ("ts", f"at:{t}", "n_row"))
            tb.insert("end", "\t", ("n_row",))
            for text, tags in parts:
                tb.insert("end", text, ("n_row", *tags))
            tb.insert("end", "\n", ("n_row",))

        if n.outline:
            tb.insert("end", "Plan\n", ("n_h",))
            for o in n.outline:
                timed(o.time, [(o.title, ())])
        if n.terms:
            tb.insert("end", "Pojęcia\n", ("n_h",))
            for t in n.terms:
                timed(t.time, [(t.term, ("n_term",)), (f" – {t.explanation}", ())])
        if n.exam:
            tb.insert("end", "Może być na egzaminie\n", ("n_h",))
            for x in n.exam:
                timed(x.time, [(f"„{x.quote}”", ())])
        if n.roles and e.transcript.has_speakers:
            tb.insert("end", "Kto mówi\n", ("n_h",))
            for role in n.roles.values():
                why = f" – {role.reason}" if role.reason else ""
                tb.insert("end", role.label, ("n_p", "n_term"))
                tb.insert("end", why + "\n", ("n_p", "n_dim"))

    # ---------- kliknięcia ----------
    def _tag_value(self, event, prefix: str) -> str | None:
        for tag in self.text.tag_names(f"@{event.x},{event.y}"):
            if tag.startswith(prefix):
                return tag[len(prefix):]
        return None

    def _on_time_click(self, event) -> None:
        at = self._tag_value(event, "at:")
        if at is not None:
            self.play_from(float(at))

    def _on_body_click(self, event) -> None:
        if self.text.tag_ranges("sel"):  # zaznaczanie tekstu do skopiowania – nie otwieramy edycji
            return
        i = self._tag_value(event, "x")
        if i is None or not i.isdigit():
            return
        tr = self.entry.transcript
        EditTurnDialog(self.app, tr, tr.turns[int(i)], on_save=self._after_edit)

    def _on_name_click(self, event) -> None:
        name = self._tag_value(event, "who:")
        if name:
            self.rename_person(name)

    def _after_edit(self) -> None:
        self._save()
        y = self.text.yview()[0]
        self.render()
        self.text.yview_moveto(y)
        self.app.toast("Zapisano poprawkę.")

    # ---------- wyszukiwanie ----------
    def _search_key(self, event) -> None:
        if event.keysym in ("Return", "Shift_L", "Shift_R"):
            return
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(200, lambda: self._highlight(scroll=True))

    def _highlight(self, scroll: bool) -> None:
        tb = self.text
        tb.tag_remove("hl", "1.0", "end")
        tb.tag_remove("hl_on", "1.0", "end")
        self.matches, self.match_i = [], -1
        words = [w for w in self.search.get().split() if len(w) > 1 and not w.startswith("#")]
        if not words:
            self.count_lbl.configure(text="")
            return
        for w in words:
            pat = search_pattern(w)
            idx = "1.0"
            count = tk.IntVar()
            while True:
                pos = tb.search(pat, idx, stopindex="end", regexp=True, nocase=True, count=count)
                if not pos or count.get() == 0:
                    break
                end = f"{pos}+{count.get()}c"
                tb.tag_add("hl", pos, end)
                self.matches.append((pos, end))
                idx = end
        self.matches.sort(key=lambda m: tuple(int(x) for x in tb.index(m[0]).split(".")))
        if not self.matches:
            self.count_lbl.configure(text="brak")
            return
        self.count_lbl.configure(text=f"{len(self.matches)}")
        if scroll:
            self.next_match(1)

    def next_match(self, step: int) -> str:
        if not self.matches:
            return "break"
        tb = self.text
        tb.tag_remove("hl_on", "1.0", "end")
        self.match_i = (self.match_i + step) % len(self.matches)
        a, b = self.matches[self.match_i]
        tb.tag_add("hl_on", a, b)
        tb.see(a)
        self.count_lbl.configure(text=f"{self.match_i + 1} / {len(self.matches)}")
        return "break"

    # ================= odtwarzacz =================
    def _is_current_audio(self) -> bool:
        e = self.entry
        return e is not None and e.audio_path is not None and self.app.player.path == e.audio_path

    @property
    def speed(self) -> float:
        return SPEEDS[self.speed_i]

    def toggle_play(self) -> None:
        e = self.entry
        if e is None or not (e.audio_path and e.audio_path.exists()):
            return
        player = self.app.player
        if player.playing and self._is_current_audio():
            player.stop()
            self.play_btn.configure(text="▶")
        else:
            start = player.position if self._is_current_audio() else 0.0
            self.play_from(start)

    def play_from(self, t: float) -> None:
        e = self.entry
        if e is None or not (e.audio_path and e.audio_path.exists()):
            return
        self.app.player.play(e.audio_path, t, self.speed)
        self.play_btn.configure(text="❚❚")
        self.on_play_pos(t)

    def cycle_speed(self) -> None:
        self.speed_i = (self.speed_i + 1) % len(SPEEDS)
        self.speed_btn.configure(text=f"{self.speed:g}×".replace(".", ","))
        if self.app.player.playing and self._is_current_audio():
            self.play_from(self.app.player.position)

    def on_play_pos(self, t: float) -> None:
        e = self.entry
        if e is None:
            return
        dur = e.transcript.duration or 1
        if not self._dragging:
            self.time_lbl.configure(text=f"{fmt_time(t)} / {fmt_time(dur)}")
            self._pos = t
            self.draw_wave()
        if self.mode == "Transkrypcja" and self.starts and (self.app.player.playing or t > 0):
            self._set_active(max(0, bisect.bisect_right(self.starts, t) - 1))

    def on_play_stop(self) -> None:
        self.play_btn.configure(text="▶")
        self.on_play_pos(self.app.player.position if self._is_current_audio() else 0.0)

    def _set_active(self, i: int) -> None:
        if i == self.active:
            return
        tb = self.text
        old = self.active
        visible = old < 0 or self._row_visible(old)
        if old >= 0:
            tb.tag_configure(f"r{old}", background="", lmargincolor="")
            tb.tag_remove("ts_on", "1.0", "end")
        self.active = i
        tb.tag_configure(f"r{i}", background=T.SKY, lmargincolor=T.SKY)
        tb.tag_raise(f"r{i}")
        tb.tag_raise("hl")
        tb.tag_raise("hl_on")
        rng = tb.tag_ranges(f"t{i}")
        if rng:
            tb.tag_add("ts_on", rng[0], rng[1])
        if visible and self.app.player.playing and not self._row_visible(i):
            r = tb.tag_ranges(f"r{i}")
            if r:
                tb.see(r[0])

    def _row_visible(self, i: int) -> bool:
        r = self.text.tag_ranges(f"r{i}")
        return bool(r) and self.text.bbox(r[0]) is not None

    # ---------- fala ----------
    def _load_peaks(self) -> None:
        e = self.entry
        if e is None or not (e.audio_path and e.audio_path.exists()):
            return
        cache = e.folder / "peaks.json"
        if cache.exists():
            self.peaks = load_peaks(e.audio_path, cache)
            return
        entry_id, events = e.id, self.app.events
        threading.Thread(target=lambda: events.put(("peaks", entry_id, load_peaks(e.audio_path, cache))),
                         daemon=True).start()

    def set_peaks(self, entry_id: str, peaks: list[float]) -> None:
        if self.entry is not None and self.entry.id == entry_id:
            self.peaks = peaks
            self.draw_wave()

    def draw_wave(self) -> None:
        c = self.wave
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20 or self.entry is None:
            return
        step = 7
        n = max(1, w // step)
        dur = self.entry.transcript.duration or 1
        pos = (self._drag_pos if self._dragging else self._pos) / dur
        e = self.entry
        if not (e.audio_path and e.audio_path.exists()):
            c.create_text(4, h / 2, anchor="w", fill=T.SLATE, font=T.tkfont(T.SANS, 14),
                          text="Brak kopii nagrania w bibliotece – odtwarzanie niedostępne.")
            return
        src = self.peaks
        for k in range(n):
            if src:
                a, b = k * len(src) // n, max(k * len(src) // n + 1, (k + 1) * len(src) // n)
                v = max(src[a:b])
            else:
                v = 0.12
            bh = max(4, v * (h - 8))
            x = k * step + 2
            color = T.BLUE if (k + 0.5) / n <= pos else T.SLATE
            c.create_rectangle(x, (h - bh) / 2, x + 3, (h + bh) / 2, fill=color, outline="")
        cx = max(1, min(w - 2, pos * w))
        c.create_rectangle(cx - 1, 0, cx + 1, h, fill=T.INK, outline="")

    def _frac(self, event) -> float:
        return min(1.0, max(0.0, event.x / max(1, self.wave.winfo_width())))

    def _seek_click(self, event) -> None:
        if self.entry is None:
            return
        self._dragging = True
        self._seek_drag(event)

    def _seek_drag(self, event) -> None:
        if not self._dragging:
            return
        dur = self.entry.transcript.duration or 1
        self._drag_pos = self._frac(event) * dur
        self.time_lbl.configure(text=f"{fmt_time(self._drag_pos)} / {fmt_time(dur)}")
        self.draw_wave()

    def _seek_release(self, event) -> None:
        if not self._dragging:
            return
        self._dragging = False
        t = self._drag_pos
        if self.app.player.playing and self._is_current_audio():
            self.play_from(t)
        else:
            self.app.player.path = self.entry.audio_path
            self.app.player.position = t
            self.on_play_pos(t)
