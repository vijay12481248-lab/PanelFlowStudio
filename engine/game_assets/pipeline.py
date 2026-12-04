"""Unified Game Asset Production Pipeline for PanelFlow Studio.

Provides reusable production primitives built directly on PanelFlow's ArtEngine,
Wan 2.1 / Wan Animate 2, Chroma pre-padding, AIGameStudio-derived seamless tile search,
ACE-Step 1.5 music loop generation, and Qwen3-TTS / Kokoro NPC voice batching.
"""
from __future__ import annotations

import io
import json
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

STYLE_PRESETS: dict[str, str] = {
    "fantasy_handpainted": "rich painterly 2D fantasy illustration, clean dark ink silhouette contour, warm rim highlights, crisp hand-crafted detail",
    "cel_anime": "crisp cel-shaded 2D action RPG anime sprite art, clean linework, vibrant high-contrast shading, readable silhouette",
    "pixel_art": "crisp high-craft 16-bit 2D pixel art sprite, clean palette, clear pixel silhouette",
    "gothic_ink": "dark fantasy hand-inked 2D illustration, dramatic rim lighting, gothic silhouette clarity",
    "watercolor": "ethereal fantasy storybook watercolor and ink illustration, soft atmospheric washes, distinct foreground edges",
}

ANIMATION_ACTION_PRESETS: dict[str, str] = {
    "idle": "the character breathes gently in place with subtle weapon and cloth sway, feet planted steadily, the camera stays completely still",
    "walk": "the character walks smoothly in a steady side-view stride in place facing right, arms and legs swing naturally, the camera stays completely still",
    "run": "the character runs energetically in place in side profile with dynamic scarf and cape trail, the camera stays completely still",
    "attack": "the character performs a decisive melee weapon windup, crisp forward slash strike, and balanced recovery stance in place, the camera stays completely still",
    "jump": "the character bends knees to leap upward smoothly and returns to landing pose centered in frame, the camera stays completely still",
    "hurt": "the character recoils slightly backward from impact and recovers guard stance immediately, the camera stays completely still",
    "cast": "the character raises a glowing magical focus with swirling energy particles around hands in place, the camera stays completely still",
}

GAME_ASSET_PRESETS: dict[str, dict[str, Any]] = {
    "character_sprite": {
        "width": 768,
        "height": 768,
        "chroma_hex": "#00FF00",
        "framing": "full-body 2D side-scroller game hero standing on a single baseline facing right, wide empty margin all around",
    },
    "enemy_sprite": {
        "width": 768,
        "height": 768,
        "chroma_hex": "#00FF00",
        "framing": "distinctive 2D action-platformer creature enemy in side profile facing right, bold silhouette, wide empty margin all around",
    },
    "npc_sprite": {
        "width": 768,
        "height": 768,
        "chroma_hex": "#00FF00",
        "framing": "expressive friendly 2D fantasy village NPC standing full-body with signature prop, warm inviting silhouette, wide empty margin",
    },
    "boss_sprite": {
        "width": 1024,
        "height": 768,
        "chroma_hex": "#00FF00",
        "framing": "imposing fantasy boss creature full-body side profile with dramatic silhouette and clear weak-point crest, wide empty margin",
    },
    "prop": {
        "width": 768,
        "height": 768,
        "chroma_hex": "#00FF00",
        "framing": "isolated ornate 2D game environment prop item centered with generous empty margin all around",
    },
    "dialogue_portrait": {
        "width": 768,
        "height": 768,
        "chroma_hex": None,
        "framing": "expressive RPG dialogue portrait bust facing slightly toward viewer, rich dark fantasy studio background",
    },
    "tileset_ledge": {
        "width": 1024,
        "height": 512,
        "chroma_hex": None,
        "framing": "horizontal seamless repeating 2D platformer ground cap surface texture with lush grass top, mossy stone edge, uniform flat orthographic front view edge to edge",
    },
    "tileset_fill": {
        "width": 768,
        "height": 768,
        "chroma_hex": None,
        "framing": "seamless repeating orthographic 2D fantasy masonry brick and carved stone wall fill texture edge to edge with uniform even lighting",
    },
    "parallax_layer": {
        "width": 1344,
        "height": 768,
        "chroma_hex": None,
        "framing": "wide horizontal seamless 2D side-scrolling fantasy landscape layer, orthographic depth plane",
    },
    "ui_icon": {
        "width": 512,
        "height": 512,
        "chroma_hex": "#00FF00",
        "framing": "ornate RPG inventory icon artifact centered cleanly with generous margin",
    },
}

_NEGATIVE_WORD_RE = re.compile(
    r",?\s*\bno\s+(?:text|letters?|words?|watermarks?|signatures?|gradients?|shadows?|backgrounds?|extra\s+\w+)\b",
    re.I,
)


def list_presets() -> dict[str, Any]:
    """Return available style, asset-type, and animation action presets."""
    return {
        "styles": dict(STYLE_PRESETS),
        "actions": dict(ANIMATION_ACTION_PRESETS),
        "asset_types": GAME_ASSET_PRESETS,
    }


def _clean_positive(text: str) -> str:
    """CFG=1 models (HiDream/Z-Image) turn negations like 'no text' into drawings; keep positive framing."""
    return _NEGATIVE_WORD_RE.sub("", text).strip(" ,.")


def _hex_to_rgb(color_hex: str) -> tuple[int, int, int]:
    cleaned = (color_hex or "#00FF00").strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return (0, 255, 0)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def compose_game_asset_prompt(
    subject: str,
    *,
    asset_type: str = "enemy_sprite",
    style: str = "fantasy_handpainted",
    chroma_hex: str | None = None,
) -> tuple[str, str | None]:
    """Compose positive-only production prompt + effective chroma hex for a game asset."""
    preset = GAME_ASSET_PRESETS.get(asset_type, GAME_ASSET_PRESETS["prop"])
    style_desc = STYLE_PRESETS.get(style, STYLE_PRESETS["fantasy_handpainted"])
    effective_chroma = chroma_hex if chroma_hex is not None else preset.get("chroma_hex")
    parts = [_clean_positive(subject), style_desc, preset["framing"]]
    if effective_chroma:
        rgb_name = "pure flat unlit chroma green (#00FF00)" if effective_chroma.upper() == "#00FF00" else f"pure flat unlit uniform chroma color {effective_chroma.upper()}"
        parts.append(f"isolated on a solid {rgb_name} backdrop filling every corner evenly, crisp outer contour")
    return ". ".join(p.rstrip(".") for p in parts if p) + ".", effective_chroma


def prepare_sprite_for_i2v(
    picture: Path | str,
    out_path: Path | str,
    *,
    bg_hex: str = "#00FF00",
    padding_px: int = 56,
    target_width: int = 832,
    target_height: int = 480,
) -> dict[str, Any]:
    """Flatten RGBA sprite onto solid chroma backdrop and pad inside safe margins for Wan 2.1 I2V.

    Prevents ComfyUI I2V models from clipping extreme limb/weapon silhouettes against frame edges.
    """
    src_path = Path(picture)
    dst_path = Path(out_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"picture not found: {src_path}")

    bg_rgb = _hex_to_rgb(bg_hex)
    with Image.open(src_path) as im:
        rgba = im.convert("RGBA")
        alpha = np.asarray(rgba)[:, :, 3]
        ys, xs = np.where(alpha > 16)
        if len(xs) > 0 and len(ys) > 0:
            cropped = rgba.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
        else:
            cropped = rgba

        usable_w = max(32, target_width - 2 * padding_px)
        usable_h = max(32, target_height - 2 * padding_px)
        scale = min(usable_w / max(1, cropped.width), usable_h / max(1, cropped.height))
        new_w = max(1, int(round(cropped.width * scale)))
        new_h = max(1, int(round(cropped.height * scale)))
        resized = cropped.resize((new_w, new_h), Image.LANCZOS)

        canvas = Image.new("RGBA", (target_width, target_height), (*bg_rgb, 255))
        paste_x = (target_width - new_w) // 2
        paste_y = target_height - padding_px - new_h
        canvas.paste(resized, (paste_x, max(padding_px, paste_y)), resized)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(dst_path, format="PNG")
    return {
        "input": str(src_path),
        "output": str(dst_path),
        "width": target_width,
        "height": target_height,
        "padding_px": padding_px,
        "bg_hex": bg_hex.upper(),
        "subject_box": [paste_x, max(padding_px, paste_y), new_w, new_h],
    }


def extract_seamless_tile(
    picture: Path | str,
    out_path: Path | str,
    *,
    crop_width: int | None = None,
    resize_to: tuple[int, int] | None = None,
    min_span_frac: float = 0.55,
    max_span_frac: float = 0.92,
) -> dict[str, Any]:
    """Find lowest-mismatch horizontal loop window (AIGameStudio method — zero ghost crossfade).

    Evaluates candidate horizontal spans `[x0 : x0 + w]` across the image and picks the slice
    whose leftmost and rightmost columns exhibit minimum column-L1 intensity/color difference.
    """
    src_path = Path(picture)
    dst_path = Path(out_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"picture not found: {src_path}")

    with Image.open(src_path) as im:
        rgba = im.convert("RGBA")
        arr = np.asarray(rgba, dtype=np.float32)
        h, w, _ = arr.shape

        if crop_width is not None:
            widths = [max(16, min(w, int(crop_width)))]
        else:
            lo = max(16, int(w * min_span_frac))
            hi = max(lo + 1, int(w * max_span_frac))
            step = max(8, (hi - lo) // 16)
            widths = list(range(lo, hi + 1, step))

        best: tuple[float, int, int] | None = None
        for cand_w in widths:
            x_step = max(4, (w - cand_w) // 24) if w > cand_w else 1
            for x0 in range(0, max(1, w - cand_w + 1), x_step):
                x1 = x0 + cand_w - 1
                diff = float(np.mean(np.abs(arr[:, x0, :3] - arr[:, x1, :3])))
                if best is None or diff < best[0]:
                    best = (diff, x0, x0 + cand_w)

        assert best is not None
        seam_diff, x_start, x_end = best
        cropped = rgba.crop((x_start, 0, x_end, h))
        if resize_to is not None:
            cropped = cropped.resize((int(resize_to[0]), int(resize_to[1])), Image.LANCZOS)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    cropped.save(dst_path, format="PNG")
    return {
        "input": str(src_path),
        "output": str(dst_path),
        "crop_box": [x_start, 0, x_end, h],
        "output_size": [cropped.width, cropped.height],
        "seam_diff_l1": round(seam_diff, 3),
    }


def _prepare_vram(target: str, min_free_mb: float = 0.0) -> None:
    try:
        from engine.system.resources import resource_manager

        resource_manager.prepare_vram_for_sync(target, min_free_mb=min_free_mb)
    except Exception:
        pass


def generate_game_still(
    subject: str,
    out_path: Path | str,
    *,
    asset_type: str = "enemy_sprite",
    style: str = "fantasy_handpainted",
    workflow_id: str = "zimage_turbo",
    width: int | None = None,
    height: int | None = None,
    seed: int = 101,
    chroma_hex: str | None = None,
    reference_image: Path | str | None = None,
    make_seamless: bool = False,
) -> dict[str, Any]:
    """Generate a still game asset through PanelFlow ArtEngine with preset composition & optional seamless crop."""
    from engine.comfyui.art import ArtEngine, EDIT_WORKFLOW_ID

    preset = GAME_ASSET_PRESETS.get(asset_type, GAME_ASSET_PRESETS["prop"])
    w = int(width or preset["width"])
    h = int(height or preset["height"])
    prompt, effective_chroma = compose_game_asset_prompt(
        subject, asset_type=asset_type, style=style, chroma_hex=chroma_hex
    )

    _prepare_vram("comfyui", min_free_mb=8000.0)
    engine = ArtEngine()
    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    if workflow_id == EDIT_WORKFLOW_ID and reference_image is not None:
        art = engine.edit(prompt, [Path(reference_image)], width=w, height=h, seed=seed, prefix=f"game_{dst.stem}")
    else:
        art = engine.generate(
            prompt,
            negative_prompt="",
            width=w,
            height=h,
            seed=seed,
            prefix=f"game_{dst.stem}",
            reference_image=Path(reference_image) if reference_image else None,
            workflow_id=workflow_id,
        )

    dst.write_bytes(art.png)
    seam_info = None
    if make_seamless:
        seam_info = extract_seamless_tile(dst, dst, resize_to=(w, h))

    return {
        "path": str(dst),
        "asset_type": asset_type,
        "style": style,
        "workflow": art.workflow_id,
        "seed": art.seed,
        "width": w,
        "height": h,
        "chroma_hex": effective_chroma,
        "prompt": prompt,
        "seam": seam_info,
    }


def animate_sprite_pack(
    picture: Path | str,
    out_dir: Path | str,
    actions: list[str] | None = None,
    *,
    subject_desc: str = "fantasy game character",
    seed_base: int = 4200,
    workflow_id: str = "wan21_14b_i2v_fast",
    seconds: float = 2.0,
    width: int = 832,
    height: int = 480,
    bg_hex: str = "#00FF00",
    padding_px: int = 56,
    force: bool = False,
) -> dict[str, Any]:
    """Prepare padded chroma frame + generate one or more animation action clips via Wan 2.1 I2V."""
    from engine.original import animate as animate_mod

    act_list = actions or ["idle", "walk", "attack"]
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    padded_pic = out_root / "_i2v_padded_ref.png"
    pad_meta = prepare_sprite_for_i2v(
        picture,
        padded_pic,
        bg_hex=bg_hex,
        padding_px=padding_px,
        target_width=width,
        target_height=height,
    )

    clips: dict[str, Any] = {}
    for idx, action in enumerate(act_list):
        action_key = action.strip().lower()
        out_clip = out_root / f"{action_key}.mp4"
        if out_clip.exists() and out_clip.stat().st_size > 0 and not force:
            clips[action_key] = {"clip": str(out_clip), "reused": True}
            continue
        act_motion = ANIMATION_ACTION_PRESETS.get(action_key, f"performs {action_key} cleanly in place, camera completely static")
        motion_prompt = (
            f"{_clean_positive(subject_desc)} on a flat solid chroma green backdrop: {act_motion}. "
            "Identity, outfit, and scale stay locked across every frame."
        )
        res = animate_mod.animate_image(
            padded_pic,
            out_clip,
            motion_prompt,
            workflow_id=workflow_id,
            seconds=seconds,
            width=width,
            height=height,
            seed=seed_base + idx * 17,
        )
        res["reused"] = False
        clips[action_key] = res

    return {
        "source_picture": str(picture),
        "padded_reference": pad_meta,
        "out_dir": str(out_root),
        "workflow": workflow_id,
        "clips": clips,
    }


def _apply_seamless_loop(wav_path: Path, crossfade_sec: float = 1.2, bpm: float | None = None) -> None:
    """Apply silence-trimmed, beat- & zero-crossing-aligned equal-power loop splice."""
    from engine.audio.studio.loop import create_seamless_loop

    create_seamless_loop(wav_path, wav_path, crossfade_sec=crossfade_sec, bpm=bpm, trim_silence=True)


def generate_game_music(
    cue_id: str,
    out_wav: Path | str,
    prompt: str,
    *,
    duration_sec: float = 28.0,
    bpm: int = 96,
    key_scale: str = "D Minor",
    seed: int = 777,
    make_loopable: bool = True,
    crossfade_sec: float = 1.2,
    model: str = "acestep-v15-turbo",
    thinking: bool = False,
    task_type: str = "text2music",
    reference_audio_path: str | None = None,
    src_audio_path: str | None = None,
    audio_cover_strength: float = 0.75,
    inference_steps: int = 8,
    guidance_scale: float = 7.0,
    lm_negative_prompt: str = "",
    trim_silence: bool = True,
) -> dict[str, Any]:
    """Generate real local ACE-Step 1.5 game music directly to a loop-ready, QA-verified WAV file."""
    from engine.audio.providers.ace_step import local_music_provider
    from engine.audio.studio.loop import analyze_audio_quality
    import shutil

    dst = Path(out_wav)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = dst.parent / "_acestep_staging"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    _prepare_vram("audio_music", min_free_mb=5500.0)
    take = local_music_provider.generate_music_take(
        project_id="game_assets",
        cue_id=cue_id,
        workspace_music_dir=tmp_dir,
        prompt=prompt,
        audio_duration=duration_sec,
        bpm=bpm,
        key_scale=key_scale,
        seed=seed,
        use_random_seed=False,
        model=model,
        thinking=thinking,
        task_type=task_type,
        reference_audio_path=reference_audio_path,
        src_audio_path=src_audio_path,
        audio_cover_strength=audio_cover_strength,
        inference_steps=inference_steps,
        guidance_scale=guidance_scale,
        lm_negative_prompt=lm_negative_prompt,
        trim_silence=trim_silence,
        seamless_loop=False,
    )
    shutil.copyfile(take.audio_file_path, dst)
    if make_loopable:
        _apply_seamless_loop(dst, crossfade_sec=crossfade_sec, bpm=float(bpm) if bpm else None)
    qa = analyze_audio_quality(dst)
    return {
        "cue_id": cue_id,
        "wav_path": str(dst),
        "duration_sec": qa["duration_s"],
        "sample_rate": qa["sample_rate"],
        "bpm": bpm,
        "key_scale": key_scale,
        "seed": take.seed,
        "model": take.model_id,
        "loopable": make_loopable,
        "qa": qa,
    }


def generate_game_sfx_batch(
    requests: list[dict[str, Any]],
    out_dir: Path | str,
    *,
    game_name: str = "Game",
) -> dict[str, Any]:
    """Game Audio Production Mode: generate organized, QA-verified SFX & ambience assets with variations."""
    import soundfile as sf
    from engine.audio.studio.loop import analyze_audio_quality
    from engine.audio.studio.sources.ambient_synth import AMBIENT_KINDS, render_ambient
    from engine.audio.studio.sources.foley_synth import FOLEY_KINDS, render_foley
    from engine.audio.studio.sources.synth import SYNTH_KINDS, render as render_synth

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    generated: list[dict[str, Any]] = []

    for idx, item in enumerate(requests):
        event_id = str(item.get("event_id") or f"sfx_{idx + 1}")
        category = str(item.get("category") or "sfx").lower()
        kind = str(item.get("kind") or "whoosh").lower()
        surface = str(item.get("surface") or "stone").lower()
        stage = str(item.get("stage") or "global")
        world = str(item.get("world") or "global")
        duration_sec = float(item.get("duration_sec") or (14.0 if kind in AMBIENT_KINDS else 0.35))
        intensity = float(item.get("intensity") or 0.75)
        variations = max(1, min(int(item.get("variations") or 1), 8))
        seed_base = int(item.get("seed_base") or (4000 + idx * 100))

        cat_dir = out_root / category
        cat_dir.mkdir(parents=True, exist_ok=True)
        for v in range(variations):
            seed = seed_base + v * 17
            suffix = f"_v{v + 1}" if variations > 1 else ""
            wav_path = cat_dir / f"{event_id}{suffix}.wav"
            if kind in FOLEY_KINDS:
                samples = render_foley(kind, duration_sec, seed, surface=surface, intensity=intensity)
            elif kind in AMBIENT_KINDS:
                samples = render_ambient(kind, duration_sec, seed)
            elif kind in SYNTH_KINDS:
                samples = render_synth(kind, duration_sec, seed)
            else:
                raise ValueError(f"Unsupported procedural SFX/ambient kind: {kind!r}")
            sf.write(str(wav_path), samples, 48000, subtype="PCM_16")
            qa = analyze_audio_quality(wav_path)
            generated.append({
                "id": f"{event_id}{suffix}",
                "game": game_name,
                "world": world,
                "stage": stage,
                "category": category,
                "event_id": event_id,
                "kind": kind,
                "surface": surface,
                "path": str(wav_path),
                "qa": qa,
            })

    return {"game": game_name, "out_dir": str(out_root), "count": len(generated), "assets": generated}


def audit_game_audio_directory(root_dir: Path | str) -> dict[str, Any]:
    """Run acoustic QA analysis over all WAV/FLAC/OGG files inside a game audio directory."""
    from engine.audio.studio.loop import analyze_audio_quality

    root = Path(root_dir)
    if not root.is_dir():
        raise ValueError(f"Audio directory not found: {root}")
    files = sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in {".wav", ".flac", ".ogg"} and "_acestep_staging" not in p.parts
    )
    reports = []
    failed = 0
    for p in files:
        try:
            qa = analyze_audio_quality(p)
            if not qa["passed"]:
                failed += 1
            reports.append({"file": str(p.relative_to(root)).replace("\\", "/"), **qa})
        except Exception as exc:
            failed += 1
            reports.append({"file": str(p.relative_to(root)).replace("\\", "/"), "passed": False, "warnings": [str(exc)]})
    return {"root": str(root), "total": len(reports), "passed": len(reports) - failed, "failed": failed, "reports": reports}


def generate_npc_voice_batch(
    lines: list[dict[str, str]],
    out_dir: Path | str,
    *,
    provider: str = "qwen3_tts",
    language: str = "English",
    speed: float = 1.0,
) -> dict[str, Any]:
    """Batch-synthesize NPC dialogue lines through Qwen3-TTS or Kokoro cleanly into a game directory."""
    from engine.audio.studio.sources.narration import _kokoro, _qwen3_batch
    import soundfile as sf

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    if not lines:
        return {"provider": provider, "lines": []}

    if provider == "qwen3_tts":
        _prepare_vram("tts", min_free_mb=3500.0)

    results: list[dict[str, Any]] = []
    if provider == "qwen3_tts":
        grouped: dict[str, list[tuple[dict[str, str], Path]]] = {}
        for item in lines:
            voice = str(item.get("voice") or "aria_female")
            line_id = str(item["id"])
            dst = out_root / f"{line_id}.wav"
            grouped.setdefault(voice, []).append((item, dst))
        for voice, entries in grouped.items():
            texts = [str(it["text"]) for it, _ in entries]
            outs = [dst for _, dst in entries]
            _qwen3_batch(texts, voice, speed, language, outs)
            for (it, dst) in entries:
                info = sf.info(str(dst))
                results.append({"id": it["id"], "voice": voice, "wav_path": str(dst), "duration_sec": round(info.duration, 3)})
    else:
        for item in lines:
            voice = str(item.get("voice") or "af_heart")
            dst = out_root / f"{item['id']}.wav"
            _kokoro(str(item["text"]), voice, speed, dst)
            info = sf.info(str(dst))
            results.append({"id": item["id"], "voice": voice, "wav_path": str(dst), "duration_sec": round(info.duration, 3)})

    return {"provider": provider, "out_dir": str(out_root), "count": len(results), "lines": results}
