"""CLI runner for the Autonomous Viral Crew (Frontier-First + Local GPU Fallback).

Usage:
  .venv\\Scripts\\python.exe tools/studio_team/viral_produce.py "Trending AI coding tools in 2026"
  .venv\\Scripts\\python.exe tools/studio_team/viral_produce.py --plan-only "Why nobody sleeps at 3 AM"
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.studio_team.bus import MessageBus
from engine.studio_team.viral import ViralProductionRequest, get_viral_dialogue, launch_viral_production
from engine.studio_team.viral.stages import concept as run_concept_stage
from engine.studio_team.viral.stages import trend_research as run_trend_stage
from engine.studio_team.workorders import STAGE_HANDLERS, WorkOrderStore, run_work_order


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Viral Content Crew (Frontier-First + Local GPU Fallback)")
    parser.add_argument("prompt", help="Abstract topic or sentence for the viral video")
    parser.add_argument("--channel", default="auto", help="YouTube channel ID or 'auto'")
    parser.add_argument("--mode", choices=("reel", "full", "both"), default="reel", help="reel (9:16), full (16:9), or both")
    parser.add_argument("--style", default="auto", help="Visual style: auto, stickman, cinematic, anime, comic")
    parser.add_argument("--length", type=int, default=25, help="Target duration in seconds")
    parser.add_argument("--local-only", action="store_true", help="Skip Frontier models and run directly on local GPU Ollama")
    parser.add_argument("--frontier-media", action="store_true", help="Attempt Browser Bridge for images/video before local GPU")
    parser.add_argument("--avoid-local-gpu", action="store_true", help="Use Frontier Browser Bridge + CPU Kokoro/FFmpeg; avoid heavy local GPU rendering")
    parser.add_argument("--plan-only", action="store_true", help="Run trend_research + concept/critique dialogue only (no media rendering)")
    args = parser.parse_args()

    req = ViralProductionRequest(
        prompt=args.prompt,
        channel_id=args.channel,
        format_mode=args.mode,
        length_s=args.length,
        visual_style=args.style,
        prefer_frontier=not args.local_only,
        use_frontier_media=args.frontier_media or args.avoid_local_gpu,
        avoid_local_gpu=args.avoid_local_gpu,
    )
    launched = launch_viral_production(req)
    wo_id = launched["id"]
    print(f"Work Order {wo_id} created (mode={args.mode}, slug={launched['spec_slug']}, prefer_frontier={launched['prefer_frontier']}, avoid_local_gpu={launched['avoid_local_gpu']})")

    store = WorkOrderStore()
    bus = MessageBus()
    if args.plan_only:
        from engine.studio_team.workorders import StageContext

        wo = store.get(wo_id)
        t_ctx = StageContext(wo_id, wo["channel_id"], "trend_research", "producer", wo["params"], {}, brief_id=wo_id)
        trend_out = run_trend_stage(t_ctx)
        store.mark_stage(wo_id, "trend_research", "done", result=trend_out, add_attempt=True)
        if args.mode in ("reel", "both"):
            c_ctx = StageContext(wo_id, wo["channel_id"], "concept", "director", wo["params"], {"trend_research": trend_out}, brief_id=wo_id)
            concept_out = run_concept_stage(c_ctx)
            store.mark_stage(wo_id, "concept", "done", result=concept_out, add_attempt=True)
    else:
        asyncio.run(run_work_order(wo_id, handlers=STAGE_HANDLERS, bus=bus, store=store))

    dialogue = get_viral_dialogue(wo_id, store=store, bus=bus)
    print(json.dumps(dialogue, indent=2, default=str))


if __name__ == "__main__":
    main()
