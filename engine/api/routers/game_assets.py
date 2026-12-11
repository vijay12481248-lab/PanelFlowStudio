"""Game-asset production endpoints: still presets, chroma padding, seamless tiles, multi-action Wan 2.1 packs, BGM loops & NPC dialogue."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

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
    driver: str | None = None
    pose_prompt: str | None = None


class PrepareI2VRequest(BaseModel):
    picture: str
    out_path: str
    bg_hex: str = "#00FF00"
    padding_px: int = Field(default=56, ge=0, le=200)
    width: int = 832
    height: int = 480


class GenerateStillRequest(BaseModel):
    subject: str
    out_path: str
    asset_type: str = "enemy_sprite"
    style: str = "fantasy_handpainted"
    workflow_id: str = "zimage_turbo"
    width: int | None = None
    height: int | None = None
    seed: int = 101
    chroma_hex: str | None = None
    reference_image: str | None = None
    make_seamless: bool = False


class SeamlessTileRequest(BaseModel):
    picture: str
    out_path: str
    crop_width: int | None = None
    resize_width: int | None = None
    resize_height: int | None = None


class AnimatePackRequest(BaseModel):
    picture: str
    out_dir: str
    actions: list[str] = Field(default_factory=lambda: ["idle", "walk", "attack"])
    subject_desc: str = "fantasy game character"
    seed_base: int = 4200
    workflow: str = "wan21_14b_i2v_fast"
    seconds: float = Field(default=2.0, ge=1.0, le=8.0)
    width: int = 832
    height: int = 480
    bg_hex: str = "#00FF00"
    padding_px: int = 56
    force: bool = False


class GameMusicRequest(BaseModel):
    cue_id: str
    out_wav: str
    prompt: str
    duration_sec: float = Field(default=48.0, ge=5.0, le=360.0)
    bpm: int = Field(default=96, ge=40, le=220)
    key_scale: str = "D Minor"
    seed: int = 777
    make_loopable: bool = True
    crossfade_sec: float = 0.85
    model: str = "acestep-v15-sft"
    thinking: bool = True
    lyrics: str = "[Instrumental]"
    use_adg: bool = True
    task_type: str = "text2music"
    reference_audio_path: str | None = None
    src_audio_path: str | None = None
    audio_cover_strength: float = 0.75
    inference_steps: int = 50
    guidance_scale: float = 7.5
    lm_negative_prompt: str = ""
    lora_profile: str = "gamedev_music"
    lora_scale: float | None = None
    shift: float = 1.0


class GameSfxAiRequest(BaseModel):
    cue_id: str
    out_path: str
    prompt: str
    duration_sec: float = Field(default=5.6, ge=5.0, le=30.0)
    seed: int = 4301
    lora_scale: float = Field(default=0.95, ge=0.0, le=1.0)
    inference_steps: int = Field(default=50, ge=8, le=100)
    guidance_scale: float = 7.5
    export_ogg: bool = False
    sample_rate: int = 44100
    target_peak_db: float = -3.5


class GameSfxItem(BaseModel):
    event_id: str
    category: str = "sfx"
    kind: str = "whoosh"
    source: str = "auto"
    cc0_query: str = ""
    cc0_weight: float = 0.28
    surface: str = "stone"
    world: str = "global"
    stage: str = "global"
    duration_sec: float | None = None
    intensity: float = 0.75
    variations: int = Field(default=1, ge=1, le=8)
    seed_base: int | None = None
    filename: str = ""


class GameSfxBatchRequest(BaseModel):
    game_name: str = "Cogbound"
    out_dir: str
    items: list[GameSfxItem]
    export_ogg: bool = False
    sample_rate: int = 44100
    target_peak_db: float = -3.5


class InstallCC0PackRequest(BaseModel):
    pack_id: str
    force: bool = False


class SearchCC0SfxRequest(BaseModel):
    query: str
    limit: int = Field(default=8, ge=1, le=30)
    include_online: bool = True
    allow_cc_by: bool = False


class SfxrItem(BaseModel):
    event_id: str
    preset: str = "blip_select"
    variations: int = Field(default=1, ge=1, le=8)
    seed_base: int | None = None
    duration_sec: float | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class GenerateSfxrRequest(BaseModel):
    out_dir: str
    items: list[SfxrItem]
    export_ogg: bool = False
    sample_rate: int = 44100
    target_peak_db: float = -3.5


class MasterAudioRequest(BaseModel):
    input_path: str
    out_path: str
    mode: str = "loop"
    target_lufs: float = -14.0
    max_tp_db: float = -1.0
    target_peak_db: float = -3.5
    sample_rate: int = 44100
    make_loopable: bool = False
    crossfade_sec: float = 1.4
    bpm: float | None = None
    trim_silence: bool = True
    quality: int = Field(default=6, ge=2, le=10)


class GameAudioAuditRequest(BaseModel):
    root_dir: str


class DialogueLineItem(BaseModel):
    id: str
    text: str
    voice: str = "aria_female"


class GameDialogueBatchRequest(BaseModel):
    lines: list[DialogueLineItem]
    out_dir: str
    provider: str = "qwen3_tts"
    language: str = "English"
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


@router.get("/presets")
def get_game_asset_presets() -> dict[str, Any]:
    """List game asset presets, visual styles, and reusable animation actions."""
    from engine.game_assets import list_presets

    return list_presets()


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
        return await asyncio.to_thread(
            animate_mod.animate_image,
            picture,
            Path(req.out_clip),
            req.prompt,
            seed=req.seed,
            seconds=req.seconds,
            width=req.width,
            height=req.height,
            workflow_id=req.workflow,
            driver=driver,
            pose_prompt=req.pose_prompt,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/prepare-i2v")
async def prepare_i2v_endpoint(req: PrepareI2VRequest) -> dict[str, Any]:
    from engine.game_assets import prepare_sprite_for_i2v

    if not Path(req.picture).is_file():
        raise HTTPException(status_code=422, detail=f"picture not found: {req.picture}")
    try:
        return await asyncio.to_thread(
            prepare_sprite_for_i2v,
            req.picture,
            req.out_path,
            bg_hex=req.bg_hex,
            padding_px=req.padding_px,
            target_width=req.width,
            target_height=req.height,
        )
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/make-seamless-tile")
async def make_seamless_tile_endpoint(req: SeamlessTileRequest) -> dict[str, Any]:
    from engine.game_assets import extract_seamless_tile

    if not Path(req.picture).is_file():
        raise HTTPException(status_code=422, detail=f"picture not found: {req.picture}")
    resize_to = (req.resize_width, req.resize_height) if (req.resize_width and req.resize_height) else None
    try:
        return await asyncio.to_thread(
            extract_seamless_tile,
            req.picture,
            req.out_path,
            crop_width=req.crop_width,
            resize_to=resize_to,
        )
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/generate-still")
async def generate_still_endpoint(req: GenerateStillRequest) -> dict[str, Any]:
    from engine.game_assets import generate_game_still

    if req.reference_image and not Path(req.reference_image).is_file():
        raise HTTPException(status_code=422, detail=f"reference_image not found: {req.reference_image}")
    try:
        return await asyncio.to_thread(
            generate_game_still,
            req.subject,
            req.out_path,
            asset_type=req.asset_type,
            style=req.style,
            workflow_id=req.workflow_id,
            width=req.width,
            height=req.height,
            seed=req.seed,
            chroma_hex=req.chroma_hex,
            reference_image=req.reference_image,
            make_seamless=req.make_seamless,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Game still generation failed: {exc}") from exc


@router.post("/animate-pack")
async def animate_pack_endpoint(req: AnimatePackRequest) -> dict[str, Any]:
    from engine.game_assets import animate_sprite_pack

    if not Path(req.picture).is_file():
        raise HTTPException(status_code=422, detail=f"picture not found: {req.picture}")
    try:
        return await asyncio.to_thread(
            animate_sprite_pack,
            req.picture,
            req.out_dir,
            req.actions,
            subject_desc=req.subject_desc,
            seed_base=req.seed_base,
            workflow_id=req.workflow,
            seconds=req.seconds,
            width=req.width,
            height=req.height,
            bg_hex=req.bg_hex,
            padding_px=req.padding_px,
            force=req.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Animate sprite pack failed: {exc}") from exc


@router.post("/generate-music")
async def generate_music_endpoint(req: GameMusicRequest) -> dict[str, Any]:
    from engine.game_assets import generate_game_music
    from engine.system.resources import resource_manager
    import time

    job_id = f"job_game_music_{int(time.time() * 1000)}"
    acquired = await resource_manager.acquire_gpu_slot(job_id, required_vram_mb=5500.0)
    if not acquired:
        raise HTTPException(status_code=503, detail="GPU is busy with another job. Retry shortly.")
    try:
        return await asyncio.to_thread(
            generate_game_music,
            req.cue_id,
            req.out_wav,
            req.prompt,
            duration_sec=req.duration_sec,
            bpm=req.bpm,
            key_scale=req.key_scale,
            seed=req.seed,
            make_loopable=req.make_loopable,
            crossfade_sec=req.crossfade_sec,
            model=req.model,
            thinking=req.thinking,
            lyrics=req.lyrics,
            use_adg=req.use_adg,
            task_type=req.task_type,
            reference_audio_path=req.reference_audio_path,
            src_audio_path=req.src_audio_path,
            audio_cover_strength=req.audio_cover_strength,
            inference_steps=req.inference_steps,
            guidance_scale=req.guidance_scale,
            lm_negative_prompt=req.lm_negative_prompt,
            lora_profile=req.lora_profile,
            lora_scale=req.lora_scale,
            shift=req.shift,
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Game music generation failed: {exc}") from exc
    finally:
        await resource_manager.release_gpu_slot(job_id)


@router.post("/generate-sfx-ai")
async def generate_sfx_ai_endpoint(req: GameSfxAiRequest) -> dict[str, Any]:
    """Generate neural game SFX/foley via ACE-Step 1.5 SFT + fine-tuned `gamedev_sfx_sft` LoRA."""
    from engine.game_assets.pipeline import generate_game_sfx_ai
    from engine.system.resources import resource_manager
    import time

    job_id = f"job_game_sfx_ai_{int(time.time() * 1000)}"
    acquired = await resource_manager.acquire_gpu_slot(job_id, required_vram_mb=5500.0)
    if not acquired:
        raise HTTPException(status_code=503, detail="GPU is busy with another job. Retry shortly.")
    try:
        return await asyncio.to_thread(
            generate_game_sfx_ai,
            req.cue_id,
            req.out_path,
            req.prompt,
            duration_sec=req.duration_sec,
            seed=req.seed,
            lora_scale=req.lora_scale,
            inference_steps=req.inference_steps,
            guidance_scale=req.guidance_scale,
            export_ogg=req.export_ogg,
            sample_rate=req.sample_rate,
            target_peak_db=req.target_peak_db,
        )
    except ConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI SFX generation failed: {exc}") from exc
    finally:
        await resource_manager.release_gpu_slot(job_id)


@router.post("/generate-sfx")
async def generate_sfx_endpoint(req: GameSfxBatchRequest) -> dict[str, Any]:
    from engine.game_assets.pipeline import generate_game_sfx_batch

    try:
        return await asyncio.to_thread(
            generate_game_sfx_batch,
            [item.model_dump() for item in req.items],
            req.out_dir,
            game_name=req.game_name,
            export_ogg=req.export_ogg,
            sample_rate=req.sample_rate,
            target_peak_db=req.target_peak_db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Game SFX generation failed: {exc}") from exc


@router.get("/sfx-generators")
async def list_sfx_generators_endpoint() -> dict[str, Any]:
    from engine.game_assets.pipeline import list_sfx_generators

    return await asyncio.to_thread(list_sfx_generators)


@router.post("/install-cc0-pack")
async def install_cc0_pack_endpoint(req: InstallCC0PackRequest) -> dict[str, Any]:
    from engine.audio.studio.sources.cc0_packs import install_cc0_pack

    try:
        return await asyncio.to_thread(install_cc0_pack, req.pack_id, force=req.force)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to install CC0 pack: {exc}") from exc


@router.post("/search-cc0-sfx")
async def search_cc0_sfx_endpoint(req: SearchCC0SfxRequest) -> dict[str, Any]:
    from engine.game_assets.pipeline import search_cc0_sfx

    try:
        return await asyncio.to_thread(
            search_cc0_sfx,
            req.query,
            limit=req.limit,
            include_online=req.include_online,
            allow_cc_by=req.allow_cc_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/generate-sfxr")
async def generate_sfxr_endpoint(req: GenerateSfxrRequest) -> dict[str, Any]:
    from engine.game_assets.pipeline import generate_sfxr_batch

    try:
        return await asyncio.to_thread(
            generate_sfxr_batch,
            [item.model_dump() for item in req.items],
            req.out_dir,
            export_ogg=req.export_ogg,
            sample_rate=req.sample_rate,
            target_peak_db=req.target_peak_db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SFXR generation failed: {exc}") from exc


@router.post("/master-audio")
async def master_audio_endpoint(req: MasterAudioRequest) -> dict[str, Any]:
    from engine.game_assets.pipeline import master_game_audio

    try:
        return await asyncio.to_thread(
            master_game_audio,
            req.input_path,
            req.out_path,
            mode=req.mode,
            target_lufs=req.target_lufs,
            max_tp_db=req.max_tp_db,
            target_peak_db=req.target_peak_db,
            sample_rate=req.sample_rate,
            make_loopable=req.make_loopable,
            crossfade_sec=req.crossfade_sec,
            bpm=req.bpm,
            trim_silence=req.trim_silence,
            quality=req.quality,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Audio mastering failed: {exc}") from exc


@router.post("/audio-qa")
async def audit_audio_endpoint(req: GameAudioAuditRequest) -> dict[str, Any]:
    from engine.game_assets.pipeline import audit_game_audio_directory

    try:
        return await asyncio.to_thread(audit_game_audio_directory, req.root_dir)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/generate-dialogue")
async def generate_dialogue_endpoint(req: GameDialogueBatchRequest) -> dict[str, Any]:
    from engine.game_assets import generate_npc_voice_batch

    try:
        return await asyncio.to_thread(
            generate_npc_voice_batch,
            [item.model_dump() for item in req.lines],
            req.out_dir,
            provider=req.provider,
            language=req.language,
            speed=req.speed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"NPC dialogue batch failed: {exc}") from exc
