"""Proste okno aplikacji Transkrypter."""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from tkinterdnd2 import DND_FILES, TkinterDnD

from .engine import (
    LANGUAGES, MODELS, SPEAKER_MODES, Cancelled, Transcriber, Transcript, default_names, fmt_time,
)
from .pdf_export import SPEAKER_COLORS, export_pdf, export_txt, render_text

AUDIO_EXT = {
    ".mp3", ".m4a", ".ogg", ".opus", ".oga", ".wav", ".aac", ".flac", ".wma", ".amr",
    ".webm", ".mp4", ".mkv", ".mov", ".3gp", ".mpga", ".m4b", ".caf",
}
AUDIO_TYPES = [
    ("Nagrania audio/wideo", " ".join(f"*{e}" for e in sorted(AUDIO_EXT))),
    ("Wszystkie pliki", "*.*"),
]
GREY = {"fg_color": "gray40", "hover_color": "gray30"}


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


class App(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self) -> None:
        super().__init__()
        self.TkdndVersion = TkinterDnD._require(self)
        ctk.set_appearance_mode("system")
        ctk.set_default_color_theme("blue")
        self.title("Transkrypter – głosówka → PDF")
        self.geometry("880x760")
        self.minsize(700, 600)
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        icon = base / "assets" / "icon.ico"
        if icon.exists():
            self.iconbitmap(str(icon))

        self.transcriber = Transcriber()
        self.events: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.worker: threading.Thread | None = None
        self.file: Path | None = None
        self.result: Transcript | None = None
        self.started_at = 0.0
        self.t_frac = 0.0
        self.d_frac: float | None = None
        self.name_entries: dict[int, ctk.CTkEntry] = {}

        self._build()
        self._register_drop(self)
        self.after(100, self._poll)

    # ---------- UI ----------
    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        pad = {"padx": 16, "pady": (12, 0)}

        # strefa upuszczania
        self.drop = ctk.CTkFrame(self, border_width=2, border_color="gray50", corner_radius=12)
        self.drop.grid(row=0, column=0, sticky="ew", **pad)
        self.drop.grid_columnconfigure(0, weight=1)
        self.drop_lbl = ctk.CTkLabel(
            self.drop, text="⬇  Przeciągnij tutaj nagranie",
            font=ctk.CTkFont(size=17, weight="bold"),
        )
        self.drop_lbl.grid(row=0, column=0, pady=(16, 2))
        ctk.CTkLabel(self.drop, text="albo", text_color="gray55").grid(row=1, column=0)
        ctk.CTkButton(self.drop, text="📂  Wybierz z dysku…", command=self.pick_file, width=190).grid(
            row=2, column=0, pady=(2, 6)
        )
        self.file_lbl = ctk.CTkLabel(self.drop, text="Nie wybrano pliku", text_color="gray55")
        self.file_lbl.grid(row=3, column=0, pady=(0, 12))

        # opcje
        opts = ctk.CTkFrame(self)
        opts.grid(row=1, column=0, sticky="ew", **pad)
        ctk.CTkLabel(opts, text="Język:").grid(row=0, column=0, padx=(10, 4), pady=(10, 4), sticky="e")
        self.lang = ctk.CTkOptionMenu(opts, values=list(LANGUAGES), width=190)
        self.lang.grid(row=0, column=1, padx=4, pady=(10, 4), sticky="w")
        ctk.CTkLabel(opts, text="Model:").grid(row=0, column=2, padx=(16, 4), pady=(10, 4), sticky="e")
        self.model = ctk.CTkOptionMenu(opts, values=list(MODELS), width=220)
        self.model.grid(row=0, column=3, padx=4, pady=(10, 4), sticky="w")

        ctk.CTkLabel(opts, text="Mówcy:").grid(row=1, column=0, padx=(10, 4), pady=(4, 10), sticky="e")
        self.speakers = ctk.CTkOptionMenu(opts, values=list(SPEAKER_MODES), width=190)
        self.speakers.grid(row=1, column=1, padx=4, pady=(4, 10), sticky="w")
        self.lecture = ctk.CTkCheckBox(
            opts, text="Wykład (prowadzący + studenci)", command=self._lecture_toggled
        )
        self.lecture.grid(row=1, column=2, columnspan=2, padx=(16, 4), pady=(4, 10), sticky="w")
        self.ts = ctk.CTkCheckBox(opts, text="Znaczniki czasu", command=self._refresh_preview)
        self.ts.select()
        self.ts.grid(row=1, column=4, padx=10, pady=(4, 10), sticky="w")

        # uruchamianie
        run = ctk.CTkFrame(self)
        run.grid(row=2, column=0, sticky="ew", **pad)
        run.grid_columnconfigure(1, weight=1)
        self.start_btn = ctk.CTkButton(run, text="▶  Transkrybuj", command=self.start, width=150, state="disabled")
        self.start_btn.grid(row=0, column=0, padx=10, pady=(10, 4))
        self.progress = ctk.CTkProgressBar(run)
        self.progress.set(0)
        self.progress.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=(10, 4))
        self.cancel_btn = ctk.CTkButton(run, text="Anuluj", command=self.do_cancel, width=90, state="disabled", **GREY)
        self.cancel_btn.grid(row=0, column=2, padx=(0, 10), pady=(10, 4))
        self.status = ctk.CTkLabel(run, text="Przeciągnij plik albo wybierz go z dysku.", anchor="w")
        self.status.grid(row=1, column=0, columnspan=3, sticky="ew", padx=10, pady=(0, 8))

        # podgląd
        self.preview = ctk.CTkTextbox(self, wrap="word", font=ctk.CTkFont(size=13))
        self.preview.grid(row=3, column=0, sticky="nsew", padx=16, pady=12)
        self.preview.configure(state="disabled")

        # panel osób (widoczny po transkrypcji z mówcami)
        self.people = ctk.CTkFrame(self)
        self.people.grid_columnconfigure((0, 1, 2), weight=1)

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=5, column=0, sticky="ew", padx=16, pady=(0, 14))
        bottom.grid_columnconfigure(0, weight=1)
        self.txt_btn = ctk.CTkButton(
            bottom, text="Zapisz TXT", command=self.save_txt, width=120, state="disabled", **GREY
        )
        self.txt_btn.grid(row=0, column=1, padx=(0, 8))
        self.pdf_btn = ctk.CTkButton(
            bottom, text="📄  Zapisz PDF", command=self.save_pdf, width=160, state="disabled"
        )
        self.pdf_btn.grid(row=0, column=2)

    # ---------- przeciąganie plików ----------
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
        self.drop.configure(border_color="#2563eb")
        return event.action

    def _drop_leave(self, event):
        self.drop.configure(border_color="gray50")
        return event.action

    def _on_drop(self, event):
        self._drop_leave(event)
        paths = [Path(p) for p in self.tk.splitlist(event.data)]
        files = [p for p in paths if p.is_file()]
        if not files:
            return event.action
        audio = [p for p in files if p.suffix.lower() in AUDIO_EXT]
        self.set_file(audio[0] if audio else files[0])
        if len(files) > 1:
            self.status.configure(text=f"Upuszczono {len(files)} plików – wzięto pierwszy: {self.file.name}")
        return event.action

    # ---------- akcje ----------
    def pick_file(self) -> None:
        p = filedialog.askopenfilename(title="Wybierz nagranie", filetypes=AUDIO_TYPES)
        if p:
            self.set_file(Path(p))

    def set_file(self, path: Path) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Trwa transkrypcja", "Poczekaj na koniec albo kliknij Anuluj.")
            return
        self.file = path
        size_mb = path.stat().st_size / 1_048_576
        self.file_lbl.configure(text=f"🎧  {path.name}  ({size_mb:.1f} MB)", text_color=("gray10", "gray90"))
        self.drop_lbl.configure(text="✔  Plik gotowy – możesz przeciągnąć inny")
        self.start_btn.configure(state="normal")
        warn = "" if path.suffix.lower() in AUDIO_EXT else "  (nietypowe rozszerzenie – spróbuję mimo to)"
        self.status.configure(text="Gotowe do transkrypcji. Kliknij „Transkrybuj”." + warn)

    def start(self) -> None:
        if not self.file:
            return
        self.result = None
        self.cancel.clear()
        self._set_preview("")
        self._show_people(False)
        self.progress.set(0)
        self.t_frac, self.started_at = 0.0, 0.0
        speakers = SPEAKER_MODES[self.speakers.get()]
        self.d_frac = 0.0 if speakers is not None else None
        for b in (self.pdf_btn, self.txt_btn, self.start_btn):
            b.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        args = (self.file, MODELS[self.model.get()], LANGUAGES[self.lang.get()], speakers, bool(self.lecture.get()))
        self.worker = threading.Thread(target=self._work, args=args, daemon=True)
        self.worker.start()

    def do_cancel(self) -> None:
        self.cancel.set()
        self.status.configure(text="Anulowanie…")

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

    def _overall(self) -> float:
        if self.d_frac is None:
            return self.t_frac
        return 0.75 * self.t_frac + 0.25 * self.d_frac

    def _poll(self) -> None:
        try:
            while True:
                ev = self.events.get_nowait()
                kind = ev[0]
                if kind == "status":
                    self.status.configure(text=ev[1])
                elif kind in ("progress", "diar"):
                    if not self.started_at:
                        self.started_at = time.time()
                    if kind == "progress":
                        self.t_frac, seg = ev[1], ev[2]
                        if seg.text:
                            self._append(f"[{fmt_time(seg.start)}] {seg.text}\n")
                    else:
                        self.d_frac = ev[1]
                    frac = self._overall()
                    self.progress.set(frac)
                    elapsed = time.time() - self.started_at
                    eta = elapsed / frac - elapsed if frac > 0.02 else 0
                    parts = [f"Tekst {self.t_frac*100:.0f}%"]
                    if self.d_frac is not None:
                        parts.append(f"mówcy {self.d_frac*100:.0f}%")
                    if eta:
                        parts.append(f"pozostało ok. {fmt_time(eta)}")
                    self.status.configure(text="Pracuję…  " + "  •  ".join(parts))
                elif kind == "done":
                    self._done(ev[1])
                elif kind == "cancelled":
                    self.status.configure(text="Anulowano.")
                    self._finish()
                elif kind == "error":
                    self.status.configure(text="❌ Błąd – szczegóły w okienku.")
                    self._finish()
                    messagebox.showerror("Błąd transkrypcji", ev[1])
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _done(self, tr: Transcript) -> None:
        self.result = tr
        self.progress.set(1)
        took = time.time() - self.started_at if self.started_at else 0
        extra = f" Rozpoznano osób: {len(tr.speaker_names)}." if tr.has_speakers else ""
        self.status.configure(
            text=f"✅ Gotowe! {fmt_time(tr.duration)} nagrania w {fmt_time(took)}.{extra} Kliknij „Zapisz PDF”."
        )
        self._finish()
        self.pdf_btn.configure(state="normal")
        self.txt_btn.configure(state="normal")
        if tr.has_speakers:
            self._build_people()
        self._refresh_preview()

    def _finish(self) -> None:
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")

    # ---------- osoby ----------
    def _show_people(self, show: bool) -> None:
        if show:
            self.people.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 12))
        else:
            self.people.grid_forget()

    def _build_people(self) -> None:
        tr = self.result
        for w in self.people.winfo_children():
            w.destroy()
        self.name_entries.clear()
        ctk.CTkLabel(
            self.people,
            text="Osoby – możesz zmienić nazwy (Enter). Ta sama nazwa dla dwóch pozycji = połączenie w jedną osobę.",
            anchor="w", text_color="gray55",
        ).grid(row=0, column=0, columnspan=3, sticky="ew", padx=10, pady=(8, 2))
        stats = tr.speaker_stats()
        total = sum(stats.values()) or 1
        for i, (spk, name) in enumerate(tr.speaker_names.items()):
            cell = ctk.CTkFrame(self.people, fg_color="transparent")
            cell.grid(row=1 + i // 3, column=i % 3, sticky="ew", padx=8, pady=4)
            cell.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(cell, text="●", text_color=_hex(SPEAKER_COLORS[i % len(SPEAKER_COLORS)]),
                         font=ctk.CTkFont(size=18)).grid(row=0, column=0, padx=(2, 4))
            e = ctk.CTkEntry(cell)
            e.insert(0, name)
            e.grid(row=0, column=1, sticky="ew")
            e.bind("<Return>", lambda _e: self._apply_names())
            e.bind("<FocusOut>", lambda _e: self._apply_names())
            ctk.CTkLabel(cell, text=f"{stats.get(spk, 0) / total * 100:.0f}%", text_color="gray55",
                         width=40).grid(row=0, column=2, padx=(4, 0))
            self.name_entries[spk] = e
        self._register_drop(self.people)
        self._show_people(True)

    def _apply_names(self) -> None:
        if not self.result:
            return
        changed = False
        for spk, e in self.name_entries.items():
            new = e.get().strip() or self.result.speaker_names[spk]
            if self.result.speaker_names.get(spk) != new:
                self.result.speaker_names[spk] = new
                changed = True
        if changed:
            self._refresh_preview()

    def _lecture_toggled(self) -> None:
        if self.result and self.result.has_speakers:
            self.result.speaker_names = default_names(self.result, bool(self.lecture.get()))
            self._build_people()
            self._refresh_preview()

    # ---------- zapis ----------
    def save_pdf(self) -> None:
        if not self.result:
            return
        self._apply_names()
        out = filedialog.asksaveasfilename(
            title="Zapisz PDF", defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
            initialdir=str(self.result.source.parent), initialfile=self.result.source.stem + ".pdf",
        )
        if not out:
            return
        try:
            export_pdf(self.result, Path(out), title=f"Transkrypcja: {self.result.source.stem}",
                       timestamps=bool(self.ts.get()))
        except PermissionError:
            messagebox.showerror("Błąd zapisu PDF", "Nie można zapisać – plik jest pewnie otwarty w innym programie.")
            return
        except Exception as e:
            messagebox.showerror("Błąd zapisu PDF", str(e))
            return
        self.status.configure(text=f"Zapisano: {out}")
        try:
            os.startfile(out)  # otwiera PDF w domyślnej przeglądarce
        except Exception:
            pass

    def save_txt(self) -> None:
        if not self.result:
            return
        self._apply_names()
        out = filedialog.asksaveasfilename(
            title="Zapisz TXT", defaultextension=".txt", filetypes=[("Tekst", "*.txt")],
            initialdir=str(self.result.source.parent), initialfile=self.result.source.stem + ".txt",
        )
        if out:
            export_txt(self.result, Path(out), timestamps=bool(self.ts.get()))
            self.status.configure(text=f"Zapisano: {out}")

    # ---------- pomocnicze ----------
    def _refresh_preview(self) -> None:
        if self.result:
            self._set_preview(render_text(self.result, timestamps=bool(self.ts.get())))

    def _set_preview(self, text: str) -> None:
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("end", text)
        self.preview.configure(state="disabled")

    def _append(self, text: str) -> None:
        self.preview.configure(state="normal")
        self.preview.insert("end", text)
        self.preview.see("end")
        self.preview.configure(state="disabled")


def main() -> None:
    App().mainloop()
