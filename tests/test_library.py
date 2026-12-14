from pathlib import Path

import pytest

from transkrypter.ai.notes import Notes, SpeakerRole, Term
from transkrypter.engine import Segment, Transcript
from transkrypter.library import Library, fold


def make_tr(text: str, name: str = "wyklad.m4a") -> Transcript:
    return Transcript(source=Path(name), language="pl", duration=60.0, model="small",
                      segments=[Segment(0, 5, text)], turns=[Segment(0, 5, text, 0)],
                      speaker_names={0: "Wykładowca"})


@pytest.fixture
def lib(tmp_path) -> Library:
    return Library(tmp_path / "library")


def test_roundtrip_keeps_transcript_notes_and_audio_copy(lib, tmp_path):
    audio = tmp_path / "nagranie.MP3"
    audio.write_bytes(b"ID3fake")
    notes = Notes(title="T", summary="S", terms=[Term("Całka", "Pole.", 3.0)],
                  roles={0: SpeakerRole("Wykładowca", "Jan")})
    e = lib.add(make_tr("Dzień dobry."), notes, audio, title="Wykład 1")
    loaded = Library(lib.root).load(e.id)
    assert loaded.title == "Wykład 1"
    assert loaded.transcript.turns[0].text == "Dzień dobry."
    assert loaded.transcript.speaker_names == {0: "Wykładowca"}
    assert loaded.notes.terms[0].term == "Całka" and loaded.notes.roles[0].name == "Jan"
    assert loaded.audio_path.read_bytes() == b"ID3fake" and loaded.audio_path.suffix == ".mp3"


def test_entries_sorted_favorites_first_then_newest(lib):
    a = lib.add(make_tr("a"), title="A")
    b = lib.add(make_tr("b"), title="B")
    a.created, b.created = "2026-01-01T10:00:00", "2026-01-02T10:00:00"
    lib.save(a)
    lib.save(b)
    assert [e.title for e in lib.entries()] == ["B", "A"]
    a.favorite = True
    lib.save(a)
    assert [e.title for e in lib.entries()] == ["A", "B"]


def test_search_text_tags_and_polish_letters(lib):
    a = lib.add(make_tr("Źródło finansowania Wikipedii."), title="Ekonomia")
    a.tags = ["ekonomia", "wykład"]
    lib.save(a)
    lib.add(make_tr("Dzwon Zygmunta na Wawelu."), title="Dzwony")
    assert [e.title for e in lib.search("zrodlo")] == ["Ekonomia"]
    assert [e.title for e in lib.search("#Wyklad")] == ["Ekonomia"]
    assert [e.title for e in lib.search("#wykład dzwon")] == []
    assert {e.title for e in lib.search("")} == {"Ekonomia", "Dzwony"}


def test_delete_removes_folder(lib):
    e = lib.add(make_tr("x"))
    lib.delete(e.id)
    assert not e.folder.exists() and lib.entries() == []


def test_corrupted_entry_is_skipped(lib):
    lib.add(make_tr("ok"), title="OK")
    bad = lib.root / "zepsuty"
    bad.mkdir()
    (bad / "entry.json").write_text("{nie json", encoding="utf-8")
    assert [e.title for e in lib.entries()] == ["OK"]


def test_fold():
    assert fold("Zażółć GĘŚLĄ jaźń") == "zazolc gesla jazn"


def test_fold_same_length_keeps_positions():
    from transkrypter.library import fold_same_length

    text = "Źródło… ŁÓDŹ — İstanbul"
    folded = fold_same_length(text)
    assert len(folded) == len(text)
    assert folded.startswith("zrodlo… lodz")
    assert folded.index("lodz") == text.index("ŁÓDŹ")


def test_search_pattern_matches_with_and_without_polish_letters():
    import re

    from transkrypter.library import search_pattern

    pat = re.compile(search_pattern("zrodlo"), re.IGNORECASE)
    assert pat.search("Wolne ŹRÓDŁO wiedzy")
    assert pat.search("zrodlo")
    assert re.search(search_pattern("a.b"), "axb") is None  # kropka to zwykły znak
