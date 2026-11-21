"""Real run of a `short_stickman` work order through the real stage handlers, ladder hooks and Plan E gates.

Uses a COPY of a finished reel (voice, music, pictures and clips already exist, so no GPU model runs): concept, narration, pictures,
music and animation find their files and skip; assembly, captions, review (real ffmpeg, real gates, real inspector if Ollama is up)
and packaging are real. Isolated app-data and database; nothing is uploaded. Pass --asr to also run the offline Whisper check.

Usage: .venv\\Scripts\\python.exe tools/studio_team/shorts_smoke.py [slug] [--keep-final]
  --keep-final  reuse the finished video of the source reel instead of re-assembling (skips ffmpeg assembly)
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
slug = next((a for a in sys.argv[1:] if not a.startswith("--")), "r01_one_percent")
tmp = Path(tempfile.mkdtemp(prefix="shorts_smoke_"))
os.environ["PANELFLOW_APP_DATA"] = str(tmp)
os.environ["PANELFLOW_WORKSPACE_ROOT"] = str(tmp / "projects")
os.environ["PANELFLOW_DATABASE_URL"] = f"sqlite:///{(tmp / 'smoke.db').as_posix()}"
out = tmp / "reels"
os.environ["PANELFLOW_SHORTS_OUT"] = str(out)
sys.path.insert(0, str(REPO))

src = REPO / "output" / "reels" / slug
if "--fresh" not in sys.argv:  # --fresh: nothing is copied, every stage really generates (GPU: ComfyUI, Qwen3-TTS, ACE-Step; ~25 min)
    for sub in ("clips", "audio", "panels"):
        shutil.copytree(src / sub, out / slug / sub)
    if "--keep-final" in sys.argv:
        shutil.copy2(src / f"{slug}.mp4", out / slug / f"{slug}.mp4")

from engine.studio_team import shorts  # noqa: E402
from engine.studio_team.approvals import ApprovalStore  # noqa: E402
from engine.studio_team.bus import MessageBus  # noqa: E402
from engine.studio_team.shorts.hooks import default_ladder  # noqa: E402
from engine.studio_team.workorders import STAGE_HANDLERS, WorkOrderStore, run_work_order  # noqa: E402


async def main() -> int:
    shorts.register_shorts_handlers()
    plan = shorts.parameterise_real(channel_id="smoke", length_s=30, style="stickman", budget_usd=0, spec_slug=slug)
    store, bus, approvals = WorkOrderStore(), MessageBus(), ApprovalStore()
    wo = store.create(plan)
    t0 = time.monotonic()
    res = await run_work_order(wo, handlers=STAGE_HANDLERS, ladder=default_ladder(bus, approvals, store), bus=bus, store=store)
    print(f"work order {wo}: {res['status']} in {time.monotonic() - t0:.0f}s, {res['stages_done']}/{res['stages_total']} stages")
    for s in store.stages(wo):
        print(f"  {s['key']:10s} {s['status']:8s} attempts={s['attempts']}  {json.dumps(s['result'])[:230] if s['result'] else s.get('error')}")
    for c in approvals.list():
        print(f"  card #{c['id']} {c['kind']} [{c['state']}] {c['title']}")
    print(f"files in {out / slug}")
    return 0 if res["status"] == "done" else 1


code = asyncio.run(main())
print(f"scratch folder kept: {tmp}")
sys.exit(code)
