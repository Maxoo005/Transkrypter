"""Wygląd aplikacji Transkrypt: kolory z identyfikacji, czcionki dołączone do programu, logo."""
from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path

import customtkinter as ctk

APP_NAME = "Transkrypt"

# --- kolory z identyfikacji ---
INK = "#0E1B2E"  # granat: pasek boczny, tekst
BLUE = "#1A47D8"  # akcent
BLUE_HOVER = "#1539B0"
SKY = "#B8CAF4"  # zaznaczenie, aktywny wiersz
SLATE = "#5E7396"  # tekst drugorzędny, fala
MIST = "#DDE5EF"  # tło
PAPER = "#E8EEF6"  # pola tekstowe
LINE = "#C5D1E2"  # linie podziału
PERIWINKLE = "#7FA0FA"  # drugi dymek logo na ciemnym tle
WHITE = "#F4F7FB"

SIDE_SELECTED = "#1D2B45"
SIDE_HOVER = "#17243A"
SIDE_TEXT = "#E6ECF5"
SIDE_MUTED = "#8B9BB4"
SIDE_LINE = "#25334B"

DANGER = "#C2362B"
MARK = "#FCE38A"  # podświetlenie wyników wyszukiwania

# kolory osób – ciemne, czytelne na jasnym tle i pasujące do granatu/niebieskiego
SPEAKER_HEX = ["#1A47D8", "#B4540F", "#0F766E", "#9D2B6B", "#5B3FC4", "#4D6B12", "#8A3B12", "#2F5F8A"]

# --- czcionki ---
SERIF = "Transkrypt Serif"
SERIF_ITALIC = "Transkrypt Serif Italic"
SANS = "Transkrypt Sans"
SANS_BOLD = "Transkrypt Sans SemiBold"
MONO = "Transkrypt Mono"
MONO_BOLD = "Transkrypt Mono Medium"
_FALLBACK = {SERIF: "Georgia", SERIF_ITALIC: "Georgia", SANS: "Segoe UI", SANS_BOLD: "Segoe UI Semibold",
             MONO: "Consolas", MONO_BOLD: "Consolas"}
_loaded = False


def base_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def load_fonts() -> bool:
    """Rejestruje czcionki z assets/fonts tylko dla tego procesu (nic nie instaluje w systemie)."""
    global _loaded
    if _loaded:
        return True
    folder = base_dir() / "assets" / "fonts"
    try:
        import ctypes

        ok = [ctypes.windll.gdi32.AddFontResourceExW(str(f), 0x10, 0) for f in folder.glob("*.ttf")]  # FR_PRIVATE
        _loaded = bool(ok) and all(ok)
    except (AttributeError, OSError):  # nie-Windows
        _loaded = False
    return _loaded


def family(name: str) -> str:
    return name if _loaded else _FALLBACK[name]


def font(name: str, size: int) -> ctk.CTkFont:
    return ctk.CTkFont(family=family(name), size=size)


def tkfont(name: str, size: int) -> tuple[str, int]:
    """Czcionka dla zwykłych widżetów tk (Text, Menu)."""
    return (family(name), size)


def speaker_color(index: int) -> str:
    return SPEAKER_HEX[index % len(SPEAKER_HEX)]


# --- logo: dwa „dymki” (koło z prostym lewym dolnym rogiem) ---
def draw_bubble(canvas: tk.Canvas, x: float, y: float, size: float, color: str) -> None:
    r = size / 2
    canvas.create_oval(x, y, x + size, y + size, fill=color, outline=color)
    canvas.create_rectangle(x, y + r, x + r, y + size, fill=color, outline=color)


def logo(master, bg: str = INK, light: str = WHITE, accent: str = PERIWINKLE, size: int = 22) -> tk.Canvas:
    c = tk.Canvas(master, width=int(size * 2.3), height=size + 2, bg=bg, highlightthickness=0, bd=0)
    draw_bubble(c, 1, 1, size, light)
    draw_bubble(c, size * 1.25, 1, size, accent)
    return c
