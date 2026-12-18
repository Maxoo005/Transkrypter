"""Wspólne elementy okna: przyciski w stylu Transkrypt, menu, zapis do formatów, udostępnianie
(Wi-Fi + QR, schowek) i okna dialogowe (edycja wypowiedzi, pytanie o tekst, notatki AI)."""
from __future__ import annotations

import os
import subprocess
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk

from . import theme as T
from .engine import Segment, Transcript, fmt_time
from .exporters import FORMATS, render_html
from .pdf_export import render_text
from .share import ShareServer, qr_image

if TYPE_CHECKING:
    from .ai.notes import Notes

DataFn = Callable[[], "tuple[Transcript, Notes | None, str, bool] | None"]


# ---------- przyciski ----------
def dark_button(master, text: str, command=None, width: int = 64, mono: bool = True, **kw) -> ctk.CTkButton:
    return ctk.CTkButton(master, text=text, command=command, width=width, height=40, corner_radius=6,
                         fg_color=T.INK, hover_color="#22324D", text_color=T.WHITE,
                         font=T.font(T.MONO_BOLD if mono else T.SANS_BOLD, 14), **kw)


def outline_button(master, text: str, command=None, width: int = 120, **kw) -> ctk.CTkButton:
    return ctk.CTkButton(master, text=text, command=command, width=width, height=40, corner_radius=6,
                         fg_color="transparent", hover_color=T.PAPER, border_width=1, border_color=T.SLATE,
                         text_color=T.INK, font=T.font(T.SANS_BOLD, 14), **kw)


def blue_button(master, text: str, command=None, width: int = 160, height: int = 44, **kw) -> ctk.CTkButton:
    return ctk.CTkButton(master, text=text, command=command, width=width, height=height, corner_radius=8,
                         fg_color=T.BLUE, hover_color=T.BLUE_HOVER, text_color=T.WHITE,
                         text_color_disabled="#AFC0E8", font=T.font(T.SANS_BOLD, 15), **kw)


def option_menu(master, values: list[str], width: int = 220, **kw) -> ctk.CTkOptionMenu:
    return ctk.CTkOptionMenu(master, values=values, width=width, height=38, corner_radius=6,
                             fg_color=T.PAPER, button_color=T.PAPER, button_hover_color=T.SKY,
                             text_color=T.INK, dropdown_fg_color=T.WHITE, dropdown_text_color=T.INK,
                             dropdown_hover_color=T.SKY, font=T.font(T.SANS, 14),
                             dropdown_font=T.font(T.SANS, 14), **kw)


def entry(master, placeholder: str = "", height: int = 40, **kw) -> ctk.CTkEntry:
    return ctk.CTkEntry(master, placeholder_text=placeholder, height=height, corner_radius=6, border_width=1,
                        fg_color=T.PAPER, border_color=T.LINE, text_color=T.INK,
                        placeholder_text_color=T.SLATE, font=T.font(T.SANS, 15), **kw)


def checkbox(master, text: str, command=None, **kw) -> ctk.CTkCheckBox:
    return ctk.CTkCheckBox(master, text=text, command=command, corner_radius=4, border_width=2,
                           fg_color=T.BLUE, hover_color=T.BLUE_HOVER, border_color=T.SLATE,
                           text_color=T.INK, font=T.font(T.SANS, 15), **kw)


def popup_menu(button, items: list[tuple[str, Callable[[], None]] | None]) -> None:
    """Rozwija menu pod przyciskiem (None = separator)."""
    menu = tk.Menu(button, tearoff=0, font=T.tkfont(T.SANS, 11), bg=T.WHITE, fg=T.INK,
                   activebackground=T.SKY, activeforeground=T.INK, bd=0, relief="flat")
    for item in items:
        if item is None:
            menu.add_separator()
        else:
            menu.add_command(label=item[0], command=item[1])
    x, y = button.winfo_rootx(), button.winfo_rooty() + button.winfo_height() + 2
    try:
        menu.tk_popup(x, y)
    finally:
        menu.grab_release()


# ---------- zapis ----------
def _safe_name(title: str) -> str:
    return "".join(c for c in title if c not in '<>:"/\\|?*').strip() or "transkrypcja"


class Exporter:
    """Zapis do wybranego formatu z oknem „Zapisz jako” i zapamiętaniem ostatniego pliku."""

    def __init__(self, status: Callable[[str], None]) -> None:
        self.status = status
        self.last_file: Path | None = None

    def save(self, fmt: str, get: DataFn) -> None:
        data = get()
        if data is None:
            return
        tr, notes, title, timestamps = data
        ext, desc, fn = FORMATS[fmt]
        out = filedialog.asksaveasfilename(
            title=f"Zapisz jako {fmt}", defaultextension=ext, filetypes=[(desc, f"*{ext}")],
            initialdir=str(self.last_file.parent if self.last_file else tr.source.parent),
            initialfile=_safe_name(title) + ext,
        )
        if not out:
            return
        try:
            fn(tr, Path(out), title, timestamps, notes)
        except PermissionError:
            messagebox.showerror("Błąd zapisu", "Nie można zapisać – plik jest pewnie otwarty w innym programie.")
            return
        except Exception as e:
            messagebox.showerror("Błąd zapisu", str(e))
            return
        self.last_file = Path(out)
        self.status(f"Zapisano: {out}")
        try:
            os.startfile(out)  # otwiera plik w domyślnym programie
        except OSError:
            pass

    def show_last(self) -> None:
        if self.last_file and self.last_file.exists():
            subprocess.Popen(["explorer", "/select,", str(self.last_file)])
        else:
            messagebox.showinfo("Brak pliku", "Najpierw zapisz transkrypcję w wybranym formacie.")


def copy_text(widget, get: DataFn, status: Callable[[str], None]) -> None:
    data = get()
    if data:
        tr, notes, _, ts = data
        widget.clipboard_clear()
        widget.clipboard_append(render_text(tr, ts, notes))
        status("Skopiowano tekst – wklej go np. w Messengerze lub mailu (Ctrl+V).")


def share_wifi(app, get: DataFn) -> None:
    data = get()
    if data:
        tr, notes, title, ts = data
        ShareDialog(app, app.share_server, render_html(tr, title, ts, notes), title)


# ---------- okna dialogowe ----------
class _Dialog(ctk.CTkToplevel):
    def __init__(self, master, title: str, geometry: str | None = None) -> None:
        super().__init__(master, fg_color=T.MIST)
        self.title(title)
        if geometry:
            self.geometry(geometry)
        self.transient(master.winfo_toplevel())
        self.after(60, self._focus)

    def _focus(self) -> None:
        if self.winfo_exists():
            self.lift()
            self.focus_force()
            try:
                self.grab_set()
            except tk.TclError:
                pass


def ask_text(master, title: str, label: str, initial: str = "", placeholder: str = "") -> str | None:
    """Okienko z jednym polem tekstowym (z wpisaną obecną wartością). None = anulowano."""
    d = _Dialog(master, title)
    d.resizable(False, False)
    result: list[str | None] = [None]
    ctk.CTkLabel(d, text=label, text_color=T.INK, font=T.font(T.SANS, 15), anchor="w").pack(
        fill="x", padx=24, pady=(20, 6))
    e = entry(d, placeholder, width=420)
    if initial:
        e.insert(0, initial)
    e.pack(padx=24)
    btns = ctk.CTkFrame(d, fg_color="transparent")
    btns.pack(fill="x", padx=24, pady=18)

    def ok(_e=None):
        result[0] = e.get().strip()
        d.destroy()

    blue_button(btns, "Zapisz", ok, width=110, height=38).pack(side="right")
    outline_button(btns, "Anuluj", d.destroy, width=100).pack(side="right", padx=8)
    e.bind("<Return>", ok)
    e.bind("<Escape>", lambda _e: d.destroy())
    d.after(120, lambda: (e.focus_set(), e.select_range(0, "end")))
    d.wait_window()
    return result[0]


class ShareDialog(_Dialog):
    """Udostępnianie w sieci lokalnej: kod QR, adres, czas do wyłączenia, przycisk „Zakończ”."""

    def __init__(self, master, server: ShareServer, html: str, title: str) -> None:
        super().__init__(master, "Pokaż na telefonie")
        self.server = server
        self.resizable(False, False)
        try:
            url = server.start(html)
        except OSError as e:
            self.destroy()
            messagebox.showerror("Udostępnianie", f"Nie udało się uruchomić udostępniania: {e}", parent=master)
            return
        img = qr_image(url)
        self._qr = ctk.CTkImage(light_image=img, dark_image=img, size=(240, 240))
        ctk.CTkLabel(self, text=title, text_color=T.INK, font=T.font(T.SERIF, 24), wraplength=380).pack(
            padx=28, pady=(22, 2))
        ctk.CTkLabel(self, text="Zeskanuj aparatem telefonu w tej samej sieci Wi-Fi", text_color=T.SLATE,
                     font=T.font(T.SANS, 14)).pack(padx=28)
        ctk.CTkLabel(self, image=self._qr, text="").pack(padx=28, pady=12)
        link = entry(self, width=380, height=36)
        link.insert(0, url)
        link.configure(state="readonly", font=T.font(T.MONO, 12))
        link.pack(padx=28)
        self.info = ctk.CTkLabel(self, text="", text_color=T.INK, font=T.font(T.MONO, 13))
        self.info.pack(padx=28, pady=(10, 2))
        ctk.CTkLabel(
            self, justify="center", text_color=T.SLATE, wraplength=380, font=T.font(T.SANS, 13),
            text="Tylko do odczytu. Bez kodu z adresu nikt w sieci nic nie zobaczy.\n"
                 "Jeśli Windows zapyta o dostęp do sieci – zezwól dla sieci prywatnej.",
        ).pack(padx=28, pady=(0, 10))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(pady=(4, 22))
        outline_button(btns, "Kopiuj adres", lambda: self._copy(url), width=130).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="Zakończ udostępnianie", width=200, height=40, corner_radius=6,
                      fg_color=T.DANGER, hover_color="#9E2A21", font=T.font(T.SANS_BOLD, 14),
                      command=self._stop).pack(side="left", padx=6)
        self.protocol("WM_DELETE_WINDOW", self._stop)
        self._tick()

    def _copy(self, url: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(url)

    def _tick(self) -> None:
        if not self.winfo_exists():
            return
        if not self.server.running:
            self.info.configure(text="udostępnianie wyłączone")
            return
        self.info.configure(text=f"wyłączy się samo za ok. {self.server.minutes_left()} min")
        self.after(5000, self._tick)

    def _stop(self) -> None:
        self.server.stop()
        self.destroy()


class EditTurnDialog(_Dialog):
    """Poprawa tekstu wypowiedzi i/lub osoby, która mówi. Czas i podział zostają bez zmian."""

    def __init__(self, master, tr: Transcript, turn: Segment, on_save: Callable[[], None]) -> None:
        super().__init__(master, "Popraw wypowiedź", "600x360")
        self.tr, self.turn, self.on_save = tr, turn, on_save
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 8))
        self.names: dict[str, int] = {}
        if tr.has_speakers:
            for spk, name in tr.speaker_names.items():
                self.names.setdefault(name, spk)
            ctk.CTkLabel(top, text="Mówi", text_color=T.SLATE, font=T.font(T.SANS, 14)).pack(side="left", padx=(0, 8))
            self.who = option_menu(top, list(self.names), width=240)
            self.who.set(tr.name(turn.speaker) if turn.speaker in tr.speaker_names else next(iter(self.names)))
            self.who.pack(side="left")
        ctk.CTkLabel(top, text=f"{fmt_time(turn.start)} – {fmt_time(turn.end)}", text_color=T.SLATE,
                     font=T.font(T.MONO, 13)).pack(side="right")
        self.text = ctk.CTkTextbox(self, wrap="word", font=T.font(T.SANS, 15), fg_color=T.PAPER,
                                   text_color=T.INK, border_width=1, border_color=T.LINE, corner_radius=6)
        self.text.insert("1.0", turn.text)
        self.text.grid(row=1, column=0, sticky="nsew", padx=24)
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=2, column=0, sticky="e", padx=24, pady=18)
        outline_button(btns, "Anuluj", self.destroy, width=100).pack(side="left", padx=8)
        blue_button(btns, "Zapisz", self._save, width=120, height=40).pack(side="left")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(150, self.text.focus_set)

    def _save(self) -> None:
        new = self.text.get("1.0", "end").strip()
        if not new:
            messagebox.showwarning("Pusty tekst", "Wypowiedź nie może być pusta.", parent=self)
            return
        self.turn.text = new
        if self.tr.has_speakers:
            self.turn.speaker = self.names[self.who.get()]
        self.on_save()
        self.destroy()


class NotesDialog(_Dialog):
    """Start notatek AI dla nagrania z biblioteki: wybór modelu i (opcjonalnie) lista uczestników."""

    def __init__(self, master, models: dict[str, str], on_start: Callable[[str, str], None]) -> None:
        super().__init__(master, "Notatki AI")
        self.resizable(False, False)
        ctk.CTkLabel(self, text="Notatki AI", text_color=T.INK, font=T.font(T.SERIF, 26)).pack(
            anchor="w", padx=26, pady=(20, 0))
        ctk.CTkLabel(self, text="Streszczenie, plan z czasami, pojęcia i role osób. Lokalnie, za darmo.",
                     text_color=T.SLATE, font=T.font(T.SANS, 14)).pack(anchor="w", padx=26, pady=(0, 14))
        ctk.CTkLabel(self, text="MODEL", text_color=T.SLATE, font=T.font(T.MONO, 11)).pack(anchor="w", padx=26)
        self.model = option_menu(self, list(models), width=420)
        self.model.pack(padx=26, pady=(2, 12))
        ctk.CTkLabel(self, text="UCZESTNICY (OPCJONALNIE)", text_color=T.SLATE, font=T.font(T.MONO, 11)).pack(
            anchor="w", padx=26)
        self.people = entry(self, "np. Tomasz Chabinka – prelegent; Anna – moderatorka", width=420)
        self.people.pack(padx=26, pady=(2, 4))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=26, pady=18)

        def go():
            choice = self.model.get()
            people = self.people.get().strip()
            self.destroy()
            on_start(models[choice], people)

        blue_button(btns, "✦  Utwórz notatki", go, width=170, height=40).pack(side="right")
        outline_button(btns, "Anuluj", self.destroy, width=100).pack(side="right", padx=8)


OLLAMA_URL = "https://ollama.com/download/windows"
BIELIK_PULL = "ollama pull SpeakLeash/bielik-minitron-7B-v3.0-instruct:Q4_K_M"


class OllamaHelpDialog(_Dialog):
    """Krótka instrukcja: jak dodać darmowe notatki AI (Ollama + Bielik), z ponownym sprawdzeniem bez restartu."""

    def __init__(self, master, missing_program: bool, on_recheck: Callable[[], None]) -> None:
        super().__init__(master, "Notatki AI – jak włączyć")
        self.resizable(False, False)
        ctk.CTkLabel(self, text="Włącz notatki AI", text_color=T.INK, font=T.font(T.SERIF, 26)).pack(
            anchor="w", padx=26, pady=(20, 0))
        ctk.CTkLabel(self, text="Darmowe i lokalne: działają na tym komputerze, bez konta i bez opłat.",
                     text_color=T.SLATE, font=T.font(T.SANS, 14)).pack(anchor="w", padx=26, pady=(0, 14))
        steps = []
        if missing_program:
            steps.append(("1", "Zainstaluj program Ollama (ok. 1 GB).", ("Otwórz ollama.com", self._open)))
        n = str(len(steps) + 1)
        steps.append((n, "Pobierz polski model Bielik 7B (ok. 4,5 GB) – wklej to polecenie w Wiersz polecenia:",
                       ("Kopiuj polecenie", self._copy)))
        steps.append((str(len(steps) + 1), "Wróć tutaj i kliknij „Sprawdź ponownie”.", None))
        for num, text, action in steps:
            row = ctk.CTkFrame(self, fg_color="transparent")
            row.pack(fill="x", padx=26, pady=6)
            ctk.CTkLabel(row, text=num, width=28, height=28, corner_radius=6, fg_color=T.INK, text_color=T.WHITE,
                         font=T.font(T.MONO_BOLD, 14)).pack(side="left", anchor="n")
            box = ctk.CTkFrame(row, fg_color="transparent")
            box.pack(side="left", fill="x", expand=True, padx=(12, 0))
            ctk.CTkLabel(box, text=text, text_color=T.INK, font=T.font(T.SANS, 14), wraplength=400, justify="left",
                         anchor="w").pack(anchor="w")
            if num == n:
                cmd = entry(box, width=400, height=34)
                cmd.insert(0, BIELIK_PULL)
                cmd.configure(state="readonly", font=T.font(T.MONO, 12))
                cmd.pack(anchor="w", pady=(4, 0))
            if action:
                outline_button(box, action[0], action[1], width=170).pack(anchor="w", pady=(6, 0))
        self.info = ctk.CTkLabel(self, text="", text_color=T.SLATE, font=T.font(T.SANS, 13))
        self.info.pack(anchor="w", padx=26, pady=(6, 0))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=26, pady=18)

        def recheck():
            self.destroy()
            on_recheck()

        blue_button(btns, "Sprawdź ponownie", recheck, width=180, height=40).pack(side="right")
        outline_button(btns, "Zamknij", self.destroy, width=100).pack(side="right", padx=8)

    def _open(self) -> None:
        import webbrowser

        webbrowser.open(OLLAMA_URL)

    def _copy(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(BIELIK_PULL)
        self.info.configure(text="Skopiowano – wklej w Wierszu polecenia (Ctrl+V) i naciśnij Enter.")
