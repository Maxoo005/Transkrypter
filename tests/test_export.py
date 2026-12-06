from pathlib import Path

import pytest

from transkrypter.engine import Segment, Transcript
from transkrypter.pdf_export import SPEAKER_COLORS, export_txt, group_paragraphs, render_text, speaker_color, split_long


def make_transcript(turns: list[Segment], names: dict[int, str] | None = None) -> Transcript:
    tr = Transcript(source=Path("nagranie.ogg"), language="pl", duration=30.0, model="small")
    tr.segments = list(turns)
    tr.turns = list(turns)
    tr.speaker_names = names or {}
    return tr


def test_group_paragraphs_splits_on_long_pause():
    segs = [Segment(0, 1, "a"), Segment(1.5, 2, "b"), Segment(5, 6, "c")]
    assert [[s.text for s in p] for p in group_paragraphs(segs)] == [["a", "b"], ["c"]]


def test_group_paragraphs_splits_long_paragraphs():
    segs = [Segment(i, i + 1, "x" * 400) for i in range(4)]
    paras = group_paragraphs(segs, max_chars=900)
    assert [len(p) for p in paras] == [3, 1]


def test_split_long_keeps_short_text():
    assert split_long("Krótko.") == ["Krótko."]


def test_split_long_breaks_on_sentence_boundaries():
    text = " ".join(["To jest zdanie numer jeden."] * 10)
    parts = split_long(text, max_chars=60)
    assert len(parts) > 1
    assert all(p.endswith(".") for p in parts)
    assert " ".join(parts) == text


def test_speaker_color_cycles():
    assert speaker_color(0) == SPEAKER_COLORS[0]
    assert speaker_color(len(SPEAKER_COLORS)) == SPEAKER_COLORS[0]


def test_render_text_without_speakers():
    tr = make_transcript([Segment(0, 1, "Cześć."), Segment(65, 66, "Pa.")])
    assert render_text(tr) == "[00:00] Cześć.\n\n[01:05] Pa.\n"
    assert render_text(tr, timestamps=False) == "Cześć.\n\nPa.\n"


def test_render_text_with_speakers():
    tr = make_transcript(
        [Segment(0, 2, "Pytanie?", 0), Segment(2, 9, "Odpowiedź.", 1)],
        names={0: "Student A", 1: "Prowadzący"},
    )
    assert render_text(tr) == "[00:00] Student A:\nPytanie?\n\n[00:02] Prowadzący:\nOdpowiedź.\n"


@pytest.mark.parametrize("timestamps", [True, False])
def test_export_txt_writes_utf8(tmp_path, timestamps):
    tr = make_transcript([Segment(0, 1, "Zażółć gęślą jaźń.")])
    out = export_txt(tr, tmp_path / "wynik.txt", timestamps=timestamps)
    assert out.read_text(encoding="utf-8") == render_text(tr, timestamps)
