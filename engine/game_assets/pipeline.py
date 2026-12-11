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
    "fantasy_handpainted": (
        "intricate high-craft painterly 2D fantasy illustration, ornate engraved filigree and layered armor/garment construction, "
        "fine leather straps, belt pouches, metal rivets, rich material textures, warm rim highlights, multi-tone cel-painted shading, clean dark ink contour"
    ),
    "cel_anime": (
        "intricate high-detail cel-shaded 2D action RPG anime sprite art, layered armor plates, ornate trim, flowing sash ribbons and accessories, "
        "crisp variable-weight dark ink linework, vibrant high-contrast shading, luminous specular highlights"
    ),
    "pixel_art": (
        "intricate high-craft 16-bit 2D pixel art sprite, rich multi-hue shading and dithered metal/cloth texture, detailed belt gear and trim, "
        "vibrant full-color palette, clean dark pixel outlines"
    ),
    "gothic_ink": (
        "intricate dark fantasy hand-inked 2D illustration, ornate baroque armor engravings, weathered tattered cloth, chained accessories, "
        "dramatic rim lighting, crisp cross-hatched dark ink linework"
    ),
    "watercolor": (
        "intricate fantasy storybook watercolor and ink illustration, layered ornamental fabrics, glowing runes, delicate botanical and brass accents, "
        "rich pigment washes, distinct dark foreground ink edges"
    ),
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
    "sprite_sheet": {
        "width": 768,
        "height": 768,
        "chroma_hex": "#00FF00",
        "framing": "gamedev_art, sprite_sheet, multi-frame aligned character animation sprite sheet grid, vibrant full-color detailed character design across every frame, crisp dark outlines, game-ready 2d asset",
    },
    "platform_tileset": {
        "width": 768,
        "height": 768,
        "chroma_hex": "#00FF00",
        "framing": "gamedev_art, platform_tileset, modular 2d game terrain and platforms, vibrant full-color artwork, crisp dark outlines, game-ready 2d asset",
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
    """CFG=1 models (Z-Image) turn negations like 'no text' into drawings; keep positive framing."""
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
    if isinstance(effective_chroma, str) and not effective_chroma.strip():
        effective_chroma = None
    framing = preset["framing"]
    if effective_chroma:
        framing = re.sub(r",?\s*isolated on a solid light gray background", "", framing, flags=re.I)
    detail_mandate = (
        "highly detailed ornate equipment and accessories, fine surface micro-textures, layered garments, "
        "weathered metal patina and specular highlights, intricate multi-part craftsmanship"
    )
    parts = [_clean_positive(subject), style_desc, detail_mandate, framing]
    if effective_chroma:
        hx = effective_chroma.strip().upper()
        if hx == "#00FF00":
            bg_phrase = "flat solid bright neon green #00FF00 chroma key greenscreen background filling every corner evenly"
        elif hx == "#0000FF":
            bg_phrase = "flat solid bright blue #0000FF chroma key bluescreen background filling every corner evenly"
        else:
            bg_phrase = f"flat solid uniform matte chroma color {hx} background filling every corner evenly"
        parts.append(f"isolated on a {bg_phrase}, vibrant full-color artwork, crisp dark ink outlines")
    elif asset_type in ("sprite_sheet", "platform_tileset"):
        parts.append("isolated on a solid light gray background, vibrant full-color artwork, crisp dark ink outlines")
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
    from engine.comfyui.art import ArtEngine, EDIT_WORKFLOW_ID, GAME_SPRITE_WORKFLOW_ID

    preset = GAME_ASSET_PRESETS.get(asset_type, GAME_ASSET_PRESETS["prop"])
    w = int(width or preset["width"])
    h = int(height or preset["height"])
    prompt, effective_chroma = compose_game_asset_prompt(
        subject, asset_type=asset_type, style=style, chroma_hex=chroma_hex
    )
    if workflow_id == "zimage_turbo" and asset_type in ("sprite_sheet", "platform_tileset"):
        workflow_id = GAME_SPRITE_WORKFLOW_ID
    if workflow_id.startswith("zimage_gamedev_") and "gamedev_art" not in prompt:
        prompt = f"gamedev_art, {prompt}"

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
    duration_sec: float = 48.0,
    bpm: int = 96,
    key_scale: str = "D Minor",
    seed: int = 777,
    make_loopable: bool = True,
    crossfade_sec: float = 0.85,
    model: str = "acestep-v15-sft",
    thinking: bool = True,
    lyrics: str = "[Instrumental]",
    use_adg: bool = True,
    task_type: str = "text2music",
    reference_audio_path: str | None = None,
    src_audio_path: str | None = None,
    audio_cover_strength: float = 0.75,
    inference_steps: int = 50,
    guidance_scale: float = 7.5,
    lm_negative_prompt: str = "",
    trim_silence: bool = True,
    lora_profile: str = "gamedev_music",
    lora_scale: float | None = None,
    shift: float = 1.0,
) -> dict[str, Any]:
    """Generate real local ACE-Step 1.5 SFT (`acestep-v15-sft`, 50 steps + ADG + 5Hz LM CoT + Game LoRA) game music."""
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
        lyrics=lyrics,
        use_adg=use_adg,
        task_type=task_type,
        reference_audio_path=reference_audio_path,
        src_audio_path=src_audio_path,
        audio_cover_strength=audio_cover_strength,
        inference_steps=inference_steps,
        guidance_scale=guidance_scale,
        lm_negative_prompt=lm_negative_prompt,
        trim_silence=trim_silence,
        seamless_loop=False,
        shift=shift,
        lora_profile=lora_profile,
        lora_scale=lora_scale,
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
        "lora_profile": qa.get("lora_profile") or take.qa_metrics.get("lora_profile"),
        "loopable": make_loopable,
        "qa": qa,
    }


def generate_game_sfx_ai(
    cue_id: str,
    out_path: Path | str,
    prompt: str,
    *,
    duration_sec: float = 5.6,
    seed: int = 4301,
    lora_scale: float = 0.95,
    inference_steps: int = 50,
    guidance_scale: float = 7.5,
    export_ogg: bool = False,
    sample_rate: int = 44100,
    target_peak_db: float = -3.5,
) -> dict[str, Any]:
    """Generate studio game SFX/foley via ACE-Step 1.5 SFT + fine-tuned `gamedev_sfx_sft` LoRA."""
    from engine.audio.providers.ace_step import local_music_provider
    from engine.audio.studio.loop import analyze_audio_quality
    import shutil

    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = dst.parent / "_acestep_sfx_staging"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    _prepare_vram("audio_music", min_free_mb=5500.0)
    sfx_prompt = prompt.strip()
    if "[sfx]" not in sfx_prompt.lower():
        sfx_prompt = f"video game sound effect, {sfx_prompt}, crisp studio foley, [sfx]"
    take = local_music_provider.generate_music_take(
        project_id="game_assets_sfx",
        cue_id=f"sfx_{cue_id}",
        workspace_music_dir=tmp_dir,
        prompt=sfx_prompt,
        audio_duration=max(5.0, float(duration_sec)),
        bpm=0,
        key_scale="",
        time_signature="",
        seed=seed,
        use_random_seed=False,
        model="acestep-v15-sft",
        thinking=True,
        lyrics="[Instrumental]",
        use_adg=True,
        inference_steps=inference_steps,
        guidance_scale=guidance_scale,
        trim_silence=True,
        seamless_loop=False,
        shift=1.0,
        lora_profile="gamedev_sfx",
        lora_scale=lora_scale,
    )
    if export_ogg or dst.suffix.lower() == ".ogg":
        qa = master_game_audio(
            take.audio_file_path,
            dst,
            mode="sfx",
            target_peak_db=target_peak_db,
            sample_rate=sample_rate,
            trim_silence=True,
        )
    else:
        shutil.copyfile(take.audio_file_path, dst)
        qa = analyze_audio_quality(dst)
    return {
        "cue_id": cue_id,
        "path": str(dst),
        "seed": take.seed,
        "model": "acestep-v15-sft",
        "lora_profile": "gamedev_sfx",
        "lora_scale": lora_scale,
        "qa": qa,
    }


def _resolve_ffmpeg() -> str:
    import shutil
    try:
        from engine.audio.studio.mix import _FFMPEG
        if _FFMPEG and Path(_FFMPEG).exists():
            return str(_FFMPEG)
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("ffmpeg binary is required for game audio mastering and OGG export")
    return found


def _measure_ogg_lufs_and_jump(ffmpeg: str, audio_path: Path) -> tuple[float, float, float]:
    """Measure integrated LUFS, true-peak dBTP, and loop boundary delta on an audio file."""
    import re
    import struct
    import subprocess

    cmd_ln = [
        ffmpeg, "-hide_banner", "-nostats", "-i", str(audio_path),
        "-af", "loudnorm=I=-14.0:TP=-1.0:LRA=9:print_format=json",
        "-f", "null", "-",
    ]
    proc_ln = subprocess.run(cmd_ln, capture_output=True, text=True, check=False)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc_ln.stderr, re.DOTALL)
    lufs, tp = -99.0, -99.0
    if m:
        payload = json.loads(m.group(0))
        lufs = float(payload.get("input_i", -99.0))
        tp = float(payload.get("input_tp", -99.0))

    cmd_pcm = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(audio_path),
        "-ac", "1", "-ar", "44100", "-f", "s16le", "-",
    ]
    proc_pcm = subprocess.run(cmd_pcm, capture_output=True, check=False)
    jump = 0.0
    if proc_pcm.returncode == 0 and len(proc_pcm.stdout) >= 4:
        first = struct.unpack("<h", proc_pcm.stdout[:2])[0] / 32768.0
        last = struct.unpack("<h", proc_pcm.stdout[-2:])[0] / 32768.0
        jump = abs(last - first)
    return lufs, tp, jump


def master_game_audio(
    input_path: Path | str,
    out_path: Path | str,
    *,
    mode: str = "loop",
    target_lufs: float = -14.0,
    max_tp_db: float = -1.0,
    target_peak_db: float = -3.5,
    sample_rate: int = 44100,
    make_loopable: bool = False,
    crossfade_sec: float = 1.4,
    bpm: float | None = None,
    trim_silence: bool = True,
    quality: int = 6,
) -> dict[str, Any]:
    """Master a WAV/FLAC/OGG clip into Godot-ready 44.1 kHz OGG/WAV with verified LUFS, peak headroom & loop seams."""
    import re
    import subprocess
    import tempfile
    import soundfile as sf
    from engine.audio.studio.loop import create_seamless_loop, trim_dead_silence

    src = Path(input_path)
    dst = Path(out_path)
    if not src.is_file():
        raise FileNotFoundError(f"Input audio not found: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _resolve_ffmpeg()
    is_loop = (mode or "loop").strip().lower() == "loop"
    out_ext = dst.suffix.lower() or ".ogg"

    with tempfile.TemporaryDirectory(prefix="pf_master_") as tmp_dir:
        tmp = Path(tmp_dir)
        work_wav = tmp / "work_in.wav"

        if is_loop and make_loopable:
            create_seamless_loop(src, work_wav, crossfade_sec=crossfade_sec, bpm=bpm, trim_silence=trim_silence)
        else:
            data, sr = sf.read(str(src), dtype="float32", always_2d=True)
            if not is_loop and trim_silence:
                data = trim_dead_silence(data, sr, threshold_db=-52.0, pad_ms=8.0, fade_ms=4.0)
            sf.write(str(work_wav), data, sr, subtype="PCM_16")

        mastered_wav = tmp / "mastered.wav"
        if is_loop:
            pass1 = subprocess.run(
                [
                    ffmpeg, "-y", "-hide_banner", "-nostats", "-i", str(work_wav),
                    "-af", f"aresample={sample_rate},loudnorm=I={target_lufs}:TP={max_tp_db}:LRA=9:print_format=json",
                    "-f", "null", "-",
                ],
                capture_output=True, text=True, check=True,
            )
            m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", pass1.stderr, re.DOTALL)
            if not m:
                raise RuntimeError("loudnorm analysis did not emit JSON stats")
            stats = json.loads(m.group(0))
            af = (
                f"aresample={sample_rate},"
                f"loudnorm=I={target_lufs}:TP={max_tp_db}:LRA=9:linear=true:"
                f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
                f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
                f"offset={stats['target_offset']}"
            )
            subprocess.run(
                [ffmpeg, "-y", "-v", "error", "-i", str(work_wav), "-af", af, "-ar", str(sample_rate), "-ac", "2", str(mastered_wav)],
                check=True,
            )
            # Zero-crossing loop seam guarantee (survives libvorbis encoder padding)
            data, sr = sf.read(str(mastered_wav), dtype="float32", always_2d=True)
            taper_ms = 5.0
            for attempt_ms in (5.0, 12.0, 22.0):
                taper_n = min(len(data) // 16, max(16, int(sr * (attempt_ms / 1000.0))))
                taper_data = data.copy()
                ramp = np.sin(np.linspace(0.0, np.pi * 0.5, taper_n, dtype=np.float32))[:, None]
                taper_data[:taper_n] *= ramp
                taper_data[-taper_n:] *= ramp[::-1]
                sf.write(str(mastered_wav), taper_data, sr, subtype="PCM_16")
                if out_ext == ".ogg":
                    subprocess.run(
                        [ffmpeg, "-y", "-v", "error", "-i", str(mastered_wav), "-ar", str(sample_rate), "-c:a", "libvorbis", "-q:a", str(quality), str(dst)],
                        check=True,
                    )
                else:
                    subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(mastered_wav), "-ar", str(sample_rate), str(dst)], check=True)
                lufs, tp, jump = _measure_ogg_lufs_and_jump(ffmpeg, dst)
                taper_ms = attempt_ms
                if jump <= 0.045:
                    break
        else:
            data, sr = sf.read(str(work_wav), dtype="float32", always_2d=True)
            data = data - np.mean(data, axis=0, keepdims=True)
            pk = float(np.max(np.abs(data))) or 1.0
            target_lin = 10.0 ** (float(target_peak_db) / 20.0)
            data = (data / pk * target_lin).astype(np.float32)
            sf.write(str(mastered_wav), data, sr, subtype="PCM_16")
            if out_ext == ".ogg":
                subprocess.run(
                    [ffmpeg, "-y", "-v", "error", "-i", str(mastered_wav), "-ar", str(sample_rate), "-c:a", "libvorbis", "-q:a", str(max(4, min(quality, 7))), str(dst)],
                    check=True,
                )
            else:
                subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(mastered_wav), "-ar", str(sample_rate), str(dst)], check=True)
            lufs, tp, jump = _measure_ogg_lufs_and_jump(ffmpeg, dst)

    return {
        "input": str(src),
        "output": str(dst),
        "mode": "loop" if is_loop else "sfx",
        "sample_rate": sample_rate,
        "integrated_lufs": round(lufs, 2),
        "true_peak_db": round(tp, 2),
        "loop_delta": round(jump, 4),
        "passed": (abs(lufs - target_lufs) <= 1.5 and tp <= -0.5 and jump <= 0.05) if is_loop else (tp <= -0.5),
    }


def list_sfx_generators() -> dict[str, Any]:
    """Catalog all integrated free, commercially safe SFX & music generators and CC0 packs."""
    from engine.audio.providers.ace_step import local_music_provider
    from engine.audio.studio.sources.ambient_synth import AMBIENT_KINDS
    from engine.audio.studio.sources.cc0_packs import list_installed_packs
    from engine.audio.studio.sources.foley_synth import FOLEY_KINDS
    from engine.audio.studio.sources.sfxr_synth import SFXR_PRESETS
    from engine.audio.studio.sources.synth import SYNTH_KINDS

    ace_health = local_music_provider.check_health(timeout=1.0)
    return {
        "commercial_safe": True,
        "generators": {
            "cc0_packs": {
                "license": "CC0 1.0 Universal (Public Domain)",
                "offline": True,
                "packs": list_installed_packs(),
            },
            "sfxr": {
                "license": "MIT",
                "offline": True,
                "vram_mb": 0,
                "presets": sorted(SFXR_PRESETS),
            },
            "foley": {
                "license": "CC0",
                "offline": True,
                "vram_mb": 0,
                "model": "panelflow-foley-v3",
                "kinds": sorted(FOLEY_KINDS),
            },
            "ambient": {
                "license": "CC0",
                "offline": True,
                "vram_mb": 0,
                "model": "panelflow-ambient-v3",
                "kinds": sorted(AMBIENT_KINDS),
            },
            "synth": {
                "license": "CC0",
                "offline": True,
                "vram_mb": 0,
                "kinds": sorted(SYNTH_KINDS),
            },
            "openverse_cc0": {
                "license": "CC0 (Openverse / Freesound CC0)",
                "offline": False,
                "api_key_required": False,
            },
            "wikimedia_cc0": {
                "license": "CC0 / Public Domain (Wikimedia Commons)",
                "offline": False,
                "api_key_required": False,
            },
            "ace_step": {
                "license": "MIT",
                "offline": True,
                "available": bool(ace_health.get("available")),
                "models_initialized": bool(ace_health.get("models_initialized")),
            },
        },
    }


def search_cc0_sfx(
    query: str,
    *,
    limit: int = 8,
    include_online: bool = True,
    allow_cc_by: bool = False,
) -> dict[str, Any]:
    """Search installed Kenney/CC0 local packs + Openverse CC0 + Wikimedia Commons PD/CC0."""
    from engine.audio.studio.sources.cc0_packs import search_installed_cc0_clips
    from engine.audio.studio.sources.openverse import OpenverseProvider
    from engine.audio.studio.sources.wikimedia_cc0 import WikimediaCC0Provider

    q = (query or "").strip()
    if not q:
        raise ValueError("query must not be empty")
    local_hits = search_installed_cc0_clips(q, limit=limit)
    online_hits: list[dict[str, Any]] = []
    if include_online:
        wm = WikimediaCC0Provider()
        for r in wm.search_records(q, limit=max(1, limit // 2), allow_cc_by=allow_cc_by):
            online_hits.append({"source": "wikimedia_cc0", **r})
        ov = OpenverseProvider()
        try:
            import urllib.parse
            params = {"q": q, "page_size": max(3, limit), "license_type": "commercial"}
            if not allow_cc_by:
                params["license"] = "cc0"
            body, _ = ov._get(f"https://api.openverse.org/v1/audio/?{urllib.parse.urlencode(params)}")
            for r in json.loads(body).get("results", [])[:max(1, limit // 2)]:
                online_hits.append({
                    "source": f"openverse/{r.get('source', 'freesound')}",
                    "id": str(r.get("id") or ""),
                    "title": str(r.get("title") or ""),
                    "url": str(r.get("url") or ""),
                    "landing_url": str(r.get("foreign_landing_url") or ""),
                    "license": f"{r.get('license', 'cc0')} {r.get('license_version') or ''}".strip().upper(),
                    "author": str(r.get("creator") or ""),
                    "duration_ms": r.get("duration"),
                })
        except Exception:
            pass
    return {"query": q, "local_cc0_hits": local_hits, "online_cc0_hits": online_hits}


def generate_sfxr_batch(
    requests: list[dict[str, Any]],
    out_dir: Path | str,
    *,
    export_ogg: bool = False,
    sample_rate: int = 44100,
    target_peak_db: float = -3.5,
) -> dict[str, Any]:
    """Generate deterministic MIT-licensed SFXR sound effects in batch (WAV or mastered OGG)."""
    import soundfile as sf
    from engine.audio.studio.sources.sfxr_synth import SfxrParams, preset_params, synthesize_sfxr

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    generated: list[dict[str, Any]] = []
    for idx, item in enumerate(requests):
        event_id = str(item.get("event_id") or f"sfxr_{idx + 1}")
        preset = str(item.get("preset") or "blip_select").lower()
        variations = max(1, min(int(item.get("variations") or 1), 8))
        seed_base = int(item.get("seed_base") or (7000 + idx * 50))
        overrides = item.get("params") or {}
        max_dur = float(item["duration_sec"]) if item.get("duration_sec") else None

        for v in range(variations):
            seed = seed_base + v * 13
            p = preset_params(preset, seed=seed)
            for k, val in overrides.items():
                if hasattr(p, k):
                    setattr(p, k, val)
            samples = synthesize_sfxr(p, seed=seed, sr=sample_rate if not export_ogg else 48000, max_duration_sec=max_dur)
            suffix = f"_0{v + 1}" if variations > 1 else ""
            wav_path = out_root / f"{event_id}{suffix}.wav"
            sf.write(str(wav_path), samples, 48000 if export_ogg else sample_rate, subtype="PCM_16")
            if export_ogg:
                ogg_path = out_root / f"{event_id}{suffix}.ogg"
                m = master_game_audio(wav_path, ogg_path, mode="sfx", target_peak_db=target_peak_db, sample_rate=sample_rate)
                wav_path.unlink(missing_ok=True)
                generated.append({"id": f"{event_id}{suffix}", "preset": preset, "license": "MIT", "path": str(ogg_path), "master": m})
            else:
                generated.append({"id": f"{event_id}{suffix}", "preset": preset, "license": "MIT", "path": str(wav_path)})
    return {"out_dir": str(out_root), "count": len(generated), "assets": generated}


def _mix_cc0_layer_with_foley(foley_audio: np.ndarray, cc0_query: str, weight: float = 0.28, sr: int = 48000) -> np.ndarray:
    """Layer a real CC0 sample (e.g. Kenney mechanical click/impact) subtly into a synthesized SFX for organic transient crunch."""
    import soundfile as sf
    from scipy.signal import resample_poly
    from math import gcd
    from engine.audio.studio.sources.cc0_packs import search_installed_cc0_clips

    hits = search_installed_cc0_clips(cc0_query, limit=1)
    if not hits:
        return foley_audio
    try:
        cc0_data, cc0_sr = sf.read(str(hits[0]["abs_path"]), dtype="float32", always_2d=True)
    except Exception:
        return foley_audio
    if cc0_sr != sr and cc0_sr > 0:
        g = gcd(int(cc0_sr), int(sr))
        cc0_data = resample_poly(cc0_data, sr // g, cc0_sr // g, axis=0).astype(np.float32)

    base = np.asarray(foley_audio, dtype=np.float32)
    is_stereo = base.ndim == 2
    cc0_mono = np.mean(cc0_data, axis=1)
    pk_cc0 = float(np.max(np.abs(cc0_mono))) or 1.0
    cc0_mono = cc0_mono / pk_cc0
    m = min(len(base), len(cc0_mono))
    if m < 32:
        return base
    pk_base = float(np.max(np.abs(base))) or 1.0
    layered = base.copy()
    if is_stereo:
        layered[:m, 0] += cc0_mono[:m] * pk_base * weight
        layered[:m, 1] += cc0_mono[:m] * pk_base * weight
    else:
        layered[:m] += cc0_mono[:m] * pk_base * weight
    pk_out = float(np.max(np.abs(layered))) or 1.0
    return (layered / pk_out * min(0.88, pk_base)).astype(np.float32)


def generate_game_sfx_batch(
    requests: list[dict[str, Any]],
    out_dir: Path | str,
    *,
    game_name: str = "Game",
    export_ogg: bool = False,
    sample_rate: int = 44100,
    target_peak_db: float = -3.5,
) -> dict[str, Any]:
    """Game Audio Production Mode: generate organized, QA-verified SFX & ambience assets across Foley/Ambient/Synth/SFXR/CC0."""
    import soundfile as sf
    from engine.audio.studio.loop import analyze_audio_quality
    from engine.audio.studio.sources.ambient_synth import AMBIENT_KINDS, render_ambient
    from engine.audio.studio.sources.cc0_packs import search_installed_cc0_clips
    from engine.audio.studio.sources.foley_synth import FOLEY_KINDS, render_foley
    from engine.audio.studio.sources.sfxr_synth import SFXR_PRESETS, preset_params, synthesize_sfxr
    from engine.audio.studio.sources.synth import SYNTH_KINDS, render as render_synth

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    generated: list[dict[str, Any]] = []

    for idx, item in enumerate(requests):
        event_id = str(item.get("event_id") or f"sfx_{idx + 1}")
        category = str(item.get("category") or "sfx").lower().strip("/")
        kind = str(item.get("kind") or "whoosh").lower()
        source = str(item.get("source") or "auto").lower()
        cc0_query = str(item.get("cc0_query") or "").strip()
        cc0_weight = float(item.get("cc0_weight") or 0.28)
        surface = str(item.get("surface") or "stone").lower()
        stage = str(item.get("stage") or "global")
        world = str(item.get("world") or "global")
        duration_sec = float(item.get("duration_sec") or (16.0 if kind in AMBIENT_KINDS else 0.35))
        intensity = float(item.get("intensity") or 0.75)
        variations = max(1, min(int(item.get("variations") or 1), 8))
        seed_base = int(item.get("seed_base") or (4000 + idx * 100))
        item_ogg = bool(item["export_ogg"]) if "export_ogg" in item else export_ogg
        exact_filename = str(item.get("filename") or "").strip()

        cat_dir = out_root / category if category else out_root
        cat_dir.mkdir(parents=True, exist_ok=True)
        for v in range(variations):
            seed = seed_base + v * 17
            if exact_filename:
                stem = exact_filename if variations == 1 else f"{exact_filename}_0{v + 1}"
            else:
                stem = f"{event_id}_0{v + 1}" if variations > 1 else event_id
            wav_path = cat_dir / f"{stem}.wav"

            lic = "CC0"
            if source == "cc0_packs":
                hits = search_installed_cc0_clips(cc0_query or kind.replace("_", " "), limit=max(variations, 3))
                if not hits:
                    raise ValueError(f"No CC0 pack match for query {cc0_query or kind!r}")
                picked = hits[v % len(hits)]
                samples, c_sr = sf.read(str(picked["abs_path"]), dtype="float32", always_2d=True)
                sf.write(str(wav_path), samples, c_sr, subtype="PCM_16")
                lic = str(picked.get("license") or "CC0")
            elif source == "sfxr" or (source == "auto" and kind in SFXR_PRESETS and kind not in FOLEY_KINDS and kind not in SYNTH_KINDS):
                samples = synthesize_sfxr(preset_params(kind, seed=seed), seed=seed, sr=48000, max_duration_sec=duration_sec)
                if cc0_query:
                    samples = _mix_cc0_layer_with_foley(samples, cc0_query, weight=cc0_weight)
                sf.write(str(wav_path), samples, 48000, subtype="PCM_16")
                lic = "MIT"
            elif kind in FOLEY_KINDS:
                samples = render_foley(kind, duration_sec, seed, surface=surface, intensity=intensity)
                if cc0_query:
                    samples = _mix_cc0_layer_with_foley(samples, cc0_query, weight=cc0_weight)
                sf.write(str(wav_path), samples, 48000, subtype="PCM_16")
            elif kind in AMBIENT_KINDS:
                samples = render_ambient(kind, duration_sec, seed)
                sf.write(str(wav_path), samples, 48000, subtype="PCM_16")
            elif kind in SYNTH_KINDS:
                samples = render_synth(kind, duration_sec, seed)
                if cc0_query:
                    samples = _mix_cc0_layer_with_foley(samples, cc0_query, weight=cc0_weight)
                sf.write(str(wav_path), samples, 48000, subtype="PCM_16")
            else:
                raise ValueError(f"Unsupported SFX/ambient kind: {kind!r}")

            if item_ogg:
                ogg_path = cat_dir / f"{stem}.ogg"
                is_loop_kind = kind in AMBIENT_KINDS or "loop" in stem
                master_info = master_game_audio(
                    wav_path,
                    ogg_path,
                    mode="loop" if is_loop_kind else "sfx",
                    target_lufs=-14.0,
                    target_peak_db=target_peak_db,
                    sample_rate=sample_rate,
                    trim_silence=not is_loop_kind,
                )
                wav_path.unlink(missing_ok=True)
                out_path = ogg_path
                qa = master_info
            else:
                out_path = wav_path
                qa = analyze_audio_quality(wav_path)

            generated.append({
                "id": stem,
                "game": game_name,
                "world": world,
                "stage": stage,
                "category": category,
                "event_id": event_id,
                "kind": kind,
                "source": source,
                "license": lic,
                "surface": surface,
                "path": str(out_path),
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
