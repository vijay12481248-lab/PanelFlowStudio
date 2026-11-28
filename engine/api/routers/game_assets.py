"""Game-asset helpers: animate one picture with Wan 2.1 or Wan Animate 2 (licence-clean for commercial games)."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/game-assets", tags=["game-assets"])


class AnimateImageRequest(BaseModel):
    picture: str
    out_clip: str
    prompt: str
    seed: int
    seconds: float = Field(default=3.6)
    width: int = 832
    height: int = 480
    workflow: str = "wan21_14b_i2v_fast"
    driver: str | None = None        # wan_animate_2: absolute path of the clip whose motion is copied
    pose_prompt: str | None = None   # wan_animate_2: the motion in the driving clip, named plainly


@router.post("/animate-image")
async def animate_image_endpoint(req: AnimateImageRequest) -> dict:
    """Animate `picture` (absolute path, first frame) into `out_clip` (absolute .mp4 path) with wan21_14b_i2v."""
    from engine.original import animate as animate_mod

    if not 1.0 <= req.seconds <= 8.0:
        raise HTTPException(status_code=422, detail="seconds must be between 1 and 8")
    picture = Path(req.picture)
    if not picture.is_file():
        raise HTTPException(status_code=422, detail=f"picture not found: {picture}")
    if req.workflow not in animate_mod.GAME_VIDEO_IDS:
        raise HTTPException(status_code=422, detail=f"workflow must be one of {', '.join(animate_mod.GAME_VIDEO_IDS)} (licence-clean for games)")
    if Path(req.out_clip).suffix.lower() != ".mp4":
        raise HTTPException(status_code=422, detail="out_clip must end in .mp4")
    driver = None
    if req.workflow == animate_mod.WAN_ANIMATE2_ID:
        if not req.driver or not Path(req.driver).is_file():
            raise HTTPException(status_code=422, detail="wan_animate_2 needs `driver`: the absolute path of an existing driving clip")
        driver = Path(req.driver)
    try:
        return await asyncio.to_thread(animate_mod.animate_image, picture, Path(req.out_clip), req.prompt, seed=req.seed,
                                       seconds=req.seconds, width=req.width, height=req.height, workflow_id=req.workflow,
                                       driver=driver, pose_prompt=req.pose_prompt)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
