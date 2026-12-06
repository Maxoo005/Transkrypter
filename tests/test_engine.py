from pathlib import Path

import pytest

from transkrypter.diarize import SpeakerLookup, SpeakerSpan
from transkrypter.engine import Segment, Transcript, Word, build_turns, default_names, fmt_time, letter


def make_transcript(turns: list[Segment]) -> Transcript:
    return Transcript(source=Path("nagranie.m4a"), language="pl", duration=60.0, model="small", turns=turns)


def words(*items: tuple[float, float, str]) -> list[Word]:
    return [Word(s, e, t) for s, e, t in items]


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(0, "00:00"), (59.9, "00:59"), (61, "01:01"), (3600, "01:00:00"), (3725, "01:02:05")],
)
def test_fmt_time(seconds, expected):
    assert fmt_time(seconds) == expected


@pytest.mark.parametrize(("i", "expected"), [(0, "A"), (25, "Z"), (26, "AA"), (27, "AB"), (52, "BA")])
def test_letter(i, expected):
    assert letter(i) == expected


def test_build_turns_assigns_sentences_and_merges_same_speaker():
    lookup = SpeakerLookup([SpeakerSpan(0, 4, 0), SpeakerSpan(4, 8, 1)])
    ws = words(
        (0.0, 0.5, " Dzień"), (0.5, 1.0, " dobry."),
        (1.2, 1.6, " Zaczynamy"), (1.6, 2.0, " zajęcia."),
        (4.5, 5.0, " Mam"), (5.0, 5.5, " pytanie."),
    )
    turns = build_turns(ws, lookup)
    assert [(t.speaker, t.text) for t in turns] == [
        (0, "Dzień dobry. Zaczynamy zajęcia."),
        (1, "Mam pytanie."),
    ]
    assert turns[0].start == 0.0 and turns[0].end == 2.0


def test_build_turns_uses_duration_weighted_vote():
    # zdanie zaczyna się na granicy: 1 krótkie słowo u osoby 0, 2 dłuższe u osoby 1
    lookup = SpeakerLookup([SpeakerSpan(0, 1.0, 0), SpeakerSpan(1.0, 5, 1)])
    ws = words((0.8, 0.95, " No"), (1.0, 2.0, " właśnie"), (2.0, 3.0, " tak."))
    [turn] = build_turns(ws, lookup)
    assert turn.speaker == 1


def test_build_turns_absorbs_short_flip_inside_other_turn():
    lookup = SpeakerLookup([SpeakerSpan(0, 3, 0), SpeakerSpan(3, 3.4, 1), SpeakerSpan(3.4, 8, 0)])
    ws = words(
        (0.0, 1.0, " Pierwsze"), (1.0, 2.9, " zdanie."),
        (3.0, 3.3, " Aha."),
        (3.5, 4.5, " Drugie"), (4.5, 5.0, " zdanie."),
    )
    turns = build_turns(ws, lookup)
    assert len(turns) == 1
    assert turns[0].speaker == 0
    assert turns[0].text == "Pierwsze zdanie. Aha. Drugie zdanie."


def test_default_names_in_order_of_appearance():
    tr = make_transcript([Segment(0, 5, "a", 3), Segment(5, 6, "b", 1), Segment(6, 9, "c", 3)])
    assert default_names(tr, lecture=False) == {3: "Osoba A", 1: "Osoba B"}


def test_default_names_lecture_mode_picks_longest_speaker_as_host():
    tr = make_transcript([
        Segment(0, 2, "pytanie", 0),
        Segment(2, 50, "wykład", 1),
        Segment(50, 52, "drugie pytanie", 2),
    ])
    assert default_names(tr, lecture=True) == {1: "Prowadzący", 0: "Student A", 2: "Student B"}


def test_default_names_lecture_mode_with_single_speaker():
    tr = make_transcript([Segment(0, 10, "monolog", 0)])
    assert default_names(tr, lecture=True) == {0: "Osoba A"}


def test_same_name_merges_people_and_adjacent_turns():
    tr = make_transcript([Segment(0, 10, "Raz.", 0), Segment(10, 14, "Dwa.", 1), Segment(14, 20, "Trzy.", 2)])
    tr.speaker_names = {0: "Anna", 1: "Anna", 2: "Piotr"}

    assert tr.people() == [("Anna", 14.0), ("Piotr", 6.0)]
    named = tr.named_turns()
    assert [(n, t.text) for n, t in named] == [("Anna", "Raz. Dwa."), ("Piotr", "Trzy.")]
    assert (named[0][1].start, named[0][1].end) == (0, 14)
