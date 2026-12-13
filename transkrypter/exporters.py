"""Eksport do wielu formatów: PDF, Word, Markdown, TXT, napisy SRT/VTT i samodzielny plik HTML."""
from __future__ import annotations

import datetime as dt
import html
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from .engine import Segment, Transcript, fmt_time
from .pdf_export import SPEAKER_COLORS, export_pdf, export_txt, group_paragraphs

if TYPE_CHECKING:
    from .ai.notes import Notes


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _color_map(tr: Transcript) -> dict[str, tuple[int, int, int]]:
    return {name: SPEAKER_COLORS[i % len(SPEAKER_COLORS)] for i, (name, _) in enumerate(tr.people())}


def blocks(tr: Transcript) -> list[tuple[str, Segment]]:
    """Kolejne bloki tekstu: (osoba, wypowiedź) albo ("", akapit), gdy nie rozpoznano mówców."""
    if tr.has_speakers:
        return tr.named_turns()
    out = []
    for para in group_paragraphs(tr.turns):
        out.append(("", Segment(para[0].start, para[-1].end, " ".join(s.text for s in para).strip())))
    return out


def _meta_line(tr: Transcript) -> str:
    return f"Długość: {fmt_time(tr.duration)} • Język: {tr.language} • Wygenerowano: {dt.datetime.now():%d.%m.%Y %H:%M}"


# ---------- Markdown ----------
def render_markdown(tr: Transcript, title: str, timestamps: bool = True, notes: Notes | None = None) -> str:
    md = [f"# {title}", "", f"*Plik: {tr.source.name} • {_meta_line(tr)}*", ""]
    if tr.has_speakers:
        md += ["**Uczestnicy:** " + ", ".join(f"{n} ({fmt_time(sec)})" for n, sec in tr.people()), ""]
    if notes is not None:
        md += [f"## Notatki AI{': ' + notes.title if notes.title else ''}", "",
               f"> Wygenerowane lokalnie przez model {notes.model} – mogą zawierać błędy.", ""]
        if notes.summary:
            md += ["### Streszczenie", "", notes.summary, ""]
        if notes.outline:
            md += ["### Plan", ""] + [f"- `{fmt_time(o.time)}` {o.title}" for o in notes.outline] + [""]
        if notes.terms:
            md += ["### Pojęcia", ""] + [f"- **{t.term}** (`{fmt_time(t.time)}`) – {t.explanation}"
                                         for t in notes.terms] + [""]
        if notes.exam:
            md += ["### Może być na egzaminie", ""] + [f"- `{fmt_time(e.time)}` „{e.quote}”" for e in notes.exam] + [""]
    md += ["## Transkrypcja", ""]
    for name, seg in blocks(tr):
        bits = [f"`{fmt_time(seg.start)}`" if timestamps else "", f"**{name}:**" if name else ""]
        head = " ".join(x for x in bits if x)
        md += [f"{head} {seg.text}".strip(), ""]
    return "\n".join(md)


def export_markdown(tr: Transcript, out: Path, title: str, timestamps: bool = True,
                    notes: Notes | None = None) -> Path:
    out.write_text(render_markdown(tr, title, timestamps, notes), encoding="utf-8")
    return out


# ---------- napisy SRT / VTT ----------
def subtitle_cues(tr: Transcript, max_chars: int = 84, max_dur: float = 7.0) -> list[tuple[float, float, str]]:
    """Krótkie fragmenty do napisów. Bazą są segmenty Whispera (mają dokładne czasy); długie
    dzielimy na słowach z proporcjonalnym podziałem czasu. Przy rozpoznanych mówcach dodajemy
    imię na początku napisu, gdy zmienia się osoba."""
    source = tr.segments or tr.turns
    cues: list[tuple[float, float, str]] = []
    last_speaker = None
    for seg in source:
        words = seg.text.split()
        if not words:
            continue
        parts: list[list[str]] = [[]]
        for w in words:
            if parts[-1] and len(" ".join(parts[-1] + [w])) > max_chars:
                parts.append([])
            parts[-1].append(w)
        total = sum(len(" ".join(p)) for p in parts) or 1
        t = seg.start
        for p in parts:
            text = " ".join(p)
            dur = (seg.end - seg.start) * len(text) / total
            start, end = t, min(t + max(dur, 0.8), t + max_dur, seg.end if seg.end > t else t + 0.8)
            t += dur
            if tr.has_speakers:
                spk = _speaker_at(tr, (start + end) / 2)
                if spk and spk != last_speaker:
                    text = f"{spk}: {text}"
                    last_speaker = spk
            cues.append((start, end, text))
    return cues


def _speaker_at(tr: Transcript, t: float) -> str:
    best, dist = "", float("inf")
    for name, seg in tr.named_turns():
        d = 0.0 if seg.start <= t <= seg.end else min(abs(t - seg.start), abs(t - seg.end))
        if d < dist:
            best, dist = name, d
    return best


def _ts(seconds: float, sep: str) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def render_srt(tr: Transcript) -> str:
    return "\n".join(f"{i}\n{_ts(a, ',')} --> {_ts(b, ',')}\n{text}\n"
                     for i, (a, b, text) in enumerate(subtitle_cues(tr), 1))


def render_vtt(tr: Transcript) -> str:
    return "WEBVTT\n\n" + "\n".join(f"{_ts(a, '.')} --> {_ts(b, '.')}\n{text}\n" for a, b, text in subtitle_cues(tr))


def export_srt(tr: Transcript, out: Path, title: str = "", timestamps: bool = True, notes: Notes | None = None) -> Path:
    out.write_text(render_srt(tr), encoding="utf-8")
    return out


def export_vtt(tr: Transcript, out: Path, title: str = "", timestamps: bool = True, notes: Notes | None = None) -> Path:
    out.write_text(render_vtt(tr), encoding="utf-8")
    return out


# ---------- Word ----------
def export_docx(tr: Transcript, out: Path, title: str, timestamps: bool = True, notes: Notes | None = None) -> Path:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading(title, level=0)
    meta = doc.add_paragraph(f"Plik: {tr.source.name}\n{_meta_line(tr)}")
    meta.runs[0].font.color.rgb = RGBColor(110, 110, 110)
    colors = _color_map(tr)
    if tr.has_speakers:
        p = doc.add_paragraph()
        p.add_run("Uczestnicy: ").bold = True
        for i, (name, sec) in enumerate(tr.people()):
            r = p.add_run(name)
            r.bold = True
            r.font.color.rgb = RGBColor(*colors[name])
            p.add_run(f" ({fmt_time(sec)}){', ' if i < len(tr.people()) - 1 else ''}")
    if notes is not None:
        doc.add_heading(f"Notatki AI{': ' + notes.title if notes.title else ''}", level=1)
        warn = doc.add_paragraph(f"Wygenerowane lokalnie przez model {notes.model} – mogą zawierać błędy.")
        warn.runs[0].italic = True
        if notes.summary:
            doc.add_heading("Streszczenie", level=2)
            doc.add_paragraph(notes.summary)
        if notes.outline:
            doc.add_heading("Plan", level=2)
            for o in notes.outline:
                doc.add_paragraph(f"[{fmt_time(o.time)}] {o.title}", style="List Bullet")
        if notes.terms:
            doc.add_heading("Pojęcia", level=2)
            for t in notes.terms:
                p = doc.add_paragraph(style="List Bullet")
                p.add_run(t.term).bold = True
                p.add_run(f" [{fmt_time(t.time)}] – {t.explanation}")
        if notes.exam:
            doc.add_heading("Może być na egzaminie", level=2)
            for e in notes.exam:
                p = doc.add_paragraph(style="List Bullet")
                r = p.add_run(f"[{fmt_time(e.time)}] „{e.quote}”")
                r.font.color.rgb = RGBColor(194, 65, 12)
    doc.add_heading("Transkrypcja", level=1)
    for name, seg in blocks(tr):
        p = doc.add_paragraph()
        if timestamps:
            r = p.add_run(f"[{fmt_time(seg.start)}] ")
            r.font.color.rgb = RGBColor(130, 130, 130)
            r.font.size = Pt(9)
        if name:
            r = p.add_run(f"{name}: ")
            r.bold = True
            r.font.color.rgb = RGBColor(*colors.get(name, (0, 0, 0)))
        p.add_run(seg.text)
    doc.save(str(out))
    return out


# ---------- HTML (jeden plik, działa na telefonie, z wyszukiwarką) ----------
_HTML_CSS = """
:root{--fg:#1f2328;--muted:#6b7280;--bg:#fff;--card:#f6f8fa;--accent:#2563eb}
@media (prefers-color-scheme:dark){:root{--fg:#e6edf3;--muted:#9aa4b2;--bg:#0d1117;--card:#161b22}}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
color:var(--fg);background:var(--bg)}main{max-width:820px;margin:0 auto;padding:20px 16px 60px}
h1{font-size:1.6rem;margin:.2em 0}h2{margin-top:1.6em;font-size:1.25rem}h3{color:var(--accent);margin-bottom:.3em}
.meta{color:var(--muted);font-size:.9rem}
.notes{background:var(--card);border-radius:12px;padding:4px 18px 12px;margin-top:16px}
.warn{color:var(--muted);font-size:.85rem;font-style:italic}.t{color:var(--muted);font-size:.8rem;font-variant-numeric:tabular-nums}
.who{font-weight:700}.turn{margin:0 0 14px}.exam{color:#c2410c;font-weight:600}
#q{position:sticky;top:0;width:100%;padding:10px 14px;font-size:1rem;border:1px solid #8884;border-radius:10px;
background:var(--bg);color:var(--fg);margin:12px 0}mark{background:#fde68a;color:#000;border-radius:3px}
.hidden{display:none}
"""

_HTML_JS = r"""
const q=document.getElementById('q'),turns=[...document.querySelectorAll('.turn')];
turns.forEach(t=>t.dataset.raw=t.querySelector('.txt').innerHTML);
const esc=v=>v.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
q.addEventListener('input',()=>{const v=q.value.trim().toLowerCase();
turns.forEach(t=>{const el=t.querySelector('.txt');el.innerHTML=t.dataset.raw;
if(!v){t.classList.remove('hidden');return}
const hit=el.textContent.toLowerCase().includes(v)||(t.dataset.who||'').toLowerCase().includes(v);
t.classList.toggle('hidden',!hit);
if(hit){el.innerHTML=el.innerHTML.replace(new RegExp(esc(v),'gi'),m=>'<mark>'+m+'</mark>')}})});
"""


def render_html(tr: Transcript, title: str, timestamps: bool = True, notes: Notes | None = None) -> str:
    e = html.escape
    colors = _color_map(tr)
    parts = [f"<!DOCTYPE html><html lang='pl'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(title)}</title>"
             f"<style>{_HTML_CSS}</style></head><body><main>",
             f"<h1>{e(title)}</h1><div class='meta'>{e(tr.source.name)} • {e(_meta_line(tr))}</div>"]
    if tr.has_speakers:
        people = ", ".join(f"<span class='who' style='color:{_hex(colors[n])}'>{e(n)}</span> ({fmt_time(s)})"
                           for n, s in tr.people())
        parts.append(f"<p class='meta'>Uczestnicy: {people}</p>")
    if notes is not None:
        parts.append(f"<section class='notes'><h2>Notatki AI{': ' + e(notes.title) if notes.title else ''}</h2>"
                     f"<p class='warn'>Wygenerowane lokalnie przez model {e(notes.model)} – mogą zawierać błędy.</p>")
        if notes.summary:
            parts.append(f"<h3>Streszczenie</h3><p>{e(notes.summary)}</p>")
        if notes.outline:
            parts.append("<h3>Plan</h3><ul>" + "".join(
                f"<li><span class='t'>{fmt_time(o.time)}</span> {e(o.title)}</li>" for o in notes.outline) + "</ul>")
        if notes.terms:
            parts.append("<h3>Pojęcia</h3><ul>" + "".join(
                f"<li><b>{e(t.term)}</b> <span class='t'>{fmt_time(t.time)}</span> – {e(t.explanation)}</li>"
                for t in notes.terms) + "</ul>")
        if notes.exam:
            parts.append("<h3>Może być na egzaminie</h3><ul>" + "".join(
                f"<li class='exam'><span class='t'>{fmt_time(x.time)}</span> „{e(x.quote)}”</li>"
                for x in notes.exam) + "</ul>")
        parts.append("</section>")
    parts.append("<h2>Transkrypcja</h2><input id='q' type='search' placeholder='🔍 Szukaj w transkrypcji…'>")
    for name, seg in blocks(tr):
        ts = f"<span class='t'>{fmt_time(seg.start)}</span> " if timestamps else ""
        who = (f"<span class='who' style='color:{_hex(colors.get(name, (0, 0, 0)))}'>{e(name)}</span><br>"
               if name else "")
        who_attr = e(name, quote=True)
        parts.append(f"<p class='turn' data-who=\"{who_attr}\">{ts}{who}"
                     f"<span class='txt'>{e(seg.text)}</span></p>")
    parts.append("<p class='meta'>Utworzono w aplikacji Transkrypt.</p></main>"
                 f"<script>{_HTML_JS}</script></body></html>")
    return "\n".join(parts)


def export_html(tr: Transcript, out: Path, title: str, timestamps: bool = True, notes: Notes | None = None) -> Path:
    out.write_text(render_html(tr, title, timestamps, notes), encoding="utf-8")
    return out


def _pdf(tr, out, title, timestamps=True, notes=None):
    return export_pdf(tr, out, title, timestamps=timestamps, notes=notes)


def _txt(tr, out, title="", timestamps=True, notes=None):
    return export_txt(tr, out, timestamps=timestamps, notes=notes)


# nazwa w menu -> (rozszerzenie, opis pliku, funkcja(tr, out, title, timestamps, notes))
ExportFn = Callable[..., Path]
FORMATS: dict[str, tuple[str, str, ExportFn]] = {
    "PDF": (".pdf", "Dokument PDF", _pdf),
    "Word (DOCX)": (".docx", "Dokument Word", export_docx),
    "Markdown (Notion, Obsidian)": (".md", "Markdown", export_markdown),
    "HTML (przeglądarka, telefon)": (".html", "Strona HTML", export_html),
    "TXT": (".txt", "Tekst", _txt),
    "Napisy SRT": (".srt", "Napisy SubRip", export_srt),
    "Napisy VTT": (".vtt", "Napisy WebVTT", export_vtt),
}
