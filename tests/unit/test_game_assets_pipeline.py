"""Unit tests for PanelFlow Studio Game Asset Production pipeline and 16GB VRAM coordinator."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from engine.game_assets import pipeline
from engine.system.resources import SystemResourceManager


def test_compose_game_asset_prompt_strips_negations_and_adds_chroma():
    prompt, chroma = pipeline.compose_game_asset_prompt(
        "Forest Briarthorn Boar, no text, no watermark",
        asset_type="enemy_sprite",
        style="fantasy_handpainted",
    )
    assert "no text" not in prompt.lower()
    assert "no watermark" not in prompt.lower()
    assert "#00FF00" in prompt
    assert chroma == "#00FF00"

    sheet_prompt, sheet_chroma = pipeline.compose_game_asset_prompt(
        "Cyber Samurai running cycle",
        asset_type="sprite_sheet",
        style="pixel_art",
    )
    assert sheet_chroma == "#00FF00"
    assert "#00FF00" in sheet_prompt
    assert "light gray background" not in sheet_prompt.lower()
    assert "ornate" in prompt.lower()
    assert "micro-textures" in prompt.lower()


def test_prepare_sprite_for_i2v_flattens_alpha_with_safe_margins(tmp_path):
    src = tmp_path / "hero.png"
    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    for y in range(20, 110):
        for x in range(30, 90):
            img.putpixel((x, y), (220, 60, 40, 255))
    img.save(src)

    out = tmp_path / "hero_i2v.png"
    meta = pipeline.prepare_sprite_for_i2v(src, out, bg_hex="#00FF00", padding_px=56, target_width=832, target_height=480)
    assert out.is_file()
    assert meta["padding_px"] == 56
    with Image.open(out) as loaded:
        assert loaded.size == (832, 480)
        assert loaded.getpixel((0, 0))[:3] == (0, 255, 0)
        assert loaded.getpixel((831, 479))[:3] == (0, 255, 0)


def test_extract_seamless_tile_picks_low_seam_loop(tmp_path):
    w, h = 256, 64
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    for x in range(w):
        val = int(128 + 100 * np.sin(2.0 * np.pi * x / 128.0))
        arr[:, x] = [val, 160, 80, 255]
    src = tmp_path / "wave.png"
    out = tmp_path / "wave_tile.png"
    Image.fromarray(arr, mode="RGBA").save(src)

    res = pipeline.extract_seamless_tile(src, out, crop_width=128, resize_to=(128, 64))
    assert out.is_file()
    assert res["seam_diff_l1"] < 6.0


def test_animate_sprite_pack_pads_once_and_reuses_existing(tmp_path, monkeypatch):
    from engine.original import animate as animate_mod

    src = tmp_path / "boar.png"
    Image.new("RGBA", (64, 64), (200, 40, 40, 255)).save(src)
    calls = []

    def fake_animate_image(pic, out_clip, prompt, **kw):
        calls.append((Path(pic).name, Path(out_clip).name, kw["seed"], prompt))
        Path(out_clip).parent.mkdir(parents=True, exist_ok=True)
        Path(out_clip).write_bytes(b"MP4")
        return {"clip": str(out_clip), "seed": kw["seed"]}

    monkeypatch.setattr(animate_mod, "animate_image", fake_animate_image)

    out_dir = tmp_path / "boar_pack"
    r1 = pipeline.animate_sprite_pack(src, out_dir, actions=["idle", "walk"], subject_desc="Briar Boar", seed_base=100)
    assert len(calls) == 2
    assert r1["clips"]["idle"]["reused"] is False
    assert r1["clips"]["walk"]["reused"] is False
    assert (out_dir / "_i2v_padded_ref.png").is_file()

    r2 = pipeline.animate_sprite_pack(src, out_dir, actions=["idle", "walk"], subject_desc="Briar Boar", seed_base=100)
    assert len(calls) == 2
    assert r2["clips"]["idle"]["reused"] is True


def test_prepare_vram_for_evicts_conflicting_engines(monkeypatch):
    rm = SystemResourceManager()
    events = []

    monkeypatch.setattr(rm, "get_gpu_memory", lambda: {"available": True, "total_mb": 16311.0, "free_mb": 800.0, "used_mb": 15511.0})

    async def fake_ollama(*args, **kwargs):
        events.append("evict_ollama")
        return True

    async def fake_free_comfy():
        events.append("free_comfyui")

    async def fake_runtime(*args, **kwargs):
        return {"online": True, "total_ollama_vram_mb": 5200.0, "models": [{"name": "qwen3.5:9b"}]}

    monkeypatch.setattr(rm, "_try_evict_ollama", fake_ollama)
    monkeypatch.setattr(rm, "_try_free_comfyui_cache", fake_free_comfy)
    monkeypatch.setattr(rm, "get_ollama_runtime", fake_runtime)

    res_music = asyncio.run(rm.prepare_vram_for("audio_music", min_free_mb=5500.0, wait_s=0.0))
    assert "free_comfyui" in res_music["actions"]
    assert "evict_ollama" in res_music["actions"]

    events.clear()
    res_comfy = asyncio.run(rm.prepare_vram_for("comfyui", wait_s=0.0))
    assert res_comfy["actions"] == ["evict_ollama"]


def test_game_assets_router_and_mcp_registry():
    from engine.api.routers import game_assets
    from engine.mcp import tools  # noqa: F401
    from engine.mcp.registry import registry

    app = FastAPI()
    app.include_router(game_assets.router)
    client = TestClient(app)
    resp = client.get("/api/game-assets/presets")
    assert resp.status_code == 200
    data = resp.json()
    assert "tileset_ledge" in data["asset_types"]
    assert "walk" in data["actions"]

    tool_names = set(registry._tools.keys()) if hasattr(registry, "_tools") else {t["name"] for t in registry.list_tools()}
    assert {
        "panelflow_game_asset_presets",
        "panelflow_generate_game_still",
        "panelflow_prepare_sprite_for_i2v",
        "panelflow_make_seamless_tile",
        "panelflow_animate_image",
        "panelflow_animate_sprite_pack",
        "panelflow_generate_game_music",
        "panelflow_generate_game_dialogue",
    }.issubset(tool_names)


def test_ace_step_launch_disables_unused_lm_to_protect_16gb_vram(tmp_path, monkeypatch):
    from engine.audio.providers import ace_step

    fake_py = tmp_path / "python.exe"
    fake_py.write_text("", encoding="utf-8")
    monkeypatch.setattr(ace_step, "ACE_STEP_PYTHON", fake_py)
    monkeypatch.setattr(ace_step, "ACE_STEP_DIR", tmp_path)

    captured_env = {}

    class FakeProc:
        returncode = 0
        def poll(self): return None

    def fake_popen(cmd, **kw):
        captured_env.update(kw.get("env") or {})
        return FakeProc()

    calls = {"n": 0}
    def fake_health(timeout=2.0):
        calls["n"] += 1
        return {"available": calls["n"] >= 2}

    prov = ace_step.ACEStepProvider("http://127.0.0.1:8001")
    monkeypatch.setattr(prov, "check_health", fake_health)
    monkeypatch.setattr(ace_step.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(ace_step.time, "sleep", lambda *_: None)

    assert prov.ensure_service_running() is True
    # ACE-Step 1.5 SFT is the default and it plans with the 5Hz LM (thinking/CoT), per AGENTS.md
    assert captured_env.get("ACESTEP_INIT_LLM") == "true"
    assert captured_env.get("ACESTEP_CONFIG_PATH") == "acestep-v15-sft"
    assert captured_env.get("ACESTEP_LM_MODEL_PATH") == "acestep-5Hz-lm-1.7B"
    assert "expandable_segments:True" in captured_env.get("PYTORCH_CUDA_ALLOC_CONF", "")
    # a turbo draft can still be launched without the LM, explicitly
    captured_env.clear()
    calls["n"] = 0
    assert prov.ensure_service_running(init_llm=False) is True
    assert captured_env.get("ACESTEP_INIT_LLM") == "false"
