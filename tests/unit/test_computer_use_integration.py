"""Tests for commercial-safe Computer-Use engine, Set-of-Mark deduplication, PanelFlow control, and MCP presets."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from engine.api.routers import computer_use as cu_router
from engine.computer_use.desktop import (
    capture_som_snapshot,
    execute_desktop_action,
    get_computer_use_stats,
    inspect_window_ui,
)
from engine.computer_use.oss_catalog import list_oss_computer_use_projects
from engine.computer_use.panelflow_bridge import execute_panelflow_control
from engine.game_studio.crew import GAME_STUDIO_AGENTS, GAME_STUDIO_TIERS, register_game_studio_crew
from engine.game_studio.tools import build_ai_studio_agent_registry, build_game_studio_registry
from engine.studio_team.agents import validate_registry
from engine.studio_team.bus import MessageBus
from engine.studio_team.mcp_client import BUILTIN_MCP_PRESETS


def _fake_window_img() -> Image.Image:
    img = Image.new("RGB", (1280, 800), (18, 24, 38))
    draw = ImageDraw.Draw(img)
    # Two clear button rectangles so OpenCV Canny contour SoM detects them reliably
    draw.rectangle([40, 40, 240, 96], fill=(59, 130, 246), outline=(255, 255, 255), width=2)
    draw.rectangle([280, 40, 500, 96], fill=(16, 185, 129), outline=(255, 255, 255), width=2)
    return img


def test_oss_catalog_and_mcp_presets():
    catalog = list_oss_computer_use_projects()
    ids = {p["id"] for p in catalog}
    assert {"panelflow_native_uia", "windows_mcp", "playwright_mcp", "microsoft_ufo", "vercel_agent_desktop"} <= ids
    assert all(p["commercial_safe"] is True for p in catalog)
    assert "windows_mcp" in BUILTIN_MCP_PRESETS
    assert "playwright" in BUILTIN_MCP_PRESETS


def test_uia_inspection_som_dedup_and_ref_action():
    fake_win = {"hwnd": 9001, "title": "PanelFlow Studio", "pid": 1234, "process": "PanelFlow.exe", "rect": [100, 50, 1280, 800]}
    fake_uia = [
        {"name": "Generate Audio", "control_type": "Button", "automation_id": "btnGenAudio", "value": "", "rect": [140, 90, 200, 56]},
        {"name": "Target LUFS", "control_type": "Edit", "automation_id": "txtLufs", "value": "-14.0", "rect": [380, 90, 120, 40]},
    ]
    img = _fake_window_img()

    inspected = inspect_window_ui(
        window_title="PanelFlow",
        include_ocr=True,
        window_lister=lambda **_k: [fake_win],
        uia_provider=lambda _h, _m: fake_uia,
        ocr_provider=lambda _i, ox, oy: [{"text": "Audio Mastering", "rect": [ox + 60, oy + 140, 140, 24]}],
        image_grabber=lambda _r: img,
    )
    assert inspected["found"] is True
    assert inspected["element_count"] == 2
    assert inspected["ocr_count"] == 1
    assert inspected["elements"][0]["ref"] == "@e1"
    assert inspected["elements"][0]["center"] == [240, 118]
    assert inspected["estimated_vision_tokens_saved"] >= 1800

    # First SoM capture creates annotated image; second identical frame skips image tokens!
    s1 = capture_som_snapshot(
        hwnd=9001,
        max_dim=800,
        skip_if_unchanged=True,
        window_lister=lambda **_k: [fake_win],
        image_grabber=lambda _r: img,
    )
    assert s1["ok"] is True
    assert s1["frame_changed"] is True
    assert Path(s1["image_path"]).is_file()
    assert max(s1["size"]) <= 800

    s2 = capture_som_snapshot(
        hwnd=9001,
        max_dim=800,
        skip_if_unchanged=True,
        window_lister=lambda **_k: [fake_win],
        image_grabber=lambda _r: img,
    )
    assert s2["ok"] is True
    assert s2["frame_changed"] is False
    assert s2["skipped"] is True

    executed = []
    act_res = execute_desktop_action(
        action="click",
        ref="@e1",
        executor=lambda payload: executed.append(payload) or {"ok": True, "clicked": [payload["x"], payload["y"]]},
    )
    assert act_res["ok"] is True
    assert executed[0]["x"] == 240 and executed[0]["y"] == 118
    assert get_computer_use_stats()["actions_executed"] >= 1


def test_panelflow_direct_control_and_audio_qa(tmp_path: Path):
    sr = 44100
    t = np.linspace(0.0, 0.5, sr // 2, endpoint=False, dtype=np.float32)
    wave = 0.25 * np.sin(2.0 * np.pi * 220.0 * t)
    wav_path = tmp_path / "test_loop.wav"
    sf.write(str(wav_path), wave, sr)

    status = execute_panelflow_control("studio_status")
    assert status["ok"] is True and "active_profile" in status

    caps = execute_panelflow_control("list_audio_capabilities")
    assert caps["ok"] is True and caps["music_default"]["model"] == "acestep-v15-sft"

    qa = execute_panelflow_control("audio_qa_file", {"file_path": str(wav_path)})
    assert qa["ok"] is True and "qa" in qa

    prompts = execute_panelflow_control("search_prompt_vault", {"query": "sprite"})
    assert prompts["ok"] is True and "templates" in prompts


def test_computer_use_router_and_agent_registries(tmp_path: Path):
    register_game_studio_crew()
    bus = MessageBus()
    reg = build_game_studio_registry(bus)
    validate_registry(
        reg,
        GAME_STUDIO_AGENTS,
        expected_roles=tuple(GAME_STUDIO_TIERS.keys()),
        max_prompt_chars=1600,
    )
    ai_reg, ai_tools = build_ai_studio_agent_registry(bus, tmp_path / "ws")
    for name in ("cu_list_windows", "cu_inspect_ui", "cu_som_snapshot", "cu_act", "panelflow_control"):
        assert name in ai_tools
        assert ai_reg.get(name) is not None

    app = FastAPI()
    app.include_router(cu_router.router)
    client = TestClient(app)

    assert client.get("/api/computer-use/oss-catalog").status_code == 200
    ctrl = client.post("/api/computer-use/panelflow-control", json={"action": "list_mcp_servers", "params": {}})
    assert ctrl.status_code == 200
    assert "windows_mcp" in ctrl.json()["presets"]
    assert client.get("/api/computer-use/stats").status_code == 200


def test_filesystem_picker_browse_mkdir_and_ui_hooks(tmp_path: Path, monkeypatch):
    from engine.computer_use.fs_picker import (
        browse_local_directory,
        create_local_directory,
        pick_local_files,
        pick_local_folder,
    )

    sample_dir = tmp_path / "studio_root"
    sample_dir.mkdir(parents=True)
    audio_f = sample_dir / "boss_theme.ogg"
    audio_f.write_bytes(b"OGG")
    (sample_dir / "project.godot").write_text('config/name="Demo"\n', encoding="utf-8")

    # Test injected native dialog wrappers
    fld = pick_local_folder(dialog_runner=lambda _a: {"cancelled": False, "path": str(sample_dir)})
    assert fld["cancelled"] is False and fld["path"] == str(sample_dir)

    fls = pick_local_files(filter_kind="audio", dialog_runner=lambda _a: {"cancelled": False, "paths": [str(audio_f)]})
    assert fls["cancelled"] is False and fls["files"][0]["kind"] == "audio"

    # Test real browse + mkdir on tmp_path
    listed = browse_local_directory(str(sample_dir))
    assert listed["has_project_godot"] is True
    assert any(e["name"] == "boss_theme.ogg" and e["kind"] == "audio" for e in listed["entries"])

    created = create_local_directory(str(sample_dir), "NewBiomeProject")
    assert created["created"] is True and Path(created["path"]).is_dir()

    # Router /fs/browse & /fs/mkdir + stubbed pick-folder/pick-files
    monkeypatch.setattr(cu_router, "pick_local_folder", lambda **_k: {"cancelled": False, "path": str(sample_dir)})
    monkeypatch.setattr(
        cu_router,
        "pick_local_files",
        lambda **_k: {"cancelled": False, "files": [{"path": str(audio_f), "name": "boss_theme.ogg", "kind": "audio", "ext": ".ogg", "size_bytes": 3}]},
    )

    app = FastAPI()
    app.include_router(cu_router.router)
    client = TestClient(app)

    assert client.post("/api/computer-use/fs/pick-folder", json={}).json()["path"] == str(sample_dir)
    assert client.post("/api/computer-use/fs/pick-files", json={"filter_kind": "audio"}).json()["files"][0]["kind"] == "audio"
    b_res = client.get(f"/api/computer-use/fs/browse?path={sample_dir}")
    assert b_res.status_code == 200 and b_res.json()["has_project_godot"] is True
    m_res = client.post("/api/computer-use/fs/mkdir", json={"parent_path": str(sample_dir), "folder_name": "Cutscenes"})
    assert m_res.status_code == 200 and (sample_dir / "Cutscenes").is_dir()

    # Verify AI Studio HTML & JS contain the + Add Context menu & FsModal
    html = Path("engine/chronoflow/static/index.html").read_text(encoding="utf-8", errors="ignore")
    js = Path("engine/chronoflow/static/unified_chat.js").read_text(encoding="utf-8", errors="ignore")
    assert "ucPlusBtn" in html and "ucAddContextMenu" in html and "ucFsModal" in html
    assert "ucPickLocalFiles" in js and "ucToggleAddContextMenu" in js and "ucOpenFsModal" in js
