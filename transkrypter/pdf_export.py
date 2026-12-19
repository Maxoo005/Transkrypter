"""Eksport transkrypcji do PDF (z polskimi znakami) i TXT."""
from __future__ import annotations

import datetime as dt
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from fpdf import FPDF

from .engine import Segment, Transcript, fmt_time

if TYPE_CHECKING:
    from .ai.notes import Notes

FONT_CANDIDATES = [
    ("arial.ttf", "arialbd.ttf"),
    ("segoeui.ttf", "segoeuib.ttf"),
    ("calibri.ttf", "calibrib.ttf"),
]

# kolory mówców (czytelne na białym tle)
SPEAKER_COLORS = [
    (37, 99, 235), (220, 38, 38), (22, 163, 74), (147, 51, 234),
    (234, 88, 12), (8, 145, 178), (190, 24, 93), (101, 85, 60),
]


def speaker_color(i: int) -> tuple[int, int, int]:
    return SPEAKER_COLORS[i % len(SPEAKER_COLORS)]


def _bundled_fonts_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "fonts"


def _find_fonts() -> tuple[Path, Path]:
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for regular, bold in FONT_CANDIDATES:
        r, b = fonts_dir / regular, fonts_dir / bold
        if r.exists() and b.exists():
            return r, b
    # bez czcionek Windows (np. Linux w CI) – czcionka dołączona do aplikacji, też z polskimi znakami
    r, b = _bundled_fonts_dir() / "TranskryptSans.ttf", _bundled_fonts_dir() / "TranskryptSans-SemiBold.ttf"
    if r.exists() and b.exists():
        return r, b
    raise FileNotFoundError("Nie znaleziono czcionki TTF z polskimi znakami (Arial/Segoe UI).")


def group_paragraphs(segments: list[Segment], pause: float = 2.0, max_chars: int = 900) -> list[list[Segment]]:
    """Łączy segmenty w akapity: nowy akapit po dłuższej pauzie lub gdy akapit robi się długi."""
    paras: list[list[Segment]] = []
    cur: list[Segment] = []
    length = 0
    for seg in segments:
        if cur and (seg.start - cur[-1].end > pause or length > max_chars):
            paras.append(cur)
            cur, length = [], 0
        cur.append(seg)
        length += len(seg.text)
    if cur:
        paras.append(cur)
    return paras


def split_long(text: str, max_chars: int = 900) -> list[str]:
    """Dzieli długą wypowiedź na akapity na granicach zdań."""
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    paras, cur = [], ""
    for s in sentences:
        if cur and len(cur) + len(s) > max_chars:
            paras.append(cur.strip())
            cur = ""
        cur += s + " "
    if cur.strip():
        paras.append(cur.strip())
    return paras


class _PDF(FPDF):
    footer_text = ""

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Body", size=8)
        self.set_text_color(130, 130, 130)
        self.cell(0, 6, f"{self.footer_text}   •   strona {self.page_no()}/{{nb}}", align="C")


ACCENT = (37, 99, 235)
EXAM = (194, 65, 12)


def _heading(pdf: FPDF, text: str, size: float = 13) -> None:
    pdf.ln(2)
    pdf.set_font("Body", "B", size)
    pdf.set_text_color(*ACCENT)
    pdf.cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(20, 20, 20)


def _timed_line(pdf: FPDF, t: float, bold: str, rest: str = "", color=(20, 20, 20)) -> None:
    """Wiersz listy: [czas] pogrubiony tekst – reszta (zawijany)."""
    pdf.set_font("Body", size=9)
    pdf.set_text_color(130, 130, 130)
    ts = f"[{fmt_time(t)}]  "
    pdf.cell(pdf.get_string_width(ts), 5.5, ts)
    pdf.set_text_color(*color)
    pdf.set_font("Body", "B", 10.5)
    if rest:
        pdf.write(5.5, bold)
        pdf.set_font("Body", size=10.5)
        pdf.set_text_color(40, 40, 40)
        pdf.write(5.5, f" – {rest}")
    else:
        pdf.write(5.5, bold)
    pdf.ln(6.5)


def _notes_section(pdf: FPDF, n: Notes) -> None:
    pdf.set_font("Body", "B", 15)
    pdf.set_text_color(20, 20, 20)
    pdf.multi_cell(0, 8, f"Notatki AI{': ' + n.title if n.title else ''}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Body", size=8.5)
    pdf.set_text_color(130, 130, 130)
    pdf.multi_cell(0, 4.5, f"Wygenerowane lokalnie przez model {n.model}. Mogą zawierać błędy – "
                           "znaczniki czasu pozwalają sprawdzić każdy punkt w transkrypcji.",
                   new_x="LMARGIN", new_y="NEXT")
    if n.summary:
        _heading(pdf, "Streszczenie")
        pdf.set_font("Body", size=11)
        pdf.multi_cell(0, 6, n.summary, align="J", new_x="LMARGIN", new_y="NEXT")
    if n.outline:
        _heading(pdf, "Plan")
        for o in n.outline:
            _timed_line(pdf, o.time, o.title)
    if n.terms:
        _heading(pdf, "Pojęcia")
        for t in n.terms:
            _timed_line(pdf, t.time, t.term, t.explanation)
    if n.exam:
        _heading(pdf, "Może być na egzaminie", 13)
        for e in n.exam:
            _timed_line(pdf, e.time, f"„{e.quote}”", color=EXAM)


def export_pdf(tr: Transcript, out: Path, title: str, timestamps: bool = True, notes: Notes | None = None) -> Path:
    regular, bold = _find_fonts()
    pdf = _PDF(format="A4")
    pdf.footer_text = tr.source.name
    pdf.alias_nb_pages()
    pdf.set_margins(20, 20, 20)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_font("Body", "", str(regular))
    pdf.add_font("Body", "B", str(bold))
    pdf.set_title(title)
    pdf.set_creator("Transkrypt")
    pdf.add_page()

    pdf.set_font("Body", "B", 18)
    pdf.multi_cell(0, 9, title)
    pdf.ln(2)

    pdf.set_font("Body", size=9.5)
    pdf.set_text_color(100, 100, 100)
    meta = (
        f"Plik: {tr.source.name}\n"
        f"Długość nagrania: {fmt_time(tr.duration)}   •   Język: {tr.language}   •   Model: {tr.model}\n"
        f"Wygenerowano: {dt.datetime.now():%d.%m.%Y %H:%M}"
    )
    pdf.multi_cell(0, 5, meta)

    if tr.has_speakers:
        pdf.ln(2)
        people = tr.people()
        total = sum(sec for _, sec in people) or 1
        pdf.set_font("Body", "B", 9.5)
        pdf.set_text_color(60, 60, 60)
        pdf.cell(0, 5, "Uczestnicy:", new_x="LMARGIN", new_y="NEXT")
        for idx, (name, sec) in enumerate(people):
            pdf.set_font("Body", "B", 9.5)
            pdf.set_text_color(*speaker_color(idx))
            pdf.cell(pdf.get_string_width(f"■ {name}") + 2, 5, f"■ {name}")
            pdf.set_font("Body", size=9.5)
            pdf.set_text_color(100, 100, 100)
            pdf.cell(0, 5, f" – mówi ok. {fmt_time(sec)} ({sec / total * 100:.0f}%)", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(3)
    pdf.set_draw_color(200, 200, 200)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(5)

    if notes is not None:
        _notes_section(pdf, notes)
        pdf.add_page()
        pdf.set_font("Body", "B", 15)
        pdf.set_text_color(20, 20, 20)
        pdf.cell(0, 8, "Transkrypcja", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    if tr.has_speakers:
        color_idx = {name: i for i, (name, _) in enumerate(tr.people())}
        for label, turn in tr.named_turns():
            if timestamps:
                pdf.set_font("Body", size=9)
                pdf.set_text_color(130, 130, 130)
                ts = f"[{fmt_time(turn.start)}]  "
                pdf.cell(pdf.get_string_width(ts), 5, ts)
            pdf.set_font("Body", "B", 10.5)
            pdf.set_text_color(*speaker_color(color_idx.get(label, 0)))
            pdf.cell(0, 5, label, new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(20, 20, 20)
            pdf.set_font("Body", size=11)
            for para in split_long(turn.text):
                pdf.multi_cell(0, 6, para, align="J")
                pdf.ln(1)
            pdf.ln(2.5)
    else:
        pdf.set_text_color(20, 20, 20)
        for para in group_paragraphs(tr.turns):
            text = " ".join(s.text for s in para).strip()
            if timestamps:
                pdf.set_font("Body", "B", 9)
                pdf.set_text_color(70, 110, 170)
                pdf.cell(0, 5, f"[{fmt_time(para[0].start)}]", new_x="LMARGIN", new_y="NEXT")
                pdf.set_text_color(20, 20, 20)
            pdf.set_font("Body", size=11)
            pdf.multi_cell(0, 6, text, align="J")
            pdf.ln(3)

    out.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out))
    return out


def render_text(tr: Transcript, timestamps: bool = True, notes: Notes | None = None) -> str:
    blocks = []
    if notes is not None:
        from .ai.notes import render_notes_text

        blocks.append(render_notes_text(notes).rstrip() + "\n\n" + "=" * 40 + "\nTRANSKRYPCJA\n" + "=" * 40)
    if tr.has_speakers:
        for name, t in tr.named_turns():
            head = (f"[{fmt_time(t.start)}] " if timestamps else "") + f"{name}:"
            blocks.append(f"{head}\n{t.text}")
    else:
        for para in group_paragraphs(tr.turns):
            text = " ".join(s.text for s in para).strip()
            blocks.append(f"[{fmt_time(para[0].start)}] {text}" if timestamps else text)
    return "\n\n".join(blocks) + "\n"


def export_txt(tr: Transcript, out: Path, timestamps: bool = True, notes: Notes | None = None) -> Path:
    out.write_text(render_text(tr, timestamps, notes), encoding="utf-8")
    return out
