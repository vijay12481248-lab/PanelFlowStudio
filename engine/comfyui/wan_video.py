"""Wan 2.2 14B video: the one place PanelFlow builds a video graph.

16 fps, 4k+1 frames, at most 81 (about 5 s) in one clip on a 16 GB card; anything longer is split into more shots by the caller.
Every clip carries a silent audio track, so it can be stitched and muxed next to imported clips that have sound.
"""
from __future__ import annotations

import random
import re
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from engine.comfyui.art import ArtEngine, ComfyImageGenerationError, _patch_workflow
from engine.comfyui.client import ComfyUIClient
from engine.comfyui.registry import ComfyWorkflowRegistry

FPS = 16
MAX_FRAMES = 81
MAX_SECONDS = MAX_FRAMES / FPS
I2V_ID = "wan22_14b_i2v_fast"
FLF_ID = "wan22_14b_flf2v_fast"  # first + last picture, or the last picture only
LANDSCAPE, PORTRAIT = (832, 480), (480, 832)
STATIC_CAMERA = "The camera is static, fixed on a tripod, with no zoom, no pan and no tilt"


def wan_frames(seconds: float | None = None) -> int:
    """Frame count for a clip of `seconds` (None = the longest). Refuses what one clip cannot hold instead of cutting it short."""
    if seconds is None:
        return MAX_FRAMES
    frames = round(seconds * FPS)
    if frames > MAX_FRAMES + 3:  # 5.17 s (the old chunk length) still rounds to one full clip
        raise ValueError(f"Wan 2.2 renders at most {MAX_SECONDS:.2f} s in one clip, asked for {seconds:.2f} s: split the shot")
    return max(5, 4 * round((min(frames, MAX_FRAMES) - 1) / 4) + 1)


def _snap(value: int) -> int:
    return max(256, min(2048, round(value / 16) * 16))


_HEADING = re.compile(r"^(subject_definitions|summary|retention_analysis|detailed_description|integrated_multimodal_description|"
                      r"overall_soundscape|non_diegetic_music):[ \t]*", re.M)


def plain_prompt(text: str) -> str:
    """The picture-and-motion part of a prompt. Shots saved in the old six-heading layout keep only their description."""
    parts = _HEADING.split(text)
    if len(parts) > 1:
        sections = {name: body.strip() for name, body in zip(parts[1::2], parts[2::2])}
        text = (sections.get("detailed_description") or sections.get("integrated_multimodal_description") or sections.get("summary")
                or parts[0])
    return re.sub(r"<[^>]*>", "", text).strip()


def video_size(width: int, height: int) -> tuple[int, int]:
    """A 16 GB card renders Wan 2.2 14B at 480p: larger frames are scaled down with their shape kept."""
    scale = min(1.0, (LANDSCAPE[0] * LANDSCAPE[1] / (width * height)) ** 0.5)
    return _snap(width * scale), _snap(height * scale)


def video_graph(prompt: str, *, width: int, height: int, seconds: float | None, seed: int | None = None, first: str | None = None,
                last: str | None = None, prefix: str = "video/panelflow", negative_prompt: str | None = None,
                client: ComfyUIClient | None = None) -> tuple[str, dict[str, Any], str]:
    """(workflow id, ready-to-submit graph, workflow sha256). `first` / `last` are names in ComfyUI's input folder."""
    if not (first or last):
        raise ValueError("Wan 2.2 image-to-video needs a first or a last picture")
    workflow_id = FLF_ID if last else I2V_ID
    registry = ComfyWorkflowRegistry(client)
    workflow, sha = registry.load(workflow_id)
    slots = dict(registry.metadata(workflow_id)["patch_slots"])
    if not first:
        slots.pop("reference_image")
    last_slot = slots.pop("last_image", None)
    if seed is None:
        seed = random.randint(1, 2**31 - 1)
    width, height = video_size(width, height)
    graph = _patch_workflow(workflow, slots, plain_prompt(prompt), negative_prompt, width, height, seed, prefix,
                            reference_image=first, duration=wan_frames(seconds) / FPS)
    if last:
        graph[last_slot["node_id"]]["inputs"][last_slot["input"]] = last
    if not first:  # last picture only: unwire the start picture
        load = graph["8"]["inputs"].pop("start_image")[0]
        del graph[load]
    return workflow_id, graph, sha


def _size_for(picture: Path) -> tuple[int, int]:
    with Image.open(picture) as image:
        return PORTRAIT if image.height > image.width else LANDSCAPE


def make_clip(prompt: str, *, seconds: float | None, seed: int | None = None, first: Path | None = None, last: Path | None = None,
              size: tuple[int, int] | None = None, client: ComfyUIClient | None = None, timeout: float = 1800.0,
              prefix: str = "video/panelflow", negative_prompt: str | None = None,
              is_cancelled: Callable[[], bool] = lambda: False) -> bytes:
    """Render one clip from project pictures and return the mp4 bytes."""
    if not (first or last):
        raise ValueError("Wan 2.2 image-to-video needs a first or a last picture")
    wan_frames(seconds)  # refuse a bad length before anything is uploaded
    from engine.comfyui.service import _history_videos

    client = client or ComfyUIClient()
    registry = ComfyWorkflowRegistry(client)
    pre = registry.preflight(FLF_ID if last else I2V_ID)
    if not pre["ready"]:
        raise ComfyImageGenerationError(f"ComfyUI video workflow is not ready: nodes {pre['missing_nodes']}, models {pre['missing_models']}")
    width, height = size or _size_for(first or last)
    _, graph, _ = video_graph(prompt, width=width, height=height, seconds=seconds, seed=seed, client=client, prefix=prefix,
                              first=client.upload_image(first) if first else None, last=client.upload_image(last) if last else None,
                              negative_prompt=negative_prompt)
    raw, _prompt_id, _ = ArtEngine(client, registry).run(graph, timeout=timeout, is_cancelled=is_cancelled, collect=_history_videos)
    return raw
