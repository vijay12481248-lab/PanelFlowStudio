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
    assert res["workflow"] == "wan21_14b_i2v" and res["seed"] == 7 and res["clip"] == str(out)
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
