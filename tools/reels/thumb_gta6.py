"""Five YouTube-thumbnail variations for r18_gta6_reaction.

  .venv\\Scripts\\python.exe tools/reels/thumb_gta6.py art       # draw 5 pictures (ComfyUI)
  .venv\\Scripts\\python.exe tools/reels/thumb_gta6.py compose   # grade + title -> v_<name>.jpg + v_sheet.jpg

Reuses tools/reels/thumb_viral.py's ArtEngine drawing, colour grade and PIL title compositing.
Registers the spec at runtime - no shared file is edited. The picture carries no text; PIL draws the
title. Each title is <=3 words and shares no words with the video title
"POV: GTA 6 Finally Loaded (Wait For The Ending)"; all five lint at 100/100 with yt-package/title.py.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import thumb_viral  # noqa: E402

SLUG = "r18_gta6_reaction"
GUY = ("a stick-figure young adult man in a grey hoodie with messy black hair and a headset worn backwards, "
       "huge round dot eyes, very thick black marker outlines")

# name -> (scene prompt, [(y, text, fill)], font px, grade (saturation, contrast, tint RGB, tint strength))
VARIATIONS = {
    "a_wait": (
        f"extreme close-up of {GUY} frozen in awe, staring up at a bright cyan glow just above the frame, "
        "his mouth slightly open, both hands out of frame, no objects and no screens anywhere in the picture, "
        "cyan and purple neon glow behind him, dark clean background, empty space at the top",
        [(190, "13 YEARS", "#FFE500"), (400, "LATER", "#FFFFFF")], 200, (1.35, 1.15, (0, 90, 255), 0.10)),
    "b_dates": (
        f"{GUY} sitting at his desk facing a glowing monitor, the background split straight down the middle - left half icy cyan, "
        "right half hot magenta purple, neon strips, his face large and centred, empty space at the top",
        [(190, "2013", "#FFFFFF"), (400, "TO 2026", "#FFE500")], 200, (1.30, 1.20, (120, 0, 255), 0.12)),
    "c_download": (
        f"extreme close-up of {GUY} with his smile collapsing into pure horror, eyes wide, mouth open, a sweat drop, "
        "a monitor behind him showing one plain grey loading bar with no words, hot red-orange glow behind, empty space at the top",
        [(190, "SIX", "#FFFFFF"), (400, "HOURS", "#FF2A2A")], 210, (1.40, 1.20, (255, 40, 20), 0.12)),
    "d_noway": (
        f"{GUY} screaming with pure joy, both fists raised high, hair flying up, headset slipping off one ear, "
        "electric blue and yellow radial burst behind him, his face and fists large and centred, empty space at the top",
        [(250, "NO WAY", "#FFE500")], 220, (1.40, 1.25, (255, 200, 0), 0.10)),
    "e_sick": (
        f"{GUY} slumped at his desk in defeat, one hand over his face, the other holding a phone, an empty soda can tipped over, "
        "dim purple neon in the bedroom, his whole upper body large and centred, empty space at the top",
        [(190, "CALL IN", "#FFFFFF"), (400, "SICK", "#FF2A2A")], 200, (1.20, 1.10, (90, 0, 180), 0.14)),
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("art", "compose"):
        sys.exit(__doc__)
    thumb_viral.VIRAL[SLUG] = VARIATIONS
    if sys.argv[1] == "art":
        thumb_viral.stage_art(SLUG)
        return
    from PIL import Image
    paths = [thumb_viral.compose(SLUG, n, s) for n, s in VARIATIONS.items()
             if (thumb_viral.OUT / SLUG / "thumb" / f"vart_{n}.png").exists()]
    sheet = Image.new("RGB", (360 * len(paths), 640))
    for i, p in enumerate(paths):
        sheet.paste(Image.open(p).resize((360, 640)), (i * 360, 0))
    out = thumb_viral.OUT / SLUG / "thumb" / "v_sheet.jpg"
    sheet.save(out, quality=92)
    print("sheet:", out)
    print(*paths, sep="\n")


if __name__ == "__main__":
    main()
