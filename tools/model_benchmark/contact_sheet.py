"""Build labeled contact sheets from a benchmark results directory (one sheet per workflow subdir)."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw


def sheet_for(workflow_dir: Path, cell: int = 340, cols: int = 5) -> Path | None:
    files = sorted(workflow_dir.glob("*.png"))
    if not files:
        return None
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 22)), (24, 24, 24))
    draw = ImageDraw.Draw(sheet)
    for i, f in enumerate(files):
        im = Image.open(f).convert("RGB")
        im.thumbnail((cell, cell))
        x, y = (i % cols) * cell, (i // cols) * (cell + 22)
        sheet.paste(im, (x, y + 22))
        draw.text((x + 6, y + 4), f.stem, fill=(255, 255, 90))
    out = workflow_dir / "contact_sheet.png"
    sheet.save(out)
    return out


if __name__ == "__main__":
    root = Path(sys.argv[1])
    for sub in sorted(p for p in root.iterdir() if p.is_dir()):
        made = sheet_for(sub)
        if made:
            print(f"{sub.name}: {made}")
