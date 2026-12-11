"""Animate key beats with registered Image-to-Video workflows.

Supported workflows:
- `wan21_14b_i2v`: Wan2.1 14B Image-to-Video (primary workflow, 832x480 native 16:9, natural Kinematic Delta prose).
- `wan22_5b_i2v`: Wan2.2 TI2V-5B Image-to-Video (one 10 GB Apache-2.0 model, 720p/24 fps native, same prose prompt).
- `fastvideo_h3_i2v`: Fast MiniMax H3 Image-to-Video (multimodal XML prompt format).

A beat's picture is the first frame; the clip lands in `<workspace>/clips/<beat>.mp4`, where `video.py` already looks (it drops the clip's own
audio, ping-pongs it to the narration length and shows it whole). The motion prompt is composed from the beat's ShotSpec and narration, the same
way image prompts are: nothing is typed per story.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Callable

from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
from engine.comfyui.art import ArtEngine, ComfyImageGenerationError, _patch_workflow
from engine.original.models import OriginalStory, Panel
from engine.original.prompt import UNIVERSAL_VIDEO_NEGATIVE_PROMPT
from engine.original.shotspec import ShotSpec

WAN21_I2V_ID = "wan21_14b_i2v"
WAN21_I2V_FAST_ID = "wan21_14b_i2v_fast"  # + lightx2v 4-step LoRA
WAN22_I2V_ID = "wan22_5b_i2v"  # Wan2.2 TI2V-5B, one model for text and image to video
WAN22_14B_I2V_ID = "wan22_14b_i2v"  # Wan2.2 MoE A14B High/Low Noise FP8
WAN22_14B_I2V_FAST_ID = "wan22_14b_i2v_fast"  # Wan2.2 MoE A14B + LightX2V 4-step LoRAs
FAST_H3_ID = "fastvideo_h3_i2v"
WAN_ANIMATE2_ID = "wan_animate_2"
# Apache-2.0 graphs allowed for commercial game assets (Wan2.2-Animate-14B upstream is Apache-2.0 as well)
GAME_VIDEO_IDS = (WAN21_I2V_ID, WAN21_I2V_FAST_ID, WAN22_I2V_ID, WAN22_14B_I2V_ID, WAN22_14B_I2V_FAST_ID, WAN_ANIMATE2_ID)
DEFAULT_WORKFLOW_ID = WAN21_I2V_ID
STATIC_CAMERA = "nothing; it is a Static Shot, fixed on a tripod, with no zoom, no pan and no tilt"  # the default: a push-in is opt-in per panel (Panel.camera)
DEFAULT_SECONDS = 3.6  # default duration in seconds; video.py ping-pongs clips to the narration
ANIMATE2_FRAMES = 81  # Wan Animate 2's native segment: 81 frames at 24 fps = 3.375 s
ANIMATE2_FPS = 24.0
ANIMATE2_SECONDS = ANIMATE2_FRAMES / ANIMATE2_FPS
BEATS_PER_CLIP = 4.5  # default: about one animated beat in 4-5
DEFAULT_WIDTH = 832
DEFAULT_HEIGHT = 480
DRIVER_SUFFIXES = (".mp4", ".mov", ".webm", ".mkv")


def animate2_looks_prompt(story: OriginalStory, panel: Panel) -> str:
    """Wan Animate 2's main prompt: who the character is and what the world looks like. Looks only, no motion words:
    the motion comes from the driving clip and is described in the separate pose prompt."""
    chars = {c.id: c for c in story.bible.characters}
    parts: list[str] = []
    if panel.director:
        spec = ShotSpec(**panel.director)
        who = []
        for cp in spec.characters:
            c = chars.get(cp.id)
            look = ", ".join(t.strip() for t in c.look.split(",")[:4]) if c and c.look else ""
            who.append(f"{c.name} ({look})" if (c and look) else (c.name if c else cp.id))
        if who:
            parts.append("Character Description: " + "; ".join(who))
        if spec.setting:
            parts.append(f"Background description: {spec.setting}")
        atmo = []
        if spec.lighting:
            atmo.append(f"{spec.lighting} lighting")
        if spec.mood:
            atmo.append(f"{spec.mood} atmosphere")
        if atmo:
            parts.append(", ".join(atmo))
    else:
        parts.append("Character Description: " + (panel.action or "the character"))
    if not any(p.startswith("Background description") for p in parts):
        parts.append(f"Background description: {panel.caption or 'the story setting'}")
    return "\n".join(p.rstrip(".") for p in parts if p)


def animate2_pose_prompt(story: OriginalStory, panel: Panel) -> str:
    """Wan Animate 2's pose prompt: the motion happening in the driving clip, phrased generically (the model reads
    the driving frames themselves; this only names the action so the pose branch and the text agree)."""
    if panel.director:
        spec = ShotSpec(**panel.director)
        acts = []
        for cp in spec.characters:
            acts += [a for a in (cp.pose, cp.action) if a]
        if acts:
            return "a person " + ", ".join(acts).rstrip(".")
    if panel.motion:
        return panel.motion.strip().rstrip(".")
    if panel.action:
        return panel.action.strip().rstrip(".")
    return "a person moving naturally"


def wan_motion_prompt(story: OriginalStory, panel: Panel) -> str:
    """Compose natural Kinematic Delta motion prose for Wan2.1 without MiniMax H3 XML tags."""
    chars = {c.id: c for c in story.bible.characters}
    parts: list[str] = []

    # Camera kinematics
    if panel.camera and panel.camera.strip():
        cam = panel.camera.strip()
        cam_desc = cam if cam.lower().startswith(("the camera", "camera")) else f"The camera does {cam}"
    else:
        cam_desc = "The camera is static, fixed on a tripod with no zoom, no pan, and no tilt"
    parts.append(cam_desc.rstrip("."))

    # Subject action and scene dynamics
    if panel.director:
        spec = ShotSpec(**panel.director)
        who = []
        for cp in spec.characters:
            c = chars.get(cp.id)
            look = ", ".join(t.strip() for t in c.look.split(",")[:3]) if c and c.look else ""
            char_ident = f"{c.name} ({look})" if (c and look) else (c.name if c else cp.id)
            actions = [a for a in (cp.pose, f"expression {cp.expression}" if cp.expression else "", cp.action) if a]
            act_str = f" {', '.join(actions)}" if actions else ""
            who.append(f"{char_ident}{act_str}")
        who_str = "; ".join(who)
        if who_str:
            parts.append(who_str)
        if spec.setting:
            parts.append(f"in {spec.setting}")
        if spec.lighting or spec.mood:
            atmo = []
            if spec.lighting:
                atmo.append(f"{spec.lighting} lighting")
            if spec.mood:
                atmo.append(f"{spec.mood} atmosphere")
            parts.append(", ".join(atmo))
    else:
        if panel.action:
            parts.append(panel.action.strip())

    # Moment action / narration
    if panel.motion:
        parts.append(panel.motion.strip())
    elif panel.caption:
        parts.append(f"Action of the moment: {panel.caption.strip()}")

    # Secondary dynamics & temporal anti-morphing
    parts.append("Natural cloth and hair physics, smooth continuous cinematic motion, identity and environment stay consistent as drawn")

    return ". ".join(p.rstrip(".") for p in parts if p) + "."


def motion_prompt(story: OriginalStory, panel: Panel, workflow_id: str = FAST_H3_ID) -> str:
    """The motion prompt text for one beat.

    When workflow_id is a Wan Image-to-Video graph, composes natural Kinematic Delta prose without MiniMax XML tags.
    When workflow_id is FAST_H3_ID, composes MiniMax H3 multimodal format with XML tags.
    """
    if workflow_id in (WAN21_I2V_ID, WAN21_I2V_FAST_ID, WAN22_I2V_ID, WAN22_14B_I2V_ID, WAN22_14B_I2V_FAST_ID):
        return wan_motion_prompt(story, panel)
    chars = {c.id: c for c in story.bible.characters}
    if panel.director:
        spec = ShotSpec(**panel.director)
        who = []
        for cp in spec.characters:
            c = chars.get(cp.id)
            look = ", ".join(t.strip() for t in c.look.split(",")[:3]) if c else ""
            who.append(f"{c.name if c else cp.id} ({look}) {cp.pose}, expression {cp.expression}" + (f", {cp.action}" if cp.action else ""))
        scene = f"{spec.setting}. {'; '.join(who)}. The moment in the story: {panel.caption} Lighting: {spec.lighting}. Mood: {spec.mood}."
    else:
        scene = f"{panel.action}. The moment in the story: {panel.caption}"
    camera = panel.camera or STATIC_CAMERA
    return ("For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
            f"integrated_multimodal_description: [Shot 1] {scene} The camera does {camera}. Only the action of this moment moves; everything else stays exactly as drawn.\n\n"
            "overall_soundscape: quiet, realistic ambience that matches the room, no speech.\n\nnon_diegetic_music: none.")


def _action_score(panel: Panel) -> int:
    """How much happens in a beat: the length of what its characters do, plus what must be visible. More action = a better candidate to move."""
    if not panel.director:
        return len(panel.action)
    spec = ShotSpec(**panel.director)
    return sum(len(cp.action) for cp in spec.characters) + 10 * len(spec.key_visuals)


def pick_beats(story: OriginalStory, max_clips: int | None = None) -> list[str]:
    """Generic choice of beats to animate: the most active beat of each scene, then the next most active overall, up to `max_clips`
    (default about one beat in 4-5). Returned in story order."""
    n = len(story.panels)
    limit = max(1, max_clips if max_clips is not None else round(n / BEATS_PER_CLIP))
    chosen: list[str] = []
    for sc in dict.fromkeys(p.scene_id for p in story.panels):
        best = max((p for p in story.panels if p.scene_id == sc), key=_action_score)
        chosen.append(best.id)
    rest = sorted((p for p in story.panels if p.id not in chosen), key=_action_score, reverse=True)
    if len(chosen) > limit:
        chosen = sorted(chosen, key=lambda i: _action_score(next(p for p in story.panels if p.id == i)), reverse=True)[:limit]
    chosen += [p.id for p in rest[: max(0, limit - len(chosen))]]
    order = {p.id: k for k, p in enumerate(story.panels)}
    return sorted(chosen, key=order.get)


def release_ollama() -> None:
    """Unload the local LLM so GPU video/audio has VRAM (Ollama reloads it on next request). Best effort."""
    try:
        import httpx

        from engine.llm.registry import llm_registry

        provider = llm_registry.get_ollama_provider()
        for model in {provider.vision_model, provider.text_model, provider.reasoning_model, provider.narration_model}:
            httpx.post(f"{provider.endpoint_url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=20.0)
    except Exception:
        pass
    try:
        from engine.system.resources import resource_manager

        resource_manager.prepare_vram_for_sync("comfyui", wait_s=1.0)
    except Exception:
        pass


def _driver_for(beat_id: str, driver: "Path | str | dict[str, Path | str] | None") -> Path | None:
    """The driving clip for one beat: a single clip for every beat, or a per-beat mapping."""
    if driver is None:
        return None
    if isinstance(driver, dict):
        chosen = driver.get(beat_id) or driver.get("*")
        return Path(chosen) if chosen else None
    return Path(driver)


def animate_beats(story: OriginalStory, ws: Path, beat_ids: list[str] | None = None, max_clips: int | None = None, *,
                  workflow_id: str = WAN21_I2V_ID, seconds: float = DEFAULT_SECONDS, width: int = DEFAULT_WIDTH,
                  height: int = DEFAULT_HEIGHT, negative_prompt: str | None = None, client: ComfyUIClient | None = None,
                  timeout: float = 1800.0, progress: Callable[[float, str], None] = lambda p, m: None,
                  is_cancelled: Callable[[], bool] = lambda: False, free_llm_memory: bool = True,
                  driver: Path | str | dict[str, Path | str] | None = None) -> dict:
    """Make `clips/<beat>.mp4` for each chosen beat (explicit ids, else `pick_beats`). A clip newer than its picture is reused; a failed beat
    is reported and the rest continue (a story with a missing clip just shows that picture still).

    With `workflow_id="wan_animate_2"` the beat is a motion transfer: the panel picture is the character and `driver` is the clip whose
    performance is copied (one clip for every beat, or `{beat_id: path}` with "*" as the fallback)."""
    by_id = {p.id: p for p in story.panels}
    ids = beat_ids if beat_ids else pick_beats(story, max_clips)
    unknown = [i for i in ids if i not in by_id]
    if unknown:
        raise ValueError(f"unknown beats: {unknown}")
    missing = [i for i in ids if not (ws / "panels" / f"{i}.png").exists()]
    if missing:
        raise ValueError(f"no picture yet for: {missing} (draw the art first)")
    if workflow_id == WAN_ANIMATE2_ID:
        if driver is None:
            raise ValueError("Wan Animate 2 needs a driving clip: pass driver=<mp4 path> (or {beat_id: path}) whose motion is copied onto each picture")
        absent = [str(p) for p in (_driver_for(i, driver) for i in ids) if p is not None and not p.is_file()]
        if absent:
            raise ValueError(f"driving clip not found: {absent}")
        if any(_driver_for(i, driver) is None for i in ids):
            raise ValueError(f"no driving clip for some beats: {[i for i in ids if _driver_for(i, driver) is None]}")
    client = client or ComfyUIClient()
    workflow, sha, slots, engine = _prepare(client, workflow_id)
    from engine.comfyui.service import _history_videos

    neg_prompt = negative_prompt if negative_prompt is not None else UNIVERSAL_VIDEO_NEGATIVE_PROMPT

    clips = ws / "clips"
    clips.mkdir(exist_ok=True)
    log_path = clips / "animate.json"
    try:
        log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {}
    except (json.JSONDecodeError, OSError):
        log = {}
    if free_llm_memory:
        release_ollama()
    uploaded: dict[str, str] = {}
    done, skipped, failed = [], [], []
    for n, bid in enumerate(ids):
        if is_cancelled():
            raise RuntimeError("cancelled")
        picture, clip = ws / "panels" / f"{bid}.png", clips / f"{bid}.mp4"
        if clip.exists() and clip.stat().st_size > 0 and clip.stat().st_mtime >= picture.stat().st_mtime:
            skipped.append(bid)
            continue
        progress(n / len(ids), f"Animating {bid} ({n + 1}/{len(ids)})")
        seed = int(hashlib.sha256(f"{story.bible.premise.title}|{bid}".encode()).hexdigest()[:12], 16)
        pose_text = None
        driver_name = None
        if workflow_id == WAN_ANIMATE2_ID:
            text = animate2_looks_prompt(story, by_id[bid])
            pose_text = animate2_pose_prompt(story, by_id[bid])
            path = _driver_for(bid, driver)
            key = str(path)
            if key not in uploaded:
                uploaded[key] = client.upload_video(path)
            driver_name = uploaded[key]
        elif workflow_id in (WAN21_I2V_ID, WAN22_I2V_ID):
            text = wan_motion_prompt(story, by_id[bid])
        else:
            text = motion_prompt(story, by_id[bid], workflow_id=workflow_id)
        started = time.monotonic()
        try:
            patched = _patch_workflow(
                workflow,
                slots,
                text,
                neg_prompt,
                width,
                height,
                seed,
                f"video/panelflow_{bid}",
                reference_image=client.upload_image(picture),
                duration=seconds,
                pose_image=driver_name,
                pose_prompt=pose_text,
            )
            raw, prompt_id, _ = engine.run(patched, timeout=timeout, is_cancelled=is_cancelled, collect=_history_videos)
        except Exception as exc:
            if is_cancelled():
                raise RuntimeError("cancelled")
            failed.append({"beat": bid, "error": str(exc)[:200]})
            continue
        clip.write_bytes(raw)
        log[bid] = {
            "clip": f"clips/{bid}.mp4",
            "seed": seed,
            "seconds": ANIMATE2_SECONDS if workflow_id == WAN_ANIMATE2_ID else seconds,
            "prompt": text,
            "pose_prompt": pose_text,
            "driver": str(_driver_for(bid, driver)) if driver_name else None,
            "workflow": workflow_id,
            "workflow_sha256": sha,
            "prompt_id": prompt_id,
            "elapsed_s": round(time.monotonic() - started, 1),
        }
        log_path.write_text(json.dumps(log, indent=1), encoding="utf-8")
        done.append(bid)
    if is_cancelled():
        raise RuntimeError("cancelled")
    progress(1.0, f"Animated {len(done)}, reused {len(skipped)}, failed {len(failed)}")
    return {
        "animated": done,
        "reused": skipped,
        "failed": failed,
        "workflow": workflow_id,
        "workflow_sha256": sha,
        "seconds_each": [log[b]["elapsed_s"] for b in done],
    }


def _prepare(client: ComfyUIClient, workflow_id: str):
    """Preflight and load a video workflow: returns (graph, sha256, patch_slots, ArtEngine)."""
    registry = ComfyWorkflowRegistry(client)
    pre = registry.preflight(workflow_id)
    if not pre["ready"]:
        raise ComfyImageGenerationError(f"ComfyUI workflow preflight failed: missing nodes={pre['missing_nodes']}, missing models={pre['missing_models']}")
    workflow, sha = registry.load(workflow_id)
    slots = registry.metadata(workflow_id)["patch_slots"]
    return workflow, sha, slots, ArtEngine(client, registry)


def animate_image(picture: Path, out_clip: Path, prompt: str, *, workflow_id: str = WAN21_I2V_ID, seconds: float = DEFAULT_SECONDS,
                  width: int = DEFAULT_WIDTH, height: int = DEFAULT_HEIGHT, seed: int, negative_prompt: str | None = None,
                  client: ComfyUIClient | None = None, timeout: float = 1800.0, driver: Path | None = None,
                  pose_prompt: str | None = None) -> dict:
    """Animate one picture into `out_clip` for game assets, outside any story. Only Apache-2.0 graphs are accepted (GAME_VIDEO_IDS):
    Wan 2.1 I2V (the picture is the first frame, `prompt` describes the motion), Wan 2.2 TI2V-5B (same, one 10 GB model) or Wan Animate 2
    (motion transfer: the picture is the character, `driver` is the clip whose motion is copied, `prompt` describes looks only and
    `pose_prompt` names the motion)."""
    if workflow_id not in GAME_VIDEO_IDS:
        raise ValueError(f"animate_image only runs {', '.join(GAME_VIDEO_IDS)} (licence-clean for commercial games), got {workflow_id}")
    picture, out_clip = Path(picture), Path(out_clip)
    if not picture.is_file():
        raise FileNotFoundError(f"picture not found: {picture}")
    if workflow_id == WAN_ANIMATE2_ID:
        if driver is None or not Path(driver).is_file():
            raise ValueError(f"Wan Animate 2 needs a driving clip whose motion is copied onto the picture (driver={driver})")
        if Path(driver).suffix.lower() not in DRIVER_SUFFIXES:
            raise ValueError(f"driving clip must be one of {DRIVER_SUFFIXES}")
        seconds = ANIMATE2_SECONDS
    client = client or ComfyUIClient()
    driver_name = client.upload_video(Path(driver)) if workflow_id == WAN_ANIMATE2_ID else None
    workflow, sha, slots, engine = _prepare(client, workflow_id)
    from engine.comfyui.service import _history_videos

    release_ollama()
    started = time.monotonic()
    patched = _patch_workflow(workflow, slots, prompt, negative_prompt if negative_prompt is not None else UNIVERSAL_VIDEO_NEGATIVE_PROMPT,
                              width, height, seed, f"video/game_{out_clip.stem}", reference_image=client.upload_image(picture), duration=seconds,
                              pose_image=driver_name, pose_prompt=pose_prompt if driver_name else None)
    raw, prompt_id, _ = engine.run(patched, timeout=timeout, collect=_history_videos)
    out_clip.parent.mkdir(parents=True, exist_ok=True)
    out_clip.write_bytes(raw)
    out = {"clip": str(out_clip), "seed": seed, "workflow": workflow_id, "workflow_sha256": sha, "prompt_id": prompt_id,
           "elapsed_s": round(time.monotonic() - started, 1)}
    if driver_name:
        out.update({"driver": str(driver), "pose_prompt": pose_prompt})
    return out
