"""ChronoFlow's Magic Brush / range editing and the story workbench, now served by the engine (they used to need the port 7860 server)."""
import base64
import io
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from engine.api.routers import chronoflow_nle as nle
from engine.api.routers import chronoflow_stories as stories
from engine.api.routers import original


def _png_bytes(size=(32, 24), color=(10, 120, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format="PNG")
    return out.getvalue()


def _data_url(raw: bytes | None = None) -> str:
    return "data:image/png;base64," + base64.b64encode(raw or _png_bytes()).decode()


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    inputs, outputs = tmp_path / "inputs", tmp_path / "outputs"
    inputs.mkdir(); outputs.mkdir()
    monkeypatch.setattr(nle, "COMFY_INPUT_DIR", inputs)
    monkeypatch.setattr(nle, "STUDIO_OUTPUT_DIR", outputs)
    return inputs, outputs


@pytest.fixture
def client(dirs):
    app = FastAPI()
    app.include_router(nle.router)
    return TestClient(app)


# ---------- helpers ----------
def test_a_client_file_name_can_never_leave_the_input_folder():
    assert nle.safe_name("../../evil.png") == "evil.png"
    assert nle.safe_name("C:\\Windows\\system32\\x.jpg") in ("x.jpg", "C:\\Windows\\system32\\x.jpg.png")
    assert nle.safe_name("a/b/c.webp") == "c.webp"
    assert nle.safe_name("notes.txt").endswith(".txt.png"), "a non-picture extension is not trusted"
    assert nle.safe_name(None).startswith("ref_") and nle.safe_name(".hidden").startswith("ref_")
    assert "/" not in nle.safe_name("x/../../y") and ".." not in nle.safe_name("x/../../y")


def test_a_data_url_must_be_a_real_picture_within_the_limit():
    assert nle.decode_data_url(_data_url()).startswith(b"\x89PNG")
    with pytest.raises(ValueError, match="base64"):
        nle.decode_data_url("data:image/png;base64,!!!not base64!!!")
    with pytest.raises(ValueError, match="readable picture"):
        nle.decode_data_url("data:image/png;base64," + base64.b64encode(b"just text").decode())
    with pytest.raises(ValueError, match="larger"):
        nle.decode_data_url(_data_url(), limit=10)


def test_code_fences_and_the_master_lookup(dirs, monkeypatch):
    assert nle.strip_code_fence("```text\nhello\n```") == "hello"
    assert nle.strip_code_fence("  plain  ") == "plain"
    _, outputs = dirs
    assert nle.latest_master(None) is None
    older = outputs / "chronoflow_master_aaa.mp4"; older.write_bytes(b"x")
    newer = outputs / "chronoflow_master_bbb.mp4"; newer.write_bytes(b"y")
    import os, time
    os.utime(older, (time.time() - 100, time.time() - 100))
    assert nle.latest_master(None) == newer, "the newest master when no job is named"
    assert nle.latest_master("aaa") == older, "the job's own master first"
    assert nle.latest_master("../../etc/passwd") is None, "a job id is reduced to a bare name, and a job with no video never gets another job's"
    assert nle.latest_master("zzz") is None
    monkeypatch.setattr(nle.media_tools, "resolve_media", lambda name: outputs / name if (outputs / name).exists() else None)
    (outputs / "imp_1_chunk_1.mp4").write_bytes(b"z")
    assert nle.latest_master("imp_1", {"master_video": "/chronoflow/outputs/imp_1_chunk_1.mp4"}) == outputs / "imp_1_chunk_1.mp4", "an imported job's own video"


def test_a_replacement_clip_is_rendered_at_the_shape_of_the_video_it_joins(dirs, monkeypatch):
    inputs, outputs = dirs
    assert nle.render_size({}, None) == (832, 480), "nothing known: the default"
    assert nle.render_size({"width": 1024, "height": 576}, None) == (832, 480), "the job's declared size is scaled to 480p"
    master = outputs / "chronoflow_master_j2.mp4"; master.write_bytes(b"m")
    monkeypatch.setattr(nle.media_tools, "probe", lambda p: {"width": 768, "height": 1344})
    assert nle.render_size({"width": 1344, "height": 768}, "j2") == (480, 832), "a portrait master wins over a landscape job record"
    monkeypatch.setattr(nle.media_tools, "probe", lambda p: (_ for _ in ()).throw(RuntimeError("no ffprobe")))
    portrait = inputs / "start.png"; portrait.write_bytes(_png_bytes((108, 192)))
    assert nle.render_size({"width": 1344, "height": 768}, "j2", portrait) == (480, 832), "an unreadable master: the start frame's shape"
    assert nle.render_size({}, "j2") == (832, 480), "no master and no frame: the default"


def test_the_start_frame_is_cropped_to_the_clip_shape_never_stretched(dirs):
    inputs, _ = dirs
    wide = inputs / "wide.png"; wide.write_bytes(_png_bytes((192, 108)))
    assert nle.fit_anchor(wide, (192, 108)) == "wide.png", "already the right shape: untouched"
    name = nle.fit_anchor(wide, (108, 192))
    with Image.open(inputs / name) as fitted:
        assert fitted.size == (108, 192)


# ---------- upload_ref ----------
def test_upload_ref_stores_a_picture_under_a_safe_name(client, dirs):
    inputs, _ = dirs
    res = client.post("/api/chronoflow/nle/upload_ref", json={"image": _data_url(), "filename": "../../outside.png"})
    assert res.status_code == 200
    body = res.json()
    assert body["filename"] == "outside.png" and body["url"] == "/inputs/outside.png"
    assert (inputs / "outside.png").is_file() and not (inputs.parent.parent / "outside.png").exists()


def test_upload_ref_refuses_bad_data_urls_and_arbitrary_paths_and_urls(client, tmp_path):
    for image in ("data:image/png;base64,AAAA", "https://example.com/x.png", str(tmp_path / "secret.png"), "not-a-file.png"):
        (tmp_path / "secret.png").write_bytes(_png_bytes())
        assert client.post("/api/chronoflow/nle/upload_ref", json={"image": image}).status_code == 400, image


def test_upload_ref_can_reuse_a_picture_from_the_media_folders(client, dirs, monkeypatch, tmp_path):
    inputs, _ = dirs
    media = tmp_path / "media"; media.mkdir()
    (media / "shot.png").write_bytes(_png_bytes())
    monkeypatch.setattr(nle.media_tools, "resolve_media", lambda name: media / name if (media / name).exists() else None)
    res = client.post("/api/chronoflow/nle/upload_ref", json={"image": "shot.png", "filename": "kept.png"})
    assert res.status_code == 200 and (inputs / "kept.png").read_bytes() == _png_bytes()


# ---------- frame/generate ----------
def test_frame_generate_draws_with_the_real_art_engine_method(client, dirs, monkeypatch):
    inputs, _ = dirs
    (inputs / "anchor.png").write_bytes(_png_bytes())
    seen = {}

    class FakeArt:
        def generate(self, prompt, **kw):
            seen.update(prompt=prompt, **kw)
            return type("A", (), {"png": _png_bytes((64, 36))})()

    import engine.comfyui.art as art
    monkeypatch.setattr(art, "ArtEngine", FakeArt)
    res = client.post("/api/chronoflow/nle/frame/generate", json={"prompt": "a lantern in the rain", "time": 3.5, "reference_image": "../anchor.png"})
    assert res.status_code == 200
    body = res.json()
    assert body["success"] and body["time"] == 3.5 and body["image_url"] == f"/inputs/{body['id']}"
    assert (inputs / body["id"]).is_file()
    assert seen["prompt"] == "a lantern in the rain" and (seen["width"], seen["height"]) == (1024, 576)
    assert seen["reference_images"] == [_png_bytes()], "the chosen reference picture is passed to the art engine"
    assert client.post("/api/chronoflow/nle/frame/generate", json={"prompt": ""}).status_code == 422


def test_the_real_art_engine_has_the_method_the_route_calls():
    from engine.comfyui.art import ArtEngine
    assert callable(getattr(ArtEngine, "generate", None)) and not hasattr(ArtEngine, "generate_image")


# ---------- range routes ----------
def test_range_auto_prompt_writes_a_prompt_and_a_summary(client, dirs, monkeypatch):
    seen = {}

    async def fake_write(system, user, anchor):
        seen.update(system=system, user=user, anchor=anchor)
        return "summary:\nA slow push-in on the hero.\n\ndetailed_description:\nThe hero turns."

    monkeypatch.setattr(nle, "_write_prompt", fake_write)
    res = client.post("/api/chronoflow/nle/range/auto_prompt", json={"t_start": 1.0, "t_end": 3.0, "adjustments": "make him turn left"})
    assert res.status_code == 200
    body = res.json()
    assert body["success"] and body["summary"] == "A slow push-in on the hero." and body["duration"] == 2.0 and body["anchor_image"] is None
    assert "make him turn left" in seen["user"] and "[1.0s -> 3.0s]" in seen["system"]


def test_range_auto_prompt_reports_a_missing_local_model_as_a_bad_gateway(client, monkeypatch):
    async def down(*a):
        raise ConnectionError("ollama is not running")

    monkeypatch.setattr(nle, "_write_prompt", down)
    res = client.post("/api/chronoflow/nle/range/auto_prompt", json={"adjustments": "x"})
    assert res.status_code == 502 and "ollama" in res.json()["detail"]


def test_range_generate_needs_an_anchor_frame_and_a_prompt(client, dirs, monkeypatch):
    res = client.post("/api/chronoflow/nle/range/generate", json={"prompt": "he runs"})
    assert res.status_code == 400 and "no frame to start from" in res.json()["detail"].lower()
    inputs, _ = dirs
    (inputs / "start.png").write_bytes(_png_bytes())

    async def model_away(*a):
        raise ConnectionError("ollama is not running")

    monkeypatch.setattr(nle, "_write_prompt", model_away)
    monkeypatch.setattr("engine.original.animate.release_ollama", lambda: None)
    res = client.post("/api/chronoflow/nle/range/generate", json={"reference_image": "start.png", "prompt": ""})
    assert res.status_code == 400 and "no prompt" in res.json()["detail"].lower()


def test_range_generate_renders_a_clip_from_the_anchor(client, dirs, monkeypatch):
    inputs, outputs = dirs
    (inputs / "start.png").write_bytes(_png_bytes((192, 108)))
    clip = outputs / "raw.mp4"; clip.write_bytes(b"clip")
    seen = {}
    released = []
    monkeypatch.setattr("engine.original.animate.release_ollama", lambda: released.append(True))

    class FakePipeline:
        async def build_video_graph(self, prompt, width, height, seconds, first_frame_filename=None):
            seen.update(prompt=prompt, width=width, height=height, seconds=seconds, first_frame_filename=first_frame_filename)
            return {"graph": True}

        async def execute_prompt(self, graph):
            return clip

    monkeypatch.setattr(nle.cf, "pipeline", FakePipeline())
    full = "summary:\nx\ndetailed_description:\nhe runs"
    res = client.post("/api/chronoflow/nle/range/generate", json={"t_start": 0, "t_end": 2.0, "prompt": full, "reference_image": "start.png"})
    assert res.status_code == 200
    body = res.json()
    assert body["success"] and body["clip_filename"].startswith("range_chunk_") and (outputs / body["clip_filename"]).read_bytes() == b"clip"
    assert seen["seconds"] == 2.0 and seen["prompt"] == full
    with Image.open(inputs / seen["first_frame_filename"]) as start:
        assert start.size == (seen["width"], seen["height"]), "the start frame is the chosen picture, fitted to the clip's size"
    assert seen["width"] > seen["height"] and seen["width"] * seen["height"] <= 832 * 480 * 1.1, "no job and no master: the start frame's shape at 480p"
    assert released, "the local LLM is unloaded before the video model renders"


def test_range_generate_writes_the_prompt_itself_when_the_box_is_empty(client, dirs, monkeypatch):
    inputs, outputs = dirs
    (inputs / "start.png").write_bytes(_png_bytes((192, 108)))
    clip = outputs / "raw.mp4"; clip.write_bytes(b"clip")
    seen = {}

    class FakePipeline:
        async def build_video_graph(self, prompt, width, height, seconds, first_frame_filename=None):
            seen["prompt"] = prompt
            return {}

        async def execute_prompt(self, graph):
            return clip

    async def fake_write(system, user, anchor):
        seen["user"] = user
        return "summary:\nx\n\ndetailed_description:\nthe hero turns slowly to the window"

    monkeypatch.setattr(nle.cf, "pipeline", FakePipeline())
    monkeypatch.setattr(nle, "_write_prompt", fake_write)
    monkeypatch.setattr("engine.original.animate.release_ollama", lambda: None)
    res = client.post("/api/chronoflow/nle/range/generate", json={"t_start": 0, "t_end": 1.7, "prompt": "", "current_prompt": "the hero sits", "reference_image": "start.png"})
    assert res.status_code == 200 and "turns slowly" in seen["prompt"] and res.json()["prompt"] == seen["prompt"]
    assert "the hero sits" in seen["user"], "the shot's original prompt is context for the new one"


def test_range_generate_refuses_a_range_longer_than_one_clip(client, dirs):
    inputs, _ = dirs
    (inputs / "start.png").write_bytes(_png_bytes())
    res = client.post("/api/chronoflow/nle/range/generate", json={"t_start": 0, "t_end": 62, "prompt": "x", "reference_image": "start.png"})
    assert res.status_code == 400 and "5 s" in res.json()["detail"]


def test_range_apply_splices_into_the_master_and_keeps_names_safe(client, dirs, monkeypatch):
    _, outputs = dirs
    (outputs / "chronoflow_master_j1.mp4").write_bytes(b"master")
    (outputs / "newclip.mp4").write_bytes(b"clip")
    updates = {}
    calls = {}

    def fake_splice(base, rep, t0, t1, out):
        calls.update(base=base.name, rep=rep.name, t=(t0, t1))
        out.write_bytes(b"spliced")
        return out

    monkeypatch.setattr(nle.media_tools, "splice_timeline_range", fake_splice)
    monkeypatch.setattr(nle.media_tools, "resolve_media", lambda name: None)
    monkeypatch.setattr(nle.cf.supervisor, "update_job", lambda job_id, **kw: updates.update(job_id=job_id, **kw))
    res = client.post("/api/chronoflow/nle/range/apply", json={"job_id": "j1", "clip_filename": "../../newclip.mp4", "t_start": 1.0, "t_end": 2.5})
    assert res.status_code == 200
    assert calls == {"base": "chronoflow_master_j1.mp4", "rep": "newclip.mp4", "t": (1.0, 2.5)}
    assert (outputs / "chronoflow_master_j1.mp4").read_bytes() == b"spliced", "the master now holds the spliced video"
    assert updates["job_id"] == "j1" and updates["master_video"] == "/outputs/chronoflow_master_j1.mp4"
    assert client.post("/api/chronoflow/nle/range/apply", json={"job_id": "j1", "clip_filename": "missing.mp4"}).status_code == 404


def test_range_apply_without_any_master_is_a_404(client):
    assert client.post("/api/chronoflow/nle/range/apply", json={"clip_filename": "x.mp4"}).status_code == 404


# ---------- the story workbench adapter ----------
@pytest.fixture
def story_client(tmp_path, monkeypatch):
    root = tmp_path / "Original_Stories"
    ws = root / "tale"
    (ws / "panels").mkdir(parents=True)
    (ws / "panels" / "p001.png").write_bytes(_png_bytes())
    (ws / "panels" / "_candidates" / "p001").mkdir(parents=True)
    (ws / "panels" / "_candidates" / "p001" / "c002.png").write_bytes(_png_bytes((8, 8)))
    (ws / "voice").mkdir()
    (ws / "voice" / "p001.wav").write_bytes(b"RIFFxxxxWAVE")
    (ws / "story.json").write_text(json.dumps({"bible": {"premise": {"title": "A Tale", "genre": "fantasy"}}, "panels": [{"id": "p001"}]}), encoding="utf-8")
    (ws / "art.json").write_text(json.dumps([{"panel_id": "p001", "score": 0.4, "status": "needs_review", "review": {"defects": ["extra finger"]}}]), encoding="utf-8")
    (root / "not_a_story").mkdir()
    monkeypatch.setattr(original, "STORY_ROOT", root)
    app = FastAPI()
    app.include_router(stories.router)
    return TestClient(app), ws


def test_the_story_list_shows_only_real_stories(story_client):
    c, _ = story_client
    body = c.get("/api/original_stories/list").json()
    assert body["success"] and body["stories"] == [
        {"slug": "tale", "title": "A Tale", "genre": "fantasy", "total_panels": 1, "has_art": True, "has_video": False}]


def test_panel_pictures_candidates_and_audio_are_served_and_ids_are_checked(story_client):
    c, _ = story_client
    assert c.get("/api/original_stories/tale/panel/p001").content == _png_bytes()
    assert c.get("/api/original_stories/tale/panel/p001?candidate=2").content == _png_bytes((8, 8))
    assert c.get("/api/original_stories/tale/panel/p001?candidate=oops").content == _png_bytes(), "a bad candidate number falls back to the panel"
    assert c.get("/api/original_stories/tale/panel/p404").status_code == 404
    assert c.get("/api/original_stories/tale/panel/..%2F..%2Fstory").status_code == 404
    assert c.get("/api/original_stories/tale/panel/bad.id").status_code == 404, "ids are letters, digits, - and _ only"
    assert c.get("/api/original_stories/tale/audio/p001").content.startswith(b"RIFF")
    assert c.get("/api/original_stories/tale/audio/p002").status_code == 404
    assert c.get("/api/original_stories/nosuch/panel/p001").status_code == 404


def test_agent_actions_give_somatic_cues_or_the_stored_audit(story_client):
    c, _ = story_client
    cues = c.post("/api/original_stories/tale/panel/p001/agent_action", json={"action": "somatic_emotion", "archetype": "dread_terror", "custom_cues": "rain"}).json()
    assert cues["success"] and cues["archetype_title"].startswith("Paralyzing Dread") and cues["somatic_prompt"].startswith("rain, ")
    default = c.post("/api/original_stories/tale/panel/p001/agent_action", json={}).json()
    assert default["archetype"] == "visceral_pain", "no body at all means the default action and archetype"
    audit = c.post("/api/original_stories/tale/panel/p001/agent_action", json={"action": "vision_audit"}).json()
    assert audit["score"] == 0.4 and audit["status"] == "needs_review" and audit["defects"] == ["extra finger"]
    assert c.post("/api/original_stories/tale/panel/p001/agent_action", json={"action": "nope"}).status_code == 400


def test_approve_reroll_and_open_call_the_original_story_functions(story_client, monkeypatch):
    c, _ = story_client
    seen = {}
    monkeypatch.setattr(original, "approve_panel", lambda slug, panel_id, req: seen.update(approve=(slug, panel_id, req.episode)) or {"ok": 1})

    async def fake_reroll(slug, panel_id, req):
        seen["reroll"] = (slug, panel_id, req.episode, req.seed, req.prompt)
        return {"ok": 2}

    monkeypatch.setattr(original, "reroll_panel", fake_reroll)
    monkeypatch.setattr(original, "open_story", lambda slug, req: f"opened {slug}")
    assert c.post("/api/original_stories/tale/panel/p001/approve", json={"episode": "e1"}).json() == {"ok": 1}
    assert c.post("/api/original_stories/tale/panel/p001/reroll", json={"seed": 7, "prompt": "brighter"}).json() == {"ok": 2}
    assert c.post("/api/original_stories/tale/open").json() == {"success": True, "detail": "opened tale"}
    assert seen == {"approve": ("tale", "p001", "e1"), "reroll": ("tale", "p001", None, 7, "brighter")}
    assert c.post("/api/original_stories/tale/panel/../approve").status_code in (404, 405)


# ---------- the splice, with real ffmpeg ----------
@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg is not installed")
def test_a_clip_of_another_shape_and_length_is_fitted_into_the_master(tmp_path):
    import subprocess
    from engine.chronoflow import media_tools

    def make(path, size, seconds):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=24:duration={seconds}",
                        "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-shortest", "-pix_fmt", "yuv420p", str(path)], check=True)

    base, clip, out = tmp_path / "base.mp4", tmp_path / "clip.mp4", tmp_path / "out.mp4"
    make(base, "96x160", 6)        # portrait master
    make(clip, "160x96", 3)        # landscape clip, longer than the 1.5 s range it replaces
    for t0, t1 in ((0.0, 1.5), (2.0, 3.5), (4.0, 5.5), (2.0, 5.0)):
        media_tools.splice_timeline_range(base, clip, t0, t1, out)
        info = media_tools.probe(out)
        assert (info["width"], info["height"]) == (96, 160), "the master's shape, not the clip's"
        assert abs(info["duration"] - 6.0) < 0.2, f"[{t0},{t1}]: everything after the range keeps its timestamps"
    make(clip, "160x96", 1)        # a clip shorter than the range holds its last frame
    media_tools.splice_timeline_range(base, clip, 2.0, 4.0, out)
    assert abs(media_tools.probe(out)["duration"] - 6.0) < 0.2


def test_a_draft_range_renders_at_fewer_pixels(client, dirs, monkeypatch):
    inputs, outputs = dirs
    (inputs / "start.png").write_bytes(_png_bytes((108, 192)))      # portrait
    clip = outputs / "raw.mp4"; clip.write_bytes(b"clip")
    runs = []

    class FakePipeline:
        async def build_video_graph(self, prompt, width, height, seconds, first_frame_filename=None):
            runs.append((width, height))
            return {}

        async def execute_prompt(self, graph):
            return clip

    monkeypatch.setattr(nle.cf, "pipeline", FakePipeline())
    monkeypatch.setattr("engine.original.animate.release_ollama", lambda: None)
    body = {"t_start": 0, "t_end": 1.7, "prompt": "summary:\nx\ndetailed_description:\ny", "reference_image": "start.png"}
    assert client.post("/api/chronoflow/nle/range/generate", json=body).status_code == 200
    assert client.post("/api/chronoflow/nle/range/generate", json={**body, "draft": True}).status_code == 200
    full, draft = runs
    assert full[0] < full[1] and draft[0] < draft[1]  # portrait stays portrait
    assert draft[0] * draft[1] < 0.75 * full[0] * full[1]
