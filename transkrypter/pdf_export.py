"""Eksport transkrypcji do PDF (z polskimi znakami) i TXT."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

from fpdf import FPDF

from .engine import Segment, Transcript, fmt_time

FONT_CANDIDATES = [
    ("arial.ttf", "arialbd.ttf"),
    ("segoeui.ttf", "segoeuib.ttf"),
    ("calibri.ttf", "calibrib.ttf"),
]


def _find_fonts() -> tuple[Path, Path]:
    fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    for regular, bold in FONT_CANDIDATES:
        r, b = fonts_dir / regular, fonts_dir / bold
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


class _PDF(FPDF):
    footer_text = ""

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Body", size=8)
        self.set_text_color(130, 130, 130)
        self.cell(0, 6, f"{self.footer_text}   •   strona {self.page_no()}/{{nb}}", align="C")


def export_pdf(tr: Transcript, out: Path, title: str, timestamps: bool = True) -> Path:
    regular, bold = _find_fonts()
    pdf = _PDF(format="A4")
    pdf.footer_text = tr.source.name
    pdf.alias_nb_pages()
    pdf.set_margins(20, 20, 20)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_font("Body", "", str(regular))
    pdf.add_font("Body", "B", str(bold))
    pdf.set_title(title)
    pdf.set_creator("Transkrypter")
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

    pdf.ln(3)
    pdf.set_draw_color(200, 200, 200)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(5)

    pdf.set_text_color(20, 20, 20)
    for para in group_paragraphs(tr.segments):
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


def render_text(tr: Transcript, timestamps: bool = True) -> str:
    blocks = []
    for para in group_paragraphs(tr.segments):
        text = " ".join(s.text for s in para).strip()
        blocks.append(f"[{fmt_time(para[0].start)}] {text}" if timestamps else text)
    return "\n\n".join(blocks) + "\n"


def export_txt(tr: Transcript, out: Path, timestamps: bool = True) -> Path:
    out.write_text(render_text(tr, timestamps), encoding="utf-8")
    return out
