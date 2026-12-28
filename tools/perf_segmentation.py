import json, pathlib
import numpy as np
from PIL import Image

def is_gutter(block):
    m = float(block.mean()); s = float(block.std())
    return m < 25 or (m > 230 and s < 35)

for n in range(1, 21):
    ws = pathlib.Path(f"manhua_reviews/gatekeeper_ch{n}")
    subs_dir = ws / "render_segments_ref" / "subs"
    if not subs_dir.exists():
        print(f"ch{n:02d}: no subs")
        continue
    by_seg = {}
    for sp in sorted(subs_dir.glob("s*.png")):
        seg = sp.stem.rsplit("_", 1)[0]
        by_seg.setdefault(seg, []).append(sp)
    segcache = subs_dir.parent / "_segcache.json"
    if segcache.exists():
        try:
            keep = set(json.loads(segcache.read_text(encoding="utf-8")).keys())
            by_seg = {seg: [s for s in lst if f"{s.stem}.mp4" in keep] for seg, lst in by_seg.items()}
        except Exception:
            pass
    total_bounds = cut_bounds = 0
    examples = []
    for seg, lst in sorted(by_seg.items()):
        if len(lst) < 2:
            continue
        for a, b in zip(lst, lst[1:]):
            total_bounds += 1
            ga = np.asarray(Image.open(a).convert("L"), dtype=float)
            gb_ = np.asarray(Image.open(b).convert("L"), dtype=float)
            bot_ok = is_gutter(ga[-3:])
            top_ok = is_gutter(gb_[:3])
            if not (bot_ok and top_ok):
                cut_bounds += 1
                if len(examples) < 2:
                    examples.append(f"{a.name}->{b.name} bot_gutter={bot_ok} top_gutter={top_ok}")
    print(f"ch{n:02d}: interior boundaries={total_bounds} cut-through={cut_bounds} ({100*cut_bounds/max(total_bounds,1):.0f}%)")
    for e in examples:
        print(f"      {e}")
