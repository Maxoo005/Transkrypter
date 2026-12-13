import re
from pathlib import Path

import pytest

from transkrypter.ai.notes import ExamHint, Notes, OutlineItem, Term
from transkrypter.engine import Segment, Transcript
from transkrypter.exporters import FORMATS, render_html, render_markdown, render_srt, render_vtt, subtitle_cues


@pytest.fixture
def tr() -> Transcript:
    turns = [
        Segment(0.0, 6.0, "Dzień dobry, zaczynamy wykład o całkach.", 0),
        Segment(6.5, 9.0, "Czy to będzie na kolokwium?", 1),
    ]
    segs = [Segment(0.0, 6.0, "Dzień dobry, zaczynamy wykład o całkach."),
            Segment(6.5, 9.0, "Czy to będzie na kolokwium?")]
    return Transcript(source=Path("wyklad.m4a"), language="pl", duration=9.0, model="small",
                      segments=segs, turns=turns, speaker_names={0: "Wykładowca", 1: "Student <A> & \"B\""})


@pytest.fixture
def notes() -> Notes:
    return Notes(title="Całki", summary="Wstęp do całek.", model="test", outline=[OutlineItem(0, "Wstęp")],
                 terms=[Term("Całka", "Pole pod wykresem.", 0)], exam=[ExamHint("To będzie na kolokwium", 6.5)])


@pytest.mark.parametrize("fmt", list(FORMATS))
def test_every_format_writes_a_file(fmt, tr, notes, tmp_path):
    ext, _, fn = FORMATS[fmt]
    out = fn(tr, tmp_path / f"wynik{ext}", "Transkrypcja: wykład", True, notes)
    assert out.exists() and out.stat().st_size > 50


def test_srt_has_numbered_cues_with_millisecond_times_and_speaker_prefix(tr):
    srt = render_srt(tr)
    assert srt.startswith("1\n00:00:00,000 --> ")
    assert re.search(r"\n2\n00:00:06,500 --> 00:00:09,000\nStudent", srt)
    assert "Wykładowca: Dzień dobry" in srt


def test_vtt_header_and_dot_separator(tr):
    vtt = render_vtt(tr)
    assert vtt.startswith("WEBVTT\n\n00:00:00.000 --> ")


def test_long_segment_is_split_into_short_cues():
    text = " ".join(["słowo"] * 60)
    t = Transcript(source=Path("a.mp3"), language="pl", duration=30, model="small",
                   segments=[Segment(0, 30, text)], turns=[Segment(0, 30, text)])
    cues = subtitle_cues(t, max_chars=84)
    assert len(cues) > 1
    assert all(len(c[2]) <= 84 for c in cues)
    assert all(a < b for a, b, _ in cues)
    assert [c[0] for c in cues] == sorted(c[0] for c in cues)


def test_html_escapes_names_and_contains_notes_and_search(tr, notes):
    page = render_html(tr, "Tytuł <test>", notes=notes)
    assert "<test>" not in page and "&lt;test&gt;" in page
    assert 'data-who="Student &lt;A&gt; &amp; &quot;B&quot;"' in page
    assert "Pole pod wykresem." in page and "id='q'" in page


def test_markdown_structure(tr, notes):
    md = render_markdown(tr, "Wykład", notes=notes)
    assert md.startswith("# Wykład")
    assert "## Notatki AI: Całki" in md and "## Transkrypcja" in md
    assert "`00:06` **Student <A> & \"B\":** Czy to będzie na kolokwium?" in md
