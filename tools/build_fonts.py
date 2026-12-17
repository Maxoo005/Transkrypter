"""Tworzy statyczne czcionki aplikacji z czcionek zmiennych Google Fonts (licencja OFL).

Tk na Windows nie potrafi wybrać grubości ze zmiennej czcionki, więc z każdej robimy osobne pliki
z unikalną nazwą rodziny. Użycie:

    python tools/build_fonts.py <folder z pobranymi plikami>

Źródła: https://github.com/google/fonts/tree/main/ofl/{newsreader,hankengrotesk,dmmono}
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

OUT = Path(__file__).resolve().parent.parent / "assets" / "fonts"

# (plik źródłowy, osie, nazwa rodziny w aplikacji, nazwa pliku)
STATIC = [
    ("newsreader__Newsreader[opsz,wght].ttf", {"opsz": 72, "wght": 500}, "Transkrypt Serif", "TranskryptSerif.ttf"),
    ("newsreader__Newsreader-Italic[opsz,wght].ttf", {"opsz": 72, "wght": 500}, "Transkrypt Serif Italic",
     "TranskryptSerif-Italic.ttf"),
    ("hankengrotesk__HankenGrotesk[wght].ttf", {"wght": 400}, "Transkrypt Sans", "TranskryptSans.ttf"),
    ("hankengrotesk__HankenGrotesk[wght].ttf", {"wght": 600}, "Transkrypt Sans SemiBold",
     "TranskryptSans-SemiBold.ttf"),
]
COPY = [
    ("dmmono__DMMono-Regular.ttf", "Transkrypt Mono", "TranskryptMono.ttf"),
    ("dmmono__DMMono-Medium.ttf", "Transkrypt Mono Medium", "TranskryptMono-Medium.ttf"),
]
LICENSES = {"newsreader__OFL.txt": "OFL-Newsreader.txt", "hankengrotesk__OFL.txt": "OFL-HankenGrotesk.txt",
            "dmmono__OFL.txt": "OFL-DMMono.txt"}


def rename(font: TTFont, family: str) -> None:
    """Nowa, unikalna nazwa rodziny (OFL: zmodyfikowana wersja nie może nosić zastrzeżonej nazwy)."""
    name = font["name"]
    ps = family.replace(" ", "") + "-Regular"
    for rec in list(name.names):
        if rec.nameID in (16, 17, 21, 22, 25):
            name.removeNames(nameID=rec.nameID)
    for nid, value in ((1, family), (2, "Regular"), (3, f"Transkrypt;{ps}"), (4, family), (6, ps)):
        name.setName(value, nid, 3, 1, 0x409)
        name.setName(value, nid, 1, 0, 0)
    font["OS/2"].fsSelection = (font["OS/2"].fsSelection & ~0b1100001) | 0b1000000  # REGULAR
    font["head"].macStyle = 0


def main(src: Path) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for file, axes, family, out in STATIC:
        font = instantiateVariableFont(TTFont(src / file), axes)
        rename(font, family)
        font.save(OUT / out)
        print("✔", out)
    for file, family, out in COPY:
        font = TTFont(src / file)
        rename(font, family)
        font.save(OUT / out)
        print("✔", out)
    for file, out in LICENSES.items():
        shutil.copy2(src / file, OUT / out)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
