r"""Audit the OLD sound-effect timing of a cinematic reel: where each hand-written / automatic effect lands against the real shot and the spoken words.

  .venv\Scripts\python.exe tools/reels/sfx_audit.py spec_samosa:SAMOSA r12_last_samosa
  .venv\Scripts\python.exe tools/reels/sfx_audit.py spec_mosquito:MOSQUITO r11_mosquito_war

Re-creates what cine.py did before sfx_plan.py: every `sfx=[(name, seconds into the shot)]` entry, a boom/whoosh/zap on every flash/whip/glitch cut and a thud on every
camera punch. Prints each with the word being spoken at that moment, and what sfx_plan.py makes of the same shot. Needs the reel's timeline.json and audio/sN.words.json.
"""
import importlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sfx_plan as sp  # noqa: E402

LEAD = 0.15
OLD_AUTO = dict(whip=("whoosh", -0.25), zoom=("swoosh", -0.1), flash=("boom", 0.0), glitch=("zap", -0.05))


def main(target: str, slug: str) -> None:
    mod, var = target.split(":")
    reel = getattr(importlib.import_module(mod), var)
    d = HERE.parents[1] / "output" / "reels" / slug
    shots, total = sp.shots_from_cine(reel, d)
    tl = json.loads((d / "timeline.json").read_text(encoding="utf-8"))
    allold = []
    print(f"=== {slug}: old effects against the picture and the words (video {total:.2f}s)")
    for sc, sh, t in zip(reel["scenes"], shots, tl):
        old = [(n, sh.start + a, "hand-written") for n, a in sc.get("sfx", [])]
        if sh.i > 1 and sh.tr in OLD_AUTO and sc.get("autosfx", True):
            n, off = OLD_AUTO[sh.tr]
            old.append((n, sh.start + off, f"auto ({sh.tr} cut)"))
        for mv, fr, _ in sc.get("cam", []):
            if mv in ("punch", "punchout") and sc.get("autosfx", True):
                old.append(("thud", sh.start + fr * t["d"], "auto (camera punch)"))
        if not old:
            continue
        print(f"\nshot {sh.i} [{sh.start:.2f}-{sh.end:.2f}s]  says: {sh.line!r}\n   shows: {(sh.act or sh.img)[:120]}")
        derived = {c.effect for c in sp.plan_shot(sh)[0]}
        for n, at, how in sorted(old, key=lambda x: x[1]):
            if how.startswith("auto (camera punch)"):          # the old rule hit a thud on every punch; it is only right when the picture has an impact
                ok, why = bool(derived & {"thud", "slap", "crash"}), "the picture shows no impact"
            elif how.startswith("auto") and n in ("whoosh", "swoosh"):
                ok, why = True, ""                              # a whip pan / zoom cut is visible motion
            else:
                ok, why = sp.validate(sh, n) if (n in sp.NONDIEGETIC or any(r.effect == n for r in sp.RULES) or n in sp.EXTRA_SOURCE) else (True, "")
            allold.append((at, n, ok))
            flag = "" if ok else f"   <-- NO SOURCE IN THE SHOT: {why[:70]}"
            over = f"{at:.2f}s > video end" if at >= total else ""
            print(f"   {at:6.2f}s {n:9s} {how:20s} playing: {sp.spoken_at(shots, at)}{flag} {over}")
    allold.sort()
    nosrc = sum(1 for *_x, ok in allold if not ok)
    stacked = sum(1 for k in range(1, len(allold)) if allold[k][0] - allold[k - 1][0] < 0.08)
    print(f"\nOLD TOTAL: {len(allold)} effects in {total:.0f}s; {nosrc} have no source in their shot; {stacked} sit within 80 ms of another hit; "
          f"{sum(1 for t, *_ in allold if t >= total)} land after the video ends")
    plan = sp.plan_shots(shots, total, cine=True)
    print(f"\n--- sfx_plan.py on the same shots: {len(plan.cues)} cues, {len(plan.rejected)} refused/merged")
    for c in plan.cues:
        print(f"   {c.t:6.2f}s {c.effect:9s} shot {c.shot:<2} {c.timing:10s} {c.evidence[:34]:34s} playing: {c.spoken}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
