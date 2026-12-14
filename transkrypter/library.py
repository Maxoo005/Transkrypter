"""Biblioteka transkrypcji: każda transkrypcja (z notatkami AI, tagami i kopią nagrania)
w osobnym folderze w %LOCALAPPDATA%\\Transkrypter\\library. Wyszukiwanie po wszystkich nagraniach."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import secrets
import shutil
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .ai.notes import ExamHint, Notes, OutlineItem, SpeakerRole, Term
from .engine import APP_DIR, Segment, Transcript

LIBRARY_DIR = APP_DIR / "library"
FORMAT_VERSION = 1


# ---------- zapis/odczyt obiektów ----------
def transcript_to_dict(tr: Transcript) -> dict:
    return {
        "source": str(tr.source), "language": tr.language, "duration": tr.duration, "model": tr.model,
        "segments": [asdict(s) for s in tr.segments], "turns": [asdict(s) for s in tr.turns],
        "speaker_names": {str(k): v for k, v in tr.speaker_names.items()},
    }


def transcript_from_dict(d: dict) -> Transcript:
    return Transcript(
        source=Path(d["source"]), language=d.get("language", ""), duration=d.get("duration", 0.0),
        model=d.get("model", ""), segments=[Segment(**s) for s in d.get("segments", [])],
        turns=[Segment(**s) for s in d.get("turns", [])],
        speaker_names={int(k): v for k, v in d.get("speaker_names", {}).items()},
    )


def notes_to_dict(n: Notes | None) -> dict | None:
    if n is None:
        return None
    d = asdict(n)
    d["roles"] = {str(k): v for k, v in d["roles"].items()}
    return d


def notes_from_dict(d: dict | None) -> Notes | None:
    if not d:
        return None
    return Notes(
        title=d.get("title", ""), summary=d.get("summary", ""),
        outline=[OutlineItem(**x) for x in d.get("outline", [])], terms=[Term(**x) for x in d.get("terms", [])],
        exam=[ExamHint(**x) for x in d.get("exam", [])],
        roles={int(k): SpeakerRole(**v) for k, v in d.get("roles", {}).items()},
        model=d.get("model", ""), seconds=d.get("seconds", 0.0), rejected=d.get("rejected", 0),
    )


def fold(s: str) -> str:
    """Małe litery bez polskich znaków – żeby „zrodlo” znalazło „źródło”."""
    s = s.lower().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _fold_char(c: str) -> str:
    low = c.lower()[:1] or c
    if low == "ł":
        return "l"
    base = unicodedata.normalize("NFD", low)[0]
    return base if not unicodedata.combining(base) else low


_VARIANTS = {"a": "aą", "c": "cć", "e": "eę", "l": "lł", "n": "nń", "o": "oó", "s": "sś", "z": "zźż"}


def search_pattern(query: str) -> str:
    """Wyrażenie regularne, w którym „zrodlo” znajduje też „źródło” (wielkość liter: flaga nocase/IGNORECASE)."""
    return "".join(f"[{_VARIANTS[ch]}]" if ch in _VARIANTS else re.escape(ch) for ch in fold(query))


def fold_same_length(s: str) -> str:
    """Jak fold(), ale znak za znak – pozycje trafień pasują do oryginalnego tekstu (podświetlanie)."""
    return "".join(_fold_char(c) for c in s)


@dataclass
class Entry:
    id: str
    title: str
    created: str
    transcript: Transcript
    notes: Notes | None = None
    tags: list[str] = field(default_factory=list)
    favorite: bool = False
    audio: str | None = None  # nazwa pliku kopii nagrania w folderze wpisu
    folder: Path = field(default=Path("."), repr=False)

    @property
    def audio_path(self) -> Path | None:
        return self.folder / self.audio if self.audio else None

    @property
    def created_label(self) -> str:
        try:
            return dt.datetime.fromisoformat(self.created).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            return self.created

    def full_text(self) -> str:
        return " ".join(t.text for t in self.transcript.turns)


class Library:
    def __init__(self, root: Path = LIBRARY_DIR) -> None:
        self.root = root
        self._cache: dict[str, tuple[float, Entry]] = {}

    # --- zapis ---
    def add(self, tr: Transcript, notes: Notes | None = None, audio: Path | None = None,
            title: str | None = None) -> Entry:
        now = dt.datetime.now()
        entry_id = f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        folder = self.root / entry_id
        folder.mkdir(parents=True, exist_ok=True)
        audio_name = None
        if audio is not None and audio.is_file():
            audio_name = "audio" + audio.suffix.lower()
            shutil.copy2(audio, folder / audio_name)
        entry = Entry(id=entry_id, title=title or tr.source.stem, created=now.isoformat(timespec="seconds"),
                      transcript=tr, notes=notes, audio=audio_name, folder=folder)
        self.save(entry)
        return entry

    def save(self, entry: Entry) -> None:
        data = {
            "version": FORMAT_VERSION, "id": entry.id, "title": entry.title, "created": entry.created,
            "tags": entry.tags, "favorite": entry.favorite, "audio": entry.audio,
            "transcript": transcript_to_dict(entry.transcript), "notes": notes_to_dict(entry.notes),
        }
        entry.folder.mkdir(parents=True, exist_ok=True)
        tmp = entry.folder / "entry.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, entry.folder / "entry.json")  # zapis atomowy – przerwany zapis nie psuje wpisu

    def delete(self, entry_id: str) -> None:
        folder = self.root / entry_id
        if folder.is_dir() and folder.parent == self.root:
            shutil.rmtree(folder)
        self._cache.pop(entry_id, None)

    # --- odczyt ---
    def load(self, entry_id: str) -> Entry:
        path = self.root / entry_id / "entry.json"
        mtime = path.stat().st_mtime
        cached = self._cache.get(entry_id)
        if cached and cached[0] == mtime:
            return cached[1]
        d = json.loads(path.read_text(encoding="utf-8"))
        entry = Entry(id=d["id"], title=d.get("title", d["id"]), created=d.get("created", ""),
                      transcript=transcript_from_dict(d["transcript"]), notes=notes_from_dict(d.get("notes")),
                      tags=list(d.get("tags", [])), favorite=bool(d.get("favorite", False)),
                      audio=d.get("audio"), folder=path.parent)
        self._cache[entry_id] = (mtime, entry)
        return entry

    def entries(self) -> list[Entry]:
        """Wszystkie wpisy: ulubione na górze, potem od najnowszych. Uszkodzone pliki są pomijane."""
        if not self.root.is_dir():
            return []
        out = []
        for folder in self.root.iterdir():
            if (folder / "entry.json").is_file():
                try:
                    out.append(self.load(folder.name))
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        out.sort(key=lambda e: e.created, reverse=True)
        out.sort(key=lambda e: not e.favorite)
        return out

    def all_tags(self) -> list[str]:
        return sorted({t for e in self.entries() for t in e.tags}, key=fold)

    def search(self, query: str) -> list[Entry]:
        """Słowa muszą wystąpić w tytule, notatkach lub tekście (bez względu na wielkość liter
        i polskie znaki); „#tag” zawęża do wpisów z tym tagiem."""
        words = query.split()
        tags = [fold(w[1:]) for w in words if w.startswith("#") and len(w) > 1]
        terms = [fold(w) for w in words if not w.startswith("#")]
        out = []
        for e in self.entries():
            if tags and not all(any(fold(t) == tag for t in e.tags) for tag in tags):
                continue
            if terms:
                hay = fold(" ".join([e.title, " ".join(e.tags), e.full_text(),
                                     e.notes.summary if e.notes else "",
                                     " ".join(t.term for t in e.notes.terms) if e.notes else ""]))
                if not all(t in hay for t in terms):
                    continue
            out.append(e)
        return out
