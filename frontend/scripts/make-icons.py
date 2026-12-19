"""Writes the PWA icons into public/icons/ (needs Pillow). Flat, from tokens.css: a lens ring and
handle in --rail-count on the --rail ground. The maskable icon keeps the mark inside the central
60% so any launcher mask leaves it whole. Run: python scripts/make-icons.py"""
from pathlib import Path

from PIL import Image, ImageDraw

RAIL, MARK = "#15233b", "#8fd0cb"
OUT = Path(__file__).resolve().parent.parent / "public" / "icons"


def icon(size: int, mark: float) -> Image.Image:
    s = size * 4  # draw large, then scale down for clean edges
    img = Image.new("RGB", (s, s), RAIL)
    d = ImageDraw.Draw(img)
    span = s * mark  # the mark's bounding box (ring plus handle)
    left = (s - span) / 2
    r = span * 0.34  # ring radius
    cx, cy = left + r + span * 0.04, left + r + span * 0.04
    w = round(span * 0.1)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=MARK, width=w)
    a = r * 0.7071 + w * 0.2
    end = left + span * 0.97
    d.line([(cx + a, cy + a), (end, end)], fill=MARK, width=w)
    return img.resize((size, size), Image.LANCZOS)


OUT.mkdir(parents=True, exist_ok=True)
icon(192, 0.62).save(OUT / "icon-192.png", optimize=True)
icon(512, 0.62).save(OUT / "icon-512.png", optimize=True)
icon(512, 0.5).save(OUT / "maskable-512.png", optimize=True)
