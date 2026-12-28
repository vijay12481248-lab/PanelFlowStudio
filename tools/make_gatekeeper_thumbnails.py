"""Gatekeeper thumbnail generator (Manga Explained template, researched 2026-12-16):
split before/after diptych, lightning divider, huge yellow italic bottom labels,
oversized red number badge. Sources are our already-blurred chapter panels.

Usage:
  make_gatekeeper_thumbnails.py --merged          # Gatekeeper_Chapters_1-20 thumb
  make_gatekeeper_thumbnails.py --chapter 1       # per-chapter thumb (needs --left/--right)
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 1280, 720


def _font(size, italic=True):
    name = "arialbi.ttf" if italic else "arialbd.ttf"
    try:
        return ImageFont.truetype(rf"C:\Windows\Fonts\{name}", size)
    except Exception:
        return ImageFont.load_default()


def cover_crop(im, box, size):
    crop = im.crop(box)
    crop = crop.resize(size, Image.LANCZOS)
    return crop


def graded(im):
    im = ImageEnhance.Color(im).enhance(1.35)
    im = ImageEnhance.Contrast(im).enhance(1.12)
    im = ImageEnhance.Brightness(im).enhance(0.97)
    return im


def lightning(draw, cx, top=0, bottom=H):
    pts = [(cx + ((-1) ** i) * (26 if i % 2 else 10), top + (bottom - top) * i / 12) for i in range(13)]
    draw.line(pts, fill=(255, 220, 60), width=14)
    draw.line(pts, fill=(255, 255, 255), width=6)


def label(draw, text, xy, font, align_right=False):
    x, y = xy
    if align_right:
        tw = draw.textlength(text, font=font)
        x -= tw
    draw.text((x, y), text, font=font, fill=(255, 212, 0), stroke_width=7, stroke_fill=(0, 0, 0))


def split_thumb(left_im, right_im, left_label, right_label, number, out_path):
    canvas = Image.new("RGB", (W, H))
    canvas.paste(graded(left_im), (0, 0))
    canvas.paste(graded(right_im), (W // 2, 0))
    d = ImageDraw.Draw(canvas)
    lightning(d, W // 2)
    # vignette darkening at edges
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.rectangle([0, 0, W, H], outline=90, width=60)
    canvas = Image.composite(canvas, ImageEnhance.Brightness(canvas).enhance(0.72), vig.point(lambda v: 255 - v) if False else vig)
    d = ImageDraw.Draw(canvas)
    f_label = _font(64, italic=True)
    label(d, left_label, (28, H - 92), f_label)
    label(d, right_label, (W - 28, H - 92), f_label, align_right=True)
    if number:
        f_num = _font(110, italic=False)
        tw = d.textlength(number, font=f_num)
        d.text((W - tw - 36, 18), number, font=f_num, fill=(232, 24, 24), stroke_width=8, stroke_fill=(0, 0, 0))
    canvas.save(out_path)
    print("saved", out_path)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--merged", action="store_true")
    ap.add_argument("--chapter", type=int, default=None)
    ap.add_argument("--left", type=Path, default=None, help="left panel image (weak state)")
    ap.add_argument("--right", type=Path, default=None, help="right panel image (powerful state)")
    ap.add_argument("--left-label", default="POWERLESS")
    ap.add_argument("--right-label", default="POWERFUL")
    ap.add_argument("--number", default=None)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.merged:
        left_src = ROOT / "manhua_reviews/gatekeeper_ch1/pages/page_03.webp"
        right_src = ROOT / "manhua_reviews/gatekeeper_ch9/pages/page_14.webp"
        left = cover_crop(Image.open(left_src).convert("RGB"), (60, 170, 740, 940), (W // 2, H))
        right = cover_crop(Image.open(right_src).convert("RGB"), (80, 180, 800, 1020), (W // 2, H))
        split_thumb(left, right, "POWERLESS", "POWERFUL", args.number or "20", args.out)
        return 0
    if args.chapter and args.left and args.right:
        left = cover_crop(Image.open(args.left).convert("RGB"), (0, 0, 10**9, 10**9)[:0] or (0, 0, Image.open(args.left).width, Image.open(args.left).height), (W // 2, H))
        right = cover_crop(Image.open(args.right).convert("RGB"), (0, 0, Image.open(args.right).width, Image.open(args.right).height), (W // 2, H))
        split_thumb(left, right, args.left_label, args.right_label, args.number or str(args.chapter), args.out)
        return 0
    ap.error("use --merged or --chapter N --left IMG --right IMG")


if __name__ == "__main__":
    raise SystemExit(main())
