r"""Contact sheet for a character-consistency check: the character's reference pictures in the top row, every panel of a reel below.

  .venv\Scripts\python.exe tools/reels/character_sheet.py <character> <reel-slug> [out.jpg] [cell_height]

Panels are shown at cell_height (default 640) so hair, headset side, outfit and sneakers can be compared by eye; judge individual panels at full size too.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import characters  # noqa: E402


def sheet(character: str, slug: str, out: Path, h: int = 640) -> Path:
    def cell(p: Path, label: str) -> Image.Image:
        im = Image.open(p).convert("RGB")
        w = round(im.width * h / im.height)
        im = im.resize((w, h), Image.LANCZOS)
        ImageDraw.Draw(im).rectangle((0, 0, 150, 24), fill="black")
        ImageDraw.Draw(im).text((4, 5), label, fill="white")
        return im

    refs = [cell(p, f"REF {p.stem}"[:24]) for p in characters.refs(character)]
    panels = [cell(p, f"{slug[:3]} {p.stem}") for p in sorted((ROOT / "output" / "reels" / slug / "panels").glob("s*.png"))]
    rows = [refs, panels[:4], panels[4:]]
    rows = [r for r in rows if r]
    width = max(sum(c.width for c in r) + 8 * (len(r) + 1) for r in rows)
    canvas = Image.new("RGB", (width, len(rows) * (h + 8) + 8), "#202020")
    for ri, r in enumerate(rows):
        x = 8
        for c in r:
            canvas.paste(c, (x, 8 + ri * (h + 8)))
            x += c.width + 8
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=90)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    dest = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "output" / "reels" / sys.argv[2] / "character_sheet.jpg"
    print(sheet(sys.argv[1], sys.argv[2], dest, int(sys.argv[4]) if len(sys.argv) > 4 else 640))
