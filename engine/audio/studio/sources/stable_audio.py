"""Sounds from a description with Stable Audio 3 Medium, run by the local ComfyUI (the official recipe: 8 steps, cfg 1, lcm / simple).

Licence: Stability AI Community License - free below 1 million US dollars yearly revenue; for commercial use the owner registers with Stability AI.
"""
from __future__ import annotations

import secrets
import time
from pathlib import Path, PureWindowsPath
from typing import Any

from engine.audio.studio.plan import Provenance
from engine.audio.studio.sources.music import _ONE_AT_A_TIME, ResourceSlot

CKPT, TEXT = "stable_audio_3_medium.safetensors", "t5gemma_b_b_ul2.safetensors"
SECONDS, TAKES = (1.0, 180.0), (1, 4)
LICENCE = "Stability AI Community License"


def _choice(info: dict[str, Any], node: str, field: str, name: str) -> str:
    """The model file as ComfyUI lists it (it may sit in a subfolder)."""
    names = ((((info.get(node) or {}).get("input") or {}).get("required") or {}).get(field) or [[]])[0]
    hit = next((n for n in names if PureWindowsPath(str(n)).name == name), None) if isinstance(names, list) else None
    if not hit:
        raise RuntimeError(f"Stable Audio 3 is not in ComfyUI's model folders ({name} is missing)")
    return hit


def workflow(text: str, seconds: float, takes: int, seed: int, ckpt: str, clip: str) -> dict[str, Any]:
    def node(kind: str, **inputs: Any) -> dict[str, Any]:
        return {"class_type": kind, "inputs": inputs}
    return {"1": node("CheckpointLoaderSimple", ckpt_name=ckpt), "2": node("CLIPLoader", clip_name=clip, type="stable_audio", device="default"),
            "3": node("CLIPTextEncode", text=text, clip=["2", 0]), "4": node("CLIPTextEncode", text="", clip=["2", 0]),
            "5": node("EmptyLatentAudio", seconds=seconds, batch_size=takes),
            "6": node("KSampler", model=["1", 0], positive=["3", 0], negative=["4", 0], latent_image=["5", 0], seed=seed, steps=8, cfg=1.0,
                      sampler_name="lcm", scheduler="simple", denoise=1.0),
            "7": node("VAEDecodeAudio", samples=["6", 0], vae=["1", 2]), "8": node("SaveAudio", audio=["7", 0], filename_prefix="panelflow/sound")}


def generate(text: str, seconds: float, takes: int, out_dir: Path, seed: int | None = None, client: Any = None, slot: Any = None,
             timeout_s: float = 600.0, poll_s: float = 0.5) -> tuple[list[Path], Provenance]:
    """Files with the takes and where they came from. Every failure is a RuntimeError that says what to do."""
    from engine.comfyui.client import ComfyUIClient, ComfyUIError
    client = client or ComfyUIClient()
    seed = secrets.randbelow(2 ** 32) if seed is None else int(seed)
    if not _ONE_AT_A_TIME.acquire(blocking=False):
        raise RuntimeError("another sound is being made; try again when it is done")
    slot, job, got = slot or ResourceSlot(), f"job_stable_audio_{secrets.token_hex(3)}", False
    try:
        try:
            info = client.node_catalog()
        except ComfyUIError as e:
            raise RuntimeError(f"ComfyUI is not running, and Stable Audio 3 needs it: start ComfyUI and try again ({e})") from e
        wf = workflow(text, seconds, takes, seed, _choice(info, "CheckpointLoaderSimple", "ckpt_name", CKPT), _choice(info, "CLIPLoader", "clip_name", TEXT))
        got = slot.acquire(job)
        if not got:
            raise RuntimeError("the graphics card is busy with another job; try again when it is done")
        try:
            pid = client.submit_prompt(wf)
            end = time.monotonic() + timeout_s
            while not (rec := client.history(pid).get(pid)):
                if time.monotonic() > end:
                    raise RuntimeError(f"Stable Audio 3 gave nothing after {timeout_s:.0f} s; look at ComfyUI")
                time.sleep(poll_s)
            status = rec.get("status") or {}
            if status.get("status_str") != "success":
                why = next((m[1].get("exception_message") for m in reversed(status.get("messages") or []) if m[0] == "execution_error"), None)
                raise RuntimeError(f"Stable Audio 3 failed in ComfyUI: {str(why or 'no reason given').strip()[:300]}")
            files = []
            for i, a in enumerate(((rec.get("outputs") or {}).get("8") or {}).get("audio") or []):
                p = Path(out_dir) / f"take_{i}{Path(a['filename']).suffix}"
                p.write_bytes(client.download_output(a["filename"], a.get("subfolder") or "", "output"))
                files.append(p)
        except ComfyUIError as e:
            raise RuntimeError(f"ComfyUI refused the job: {e}") from e
        if not files:
            raise RuntimeError("Stable Audio 3 finished without a sound; look at ComfyUI")
        return files, Provenance(source="stable-audio-3", licence=LICENCE, model=CKPT, seed=seed)
    finally:
        if got:
            slot.release(job)
        _ONE_AT_A_TIME.release()
