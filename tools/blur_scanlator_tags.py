"""Blur scanlator watermark tags (e.g. NIGHTSUP.NET) from downloaded comic pages.

Pipeline: Windows OCR (engine.ocr WindowsMediaOCREngine) finds the tag text;
the detected text box is expanded to cover the whole banner graphic (logo on
the left, arrow tip on the right) and Gaussian-blurred in place via
engine.imaging.sanitizer.blur_image_region. A template harvested from the
first OCR hit then catches tags OCR missed (dark/busy pages) via cv2
matchTemplate. Writes a JSON report of every hit per file.

Usage: blur_scanlator_tags.py --pages-dir <dir> [--report <path>] [--template <png>]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.imaging.sanitizer import blur_image_region, matches_label
from engine.ocr.providers.windows_media_provider import WindowsMediaOCREngine

KEYWORDS = ["nightsup", "nightsupnet"]


def expand_box(bbox, img_w):
    """Text box -> whole banner box. Banner graphic extends ~58px left of the
    text (circular logo) and ~24px right (arrow tip) at 800px-wide pages."""
    x, y, w, h = [int(v) for v in bbox]
    s = img_w / 800.0
    return (max(0, x - round(58 * s)), max(0, y - round(8 * s)),
            w + round(84 * s), h + round(36 * s))


def template_hits(gray, template, thresh=0.60):
    import cv2
    res = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
    ys, xs = np.where(res >= thresh)
    boxes = []
    for yy, xx in zip(ys.tolist(), xs.tolist()):
        if all(abs(xx - bx) > 30 or abs(yy - by) > 30 for bx, by, _, _ in boxes):
            boxes.append((xx, yy, template.shape[1], template.shape[0]))
    return boxes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pages-dir", required=True, type=Path)
    ap.add_argument("--report", type=Path, default=None)
    ap.add_argument("--template", type=Path, default=None, help="existing banner template png (else harvested from first OCR hit)")
    ap.add_argument("--save-template", type=Path, default=None, help="write the harvested banner template here")
    args = ap.parse_args()
    files = sorted(p for p in args.pages_dir.iterdir() if p.suffix.lower() in (".webp", ".jpg", ".jpeg", ".png"))
    eng = WindowsMediaOCREngine()
    template = None
    if args.template and args.template.exists():
        template = np.asarray(Image.open(args.template).convert("L"), dtype=np.float32)
    report = {}
    for f in files:
        entry = {"ocr_hits": [], "template_hits": [], "blurred": 0}
        im = Image.open(f)
        img_w, _ = im.size
        try:
            res = eng.extract_text(f, f.stem)
            regions = res.regions
        except Exception as exc:
            print(f"OCR failed {f.name}: {exc}", flush=True)
            regions = []
        boxes = []
        for r in regions:
            if matches_label(r.detected_text, KEYWORDS):
                box = expand_box(r.bbox, img_w)
                boxes.append(box)
                entry["ocr_hits"].append({"text": r.detected_text, "bbox": list(r.bbox), "blurred_box": list(box)})
                if template is None and box[2] <= 300 and box[3] <= 80:
                    x, y, w, h = box
                    template = np.asarray(im.crop((x, y, x + w, y + h)).convert("L"), dtype=np.float32)
                    print(f"template harvested from {f.name} box={box}", flush=True)
                    if args.save_template:
                        im.crop((x, y, x + w, y + h)).save(args.save_template)
                        print(f"template saved: {args.save_template}", flush=True)
        # Inverted pass: white tag text on light/semi-transparent banner is missed
        # by normal OCR but read reliably on the inverted image (coords unchanged).
        try:
            inv_path = f.parent / f".inv_{f.stem}.png"
            ImageOps.invert(im.convert("RGB")).save(inv_path)
            inv_res = eng.extract_text(inv_path, f.stem + "inv")
            inv_path.unlink(missing_ok=True)
            for r in inv_res.regions:
                if matches_label(r.detected_text, KEYWORDS):
                    box = expand_box(r.bbox, img_w)
                    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
                    if any(abs(cx - (b[0] + b[2] / 2)) < 40 and abs(cy - (b[1] + b[3] / 2)) < 40 for b in boxes):
                        continue
                    boxes.append(box)
                    entry["ocr_hits"].append({"text": r.detected_text, "bbox": list(r.bbox), "blurred_box": list(box), "inverted": True})
        except Exception as exc:
            print(f"inverted OCR failed {f.name}: {exc}", flush=True)
        if template is not None and not entry["ocr_hits"]:
            gray = np.asarray(im.convert("L"), dtype=np.float32)
            for box in template_hits(gray, template):
                if all(abs(box[0] - b[0]) > 30 or abs(box[1] - b[1]) > 30 for b in boxes):
                    boxes.append(box)
                    entry["template_hits"].append({"box": list(box)})
        if boxes:
            im2 = im.copy()
            for box in boxes:
                im2 = blur_image_region(im2, box, blur_radius=18)
            im2.save(f, format=im.format or "JPEG", quality=92)
            entry["blurred"] = len(boxes)
            print(f"{f.name}: blurred {len(boxes)} (ocr={len(entry['ocr_hits'])} template={len(entry['template_hits'])})", flush=True)
        report[f.name] = entry
    out = args.report or (args.pages_dir / "blur_report.json")
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    total = sum(v["blurred"] for v in report.values())
    print(f"DONE files={len(files)} blurred_regions={total} report={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
