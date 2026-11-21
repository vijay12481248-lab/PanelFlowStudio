"""Sound-effect pass for a finished narration / dialogue reel: plan, mix, report, re-burn.

  .venv\\Scripts\\python.exe tools/reels/sound_pass.py <slug | module:VAR> [--plan-only] [--no-burn]

Reads what `make_reel.py assemble` left in output/<REEL_OUT_DIR>/<slug>/ (timing.json, audio/sN.wav, stem_voice.wav, stem_music.wav,
video_nocap.mp4), plans the effects per shot (tools/reels/sfx_plan.py: source in the shot, moment from the spoken word / the shot's own
movement), writes mix_sfx.wav + cue_report.md/json, and re-burns the final mp4 with that mix (make_reel.do_captions prefers mix_sfx.wav).
`module:VAR` loads a spec that is not in specs.REELS (e.g. spec_fever:FEVER). Planning needs no GPU; Whisper word times run on the CPU or GPU as configured.
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import make_reel as mr  # noqa: E402
import sfx_plan as sp  # noqa: E402


def load(target: str) -> dict:
    if ":" in target:
        mod, var = target.split(":")
        return getattr(importlib.import_module(mod), var)
    return mr.load_reel(target)


def run(reel: dict, plan_only: bool = False, burn: bool = True) -> dict:
    d = mr.rdir(reel)
    shots, total = sp.shots_from_reel(reel, d, video=d / "video_nocap.mp4")
    plan = sp.plan_shots(shots, total)
    voice, sr = sf.read(str(d / "stem_voice.wav"), dtype="float32")
    music, _ = sf.read(str(d / "stem_music.wav"), dtype="float32")
    n = voice.size
    music = np.pad(music, (0, max(0, n - music.size)))[:n]
    bus = sp.render(plan, voice, sr)
    numbers = sp.mix_numbers(voice, bus, sr)
    report = sp.write_report(plan, shots, d, reel["slug"], numbers)
    out = {"slug": reel["slug"], "cues": len(plan.cues), "refused": len(plan.rejected), "report": str(report), "mix": numbers}
    if plan_only:
        return out
    mix = voice + music + bus
    peak = float(np.max(np.abs(mix)))
    if peak > 0.99:                                         # only stop true clipping; loudness comes from the burn-in's loudnorm
        mix *= 0.99 / peak
    sf.write(str(d / "mix_sfx.wav"), mix, sr, subtype="PCM_16")
    sf.write(str(d / "stem_effects.wav"), bus, sr, subtype="PCM_16")
    if burn:
        out["burn"] = mr.do_captions(reel, force=True)
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    print(json.dumps(run(load(args[0]), "--plan-only" in sys.argv, "--no-burn" not in sys.argv), indent=1))
