"""Notatki AI z transkrypcji: streszczenie, plan z czasami, pojęcia, „może być na egzaminie”
oraz role mówców rozpoznane z treści.

Długie nagrania są dzielone na fragmenty (map), a streszczenia fragmentów łączone w całość
(reduce). Każda pozycja z czasem jest sprawdzana względem transkrypcji – co się nie zgadza,
jest odrzucane (ochrona przed zmyślaniem)."""
from __future__ import annotations

import difflib
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..engine import Cancelled, Segment, Transcript, fmt_time
from . import prompts
from .providers import Provider

# Bielik ma tokenizer dopasowany do polskiego (ok. 4 znaki/token). 10 tys. znaków to ok.
# 2,5 tys. tokenów – z instrukcją i odpowiedzią mieści się w kontekście 8192 z zapasem.
CHUNK_CHARS = 10_000


@dataclass
class OutlineItem:
    time: float
    title: str


@dataclass
class Term:
    term: str
    explanation: str
    time: float


@dataclass
class ExamHint:
    quote: str
    time: float


@dataclass
class SpeakerRole:
    role: str
    name: str = ""
    reason: str = ""

    @property
    def label(self) -> str:
        return f"{self.role} ({self.name})" if self.name else self.role


@dataclass
class Notes:
    title: str = ""
    summary: str = ""
    outline: list[OutlineItem] = field(default_factory=list)
    terms: list[Term] = field(default_factory=list)
    exam: list[ExamHint] = field(default_factory=list)
    roles: dict[int, SpeakerRole] = field(default_factory=dict)
    model: str = ""
    seconds: float = 0.0
    rejected: int = 0  # ile pozycji odrzucono przy sprawdzaniu


# ---------- schematy odpowiedzi (wymuszane przez dostawcę) ----------
def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props)}


_STR = {"type": "string"}
CHUNK_SCHEMA = _obj({
    "streszczenie": _STR,
    "plan": {"type": "array", "items": _obj({"czas": _STR, "temat": _STR})},
    "pojecia": {"type": "array", "items": _obj({"pojecie": _STR, "wyjasnienie": _STR, "czas": _STR})},
    "egzamin": {"type": "array", "items": _obj({"cytat": _STR, "czas": _STR})},
})
REDUCE_SCHEMA = _obj({"tytul": _STR, "streszczenie": _STR})
ROLES_SCHEMA = _obj({"osoby": {"type": "array", "items": _obj(
    {"glos": _STR, "rola": _STR, "imie": _STR, "uzasadnienie": _STR})}})


# ---------- pomocnicze ----------
_TIME_RE = re.compile(r"^\[?(?:(\d+):)?(\d{1,2}):(\d{2})\]?$")


def parse_time(s: str) -> float | None:
    m = _TIME_RE.match(s.strip())
    if not m:
        return None
    h, mnt, sec = m.groups()
    return int(h or 0) * 3600 + int(mnt) * 60 + int(sec)


def _norm(s: str) -> str:
    return re.sub(r"[^\w ]", "", s.lower()).strip()


def quote_in_text(quote: str, text: str, threshold: float = 0.8) -> bool:
    """Czy cytat (prawie) dosłownie występuje w tekście – tolerujemy drobne różnice."""
    q, t = _norm(quote), _norm(text)
    if not q:
        return False
    if q in t:
        return True
    sm = difflib.SequenceMatcher(None, t, q, autojunk=False)
    match = sm.find_longest_match(0, len(t), 0, len(q))
    return match.size / len(q) >= threshold


def _stems(phrase: str) -> list[str]:
    """Rdzenie słów (ok. 70% długości), żeby dopasować odmianę: „koszt alternatywny”
    pasuje do „kosztu alternatywnego”, „Tomasz Chabinek” do „Tomasza Chabinka”."""
    return [w[:max(4, int(len(w) * 0.7))] for w in _norm(phrase).split() if len(w) >= 3]


def phrase_in_text(phrase: str, text: str) -> bool:
    """Czy wszystkie słowa frazy (w dowolnej odmianie) występują w tekście."""
    stems = _stems(phrase)
    if not stems:
        return False
    words = _norm(text).split()
    return all(any(w.startswith(s) for w in words) for s in stems)


# Słowa, po których poznać uwagę „to będzie na egzaminie / to ważne / zadanie”.
_EXAM_CUES = re.compile(
    r"\b(egzamin\w*|kolokwi\w*|zaliczeni\w*|zaliczy\w*|sprawdzian\w*|kartkówk\w*|test\w*|"
    r"ważn\w*|zapamięt\w*|pamiętaj\w*|zadani\w*|zadaj\w*|termin\w*|koniecznie|obowiązkow\w*)\b",
    re.IGNORECASE,
)


def has_exam_cue(quote: str) -> bool:
    return bool(_EXAM_CUES.search(quote))


# Zwroty, po których pada imię osoby: przedstawienie się albo zapowiedź.
_INTRO = re.compile(
    r"(jestem|nazywam się|mam na imię|z tej strony|moje nazwisko|"
    r"zaprasza\w*|wystąpieni\w*|gość\w*|przedstawi\w*|oddaj\w* głos|powita\w*|witam|"
    r"prelegent\w*|prelekcj\w*|rozmawia\w*|rozmówc\w*|moderator\w*|prowadząc\w*|wykład\w*)",
    re.IGNORECASE,
)


def name_introduced(name: str, text: str, window: int = 80) -> bool:
    """Czy imię pada w tekście tuż po zwrocie przedstawiającym lub zapowiadającym osobę."""
    for m in _INTRO.finditer(text):
        if phrase_in_text(name, text[m.end(): m.end() + window]):
            return True
    return False


def speaker_label(tr: Transcript, t: Segment) -> str:
    return tr.name(t.speaker) if tr.has_speakers else ""


def turn_lines(tr: Transcript) -> list[tuple[Segment, str]]:
    out = []
    for t in tr.turns:
        who = speaker_label(tr, t)
        out.append((t, f"[{fmt_time(t.start)}] {who + ': ' if who else ''}{t.text}"))
    return out


def chunk_turns(tr: Transcript, max_chars: int = CHUNK_CHARS) -> list[list[tuple[Segment, str]]]:
    """Dzieli wypowiedzi na fragmenty o ograniczonej długości (długie wypowiedzi są cięte
    na zdaniach, żeby żaden fragment nie przekroczył limitu)."""
    lines: list[tuple[Segment, str]] = []
    for t, line in turn_lines(tr):
        if len(line) <= max_chars:
            lines.append((t, line))
            continue
        # bardzo długi monolog: tniemy na zdaniach, czas dzielimy proporcjonalnie
        sentences = re.split(r"(?<=[.!?…])\s+", t.text)
        buf, pos = "", 0
        for s in sentences + [None]:
            if s is None or (buf and len(buf) + len(s) > max_chars * 0.8):
                start = t.start + (t.end - t.start) * pos / max(len(t.text), 1)
                part = Segment(start, t.end, buf.strip(), t.speaker)
                who = speaker_label(tr, t)
                lines.append((part, f"[{fmt_time(start)}] {who + ': ' if who else ''}{part.text}"))
                pos += len(buf)
                buf = ""
            if s is not None:
                buf += s + " "
    chunks: list[list[tuple[Segment, str]]] = []
    cur: list[tuple[Segment, str]] = []
    size = 0
    for t, line in lines:
        if cur and size + len(line) > max_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append((t, line))
        size += len(line) + 1
    if cur:
        chunks.append(cur)
    return chunks


def _check_time(ts: str, lo: float, hi: float) -> float | None:
    t = parse_time(ts)
    if t is None or not (lo - 2 <= t <= hi + 2):
        return None
    return t


# ---------- główna funkcja ----------
def make_notes(
    tr: Transcript,
    provider: Provider,
    on_progress: Callable[[float, str], None] = lambda f, s: None,
    cancel: threading.Event | None = None,
    roles: bool = True,
    participants: str = "",
) -> Notes:
    cancel = cancel or threading.Event()
    t0 = time.time()
    notes = Notes(model=provider.name)
    chunks = chunk_turns(tr)
    all_lines = turn_lines(tr)
    steps = len(chunks) + 1 + (1 if roles and tr.has_speakers else 0)
    step = 0

    def tick(msg: str) -> None:
        if cancel.is_set():
            raise Cancelled()
        on_progress(step / steps, msg)

    summaries: list[str] = []
    for i, chunk in enumerate(chunks):
        tick(f"Notatki AI: fragment {i + 1}/{len(chunks)}…")
        lo, hi = chunk[0][0].start, chunk[-1][0].end
        text = "\n".join(line for _, line in chunk)
        res = provider.generate_json(
            prompts.SYSTEM,
            prompts.CHUNK.format(start=fmt_time(lo), end=fmt_time(hi), text=text),
            CHUNK_SCHEMA,
        )
        summaries.append(f"[{fmt_time(lo)}–{fmt_time(hi)}] {res.get('streszczenie', '').strip()}")
        for p in res.get("plan", []):
            t = _check_time(p.get("czas", ""), lo, hi)
            if t is None or not p.get("temat", "").strip():
                notes.rejected += 1
                continue
            notes.outline.append(OutlineItem(t, p["temat"].strip()))
        for p in res.get("pojecia", []):
            term = p.get("pojecie", "").strip()
            t = term_time(term, parse_time(p.get("czas", "")), all_lines)
            if t is None:  # pojęcie nie pada nigdzie w transkrypcji – zmyślone
                notes.rejected += 1
                continue
            notes.terms.append(Term(term, p.get("wyjasnienie", "").strip(), t))
        for p in res.get("egzamin", []):
            t = _check_time(p.get("czas", ""), lo, hi)
            quote = p.get("cytat", "").strip()
            # cytat musi naprawdę paść w nagraniu i zawierać sygnał typu „egzamin”, „ważne”, „zadanie”
            if t is None or not quote_in_text(quote, text) or not has_exam_cue(quote):
                notes.rejected += 1
                continue
            notes.exam.append(ExamHint(quote, t))
        step += 1

    tick("Notatki AI: streszczenie całości…")
    if len(summaries) == 1:
        res = provider.generate_json(prompts.SYSTEM, prompts.REDUCE.format(text=summaries[0]), REDUCE_SCHEMA)
    else:
        res = provider.generate_json(prompts.SYSTEM, prompts.REDUCE.format(text="\n\n".join(summaries)),
                                     REDUCE_SCHEMA)
    notes.title = res.get("tytul", "").strip()
    notes.summary = res.get("streszczenie", "").strip()
    step += 1

    if roles and tr.has_speakers:
        tick("Notatki AI: rozpoznaję role mówców…")
        notes.roles = detect_roles(tr, provider, participants=participants)
        step += 1

    notes.terms = _dedupe_terms(notes.terms)
    notes.outline.sort(key=lambda x: x.time)
    notes.exam.sort(key=lambda x: x.time)
    notes.seconds = time.time() - t0
    on_progress(1.0, "Notatki AI gotowe.")
    return notes


def role_names(roles: dict[int, SpeakerRole], current: dict[int, str]) -> dict[int, str]:
    """Nazwy osób z ról AI. Ta sama rola bez imienia dla kilku głosów dostaje litery (Student A,
    Student B), bo identyczna nazwa oznacza w aplikacji połączenie w jedną osobę. Ta sama rola
    z imieniem zostaje bez liter – to ta sama osoba rozpoznana jako kilka głosów.
    Głosy bez rozpoznanej roli zachowują dotychczasową nazwę."""
    from ..engine import letter

    labels = {spk: r.label for spk, r in roles.items() if spk in current}
    counts: dict[str, int] = {}
    for lab in labels.values():
        counts[lab] = counts.get(lab, 0) + 1
    seen: dict[str, int] = {}
    out = dict(current)
    for spk in current:
        if spk not in labels:
            continue
        lab = labels[spk]
        # ta sama rola bez imienia = różne osoby (Student A, B); z imieniem = ta sama osoba (łączymy)
        if counts[lab] > 1 and not roles[spk].name:
            i = seen.get(lab, 0)
            seen[lab] = i + 1
            lab = f"{lab} {letter(i)}"
        out[spk] = lab
    return out


def render_notes_text(n: Notes) -> str:
    parts = [f"NOTATKI AI – {n.title}" if n.title else "NOTATKI AI", "",
             f"(wygenerowane lokalnie przez model {n.model} – mogą zawierać błędy)", ""]
    if n.summary:
        parts += ["Streszczenie:", n.summary, ""]
    if n.outline:
        parts += ["Plan:"] + [f"  [{fmt_time(o.time)}] {o.title}" for o in n.outline] + [""]
    if n.terms:
        parts += ["Pojęcia:"] + [f"  • {t.term} [{fmt_time(t.time)}] – {t.explanation}" for t in n.terms] + [""]
    if n.exam:
        parts += ["Może być na egzaminie:"] + [f"  ⚠ [{fmt_time(e.time)}] „{e.quote}”" for e in n.exam] + [""]
    return "\n".join(parts)


def term_time(term: str, claimed: float | None, lines: list[tuple[Segment, str]]) -> float | None:
    """Prawdziwy czas pojęcia: podany przez model, jeśli pojęcie naprawdę tam pada;
    inaczej pierwsze miejsce w transkrypcji, gdzie pada; None, jeśli nie pada nigdzie."""
    if not term:
        return None
    if claimed is not None:
        for seg, _ in lines:
            if seg.start - 2 <= claimed <= seg.end + 2 and phrase_in_text(term, seg.text):
                return claimed
    for seg, _ in lines:
        if phrase_in_text(term, seg.text):
            return seg.start
    return None


def _dedupe_terms(terms: list[Term]) -> list[Term]:
    seen: dict[str, Term] = {}
    for t in terms:
        key = _norm(t.term)
        if key and key not in seen:
            seen[key] = t
    return sorted(seen.values(), key=lambda x: x.time)


def detect_roles(tr: Transcript, provider: Provider, samples: int = 6, sample_chars: int = 300,
                 participants: str = "") -> dict[int, SpeakerRole]:
    """Rola każdego głosu na podstawie próbek jego wypowiedzi (pierwsze, środkowe, ostatnie).
    participants: opcjonalna lista uczestników od użytkownika (np. „Anna – moderatorka; Jan – gość”)."""
    stats = tr.speaker_stats()
    total = sum(stats.values()) or 1
    by_spk: dict[int, list[Segment]] = {}
    for t in tr.turns:
        if t.speaker is not None:
            by_spk.setdefault(t.speaker, []).append(t)
    labels = {spk: f"Głos {i + 1}" for i, spk in enumerate(by_spk)}
    blocks = []
    for spk, turns in by_spk.items():
        idx = sorted({round(i * (len(turns) - 1) / max(samples - 1, 1)) for i in range(samples)})
        lines = [f"- [{fmt_time(turns[i].start)}] {turns[i].text[:sample_chars]}" for i in idx]
        blocks.append(f"{labels[spk]} (mówi ok. {fmt_time(stats.get(spk, 0))}, "
                      f"{stats.get(spk, 0) / total * 100:.0f}% czasu):\n" + "\n".join(lines))
    participants = participants.strip()
    extra = prompts.ROLES_PARTICIPANTS.format(participants=participants) if participants else ""
    res = provider.generate_json(prompts.SYSTEM, prompts.ROLES.format(text="\n\n".join(blocks), participants=extra),
                                 ROLES_SCHEMA)
    full_text = " ".join(t.text for t in tr.turns)
    back = {v: k for k, v in labels.items()}
    out: dict[int, SpeakerRole] = {}
    for o in res.get("osoby", []):
        spk = back.get(o.get("glos", "").strip())
        if spk is None or not o.get("rola", "").strip():
            continue
        name = o.get("imie", "").strip()
        # imię zostaje tylko, jeśli podał je użytkownik albo osoba się przedstawia / jest zapowiadana;
        # model lubi wpisywać nazwiska osób, o których się tylko mówi (np. „Jan Matejko”)
        if name and not (participants and phrase_in_text(name, participants)) and not name_introduced(name, full_text):
            name = ""
        out[spk] = SpeakerRole(o["rola"].strip(), name, o.get("uzasadnienie", "").strip())
    return out
