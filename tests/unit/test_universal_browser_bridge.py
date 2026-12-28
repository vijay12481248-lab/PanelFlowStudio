"""Unit tests for PanelFlow Studio Universal Browser Bridge & Native Messaging Host."""

import base64
import io
import json
import struct
import tempfile
from pathlib import Path
from PIL import Image
import pytest
from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.browser_bridge.native_host import NativeMessagingHost
from engine.database.models import AssetRecord, Base, ProjectRecord
from engine.database.session import SessionLocal, engine as db_engine
from engine.mcp.registry import registry
import engine.mcp.tools.browser_bridge_tools  # noqa: F401


@pytest.fixture(autouse=True)
def init_db():
    Base.metadata.create_all(bind=db_engine)


@pytest.fixture
def test_client():
    app = create_app()
    return TestClient(app)


@pytest.fixture
def sample_project(tmp_path):
    project_id = "test_bridge_proj"
    workspace = tmp_path / "test_workspace"
    workspace.mkdir(parents=True, exist_ok=True)

    with SessionLocal() as db:
        existing = db.query(ProjectRecord).filter(ProjectRecord.id == project_id).first()
        if existing:
            db.delete(existing)
            db.commit()

        project = ProjectRecord(
            id=project_id,
            title="Test Browser Bridge Project",
            source_type="ORIGINAL_STORY",
            workspace_path=str(workspace),
        )
        db.add(project)
        db.commit()

    return project_id, workspace


def test_native_host_framing_read_and_send():
    """Verify 32-bit little-endian framing protocol on stdin and stdout."""
    payload = {"type": "PING", "requestId": "req_123"}
    content_bytes = json.dumps(payload).encode("utf-8")
    framed_input = struct.pack("@I", len(content_bytes)) + content_bytes

    host = NativeMessagingHost()
    host.stdin = io.BytesIO(framed_input)
    host.stdout = io.BytesIO()

    # Read message
    received = host.read_message()
    assert received == payload

    # Send message back
    host.send_message({"type": "PONG", "requestId": "req_123"})
    host.stdout.seek(0)
    raw_len = host.stdout.read(4)
    out_len = struct.unpack("@I", raw_len)[0]
    out_json = json.loads(host.stdout.read(out_len).decode("utf-8"))
    assert out_json["type"] == "PONG"
    assert out_json["requestId"] == "req_123"


def test_native_host_ping_handler():
    """Verify handle_message dispatches PONG for PING."""
    host = NativeMessagingHost()
    host.stdin = io.BytesIO()
    host.stdout = io.BytesIO()

    host.handle_message({"type": "PING", "requestId": "test_ping_01"})
    host.stdout.seek(0)
    raw_len = host.stdout.read(4)
    out_len = struct.unpack("@I", raw_len)[0]
    resp = json.loads(host.stdout.read(out_len).decode("utf-8"))
    assert resp["type"] == "PONG"
    assert resp["requestId"] == "test_ping_01"


def test_browser_bridge_api_status(test_client):
    """Verify GET /api/browser-bridge/status returns provider registry and capabilities."""
    response = test_client.get("/api/browser-bridge/status")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "providers" in data
    assert "meta_ai" in data["providers"]
    meta_info = data["providers"]["meta_ai"]
    assert meta_info["name"] == "Meta AI / Imagine"
    assert meta_info["capabilities"]["textToImage"] is True
    assert "16:9" in meta_info["capabilities"]["aspectRatios"]


def test_browser_bridge_stage_prompt(test_client):
    """Verify POST /api/browser-bridge/stage-prompt constructs engineered prompt for Meta AI."""
    req_data = {
        "provider_id": "meta_ai",
        "prompt": "Celestial swordsman descending from lightning",
        "project_id": "proj_123",
        "aspect_ratio": "16:9",
        "style_preset": "manga_cinematic",
    }
    response = test_client.post("/api/browser-bridge/stage-prompt", json=req_data)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    staged = data["staged_prompt"]
    assert staged["providerId"] == "meta_ai"
    assert staged["rawPrompt"] == req_data["prompt"]
    assert "anime cinematic frame" in staged["engineeredPrompt"]


def test_browser_bridge_tab_status_sync(test_client):
    """Verify POST /api/browser-bridge/tab-status updates provider status."""
    payload = {
        "provider_id": "meta_ai",
        "isOpen": True,
        "url": "https://www.meta.ai/ai-image-generator/",
        "authState": "authenticated",
        "isGenerating": False,
    }
    response = test_client.post("/api/browser-bridge/tab-status", json=payload)
    assert response.status_code == 200

    # Verify status reflects update
    status_resp = test_client.get("/api/browser-bridge/status").json()
    meta = status_resp["providers"]["meta_ai"]
    assert meta["isOpen"] is True
    assert meta["authState"] == "authenticated"


def test_browser_bridge_import_asset_and_deduplication(test_client, sample_project):
    """Verify image ingestion, validation, containment, and SHA-256 deduplication."""
    project_id, workspace = sample_project

    # Generate a sample 256x256 test image
    img = Image.new("RGB", (256, 256), color=(30, 144, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64_data = base64.b64encode(buf.getvalue()).decode("ascii")

    req_payload = {
        "provider_id": "meta_ai",
        "source_url": "https://scontent.meta.ai/sample.png",
        "prompt": "A brave warrior standing in blue aura",
        "project_id": project_id,
        "panel_id": "panel_001",
        "data_base64": b64_data,
        "mime_type": "image/png",
    }

    # 1. Initial import
    res1 = test_client.post("/api/browser-bridge/import-asset", json=req_payload)
    assert res1.status_code == 200
    data1 = res1.json()
    assert data1["success"] is True
    assert data1["deduplicated"] is False
    assert data1["width"] == 256
    assert data1["height"] == 256
    asset_id = data1["asset_id"]

    # Verify file was written to contained workspace path
    asset_path = workspace / data1["relative_path"]
    assert asset_path.exists()
    assert asset_path.stat().st_size > 0

    # 2. Second import of the exact same image should deduplicate
    res2 = test_client.post("/api/browser-bridge/import-asset", json=req_payload)
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["success"] is True
    assert data2["deduplicated"] is True
    assert data2["asset_id"] == asset_id
    assert data2["sha256"] == data1["sha256"]


def test_mcp_browser_bridge_tool_registration():
    """Verify all 9 MCP tools are registered in MCPToolRegistry."""
    expected_tools = [
        "browser_bridge_status",
        "browser_bridge_connect",
        "browser_bridge_disconnect",
        "browser_bridge_list_providers",
        "browser_bridge_provider_status",
        "browser_bridge_prepare_prompt",
        "browser_bridge_open_provider",
        "browser_bridge_job_status",
        "browser_bridge_import_image",
        "panelflow_browser_bridge_status",
        "panelflow_browser_bridge_connect",
        "panelflow_browser_bridge_disconnect",
        "panelflow_browser_bridge_list_providers",
        "panelflow_browser_bridge_provider_status",
        "panelflow_browser_bridge_prepare_prompt",
        "panelflow_browser_bridge_open_provider",
        "panelflow_browser_bridge_job_status",
        "panelflow_browser_bridge_import_image",
    ]

    all_tool_names = {t["name"] for t in registry.list_tools()}
    for expected in expected_tools:
        assert expected in all_tool_names, f"Missing MCP tool: {expected}"


def test_browser_bridge_automated_command_lifecycle(test_client, sample_project):
    """Verify queueing automated execution command, polling, stepping, and result ingestion."""
    project_id, workspace = sample_project

    # 1. Queue command
    exec_req = {
        "provider_id": "auto",
        "prompt": "Cyberpunk runner in neon rain",
        "project_id": project_id,
        "aspect_ratio": "16:9",
        "style_preset": "manga_cinematic",
    }
    res = test_client.post("/api/browser-bridge/execute-automated", json=exec_req)
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    cmd_id = data["command_id"]
    assert data["status"] == "QUEUED"

    # 2. Extension polls command
    poll_res = test_client.get("/api/browser-bridge/poll-commands")
    assert poll_res.status_code == 200
    poll_data = poll_res.json()
    assert len(poll_data["commands"]) == 1
    dispatched = poll_data["commands"][0]
    assert dispatched["id"] == cmd_id
    assert dispatched["rawPrompt"] == "Cyberpunk runner in neon rain"

    # 3. Report execution step
    step_res = test_client.post("/api/browser-bridge/command-step", json={
        "command_id": cmd_id,
        "step": "Typing prompt into active page...",
        "status": "RUNNING",
    })
    assert step_res.status_code == 200

    # 4. Finish execution with image
    img = Image.new("RGB", (200, 200), color=(100, 200, 50))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64_data = base64.b64encode(buf.getvalue()).decode("ascii")

    result_res = test_client.post("/api/browser-bridge/command-result", json={
        "command_id": cmd_id,
        "success": True,
        "provider_id": "meta_ai",
        "images": [{
            "sourceUrl": "https://sample.meta.ai/out.png",
            "prompt": "Cyberpunk runner in neon rain",
            "projectId": project_id,
            "dataBase64": b64_data,
            "mimeType": "image/png",
            "width": 200,
            "height": 200,
        }],
    })
    assert result_res.status_code == 200
    result_data = result_res.json()
    assert len(result_data["imported_assets"]) == 1

    # 5. Check command status
    status_res = test_client.get(f"/api/browser-bridge/command-status/{cmd_id}")
    assert status_res.status_code == 200
    cmd_status = status_res.json()["command"]
    assert cmd_status["status"] == "COMPLETED"
    assert any("typing prompt" in s.lower() for s in cmd_status["steps"])
    assert any("complete" in s.lower() for s in cmd_status["steps"])

    # 6. Verify delayed step message does NOT overwrite COMPLETED status
    step_res2 = test_client.post("/api/browser-bridge/command-step", json={
        "command_id": cmd_id,
        "step": "Delayed scraper step...",
        "status": "RUNNING",
    })
    assert step_res2.status_code == 200
    status_res2 = test_client.get(f"/api/browser-bridge/command-status/{cmd_id}")
    assert status_res2.json()["command"]["status"] == "COMPLETED"

    # 7. Verify asset file serving endpoint
    asset_id = result_data["imported_assets"][0]["asset_id"]
    file_res = test_client.get(f"/api/browser-bridge/assets/{asset_id}/file")
    assert file_res.status_code == 200
    assert file_res.headers["content-type"] == "image/png"
    assert len(file_res.content) > 0

    # 8. Verify recent-assets endpoint returns the asset
    recent_res = test_client.get("/api/browser-bridge/recent-assets")
    assert recent_res.status_code == 200
    recent_data = recent_res.json()
    assert any(a["id"] == asset_id for a in recent_data["assets"])


def test_browser_bridge_import_with_default_project_fallback(test_client):
    """Verify importing an asset with project_id='default' succeeds via fallback."""
    img = Image.new("RGB", (128, 128), color=(255, 100, 50))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64_data = base64.b64encode(buf.getvalue()).decode("ascii")

    res = test_client.post("/api/browser-bridge/import-asset", json={
        "provider_id": "meta_ai",
        "source_url": "https://sample.meta.ai/default_test.png",
        "prompt": "Boy running from zombie",
        "project_id": "default",
        "data_base64": b64_data,
        "mime_type": "image/png",
    })
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["asset_id"] is not None


def test_browser_bridge_text_command_lifecycle(test_client):
    """Verify queueing automated text command (ChatGPT/Gemini), stepping, and scraping markdown response."""
    # 1. Queue text command
    res = test_client.post("/api/browser-bridge/execute-text", json={
        "provider_id": "chatgpt",
        "prompt": "Write a 5-minute anime review screenplay for Episode 1",
        "system_persona": "screenwriter",
        "project_id": "default",
    })
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    cmd_id = data["command_id"]
    assert data["status"] == "QUEUED"

    # 2. Extension polls command
    poll_res = test_client.get("/api/browser-bridge/poll-commands")
    assert poll_res.status_code == 200
    poll_cmds = poll_res.json()["commands"]
    assert any(c["id"] == cmd_id for c in poll_cmds)
    polled = next(c for c in poll_cmds if c["id"] == cmd_id)
    assert polled["type"] == "EXECUTE_TEXT_AUTOMATED"
    assert polled["modality"] == "text"

    # 3. Report step
    step_res = test_client.post("/api/browser-bridge/command-step", json={
        "command_id": cmd_id,
        "step": "Typing screenplay prompt into ChatGPT...",
        "status": "RUNNING",
    })
    assert step_res.status_code == 200

    # 4. Finish text execution
    sample_text = "Narrator: In a world shrouded by dark shadows, one hero rises.\nHero (Determined): I will never surrender!"
    res_payload = {
        "command_id": cmd_id,
        "success": True,
        "provider_id": "chatgpt",
        "text": sample_text,
        "markdown": f"# Episode 1 Review\n\n{sample_text}",
        "dialogue_segments": [
            {"speaker": "Narrator", "text": "In a world shrouded by dark shadows, one hero rises."},
            {"speaker": "Hero", "emotion": "Determined", "text": "I will never surrender!"}
        ]
    }
    result_res = test_client.post("/api/browser-bridge/command-result", json=res_payload)
    assert result_res.status_code == 200

    # 5. Verify command status
    status_res = test_client.get(f"/api/browser-bridge/command-status/{cmd_id}")
    assert status_res.status_code == 200
    cmd = status_res.json()["command"]
    assert cmd["status"] == "COMPLETED"
    assert cmd["text"] == sample_text
    assert len(cmd["dialogue_segments"]) == 2


def test_browser_bridge_vision_inspection_lifecycle(test_client, sample_project):
    """Verify queueing multimodal vision inspection with asset reference, polling, and provenance persistence."""
    project_id, workspace = sample_project

    # 1. Create and import an asset
    img = Image.new("RGB", (100, 100), color=(20, 200, 150))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64_data = base64.b64encode(buf.getvalue()).decode("ascii")

    import_res = test_client.post("/api/browser-bridge/import-asset", json={
        "provider_id": "meta_ai",
        "source_url": "https://sample.meta.ai/vision_sample.png",
        "prompt": "Cyber samurai standing in rain",
        "project_id": project_id,
        "data_base64": b64_data,
        "mime_type": "image/png",
    })
    assert import_res.status_code == 200
    asset_id = import_res.json()["asset_id"]

    # 2. Queue vision inspection on the asset
    inspect_res = test_client.post("/api/browser-bridge/inspect-image", json={
        "provider_id": "gemini",
        "asset_id": asset_id,
        "prompt": "Inspect this comic panel for anatomy, limbs, and stray text.",
        "project_id": project_id,
    })
    assert inspect_res.status_code == 200
    inspect_data = inspect_res.json()
    assert inspect_data["success"] is True
    cmd_id = inspect_data["command_id"]

    # 3. Poll command
    poll_res = test_client.get("/api/browser-bridge/poll-commands")
    assert poll_res.status_code == 200
    poll_cmds = poll_res.json()["commands"]
    assert any(c["id"] == cmd_id for c in poll_cmds)
    polled = next(c for c in poll_cmds if c["id"] == cmd_id)
    assert polled["type"] == "EXECUTE_VISION_INSPECT"
    assert polled["modality"] == "vision"
    assert polled["assetId"] == asset_id
    assert polled["referenceImageBase64"] is not None
    assert len(polled["referenceImageBase64"]) > 50

    # 4. Step update
    step_res = test_client.post("/api/browser-bridge/command-step", json={
        "command_id": cmd_id,
        "step": "Pasting image and typing critique prompt into Google Gemini...",
        "status": "RUNNING",
    })
    assert step_res.status_code == 200

    # 5. Complete inspection with PASS verdict
    critique_text = "Analysis:\n- Hands & Limbs: Both hands clearly rendered with 5 fingers each.\n- Lighting: Consistent neon rim lights.\nVERDICT: PASS"
    result_res = test_client.post("/api/browser-bridge/command-result", json={
        "command_id": cmd_id,
        "success": True,
        "provider_id": "gemini",
        "asset_id": asset_id,
        "verdict": "PASS",
        "defects": [],
        "text": critique_text,
    })
    assert result_res.status_code == 200

    # 6. Verify command status
    status_res = test_client.get(f"/api/browser-bridge/command-status/{cmd_id}")
    assert status_res.status_code == 200
    cmd_stat = status_res.json()["command"]
    assert cmd_stat["status"] == "COMPLETED"
    assert cmd_stat["verdict"] == "PASS"
    assert cmd_stat["defects"] == []

    # 7. Verify AssetRecord provenance in database
    with SessionLocal() as db:
        rec = db.query(AssetRecord).filter(AssetRecord.id == asset_id).first()
        assert rec is not None
        prov = rec.provenance or {}
        assert "vision_review" in prov
        vr = prov["vision_review"]
        assert vr["verdict"] == "PASS"
        assert vr["provider"] == "gemini"
        assert vr["defects"] == []
        assert "PASS" in vr["critique"]

    # 8. Verify recent-assets endpoint returns the vision_review badge
    recent_res = test_client.get("/api/browser-bridge/recent-assets")
    assert recent_res.status_code == 200
    recent_assets = recent_res.json()["assets"]
    matched = next((a for a in recent_assets if a["id"] == asset_id), None)
    assert matched is not None
    assert matched["vision_review"] is not None
    assert matched["vision_review"]["verdict"] == "PASS"


def test_browser_bridge_vision_defects_and_fallback(test_client, sample_project):
    """Verify inspection with defects detected and fallback to latest asset when asset_id is omitted."""
    project_id, workspace = sample_project

    # 1. Create an asset to be the latest
    img = Image.new("RGB", (80, 80), color=(255, 50, 50))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64_data = base64.b64encode(buf.getvalue()).decode("ascii")

    import_res = test_client.post("/api/browser-bridge/import-asset", json={
        "provider_id": "meta_ai",
        "source_url": "https://sample.meta.ai/defect_sample.png",
        "prompt": "Distorted monster scene",
        "project_id": project_id,
        "data_base64": b64_data,
        "mime_type": "image/png",
    })
    assert import_res.status_code == 200
    asset_id = import_res.json()["asset_id"]

    # 2. Queue inspection WITHOUT passing asset_id (triggers fallback to latest asset)
    inspect_res = test_client.post("/api/browser-bridge/inspect-image", json={
        "provider_id": "chatgpt",
        "prompt": "Audit for anatomical defects.",
    })
    assert inspect_res.status_code == 200
    inspect_data = inspect_res.json()
    assert inspect_data["success"] is True
    cmd_id = inspect_data["command_id"]

    # 3. Poll command and check fallback resolved
    poll_res = test_client.get("/api/browser-bridge/poll-commands")
    assert poll_res.status_code == 200
    poll_cmds = poll_res.json()["commands"]
    polled = next(c for c in poll_cmds if c["id"] == cmd_id)
    assert polled["assetId"] == asset_id
    assert polled["referenceImageBase64"] is not None

    # 4. Report DEFECTS result
    defects = ["Extra 6th finger on left hand", "Distorted facial profile", "Gibberish stray text in corner"]
    critique_text = "Issues found:\n- Extra 6th finger on left hand\n- Distorted facial profile\n- Gibberish stray text in corner\nVERDICT: DEFECTS"
    result_res = test_client.post("/api/browser-bridge/command-result", json={
        "command_id": cmd_id,
        "success": True,
        "provider_id": "chatgpt",
        "asset_id": asset_id,
        "verdict": "DEFECTS",
        "defects": defects,
        "text": critique_text,
    })
    assert result_res.status_code == 200

    # 5. Check provenance
    with SessionLocal() as db:
        rec = db.query(AssetRecord).filter(AssetRecord.id == asset_id).first()
        assert rec is not None
        prov = rec.provenance or {}
        vr = prov.get("vision_review", {})
        assert vr.get("verdict") == "DEFECTS"
        assert len(vr.get("defects", [])) == 3
        assert "Extra 6th finger on left hand" in vr["defects"]


def test_browser_bridge_video_generation_lifecycle(test_client, sample_project):
    """Verify video generation queueing, polling, progress steps, video blob ingestion, and streaming playback."""
    project_id, workspace = sample_project

    # 1. Queue video generation
    video_req = {
        "provider_id": "google_flow",
        "prompt": "Cyber samurai dashing through neon rain",
        "aspect_ratio": "16:9",
        "motion_intensity": "normal",
        "camera_motion": "dolly_in",
        "project_id": project_id,
    }
    res = test_client.post("/api/browser-bridge/execute-video", json=video_req)
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    cmd_id = data["command_id"]
    assert data["status"] == "QUEUED"

    # 2. Extension polls command
    poll_res = test_client.get("/api/browser-bridge/poll-commands")
    assert poll_res.status_code == 200
    poll_cmds = poll_res.json()["commands"]
    assert any(c["id"] == cmd_id for c in poll_cmds)
    polled = next(c for c in poll_cmds if c["id"] == cmd_id)
    assert polled["type"] == "EXECUTE_VIDEO_AUTOMATED"
    assert polled["modality"] == "video"
    assert polled["providerId"] == "google_flow"
    assert "dolly_in" in polled["engineeredPrompt"]

    # 3. Report render step
    step_res = test_client.post("/api/browser-bridge/command-step", json={
        "command_id": cmd_id,
        "step": "⏳ Video rendering in Google Flow... (32s elapsed)",
        "status": "RUNNING",
    })
    assert step_res.status_code == 200

    # 4. Report completed video result with dummy MP4 bytes
    fake_mp4_bytes = b"\x00\x00\x00\x1cftypisom\x00\x00\x02\x00isomiso2mp41\x00\x00\x00\x08free" + b"\x00" * 100
    b64_video = base64.b64encode(fake_mp4_bytes).decode("ascii")

    result_res = test_client.post("/api/browser-bridge/command-result", json={
        "command_id": cmd_id,
        "success": True,
        "provider_id": "google_flow",
        "videos": [{
            "sourceUrl": "blob:https://labs.google/vid_12345",
            "prompt": "Cyber samurai dashing through neon rain",
            "projectId": project_id,
            "dataBase64": b64_video,
            "mimeType": "video/mp4",
            "durationSeconds": 5.0,
            "width": 1280,
            "height": 720,
        }],
    })
    assert result_res.status_code == 200
    result_data = result_res.json()
    assert len(result_data["imported_videos"]) == 1
    vid_asset = result_data["imported_videos"][0]
    asset_id = vid_asset["asset_id"]
    assert vid_asset["duration"] == 5.0

    # 5. Check command status
    status_res = test_client.get(f"/api/browser-bridge/command-status/{cmd_id}")
    assert status_res.status_code == 200
    cmd_stat = status_res.json()["command"]
    assert cmd_stat["status"] == "COMPLETED"
    assert len(cmd_stat["imported_videos"]) == 1

    # 6. Verify streaming video endpoint
    stream_res = test_client.get(f"/api/browser-bridge/assets/{asset_id}/video")
    assert stream_res.status_code == 200
    assert stream_res.headers["content-type"] == "video/mp4"
    assert len(stream_res.content) == len(fake_mp4_bytes)

    # 7. Verify recent-assets endpoint returns video with asset_type='video'
    recent_res = test_client.get("/api/browser-bridge/recent-assets")
    assert recent_res.status_code == 200
    recent_data = recent_res.json()
    matching_vid = next((a for a in recent_data["assets"] if a["id"] == asset_id), None)
    assert matching_vid is not None
    assert matching_vid["asset_type"] == "video"
    assert matching_vid["duration"] == 5.0
    assert f"/api/browser-bridge/assets/{asset_id}/video" in matching_vid["url"]





@pytest.mark.asyncio
async def test_browser_bridge_studio_team_backend():
    """Verify Studio Team WebBridgeBackend queues text command, awaits scraping, and returns zero-cost BrainResult."""
    import asyncio
    from decimal import Decimal
    from engine.studio_team.backends.web_bridge import WebBridgeBackend
    from engine.studio_team.schemas import Backend, BrainProfile, BrainRequest, BrainTarget, Tier
    from engine.api.routers.browser_bridge import state_manager

    backend = WebBridgeBackend(timeout_seconds=3.0)
    target = BrainTarget(backend=Backend.WEB_BRIDGE, model="chatgpt")
    profile = BrainProfile(
        agent_id="screenwriter",
        tier=Tier.T1,
        targets=[target],
        allow_cloud=False,
    )
    req = BrainRequest(
        agent_id="screenwriter",
        prompt="Write a gripping cold open for a sci-fi thriller",
    )

    # Launch background simulator that completes the command
    async def simulate_extension_response():
        await asyncio.sleep(0.1)
        if state_manager.command_queue:
            cmd = state_manager.command_queue[-1]
            cmd_id = cmd["id"]
            cmd["status"] = "COMPLETED"
            cmd["markdown"] = "EXT. ICE CANYON - DUSK\n\nA lone rover treks across the frozen landscape."
            cmd["text"] = cmd["markdown"]
            state_manager.command_history[cmd_id] = cmd

    asyncio.create_task(simulate_extension_response())

    result = await backend.complete(target, profile, req)
    assert result.backend == Backend.WEB_BRIDGE
    assert result.model == "chatgpt"
    assert "EXT. ICE CANYON" in result.text
    assert result.cost_usd == Decimal("0.0")
    assert result.tokens_in > 0
    assert result.tokens_out > 0
    assert result.latency_ms >= 0


def test_browser_bridge_frontier_script_director(test_client, monkeypatch):
    """Verify Script Director frontier collaboration route and screenplay generation."""
    from engine.script_director import frontier

    # 1. Test fallback when browser extension is absent or times out (instant fallback)
    monkeypatch.setattr(frontier, "execute_frontier_text_sync", lambda *args, **kwargs: None)

    collab_req = {
        "raw_copy": "A lone cyborg warrior defends an abandoned power grid in the desert.",
        "target_format": "cinematic_short_film",
        "genre": "cyberpunk",
        "target_duration_s": 30.0,
        "use_frontier": True,
        "frontier_provider": "chatgpt",
    }
    res = test_client.post("/api/script-director/collaborate-frontier", json=collab_req)
    assert res.status_code == 200
    pkg = res.json()
    assert pkg["treatment"]["title"] != ""
    assert len(pkg["treatment"]["characters"]) >= 1
    assert len(pkg["screenplay"]["scenes"]) >= 1

    # 2. Test with mock frontier AI response
    from engine.script_director.director import DirectorAgent
    from engine.script_director.models import RawCopyInput, TargetFormat

    director = DirectorAgent()
    raw_input = RawCopyInput(
        raw_copy="A lone cyborg warrior defends an abandoned power grid in the desert.",
        target_format=TargetFormat.CINEMATIC_SHORT_FILM,
        genre="cyberpunk",
        target_duration_s=30.0,
    )
    brief = director.create_brief(raw_input)

    mock_treatment_json = json.dumps({
        "title": "Desert Grid Protocol",
        "logline": "A lone cyborg holds the line.",
        "dramatic_premise": "High tension standoff at a decaying solar array.",
        "theme_statement": "Duty above survival.",
        "characters": [
            {
                "id": "char_kai",
                "name": "Kai",
                "role": "protagonist",
                "visual_signature": "Chrome prosthetic arm",
                "want": "Hold the line",
                "need": "Accept his mortality",
                "fatal_flaw": "Unwillingness to retreat",
            }
        ],
        "narrative_beats": [
            {"beat_number": 1, "name": "Defense", "action_summary": "Defending line.", "emotional_charge": 9}
        ],
    })

    monkeypatch.setattr(frontier, "execute_frontier_text_sync", lambda *args, **kwargs: mock_treatment_json)
    treatment = frontier.generate_frontier_treatment(brief, raw_input, provider="chatgpt")
    assert treatment is not None
    assert treatment.title == "Desert Grid Protocol"
    assert len(treatment.characters) == 1

    mock_screenplay_json = json.dumps({
        "title": "Desert Grid Protocol",
        "scenes": [
            {
                "scene_number": 1,
                "slugline": "EXT. MOJAVE POWER GRID - SUNSET",
                "setting": "Towering ceramic transformers cast sharp geometric shadows.",
                "action": "KAI (chrome arm with glowing conduits) reloads his plasma pulse rifle.",
                "character": "Kai",
                "dialogue": "Grid stays online until the civilian convoy clears the perimeter.",
                "micro_expression": "Pupils contract against glare, jaw locks tight.",
                "sfx": "Low 60Hz electromagnetic hum",
            }
        ]
    })

    monkeypatch.setattr(frontier, "execute_frontier_text_sync", lambda *args, **kwargs: mock_screenplay_json)

    screenplay = frontier.generate_frontier_screenplay(treatment, brief, provider="chatgpt")
    assert screenplay is not None
    assert screenplay.title == "Desert Grid Protocol"
    assert len(screenplay.scenes) == 1
    assert screenplay.scenes[0].slugline == "EXT. MOJAVE POWER GRID - SUNSET"
    assert any("convoy clears" in el.content for el in screenplay.scenes[0].elements)


@pytest.mark.asyncio
async def test_browser_bridge_frontier_vision_judge(monkeypatch):
    """Verify WebBridgeVisionJudge implements Judge protocol and communicates with browser bridge."""
    import asyncio
    from engine.original.judges import WebBridgeVisionJudge
    from engine.api.routers.browser_bridge import state_manager

    judge = WebBridgeVisionJudge(name="test-web-judge", timeout_s=3.0)
    assert judge.name == "test-web-judge"

    fake_image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 50

    stop_event = asyncio.Event()

    async def simulate_inspection_response():
        while not stop_event.is_set():
            await asyncio.sleep(0.05)
            for cmd in list(state_manager.command_queue):
                if cmd.get("status") == "QUEUED":
                    cmd_id = cmd["id"]
                    cmd["status"] = "COMPLETED"
                    cmd["markdown"] = "CAMERA: looks_up\nPEOPLE: 1\nACTIONS: running\nEVIDENCE: Subject running toward camera."
                    cmd["text"] = cmd["markdown"]
                    state_manager.command_history[cmd_id] = cmd

    task = asyncio.create_task(simulate_inspection_response())
    try:
        reply = await judge.ask(fake_image_bytes, "Describe camera angle and actions")
        assert "looks_up" in reply

        answer = await judge.read(fake_image_bytes, ["running", "standing"])
        assert answer.ok is True
        assert answer.camera == "looks_up"
        assert answer.people == 1
    finally:
        stop_event.set()
        task.cancel()


def test_browser_bridge_open_tab_endpoint(test_client):
    """Verify POST /api/browser-bridge/open-tab queues an OPEN_TAB command."""
    from engine.api.routers.browser_bridge import state_manager

    # Clear queue
    state_manager.command_queue.clear()

    resp = test_client.post(
        "/api/browser-bridge/open-tab",
        json={"provider_id": "google_flow"}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["provider_id"] == "google_flow"
    assert "flow.google.com" in data["url"]

    # Verify command is queued in state manager
    assert len(state_manager.command_queue) == 1
    cmd = state_manager.command_queue[0]
    assert cmd["type"] == "OPEN_TAB"
    assert cmd["providerId"] == "google_flow"


def test_frontier_vertical_reel_pipeline(tmp_path, monkeypatch):
    """Verify Frontier vertical Reel spec generation and assembly."""
    from tools.reels.frontier_reel import generate_frontier_reel_spec, build_frontier_reel

    # Generate spec with fast timeout for unit tests
    spec = generate_frontier_reel_spec(
        topic="Neon Ronin in Tokyo rain",
        provider="chatgpt",
        scenes_count=2,
        timeout_sec=0.1,
    )
    assert spec is not None
    assert "scenes" in spec
    assert len(spec["scenes"]) >= 2
    assert "hook" in spec

    # Build reel in tmp_path
    out_file = build_frontier_reel(spec, out_dir=tmp_path, video_provider="google_flow")
    assert out_file.exists()
    assert out_file.stat().st_size > 0
    assert out_file.name.endswith(".mp4")

    # Verify companion files exist
    reel_dir = tmp_path / spec["slug"]
    assert (reel_dir / f"{spec['slug']}.ass").exists()
    assert (reel_dir / "spec.json").exists()


def test_saved_selectors_persistence_and_merge(test_client):
    """Verify saved custom selectors persist per provider and merge into queued commands."""
    # 1. Save custom selectors for claude
    resp = test_client.post(
        "/api/browser-bridge/selectors",
        json={
            "provider_id": "claude",
            "selectors": {
                "input": "div.ProseMirror",
                "submit": "button[aria-label='Send message']",
                "responseContainer": ".font-claude-response",
            },
        },
    )
    assert resp.status_code == 200
    assert resp.json()["selectors"]["input"] == "div.ProseMirror"

    # 2. Fetch saved selectors
    get_resp = test_client.get("/api/browser-bridge/selectors?provider_id=claude")
    assert get_resp.status_code == 200
    assert get_resp.json()["selectors"]["submit"] == "button[aria-label='Send message']"

    # 3. Execute text command without inline selectors -> merges saved ones + forwards reset_session
    exec_resp = test_client.post(
        "/api/browser-bridge/execute-automated",
        json={
            "provider_id": "claude",
            "prompt": "Write a tight 3-line noir monologue",
            "modality": "text",
            "reset_session": True,
        },
    )
    assert exec_resp.status_code == 200
    cmd_id = exec_resp.json()["command_id"]
    status_resp = test_client.get(f"/api/browser-bridge/command-status/{cmd_id}")
    cmd = status_resp.json()["command"]
    assert cmd["resetSession"] is True
    assert cmd["customSelectors"]["input"] == "div.ProseMirror"
    assert cmd["customSelectors"]["responseContainer"] == ".font-claude-response"

    # 4. Delete saved selectors
    del_resp = test_client.delete("/api/browser-bridge/selectors/claude")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True


def test_sync_tabs_and_claude_provider_status(test_client):
    """Verify /sync-tabs updates live provider isOpen/url state including Claude and VideoFX."""
    sync_resp = test_client.post(
        "/api/browser-bridge/sync-tabs",
        json={
            "providers": {
                "claude": {"isOpen": True, "url": "https://claude.ai/chat/abc"},
                "google_flow": {"isOpen": True, "url": "https://labs.google/fx/tools/video-fx"},
                "meta_ai": {"isOpen": False},
            }
        },
    )
    assert sync_resp.status_code == 200

    status_resp = test_client.get("/api/browser-bridge/status")
    providers = status_resp.json()["providers"]
    assert "claude" in providers
    assert providers["claude"]["isOpen"] is True
    assert providers["claude"]["url"] == "https://claude.ai/chat/abc"
    assert providers["google_flow"]["isOpen"] is True
    assert providers["meta_ai"]["isOpen"] is False


def test_command_step_terminal_guard_and_stale_reconciliation(test_client):
    """Verify late steps after terminal status are ignored and hung commands fail closed after 300s."""
    from datetime import datetime, timedelta, timezone
    from engine.api.routers.browser_bridge import state_manager

    exec_resp = test_client.post(
        "/api/browser-bridge/execute-automated",
        json={"provider_id": "chatgpt", "prompt": "Say hello", "modality": "text"},
    )
    cmd_id = exec_resp.json()["command_id"]

    # Complete command
    res_resp = test_client.post(
        "/api/browser-bridge/command-result",
        json={"command_id": cmd_id, "success": True, "text": "hello"},
    )
    assert res_resp.status_code == 200
    steps_before = list(state_manager.command_history[cmd_id]["steps"])

    # Late RUNNING step must not append or revert status
    test_client.post(
        "/api/browser-bridge/command-step",
        json={"command_id": cmd_id, "step": "Late ghost step", "status": "RUNNING"},
    )
    assert state_manager.command_history[cmd_id]["status"] == "COMPLETED"
    assert state_manager.command_history[cmd_id]["steps"] == steps_before

    # Stale RUNNING command > 300s old reconciles to FAILED
    stale_id = "stale-cmd-test"
    state_manager.command_history[stale_id] = {
        "id": stale_id,
        "status": "RUNNING",
        "steps": ["Started"],
        "createdAt": (datetime.now(timezone.utc) - timedelta(seconds=350)).isoformat(),
    }
    stale_resp = test_client.get(f"/api/browser-bridge/command-status/{stale_id}")
    assert stale_resp.status_code == 200
    stale_cmd = stale_resp.json()["command"]
    assert stale_cmd["status"] == "FAILED"
    assert "COMMAND_STALE_TIMEOUT" in stale_cmd["error"]


@pytest.mark.asyncio
async def test_gpu_slot_non_comfyui_evicts_and_waits(monkeypatch):
    """Verify non-ComfyUI GPU acquisition evicts ComfyUI+Ollama and polls VRAM barrier."""
    from engine.system.resources import SystemResourceManager

    mgr = SystemResourceManager()
    calls = {"free_comfy": 0, "evict_ollama": 0, "checks": 0}

    async def fake_free_comfy():
        calls["free_comfy"] += 1

    async def fake_evict_ollama(models=None):
        calls["evict_ollama"] += 1
        return True

    async def fake_ollama_runtime():
        return {"online": True, "total_ollama_vram_mb": 6500.0, "models": [{"name": "qwen3.5:9b"}]}

    def fake_can_admit(required_vram_mb=0.0, is_comfyui=False):
        calls["checks"] += 1
        # Simulate WDDM freeing VRAM on the 3rd admission check after eviction
        if calls["checks"] >= 3:
            return True, "Admitted"
        return False, "Insufficient GPU VRAM"

    monkeypatch.setattr(mgr, "_try_free_comfyui_cache", fake_free_comfy)
    monkeypatch.setattr(mgr, "_try_evict_ollama", fake_evict_ollama)
    monkeypatch.setattr(mgr, "get_ollama_runtime", fake_ollama_runtime)
    monkeypatch.setattr(mgr, "can_admit_gpu_job", fake_can_admit)

    ok = await mgr.acquire_gpu_slot("job_audio_1", required_vram_mb=4000.0, is_comfyui=False)
    assert ok is True
    assert calls["free_comfy"] == 1
    assert calls["evict_ollama"] == 1
    assert calls["checks"] == 3
    await mgr.release_gpu_slot("job_audio_1")


def test_command_sse_stream_and_long_poll_wakeup(test_client):
    """Verify SSE /command-stream pushes live completed command and poll-commands drains cleanly."""
    from engine.api.routers.browser_bridge import state_manager

    state_manager.command_queue.clear()
    exec_resp = test_client.post(
        "/api/browser-bridge/execute-automated",
        json={"provider_id": "chatgpt", "prompt": "Fast SSE test", "modality": "text"},
    )
    cmd_id = exec_resp.json()["command_id"]

    poll_resp = test_client.get("/api/browser-bridge/poll-commands?wait_s=0")
    assert poll_resp.status_code == 200
    assert any(c["id"] == cmd_id for c in poll_resp.json()["commands"])

    test_client.post(
        "/api/browser-bridge/command-result",
        json={"command_id": cmd_id, "success": True, "text": "instant response"},
    )

    with test_client.stream("GET", f"/api/browser-bridge/command-stream/{cmd_id}") as stream_resp:
        assert stream_resp.status_code == 200
        body = "".join(stream_resp.iter_text())
        assert '"status": "COMPLETED"' in body
        assert "instant response" in body


@pytest.mark.asyncio
async def test_command_result_imports_before_marking_completed(monkeypatch):
    """Verify record_command_result populates imported_assets BEFORE status becomes COMPLETED."""
    import asyncio
    import time
    from engine.api.routers import browser_bridge

    state_manager = browser_bridge.state_manager
    cmd_id = "race-check-cmd-1"
    state_manager.command_history[cmd_id] = {
        "id": cmd_id,
        "type": "EXECUTE_AUTOMATED",
        "providerId": "gemini",
        "rawPrompt": "Draw wizard",
        "projectId": "default",
        "status": "RUNNING",
        "steps": ["Started"],
    }

    observed_statuses_during_import: list[str] = []

    def slow_import(req):
        # Capture command status while asset import is still running
        observed_statuses_during_import.append(str(state_manager.command_history[cmd_id]["status"]))
        time.sleep(0.05)
        return {"asset_id": "asset-race-1", "url": "/assets/asset-race-1", "provider_id": req.provider_id}

    monkeypatch.setattr(browser_bridge, "import_browser_asset", slow_import)

    payload = browser_bridge.CommandResultPayload(
        command_id=cmd_id,
        success=True,
        provider_id="gemini",
        images=[{"sourceUrl": "https://example.com/gen.png", "width": 1024, "height": 1024}],
    )

    waiter_task = asyncio.create_task(state_manager.wait_for_command(cmd_id, timeout_seconds=5.0))
    await asyncio.sleep(0.01)
    await asyncio.to_thread(browser_bridge.record_command_result, payload)
    waited_cmd = await waiter_task

    assert observed_statuses_during_import == ["RUNNING"]
    assert waited_cmd is not None
    assert waited_cmd["status"] == "COMPLETED"
    assert len(waited_cmd["imported_assets"]) == 1
    assert waited_cmd["imported_assets"][0]["asset_id"] == "asset-race-1"


def test_youtube_upload_extension_safety_and_lifecycle(test_client, tmp_path):
    """Verify YouTube Studio browser-extension upload queue, safety gates, and result persistence."""
    video_file = tmp_path / "episode_01.mp4"
    video_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 128)
    thumb_file = tmp_path / "thumb.png"
    Image.new("RGB", (64, 36), color=(10, 20, 30)).save(thumb_file, format="PNG")

    # 1. Public without confirm_public=true MUST be rejected (403)
    res_block = test_client.post("/api/browser-bridge/youtube-upload", json={
        "video_path": str(video_file),
        "title": "Test Video",
        "made_for_kids": False,
        "visibility": "public",
        "confirm_public": False,
    })
    assert res_block.status_code == 403
    assert "CONFIRM_PUBLIC_REQUIRED" in res_block.json()["detail"]

    # 2. Schedule without confirm_public=true MUST be rejected (403)
    res_sched = test_client.post("/api/browser-bridge/youtube-upload", json={
        "video_path": str(video_file),
        "title": "Scheduled Video",
        "made_for_kids": False,
        "visibility": "schedule",
    })
    assert res_sched.status_code == 403

    # 3. Missing video file MUST be rejected (404)
    res_missing = test_client.post("/api/browser-bridge/youtube-upload", json={
        "video_path": str(tmp_path / "does_not_exist.mp4"),
        "title": "Missing",
        "made_for_kids": False,
        "visibility": "private",
    })
    assert res_missing.status_code == 404

    # 4. Valid private upload queues EXECUTE_YOUTUBE_UPLOAD with camelCase fields & fitted tags
    res_ok = test_client.post("/api/browser-bridge/youtube-upload", json={
        "video_path": str(video_file),
        "thumbnail_path": str(thumb_file),
        "channel_id": "UC12345678901234567890",
        "channel_handle": "@testchannel",
        "title": "My Generated Episode #1",
        "description": "Full recap episode.",
        "tags": ["manhua", "recap", "a" * 500],
        "made_for_kids": False,
        "altered_content": True,
        "visibility": "private",
    })
    assert res_ok.status_code == 200
    cmd_id = res_ok.json()["command_id"]

    # 5. Extension polls and receives exact payload
    poll_res = test_client.get("/api/browser-bridge/poll-commands")
    assert poll_res.status_code == 200
    cmd = next(c for c in poll_res.json()["commands"] if c["id"] == cmd_id)
    assert cmd["type"] == "EXECUTE_YOUTUBE_UPLOAD"
    assert cmd["videoPath"] == str(video_file.resolve())
    assert cmd["thumbnailPath"] == str(thumb_file.resolve())
    assert cmd["channelId"] == "UC12345678901234567890"
    assert cmd["madeForKids"] is False
    assert cmd["alteredContent"] is True
    assert cmd["tags"] == ["manhua", "recap"]

    # 6. Extension reports completion with YouTube URL
    res_done = test_client.post("/api/browser-bridge/command-result", json={
        "command_id": cmd_id,
        "success": True,
        "provider_id": "youtube_studio",
        "youtube_result": {
            "success": True,
            "videoUrl": "https://youtu.be/dQw4w9WgXcQ",
            "videoId": "dQw4w9WgXcQ",
            "channelId": "UC12345678901234567890",
            "channelName": "Test Channel",
            "visibility": "private",
        },
    })
    assert res_done.status_code == 200

    status_res = test_client.get(f"/api/browser-bridge/command-status/{cmd_id}")
    assert status_res.status_code == 200
    saved = status_res.json()["command"]
    assert saved["status"] == "COMPLETED"
    assert saved["video_url"] == "https://youtu.be/dQw4w9WgXcQ"
    assert saved["video_id"] == "dQw4w9WgXcQ"

    # 7. Detect channel endpoint queues YOUTUBE_DETECT_CHANNEL
    det_res = test_client.post("/api/browser-bridge/youtube-detect-channel")
    assert det_res.status_code == 200
    det_id = det_res.json()["command_id"]
    poll2 = test_client.get("/api/browser-bridge/poll-commands")
    assert any(c["id"] == det_id and c["type"] == "YOUTUBE_DETECT_CHANNEL" for c in poll2.json()["commands"])

    # 8. Confirm MCP tools are registered
    assert registry.get_tool("panelflow_browser_bridge_youtube_upload") is not None
    assert registry.get_tool("panelflow_browser_bridge_youtube_detect_channel") is not None


def test_youtube_upload_profile_filtered_polling(test_client, tmp_path):
    """Profile-targeted uploads must only be claimed by the matching Chrome profile."""
    from engine.api.routers.browser_bridge import state_manager

    state_manager.command_queue.clear()
    state_manager.pending_cancels.clear()
    state_manager.connected_profiles.clear()

    video_a = tmp_path / "stickman.mp4"
    video_b = tmp_path / "recap.mp4"
    video_a.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    video_b.write_bytes(b"\x00\x00\x00\x18ftypmp42")

    res_a = test_client.post("/api/browser-bridge/youtube-upload", json={
        "video_path": str(video_a),
        "title": "Stickman Ep 1",
        "made_for_kids": False,
        "profile_id": "Account_A",
        "channel_id": "UC_STICKMAN_1",
        "visibility": "private",
    })
    assert res_a.status_code == 200
    assert res_a.json()["profile_id"] == "account_a"
    cmd_a = res_a.json()["command_id"]

    res_b = test_client.post("/api/browser-bridge/youtube-upload", json={
        "video_path": str(video_b),
        "title": "Recap Ep 1",
        "made_for_kids": False,
        "profile_id": "account_b",
        "channel_id": "UC_RECAP_1",
        "visibility": "private",
    })
    assert res_b.status_code == 200
    cmd_b = res_b.json()["command_id"]

    # Unrelated profile_c sees neither command
    poll_c = test_client.get("/api/browser-bridge/poll-commands?profile_id=account_c")
    assert poll_c.status_code == 200
    assert poll_c.json()["commands"] == []

    # Untargeted poller must not steal profile-targeted uploads
    poll_none = test_client.get("/api/browser-bridge/poll-commands")
    assert poll_none.status_code == 200
    assert poll_none.json()["commands"] == []

    # Profile B claims ONLY its own command; Profile A's stays queued
    poll_b = test_client.get("/api/browser-bridge/poll-commands?profile_id=ACCOUNT_B")
    assert poll_b.status_code == 200
    ids_b = [c["id"] for c in poll_b.json()["commands"]]
    assert ids_b == [cmd_b]
    assert poll_b.json()["commands"][0]["targetProfileId"] == "account_b"

    # Profile A claims ONLY its own command
    poll_a = test_client.get("/api/browser-bridge/poll-commands?profile_id=account_a")
    assert poll_a.status_code == 200
    ids_a = [c["id"] for c in poll_a.json()["commands"]]
    assert ids_a == [cmd_a]

    # /status lists active connected profiles
    st = test_client.get("/api/browser-bridge/status").json()
    assert set(["account_a", "account_b", "account_c"]).issubset(set(st["active_profiles"]))

    # Profile-filtered detect-channel
    det = test_client.post("/api/browser-bridge/youtube-detect-channel?profile_id=account_b")
    assert det.status_code == 200
    assert det.json()["profile_id"] == "account_b"
    det_id = det.json()["command_id"]
    assert test_client.get("/api/browser-bridge/poll-commands?profile_id=account_a").json()["commands"] == []
    det_b = test_client.get("/api/browser-bridge/poll-commands?profile_id=account_b").json()["commands"]
    assert [c["id"] for c in det_b] == [det_id]

    # Profile-filtered Google Flow video generation
    vid_a = test_client.post("/api/browser-bridge/execute-video", json={
        "provider_id": "google_flow",
        "profile_id": "account_a",
        "prompt": "vertical 9:16 stickman waving happily",
        "aspect_ratio": "9:16",
        "flow_mode": "text_to_video",
    })
    assert vid_a.status_code == 200
    assert vid_a.json()["profile_id"] == "account_a"
    vid_id = vid_a.json()["command_id"]
    assert test_client.get("/api/browser-bridge/poll-commands?profile_id=account_b").json()["commands"] == []
    got_a = test_client.get("/api/browser-bridge/poll-commands?profile_id=account_a").json()["commands"]
    assert [c["id"] for c in got_a] == [vid_id]


def test_auto_profile_channel_learning_and_flow_round_robin(test_client, tmp_path):
    """Auto-discovered profiles route YouTube uploads by channel_id and skip rate-limited Flow profiles."""
    from engine.api.routers.browser_bridge import state_manager

    state_manager.command_queue.clear()
    state_manager.pending_cancels.clear()
    state_manager.connected_profiles.clear()
    state_manager.profile_registry.clear()
    state_manager.channel_to_profile.clear()
    state_manager._flow_rr_index = 0

    # Two auto-ID profiles report their open YouTube channels and Google Flow tabs
    test_client.post("/api/browser-bridge/sync-tabs", json={
        "profile_id": "prof_1111aaaa",
        "youtube_channel_ids": ["UC_ALPHA_1", "UC_ALPHA_2"],
        "google_flow_open": True,
        "providers": {"google_flow": {"isOpen": True}},
    })
    test_client.post("/api/browser-bridge/sync-tabs", json={
        "profile_id": "prof_2222bbbb",
        "youtube_channel_ids": ["UC_BETA_1"],
        "google_flow_open": True,
        "providers": {"google_flow": {"isOpen": True}},
    })

    st = test_client.get("/api/browser-bridge/status").json()
    assert st["channel_to_profile"]["UC_ALPHA_2"] == "prof_1111aaaa"
    assert st["channel_to_profile"]["UC_BETA_1"] == "prof_2222bbbb"

    # Upload WITHOUT explicit profile_id auto-routes to prof_2222bbbb via learned channel_id
    mp4 = tmp_path / "auto.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    up = test_client.post("/api/browser-bridge/youtube-upload", json={
        "video_path": str(mp4),
        "title": "Auto Routed Short",
        "channel_id": "UC_BETA_1",
        "made_for_kids": False,
        "visibility": "private",
    })
    assert up.status_code == 200
    assert up.json()["profile_id"] == "prof_2222bbbb"
    assert up.json()["auto_routed_profile"] is True
    state_manager.command_queue.clear()

    # Round-robin across open healthy Google Flow profiles
    v1 = test_client.post("/api/browser-bridge/execute-video", json={
        "provider_id": "google_flow", "prompt": "shot 1", "aspect_ratio": "9:16",
    }).json()
    v2 = test_client.post("/api/browser-bridge/execute-video", json={
        "provider_id": "google_flow", "prompt": "shot 2", "aspect_ratio": "9:16",
    }).json()
    assert {v1["profile_id"], v2["profile_id"]} == {"prof_1111aaaa", "prof_2222bbbb"}

    # Simulate rate limit on prof_1111aaaa -> must ONLY cool down that profile, not prof_2222bbbb
    test_client.post("/api/browser-bridge/command-result", json={
        "command_id": v1["command_id"],
        "success": False,
        "provider_id": "google_flow",
        "rate_limited": True,
        "http_status": 429,
        "error": "Rate limit reached",
    })
    st2 = test_client.get("/api/browser-bridge/status").json()
    assert st2["profiles"]["prof_1111aaaa"]["google_flow_in_cooldown"] is True
    assert st2["profiles"]["prof_2222bbbb"]["google_flow_in_cooldown"] is False

    v3 = test_client.post("/api/browser-bridge/execute-video", json={
        "provider_id": "google_flow", "prompt": "shot 3", "aspect_ratio": "9:16",
    }).json()
    assert v3["profile_id"] == "prof_2222bbbb"






