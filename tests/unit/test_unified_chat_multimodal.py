"""Unit tests for multimodal Unified Chat: media upload, inline image/video gen, image & video analysis."""
from __future__ import annotations

import asyncio
import base64
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from engine.api.app import create_app
from engine.api.routers import browser_bridge
from engine.database.session import init_db
from engine.memory.media_analysis import build_video_contact_sheet


def _make_sample_png_bytes() -> bytes:
    img = np.zeros((64, 64, 3), dtype=np.uint8)
    img[:, :] = (30, 120, 220)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return bytes(buf)


def _make_sample_mp4(path: Path) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, 4.0, (128, 96))
    assert writer.isOpened()
    for i in range(6):
        frame = np.full((96, 128, 3), fill_value=(i * 35, 80, 180 - i * 20), dtype=np.uint8)
        writer.write(frame)
    writer.release()


def test_upload_and_analyze_image_and_video_in_chat(tmp_path: Path):
    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)

    # 1. Create thread
    t = client.post("/api/chat/threads", json={"title": "Multimodal Lab", "project_id": "mm-proj"}).json()["thread"]
    tid = t["id"]

    # 2. Upload PNG image via base64
    png_b64 = base64.b64encode(_make_sample_png_bytes()).decode("ascii")
    up_img = client.post(
        "/api/chat/media/upload-base64",
        json={"filename": "frame_check.png", "mime_type": "image/png", "data_base64": f"data:image/png;base64,{png_b64}"},
    )
    assert up_img.status_code == 200
    img_info = up_img.json()
    assert img_info["kind"] == "image"
    assert client.get(img_info["url"]).status_code == 200

    # 3. Create & upload real MP4 video
    mp4_path = tmp_path / "sample.mp4"
    _make_sample_mp4(mp4_path)
    sheet_bytes, meta = build_video_contact_sheet(mp4_path, num_frames=4)
    assert len(sheet_bytes) > 500
    assert meta["frames"] >= 4

    with mp4_path.open("rb") as fh:
        up_vid = client.post("/api/chat/media/upload", files={"file": ("sample.mp4", fh, "video/mp4")})
    assert up_vid.status_code == 200
    vid_info = up_vid.json()
    assert vid_info["kind"] == "video"
    assert client.get(vid_info["url"]).status_code == 200

    # 4. Run image_analysis & video_analysis via mocked browser bridge command completion
    async def _complete_queued(kind_label: str, text_reply: str):
        # Background helper waiting briefly for queued command in state_manager
        for _ in range(40):
            if browser_bridge.state_manager.command_queue:
                cmd = browser_bridge.state_manager.command_queue.pop(0)
                cid = cmd["id"]
                browser_bridge.state_manager.command_history[cid]["status"] = "COMPLETED"
                browser_bridge.state_manager.command_history[cid]["text"] = text_reply
                browser_bridge.state_manager.command_history[cid]["verdict"] = "PASS"
                browser_bridge.state_manager.command_history[cid]["providerId"] = "claude"
                browser_bridge.state_manager.notify_command(cid)
                return
            await asyncio.sleep(0.02)
        raise AssertionError(f"Timed out waiting for {kind_label} command in queue")

    import threading

    try:
        # Image analysis turn
        th1 = threading.Thread(target=lambda: asyncio.run(_complete_queued("img", "Sharp blue frame, clean lighting.")))
        th1.start()
        res_img = client.post(
            f"/api/chat/threads/{tid}/send",
            json={
                "prompt": "Check this uploaded frame",
                "provider_id": "claude",
                "modality": "image_analysis",
                "media_id": img_info["media_id"],
            },
        )
        th1.join(timeout=5)
        assert res_img.status_code == 200
        d_img = res_img.json()
        assert d_img["success"] is True
        assert d_img["user_turn"]["metadata"]["attachments"][0]["url"] == img_info["url"]
        assert "Sharp blue frame" in d_img["assistant_turn"]["content"]

        # Video analysis turn -> extracts contact sheet JPEG + telemetry + Vision analysis
        th2 = threading.Thread(target=lambda: asyncio.run(_complete_queued("vid", "Smooth 4-frame gradient progression.")))
        th2.start()
        res_vid = client.post(
            f"/api/chat/threads/{tid}/send",
            json={
                "prompt": "Analyze motion continuity",
                "provider_id": "claude",
                "modality": "video_analysis",
                "media_id": vid_info["media_id"],
            },
        )
        th2.join(timeout=5)
        assert res_vid.status_code == 200
        d_vid = res_vid.json()
        assert d_vid["success"] is True
        assert d_vid["user_turn"]["metadata"]["attachments"][0]["url"] == vid_info["url"]
        assert len(d_vid["assistant_turn"]["metadata"]["images"]) == 1
        sheet_url = d_vid["assistant_turn"]["metadata"]["images"][0]["url"]
        assert client.get(sheet_url).status_code == 200
        assert "Vision & Frame Analysis" in d_vid["assistant_turn"]["content"]
        assert "Signal Measurements" in d_vid["assistant_turn"]["content"]
    finally:
        browser_bridge.state_manager.command_queue.clear()


def test_text_chat_turn_preserves_generated_images_from_bridge():
    """When Gemini/ChatGPT generates an image during a normal Chat turn, metadata.images is preserved."""
    import threading
    from engine.memory.orchestrator import ChatOrchestrator

    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)
    t = client.post("/api/chat/threads", json={"title": "Chat Image Capture", "project_id": "mm-img"}).json()["thread"]
    tid = t["id"]

    async def _complete_text_with_image():
        for _ in range(40):
            if browser_bridge.state_manager.command_queue:
                cmd = browser_bridge.state_manager.command_queue.pop(0)
                cid = cmd["id"]
                browser_bridge.state_manager.command_history[cid]["status"] = "COMPLETED"
                browser_bridge.state_manager.command_history[cid]["text"] = "Here is your generated image."
                browser_bridge.state_manager.command_history[cid]["imported_assets"] = [
                    {"asset_id": "asset-img-99", "provider_id": "gemini", "width": 1024, "height": 1024}
                ]
                browser_bridge.state_manager.notify_command(cid)
                return
            await asyncio.sleep(0.02)
        raise AssertionError("Timed out waiting for text+image command")

    th = threading.Thread(target=lambda: asyncio.run(_complete_text_with_image()))
    th.start()
    try:
        resp = client.post(
            f"/api/chat/threads/{tid}/send",
            json={"prompt": "generate an image of a golden retriever", "provider_id": "gemini", "modality": "text"},
        )
        th.join(timeout=5)
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        imgs = data["assistant_turn"]["metadata"]["images"]
        assert len(imgs) == 1
        assert imgs[0]["url"] == "/api/browser-bridge/assets/asset-img-99/file"
    finally:
        browser_bridge.state_manager.command_queue.clear()


def test_meta_ai_multi_image_generation_and_chatgpt_gallery_ui():
    """Meta AI returning 4+ images preserves all assets; unified_chat.js renders ChatGPT-style split gallery."""
    import threading

    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)
    t = client.post("/api/chat/threads", json={"title": "Meta Multi Image", "project_id": "mm-meta"}).json()["thread"]
    tid = t["id"]

    async def _complete_meta_four_images():
        for _ in range(120):
            if browser_bridge.state_manager.command_queue:
                cmd = browser_bridge.state_manager.command_queue.pop(0)
                cid = cmd["id"]
                browser_bridge.state_manager.command_history[cid]["status"] = "COMPLETED"
                browser_bridge.state_manager.command_history[cid]["imported_assets"] = [
                    {"asset_id": f"meta-img-{i}", "provider_id": "meta_ai", "width": 1024, "height": 1024}
                    for i in range(4)
                ]
                browser_bridge.state_manager.notify_command(cid)
                return
            await asyncio.sleep(0.02)
        raise AssertionError("Timed out waiting for meta_ai image command")

    th = threading.Thread(target=lambda: asyncio.run(_complete_meta_four_images()))
    th.start()
    try:
        resp = client.post(
            f"/api/chat/threads/{tid}/send",
            json={"prompt": "Generate 4 anime cinematic frames", "provider_id": "meta_ai", "modality": "image"},
        )
        th.join(timeout=5)
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        imgs = data["assistant_turn"]["metadata"]["images"]
        assert len(imgs) == 4
        assert [i["url"] for i in imgs] == [f"/api/browser-bridge/assets/meta-img-{n}/file" for n in range(4)]
        assert "Generated 4 image(s)" in data["assistant_turn"]["content"]
    finally:
        browser_bridge.state_manager.command_queue.clear()

    js_res = client.get("/chronoflow/static/unified_chat.js")
    assert js_res.status_code == 200
    assert "uc-gallery-split" in js_res.text
    assert "ucSelectGalleryImage" in js_res.text
    assert "multi-col" not in js_res.text


def test_google_flow_project_id_and_options_dispatch():
    """Video/Image requests for Google Flow carry flow_project_id, flow_mode, aspect_ratio, camera_motion, outputs_count."""
    import threading

    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)

    status = client.get("/api/browser-bridge/status").json()
    assert status["providers"]["google_flow"]["default_url"] == "https://flow.google.com/"
    assert status["providers"]["google_flow"]["capabilities"]["textToImage"] is True
    assert status["providers"]["google_flow"]["capabilities"]["videoGeneration"] is True

    tid = client.post("/api/chat/threads", json={"title": "Flow Video", "project_id": "flow-proj"}).json()["thread"]["id"]
    captured_cmd = {}

    async def _complete_flow_video():
        for _ in range(40):
            if browser_bridge.state_manager.command_queue:
                cmd = browser_bridge.state_manager.command_queue.pop(0)
                captured_cmd.update(cmd)
                cid = cmd["id"]
                browser_bridge.state_manager.command_history[cid]["status"] = "COMPLETED"
                browser_bridge.state_manager.command_history[cid]["imported_videos"] = [
                    {"asset_id": "vid-flow-1", "provider_id": "google_flow", "duration_seconds": 5.0}
                ]
                browser_bridge.state_manager.notify_command(cid)
                return
            await asyncio.sleep(0.02)
        raise AssertionError("Timed out waiting for google_flow video command")

    th = threading.Thread(target=lambda: asyncio.run(_complete_flow_video()))
    th.start()
    try:
        resp = client.post(
            f"/api/chat/threads/{tid}/send",
            json={
                "prompt": "Slow dolly shot through cyberpunk rain market",
                "provider_id": "google_flow",
                "modality": "video",
                "aspect_ratio": "9:16",
                "flow_project_id": "d44ae64d-5fb3-4e0b-8dd0-71e6e65ca448",
                "flow_mode": "text_to_video",
                "camera_motion": "dolly",
                "outputs_count": 2,
            },
        )
        th.join(timeout=5)
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert captured_cmd["flowProjectId"] == "d44ae64d-5fb3-4e0b-8dd0-71e6e65ca448"
        assert captured_cmd["flowMode"] == "text_to_video"
        assert captured_cmd["aspectRatio"] == "9:16"
        assert captured_cmd["cameraMotion"] == "dolly"
        assert captured_cmd["outputsCount"] == 2
        assert data["assistant_turn"]["metadata"]["videos"][0]["url"] == "/api/browser-bridge/assets/vid-flow-1/video"
    finally:
        browser_bridge.state_manager.command_queue.clear()


def test_video_thumbnail_analyzes_latest_video_and_generates_variations(tmp_path: Path, monkeypatch):
    """video_thumbnail modality analyzes the latest thread video via contact sheet and generates N thumbnails paired with video."""
    import threading
    from engine.memory import orchestrator as orch_mod

    seen_vision_calls = []

    async def _fake_vision_inspect(*, image_base64: str, mime_type: str = "image/jpeg", prompt: str = "", timeout_seconds: float = 60.0, **kwargs):
        seen_vision_calls.append({"b64_len": len(image_base64), "mime_type": mime_type, "prompt": prompt})
        return (
            True,
            (
                "SUMMARY: A stickman hero dashes through a dramatic glowing corridor.\n"
                "PROMPT 1: High-contrast stickman close-up action dash, crisp rim lighting\n"
                "PROMPT 2: Bold poster silhouette stickman leap against dramatic sky\n"
                "PROMPT 3: Dramatic two-tone tension stickman freeze-frame close-up"
            ),
            None,
        )

    monkeypatch.setattr(orch_mod, "ollama_vision_inspect", _fake_vision_inspect)

    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)

    # Create sample MP4 and seed a video turn in the thread via /api/chat/media/upload + video_analysis or attachment
    mp4_path = tmp_path / "stickman.mp4"
    _make_sample_mp4(mp4_path)
    with mp4_path.open("rb") as fh:
        up_vid = client.post("/api/chat/media/upload", files={"file": ("stickman.mp4", fh, "video/mp4")}).json()

    tid = client.post("/api/chat/threads", json={"title": "Video + Thumbs", "project_id": "thumb-proj"}).json()["thread"]["id"]

    # Seed a user video turn using attach + analyze or direct store turn
    from engine.database.session import SessionLocal
    from engine.memory.store import append_turn

    with SessionLocal() as db:
        append_turn(db, thread_id=tid, role="user", provider_id="owner", content="Generate 15 sec stickman animation")
        append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="google_flow",
            content="Generated 1 video(s)",
            metadata={"videos": [{"kind": "video", "url": up_vid["url"], "media_id": up_vid["media_id"]}]},
        )

    done_ev = threading.Event()

    async def _complete_thumb_gen():
        for _ in range(250):
            if done_ev.is_set():
                return
            if browser_bridge.state_manager.command_queue:
                cmd = browser_bridge.state_manager.command_queue.pop(0)
                cid = cmd["id"]
                browser_bridge.state_manager.command_history[cid]["status"] = "COMPLETED"
                browser_bridge.state_manager.command_history[cid]["imported_assets"] = [
                    {"asset_id": f"thumb-var-{i}", "provider_id": "meta_ai", "width": 1280, "height": 720}
                    for i in range(3)
                ]
                browser_bridge.state_manager.notify_command(cid)
                return
            await asyncio.sleep(0.02)
        raise AssertionError("Timed out waiting for thumbnail image command")

    th = threading.Thread(target=lambda: asyncio.run(_complete_thumb_gen()))
    th.start()
    try:
        res = client.post(
            f"/api/chat/threads/{tid}/send",
            json={
                "prompt": "Generate attractive thumbnail for above video",
                "modality": "video_thumbnail",
                "thumb_count": 3,
                "thumb_provider": "meta_ai",
                "thumb_style": "high_contrast",
                "aspect_ratio": "16:9",
            },
        )
        done_ev.set()
        th.join(timeout=6)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert len(seen_vision_calls) == 1 and seen_vision_calls[0]["b64_len"] > 200
        meta = data["assistant_turn"]["metadata"]
        assert meta["thumbnail_for_video"] is True
        assert len(meta["videos"]) == 1
        assert meta["videos"][0]["url"] == up_vid["url"]
        assert len(meta["images"]) == 3
        assert meta["images"][0]["url"] == "/api/browser-bridge/assets/thumb-var-0/file"

        js = client.get("/chronoflow/static/unified_chat.js").text
        assert "uc-vt-split" in js and "ucOpenThumbnailForm" in js
        assert "ucEnhanceThumbnailPrompts" in js
        ui_html = client.get("/chronoflow/ui").text
        assert 'id="ucThumbModal"' in ui_html and 'id="ucFlowThumbCount"' in ui_html
        assert 'id="ucThumbEnhanceBtn"' in ui_html and 'id="ucThumbEnhancedList"' in ui_html
    finally:
        done_ev.set()
        browser_bridge.state_manager.command_queue.clear()


def test_prompt_enhancer_elaborates_abstract_prompt_and_sends_variations(tmp_path: Path, monkeypatch):
    """Enhance-thumbnail-prompts elaborates an abstract prompt into N variations and dispatches each to the image model."""
    import threading
    from engine.database.session import SessionLocal
    from engine.memory import orchestrator as orch_mod
    from engine.memory.store import append_turn

    async def _offline_vision(**_kwargs):
        return False, "", "offline"

    monkeypatch.setattr(orch_mod, "ollama_vision_inspect", _offline_vision)

    init_db()
    app = create_app(allow_insecure=True)
    client = TestClient(app)

    mp4_path = tmp_path / "chase.mp4"
    _make_sample_mp4(mp4_path)
    with mp4_path.open("rb") as fh:
        up_vid = client.post("/api/chat/media/upload", files={"file": ("chase.mp4", fh, "video/mp4")}).json()

    tid = client.post("/api/chat/threads", json={"title": "Prompt Enhancer Test", "project_id": "enh-proj"}).json()["thread"]["id"]
    with SessionLocal() as db:
        append_turn(
            db,
            thread_id=tid,
            role="assistant",
            provider_id="google_flow",
            content="Generated video",
            metadata={"videos": [{"kind": "video", "url": up_vid["url"], "media_id": up_vid["media_id"]}]},
        )

    # 1. Enhance abstract prompt -> produces 3 distinct elaborated variation prompts
    enh = client.post(
        f"/api/chat/threads/{tid}/enhance-thumbnail-prompts",
        json={
            "abstract_prompt": "stickman shadow chase",
            "thumb_count": 3,
            "thumb_style": "high_contrast",
            "aspect_ratio": "16:9",
            "media_id": up_vid["media_id"],
        },
    )
    assert enh.status_code == 200
    enh_data = enh.json()
    assert enh_data["success"] is True
    assert enh_data["used_video"] is True
    prompts = enh_data["variation_prompts"]
    assert len(prompts) == 3
    assert len(set(prompts)) == 3
    assert all("stickman shadow chase" in p.lower() for p in prompts)

    # 2. Send elaborated variations to image generator -> verifies each variation prompt is dispatched
    dispatched_prompts = []
    done_ev = threading.Event()

    async def _complete_each_variation():
        idx = 0
        for _ in range(300):
            if done_ev.is_set() and not browser_bridge.state_manager.command_queue:
                return
            if browser_bridge.state_manager.command_queue:
                cmd = browser_bridge.state_manager.command_queue.pop(0)
                cid = cmd["id"]
                dispatched_prompts.append(cmd.get("rawPrompt") or cmd.get("engineeredPrompt") or "")
                browser_bridge.state_manager.command_history[cid]["status"] = "COMPLETED"
                browser_bridge.state_manager.command_history[cid]["imported_assets"] = [
                    {"asset_id": f"enh-thumb-{idx}", "provider_id": "gemini", "width": 1280, "height": 720}
                ]
                idx += 1
                browser_bridge.state_manager.notify_command(cid)
            await asyncio.sleep(0.02)

    th = threading.Thread(target=lambda: asyncio.run(_complete_each_variation()))
    th.start()
    try:
        res = client.post(
            f"/api/chat/threads/{tid}/send",
            json={
                "prompt": "stickman shadow chase",
                "modality": "video_thumbnail",
                "thumb_count": 3,
                "thumb_provider": "gemini",
                "thumb_style": "high_contrast",
                "aspect_ratio": "16:9",
                "variation_prompts": prompts,
            },
        )
        done_ev.set()
        th.join(timeout=6)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert dispatched_prompts == prompts
        meta = data["assistant_turn"]["metadata"]
        assert meta["elaborated_prompts"] == prompts
        assert len(meta["images"]) == 3
    finally:
        done_ev.set()
        browser_bridge.state_manager.command_queue.clear()
