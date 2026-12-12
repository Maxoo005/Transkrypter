from pathlib import Path

import pytest

from transkrypter.ai.notes import (
    Notes,
    chunk_turns,
    detect_roles,
    make_notes,
    parse_time,
    quote_in_text,
)
from transkrypter.engine import Segment, Transcript


def make_transcript(turns: list[Segment], names: dict[int, str] | None = None) -> Transcript:
    return Transcript(source=Path("wyklad.m4a"), language="pl", duration=600.0, model="small",
                      turns=turns, speaker_names=names or {})


class FakeProvider:
    """Udaje model: zwraca przygotowane odpowiedzi i zapisuje otrzymane prompty."""
    name = "fake"

    def __init__(self, replies: list[dict]) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    def generate_json(self, system: str, prompt: str, schema: dict) -> dict:
        self.prompts.append(prompt)
        return self.replies.pop(0)

    def release(self) -> None:
        pass


@pytest.mark.parametrize(
    ("text", "expected"),
    [("12:34", 754), ("[01:02:03]", 3723), ("0:05", 5), ("abc", None), ("12:345", None)],
)
def test_parse_time(text, expected):
    assert parse_time(text) == expected


def test_quote_in_text_tolerates_small_differences_but_rejects_inventions():
    text = "To będzie na kolokwium, więc proszę to dobrze zapamiętać."
    assert quote_in_text("to będzie na kolokwium", text)
    assert quote_in_text("To będzie na kolokwium; więc proszę to dobrze zapamiętać", text)
    assert not quote_in_text("Egzamin odbędzie się w czerwcu", text)
    assert not quote_in_text("", text)


def test_chunk_turns_respects_limit_and_keeps_order():
    turns = [Segment(i * 10, i * 10 + 9, f"Zdanie numer {i}. " * 20, 0) for i in range(30)]
    chunks = chunk_turns(make_transcript(turns), max_chars=2000)
    assert len(chunks) > 1
    assert all(sum(len(line) for _, line in c) <= 2000 + len(c) for c in chunks)
    flat = [t.start for c in chunks for t, _ in c]
    assert flat == sorted(flat)


def test_chunk_turns_splits_very_long_monologue():
    long_text = "To jest długie zdanie wykładu o rachunku prawdopodobieństwa. " * 400
    chunks = chunk_turns(make_transcript([Segment(0, 1800, long_text, 0)]), max_chars=3000)
    assert len(chunks) > 1
    assert all(len(line) <= 3000 for c in chunks for _, line in c)


def test_make_notes_rejects_items_outside_fragment_and_invented_quotes():
    turns = [
        Segment(0, 30, "Dzisiaj omówimy zdarzenia losowe. To będzie na kolokwium.", 0),
        Segment(31, 40, "Czy mogę zadać pytanie?", 1),
    ]
    tr = make_transcript(turns, {0: "Osoba A", 1: "Osoba B"})
    provider = FakeProvider([
        {
            "streszczenie": "Wstęp do zdarzeń losowych.",
            "plan": [{"czas": "00:00", "temat": "Zdarzenia losowe"},
                     {"czas": "59:00", "temat": "Czas spoza fragmentu"}],
            "pojecia": [{"pojecie": "Zdarzenie losowe", "wyjasnienie": "Podzbiór przestrzeni.", "czas": "00:00"}],
            "egzamin": [{"cytat": "To będzie na kolokwium", "czas": "00:00"},
                        {"cytat": "Egzamin jest w czerwcu", "czas": "00:00"}],
        },
        {"tytul": "Zdarzenia losowe", "streszczenie": "Wykład o zdarzeniach losowych."},
        {"osoby": [{"glos": "Głos 1", "rola": "Wykładowca", "imie": "", "uzasadnienie": "Prowadzi."},
                   {"glos": "Głos 2", "rola": "Student", "imie": "", "uzasadnienie": "Pyta."}]},
    ])
    notes = make_notes(tr, provider)
    assert isinstance(notes, Notes)
    assert [o.title for o in notes.outline] == ["Zdarzenia losowe"]
    assert [e.quote for e in notes.exam] == ["To będzie na kolokwium"]
    assert notes.rejected == 2
    assert notes.title == "Zdarzenia losowe"
    assert {k: v.role for k, v in notes.roles.items()} == {0: "Wykładowca", 1: "Student"}


def test_detect_roles_ignores_unknown_voice_labels():
    tr = make_transcript([Segment(0, 5, "Dzień dobry, jestem Anna.", 7)], {7: "Osoba A"})
    provider = FakeProvider([{"osoby": [{"glos": "Głos 9", "rola": "Gość", "imie": "", "uzasadnienie": ""},
                                        {"glos": "Głos 1", "rola": "Gość", "imie": "Anna", "uzasadnienie": ""}]}])
    roles = detect_roles(tr, provider)
    assert list(roles) == [7]
    assert roles[7].label == "Gość (Anna)"


def test_role_names_gives_letters_to_duplicate_roles_and_keeps_unknown():
    from transkrypter.ai.notes import SpeakerRole, role_names

    current = {0: "Osoba A", 1: "Osoba B", 2: "Osoba C", 3: "Osoba D"}
    roles = {0: SpeakerRole("Wykładowca"), 1: SpeakerRole("Student"), 2: SpeakerRole("Student"),
             9: SpeakerRole("Gość")}
    assert role_names(roles, current) == {0: "Wykładowca", 1: "Student A", 2: "Student B", 3: "Osoba D"}


def test_pdf_and_txt_export_include_notes(tmp_path):
    from transkrypter.ai.notes import ExamHint, Notes, OutlineItem, Term
    from transkrypter.pdf_export import export_pdf, render_text

    tr = make_transcript([Segment(0, 5, "Dzień dobry, zaczynamy wykład o całkach.", 0)], {0: "Wykładowca"})
    notes = Notes(title="Całki", summary="Wykład o całkach oznaczonych.", model="test",
                  outline=[OutlineItem(0, "Wstęp")], terms=[Term("Całka", "Pole pod wykresem.", 0)],
                  exam=[ExamHint("To będzie na egzaminie", 0)])
    text = render_text(tr, notes=notes)
    assert "Całki" in text and "Pole pod wykresem." in text and "TRANSKRYPCJA" in text
    out = export_pdf(tr, tmp_path / "out.pdf", "Test", notes=notes)
    assert out.stat().st_size > 1000


def test_detect_roles_drops_names_of_people_only_talked_about():
    tr = make_transcript([Segment(0, 9, "Jan Matejko namalował ten obraz w 1874 roku.", 0)], {0: "Osoba A"})
    provider = FakeProvider([{"osoby": [{"glos": "Głos 1", "rola": "Ekspert", "imie": "Jan Matejko",
                                         "uzasadnienie": ""}]}])
    assert detect_roles(tr, provider)[0].label == "Ekspert"


def test_detect_roles_keeps_announced_names_and_names_from_participants():
    tr = make_transcript([
        Segment(0, 9, "Wikiradio zaprasza do wysłuchania wystąpienia Tomasza Chabinka.", 0),
        Segment(10, 60, "Ekonomia Wikipedii jest ciekawa.", 1),
        Segment(61, 70, "Mam pytanie.", 2),
    ], {0: "Osoba A", 1: "Osoba B", 2: "Osoba C"})
    provider = FakeProvider([{"osoby": [
        {"glos": "Głos 1", "rola": "Lektor", "imie": "", "uzasadnienie": ""},
        {"glos": "Głos 2", "rola": "Prelegent", "imie": "Tomasz Chabinek", "uzasadnienie": ""},
        {"glos": "Głos 3", "rola": "Moderatorka", "imie": "Anna Nowak", "uzasadnienie": ""},
    ]}])
    roles = detect_roles(tr, provider, participants="Anna Nowak – moderatorka")
    assert roles[1].name == "Tomasz Chabinek"  # zapowiedziany przez lektora (inna odmiana)
    assert roles[2].name == "Anna Nowak"  # podana przez użytkownika
    assert "Anna Nowak – moderatorka" in provider.prompts[0]


def test_role_names_merges_same_named_person_but_letters_unnamed_roles():
    from transkrypter.ai.notes import SpeakerRole, role_names

    current = {0: "Osoba A", 1: "Osoba B", 2: "Osoba C", 3: "Osoba D"}
    roles = {0: SpeakerRole("Prelegent", "Jan"), 1: SpeakerRole("Prelegent", "Jan"),
             2: SpeakerRole("Słuchacz"), 3: SpeakerRole("Słuchacz")}
    assert role_names(roles, current) == {0: "Prelegent (Jan)", 1: "Prelegent (Jan)",
                                          2: "Słuchacz A", 3: "Słuchacz B"}


@pytest.mark.parametrize(
    ("quote", "expected"),
    [("To będzie na kolokwium", True), ("Proszę to zapamiętać", True), ("To bardzo ważne", True),
     ("Zadanie domowe na piątek", True), ("Dzwon praski jest ciut większy", False),
     ("Ten wynik jest ciekawy", False)],
)
def test_has_exam_cue(quote, expected):
    from transkrypter.ai.notes import has_exam_cue

    assert has_exam_cue(quote) is expected


def test_term_time_uses_real_occurrence_or_rejects():
    from transkrypter.ai.notes import term_time, turn_lines

    tr = make_transcript([Segment(0, 30, "Wstęp do zajęć.", 0),
                          Segment(30, 60, "Koszt alternatywny to wartość utraconej możliwości.", 0),
                          Segment(60, 90, "Kosztu alternatywnego nie widać na rachunku.", 0)])
    lines = turn_lines(tr)
    assert term_time("koszt alternatywny", 65, lines) == 65  # pada tam, gdzie wskazał model
    assert term_time("koszt alternatywny", 0, lines) == 30  # model podał zły czas -> pierwsze wystąpienie
    assert term_time("subsydiowanie krzyżowe", 0, lines) is None  # nie pada nigdzie
