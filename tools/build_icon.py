"""Rysuje ikonę aplikacji (assets/icon.ico) i grafiki kreatora instalacji (installer/wizard*.bmp)
w identyfikacji Transkrypt: kobalt, granat, dwa „dymki”.

    python tools/build_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

BLUE = (26, 71, 216, 255)
INK = (14, 27, 46, 255)
LIGHT = (232, 238, 246, 255)
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "icon.ico"


def bubble(d: ImageDraw.ImageDraw, x: float, y: float, size: float, color) -> None:
    """Koło z prostym lewym dolnym rogiem (znak „dymka”)."""
    d.ellipse((x, y, x + size, y + size), fill=color)
    d.rectangle((x, y + size / 2, x + size / 2, y + size), fill=color)


def draw(px: int) -> Image.Image:
    scale = 4  # rysujemy większy obraz i zmniejszamy – gładkie krawędzie
    s = px * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=s * 0.22, fill=BLUE)
    size = s * 0.30
    gap = s * 0.08
    x0 = (s - (2 * size + gap)) / 2
    y0 = (s - size) / 2
    bubble(d, x0, y0, size, LIGHT)
    bubble(d, x0 + size + gap, y0, size, INK)
    return img.resize((px, px), Image.LANCZOS)


def main() -> None:
    sizes = [16, 24, 32, 48, 64, 128, 256]
    big = draw(256)
    big.save(OUT, sizes=[(n, n) for n in sizes], append_images=[draw(n) for n in sizes[:-1]])
    big.save(OUT.with_suffix(".png"))
    print("✔", OUT)
    wizard_art()


def wizard_art() -> None:
    """Pionowa grafika kreatora (jak plakat z identyfikacji) + mała ikona w nagłówku."""
    for scale, suffix in ((1, ""), (2, "@2x")):
        w, h = 164 * scale, 314 * scale
        k = 4
        img = Image.new("RGB", (w * k, h * k), BLUE[:3])
        d = ImageDraw.Draw(img)
        W, H = w * k, h * k
        d.ellipse((-0.55 * W, 0.52 * H, 0.75 * W, 0.52 * H + 1.3 * W), fill=LIGHT[:3])  # jasne koło z lewej
        d.ellipse((0.62 * W, 0.62 * H, 1.62 * W, 0.62 * H + W), fill=INK[:3])  # granatowe z prawej
        bubble(d, 0.14 * W, 0.12 * H, 0.2 * W, LIGHT)
        bubble(d, 0.14 * W + 0.26 * W, 0.12 * H, 0.2 * W, INK)
        img.resize((w, h), Image.LANCZOS).save(ROOT / "installer" / f"wizard{suffix}.bmp")
    for n, suffix in ((55, ""), (110, "@2x")):
        small = Image.new("RGB", (n, n), (255, 255, 255))
        icon = draw(n)
        small.paste(icon, (0, 0), icon)
        small.save(ROOT / "installer" / f"wizard-small{suffix}.bmp")
    print("✔ installer/wizard*.bmp")


if __name__ == "__main__":
    main()
