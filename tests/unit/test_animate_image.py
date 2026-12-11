"""Wan 2.1 on one picture (game assets): animate_image, its HTTP route and the panelflow_animate_image MCP tool (fake ComfyUI, no GPU)."""
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.comfyui import art as comfy_art
from engine.original import animate

COMFY = Path(comfy_art.__file__).parent
ENTRY_WAN = next(e for e in json.loads((COMFY / "workflow_registry.json").read_text(encoding="utf-8")) if e["id"] == animate.WAN21_I2V_ID)
GRAPH_WAN = json.loads((COMFY / "workflows" / ENTRY_WAN["filename"]).read_text(encoding="utf-8"))


class FakeClient:
    def __init__(self):
        self.uploads = []

    def upload_image(self, path):
        self.uploads.append(Path(path).name)
        return "up_" + Path(path).name


class FakeEngine:
    def __init__(self, client, registry):
        self.graphs = []

    def run(self, wf, **kw):
        self.graphs.append(wf)
        return b"MP4", "pid1", {}


@pytest.fixture
def fake_comfy(monkeypatch):
    engines = []

    class Registry:
        def __init__(self, c):
            pass

        def preflight(self, wid):
            return {"ready": True, "missing_nodes": [], "missing_models": []}

        def load(self, wid):
            return GRAPH_WAN, "wan_sha"

        def metadata(self, wid):
            return ENTRY_WAN

    def make_engine(c, r):
        e = FakeEngine(c, r)
        engines.append(e)
        return e

    monkeypatch.setattr(animate, "ComfyWorkflowRegistry", Registry)
    monkeypatch.setattr(animate, "ArtEngine", make_engine)
    monkeypatch.setattr(animate, "release_ollama", lambda: None)
    return engines


def test_animate_image_writes_clip_with_fake_client(tmp_path, fake_comfy):
    pic = tmp_path / "frog.png"
    pic.write_bytes(b"png")
    out = tmp_path / "clips" / "frog_idle.mp4"
    client = FakeClient()
    res = animate.animate_image(pic, out, "the frog breathes slowly", seed=7, client=client)
    assert out.read_bytes() == b"MP4"
    assert res["workflow"] == "wan22_14b_i2v_fast" and res["seed"] == 7 and res["clip"] == str(out)
    assert res["workflow_sha256"] == "wan_sha" and res["prompt_id"] == "pid1"
    assert client.uploads == ["frog.png"]
    assert fake_comfy and fake_comfy[0].graphs  # one graph was run


def test_animate_image_rejects_non_wan_workflow(tmp_path, fake_comfy):
    pic = tmp_path / "frog.png"
    pic.write_bytes(b"png")
    with pytest.raises(ValueError, match="wan21_14b_i2v"):
        animate.animate_image(pic, tmp_path / "x.mp4", "p", seed=1, workflow_id="fastvideo_h3_i2v", client=FakeClient())


def test_animate_beats_still_uses_story_paths(tmp_path, fake_comfy, monkeypatch):
    from tests.unit.test_animate import story

    s = story(n_scenes=1, per_scene=1)
    ws = tmp_path / "ws"
    (ws / "panels").mkdir(parents=True)
    (ws / "panels" / "p01_1.png").write_bytes(b"png")
    out = animate.animate_beats(s, ws, ["p01_1"], client=FakeClient())
    assert out["animated"] == ["p01_1"]
    assert (ws / "clips" / "p01_1.mp4").read_bytes() == b"MP4"


def test_route_rejects_missing_picture(tmp_path):
    from engine.api.routers import game_assets

    app = FastAPI()
    app.include_router(game_assets.router)
    c = TestClient(app)
    r = c.post("/api/game-assets/animate-image",
               json={"picture": str(tmp_path / "none.png"), "out_clip": str(tmp_path / "o.mp4"), "prompt": "p", "seed": 1})
    assert r.status_code == 422


def test_route_rejects_seconds_out_of_range(tmp_path):
    from engine.api.routers import game_assets

    pic = tmp_path / "f.png"
    pic.write_bytes(b"png")
    app = FastAPI()
    app.include_router(game_assets.router)
    r = TestClient(app).post("/api/game-assets/animate-image",
                             json={"picture": str(pic), "out_clip": str(tmp_path / "o.mp4"), "prompt": "p", "seed": 1, "seconds": 9})
    assert r.status_code == 422


def test_mcp_tool_registered():
    import engine.mcp.tools  # noqa: F401  (registers every tool module)
    from engine.mcp.registry import registry

    tool = registry.get_tool("panelflow_animate_image")
    assert tool is not None
    assert tool.input_schema["required"] == ["picture", "out_clip", "prompt", "seed"]


def test_fast_wan_graph_is_registered_with_the_4_step_lora():
    reg = json.loads((COMFY / "workflow_registry.json").read_text(encoding="utf-8"))
    entry = next(e for e in reg if e["id"] == animate.WAN21_I2V_FAST_ID)
    graph = json.loads((COMFY / "workflows" / entry["filename"]).read_text(encoding="utf-8"))
    import hashlib
    assert hashlib.sha256((COMFY / "workflows" / entry["filename"]).read_bytes()).hexdigest() == entry["sha256"]
    lora = [n for n in graph.values() if n["class_type"] == "LoraLoaderModelOnly"]
    assert lora and lora[0]["inputs"]["lora_name"] == "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"
    sampler = next(n for n in graph.values() if n["class_type"] == "KSampler")
    assert sampler["inputs"]["steps"] == 4 and sampler["inputs"]["cfg"] == 1.0
    assert "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors" in entry["model_files"]
    assert {n["class_type"] for n in graph.values()} == set(entry["required_nodes"])


def test_animate_image_accepts_the_fast_wan_graph(tmp_path, fake_comfy):
    pic = tmp_path / "frog.png"
    pic.write_bytes(b"png")
    res = animate.animate_image(pic, tmp_path / "o.mp4", "p", seed=3, workflow_id=animate.WAN21_I2V_FAST_ID, client=FakeClient())
    assert res["workflow"] == animate.WAN21_I2V_FAST_ID


def test_animate_image_accepts_the_wan22_5b_graph(tmp_path, fake_comfy):
    pic = tmp_path / "frog.png"
    pic.write_bytes(b"png")
    res = animate.animate_image(pic, tmp_path / "o.mp4", "p", seed=4, workflow_id=animate.WAN22_I2V_ID, client=FakeClient())
    assert res["workflow"] == "wan22_5b_i2v" and animate.WAN22_I2V_ID in animate.GAME_VIDEO_IDS


def test_route_passes_the_workflow_and_rejects_h3(tmp_path, monkeypatch):
    from engine.api.routers import game_assets

    pic = tmp_path / "f.png"
    pic.write_bytes(b"png")
    seen = {}
    monkeypatch.setattr(animate, "animate_image", lambda *a, **k: seen.update(k) or {"workflow": k["workflow_id"]})
    app = FastAPI()
    app.include_router(game_assets.router)
    c = TestClient(app)
    body = {"picture": str(pic), "out_clip": str(tmp_path / "o.mp4"), "prompt": "p", "seed": 1}
    assert c.post("/api/game-assets/animate-image", json=dict(body, workflow="wan21_14b_i2v_fast")).status_code == 200
    assert seen["workflow_id"] == "wan21_14b_i2v_fast"
    assert c.post("/api/game-assets/animate-image", json=dict(body, workflow="fastvideo_h3_i2v")).status_code == 422


def test_mcp_tool_offers_the_workflow_choice():
    import engine.mcp.tools  # noqa: F401
    from engine.mcp.registry import registry

    props = registry.get_tool("panelflow_animate_image").input_schema["properties"]
    assert props["workflow"]["enum"] == ["wan22_14b_i2v_fast", "wan22_14b_i2v", "wan21_14b_i2v_fast", "wan21_14b_i2v", "wan22_5b_i2v", "wan_animate_2"]
    assert "driver" in props and "pose_prompt" in props


# --- Wan Animate 2 motion transfer for game sprites (picture = character, driver = clip whose motion is copied) -------------------
ENTRY_A2 = next(e for e in json.loads((COMFY / "workflow_registry.json").read_text(encoding="utf-8")) if e["id"] == animate.WAN_ANIMATE2_ID)
GRAPH_A2 = json.loads((COMFY / "workflows" / ENTRY_A2["filename"]).read_text(encoding="utf-8"))


class FakeVideoClient(FakeClient):
    def __init__(self):
        super().__init__()
        self.videos = []

    def upload_video(self, path):
        self.videos.append(Path(path).name)
        return "upv_" + Path(path).name


def test_animate_image_runs_wan_animate2_with_a_driver(tmp_path, fake_comfy, monkeypatch):
    pic = tmp_path / "hero.png"
    pic.write_bytes(b"png")
    drv = tmp_path / "walk.mp4"
    drv.write_bytes(b"mp4")
    client = FakeVideoClient()
    monkeypatch.setattr(animate, "ComfyWorkflowRegistry", type("R", (), {
        "__init__": lambda self, c: None, "preflight": lambda self, w: {"ready": True, "missing_nodes": [], "missing_models": []},
        "load": lambda self, w: (GRAPH_A2, "a2_sha"), "metadata": lambda self, w: ENTRY_A2}))
    res = animate.animate_image(pic, tmp_path / "o.mp4", "Character Description: a knight", seed=5, workflow_id=animate.WAN_ANIMATE2_ID,
                                driver=drv, pose_prompt="a person walking in place", client=client)
    assert res["workflow"] == animate.WAN_ANIMATE2_ID and res["driver"] == str(drv)
    graph = fake_comfy[-1].graphs[-1]
    slots = ENTRY_A2["patch_slots"]
    assert graph[slots["pose_image"]["node_id"]]["inputs"][slots["pose_image"]["input"]] == "upv_walk.mp4"
    assert graph[slots["pose_prompt"]["node_id"]]["inputs"][slots["pose_prompt"]["input"]] == "a person walking in place"
    assert client.uploads == ["hero.png"] and client.videos == ["walk.mp4"]


def test_animate_image_wan_animate2_needs_a_driver(tmp_path, fake_comfy):
    pic = tmp_path / "hero.png"
    pic.write_bytes(b"png")
    with pytest.raises(ValueError, match="driving clip"):
        animate.animate_image(pic, tmp_path / "o.mp4", "p", seed=1, workflow_id=animate.WAN_ANIMATE2_ID, client=FakeVideoClient())


def test_route_passes_driver_for_wan_animate2(tmp_path, monkeypatch):
    from engine.api.routers import game_assets

    pic = tmp_path / "f.png"
    pic.write_bytes(b"png")
    drv = tmp_path / "walk.mp4"
    drv.write_bytes(b"mp4")
    seen = {}
    monkeypatch.setattr(animate, "animate_image", lambda *a, **k: seen.update(k) or {"workflow": k["workflow_id"]})
    app = FastAPI()
    app.include_router(game_assets.router)
    c = TestClient(app)
    body = {"picture": str(pic), "out_clip": str(tmp_path / "o.mp4"), "prompt": "p", "seed": 1, "workflow": "wan_animate_2"}
    assert c.post("/api/game-assets/animate-image", json=body).status_code == 422   # no driver
    r = c.post("/api/game-assets/animate-image", json=dict(body, driver=str(drv), pose_prompt="a person walking"))
    assert r.status_code == 200 and seen["driver"] == drv and seen["pose_prompt"] == "a person walking"
