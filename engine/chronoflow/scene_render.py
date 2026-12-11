"""Render one storyboard card in the mode it was planned for (see start_modes.py).

Every card is one Wan 2.2 clip: from its first picture, between two pictures, or (text cards) from a Z-Image keyframe made from the description.
Nothing here changes a card's mode: a missing prompt, slot or file is a 400 that names it.
"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from engine.chronoflow import start_modes
from engine.comfyui import wan_video
from engine.chronoflow.timeline_assemble import assemble_storyboard_sequence, resolve_scene_clip

def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=400, detail=detail)


def _frame(input_dir: Path, name: str, what: str) -> Path:
    if not name or name in (".", "..") or Path(name).name != name:
        raise _bad(f"{what}: '{name}' is not a picture name")
    path = input_dir / name
    if not path.exists():
        raise _bad(f"{what}: picture '{name}' is not in the ComfyUI input folder")
    return path


async def render_scene(pipeline, scene: dict[str, Any], index: int, *, width: int, height: int,
                       out_dir: Path, input_dir: Path, tail_name: str) -> tuple[Path, str | None]:
    """Returns (mp4 in out_dir, tail-frame filename written to input_dir or None)."""
    label = f"Shot {index + 1}"
    try:
        start_modes.slots_for(scene.get("start_mode"))
    except ValueError as e:
        raise _bad(f"{label}: {e}")
    mode = start_modes.effective_mode(scene, index)
    missing = start_modes.missing_inputs(scene, index)
    if missing:
        raise _bad(f"{label} cannot render in '{scene['start_mode']}' mode, it still needs: {', '.join(missing)}")
    prompt = scene["prompt"].strip()
    seconds = float(scene.get("duration") or start_modes.SEG_SECONDS)
    try:
        wan_video.wan_frames(seconds)
    except ValueError as e:
        raise _bad(f"{label}: {e}")
    dest = out_dir / f"shot_{index + 1}_{uuid.uuid4().hex[:6]}.mp4"

    first = last = None
    if mode == "first":
        first = scene.get("first_frame") or ""
        if first:
            _frame(input_dir, first, f"{label} first frame")
        else:  # chained card: continue from the previous approved clip
            first = scene.get("prev_tail") or ""
            if not first:
                raise _bad(f"{label} continues from the previous shot, but the previous shot has no tail frame yet (render and approve it first)")
            _frame(input_dir, first, f"{label} previous tail frame")
    elif mode in ("first_last", "last"):
        if mode == "first_last":
            first = _frame(input_dir, scene["first_frame"], f"{label} first frame").name
        last = _frame(input_dir, scene["last_frame"], f"{label} last frame").name
    graph = await pipeline.build_video_graph(prompt, width, height, seconds, first_frame_filename=first, last_frame_filename=last)
    shutil.copy2(await pipeline.execute_prompt(graph), dest)

    ok = await asyncio.to_thread(pipeline.extract_tail_frame, dest, input_dir / tail_name)
    return dest, (tail_name if ok else None)
