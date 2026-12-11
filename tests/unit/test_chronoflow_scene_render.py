"""Per-mode clip dispatch for ChronoFlow storyboard cards. The ComfyUI pipeline is faked at the boundary; the routing and validation are real."""
import asyncio
from pathlib import Path

import pytest
from fastapi import HTTPException

from engine.chronoflow import scene_render as sr


class FakePipeline:
    def __init__(self, tmp: Path):
        self.tmp, self.calls, self.executed = tmp, [], 0

    async def build_video_graph(self, prompt, width, height, seconds, first_frame_filename=None, last_frame_filename=None, seed=None):
        self.calls.append({"prompt": prompt, "size": (width, height), "seconds": seconds, "first": first_frame_filename, "last": last_frame_filename})
        return {"graph": True}

    async def execute_prompt(self, graph, on_step=None):
        self.executed += 1
        p = self.tmp / "comfy_out.mp4"
        p.write_bytes(b"mp4")
        return p

    def extract_tail_frame(self, video, out):
        Path(out).write_bytes(b"png")
        return True


@pytest.fixture
def env(tmp_path):
    inp, out = tmp_path / "in", tmp_path / "out"
    inp.mkdir()
    out.mkdir()
    for name in ("a.png", "b.png", "tail.png"):
        (inp / name).write_bytes(b"png")
    return {"pipe": FakePipeline(tmp_path), "inp": inp, "out": out}


def scene(mode="text", **kw):
    s = {"start_mode": mode, "prompt": "a fox runs through snow", "duration": 5.06, "first_frame": "", "last_frame": "", "ref_images": [],
         "inherits_tail": False, "prev_tail": ""}
    s.update(kw)
    return s


def run(env, s, index=0, width=1344, height=768):
    return asyncio.run(sr.render_scene(env["pipe"], s, index, width=width, height=height,
                                       out_dir=env["out"], input_dir=env["inp"], tail_name=f"tail_{index + 1}.png"))


@pytest.mark.parametrize("card,first,last", [
    (scene("text"), None, None),
    (scene("first", first_frame="a.png", duration=3.0), "a.png", None),
    (scene("first_last", first_frame="a.png", last_frame="b.png"), "a.png", "b.png"),
    (scene("last", last_frame="b.png"), None, "b.png"),
])
def test_every_mode_sends_its_pictures_and_keeps_the_tail(env, card, first, last):
    path, tail = run(env, card)
    c = env["pipe"].calls[0]
    assert (c["first"], c["last"], c["prompt"], c["seconds"]) == (first, last, "a fox runs through snow", card["duration"])
    assert path.read_bytes() == b"mp4" and tail == "tail_1.png"


def test_a_card_longer_than_one_clip_is_400_and_renders_nothing(env):
    with pytest.raises(HTTPException) as e:
        run(env, scene("text", duration=8.0))
    assert e.value.status_code == 400 and "split the shot" in e.value.detail and env["pipe"].executed == 0


def test_the_removed_reference_mode_is_400(env):
    with pytest.raises(HTTPException) as e:
        run(env, scene("reference", ref_images=["a.png"]))
    assert e.value.status_code == 400 and "reference" in e.value.detail and env["pipe"].executed == 0


def test_missing_frame_file_is_400_and_renders_nothing(env):
    with pytest.raises(HTTPException) as e:
        run(env, scene("first_last", first_frame="a.png", last_frame="gone.png"))
    assert e.value.status_code == 400 and "gone.png" in e.value.detail and env["pipe"].executed == 0


def test_missing_prompt_or_slot_is_400(env):
    with pytest.raises(HTTPException) as e:
        run(env, scene("last", prompt="  "))
    assert e.value.status_code == 400 and "last" in e.value.detail and "prompt" in e.value.detail


def test_inherited_tail_used_when_first_frame_empty(env):
    run(env, scene("first", inherits_tail=True, prev_tail="tail.png"), index=1)
    assert env["pipe"].calls[0]["first"] == "tail.png"
    with pytest.raises(HTTPException) as e:
        run(env, scene("first", inherits_tail=True, prev_tail="not_there.png"), index=1)
    assert e.value.status_code == 400 and "tail frame" in e.value.detail


def test_chained_text_card_continues_from_the_tail(env):
    run(env, scene("text", inherits_tail=True, prev_tail="tail.png"), index=1)
    assert env["pipe"].calls[0]["first"] == "tail.png"


# ---- endpoint: wizard cards go through render_scene, legacy cards (no start_mode) do not
def _client(monkeypatch, fake):
    from fastapi.testclient import TestClient

    from engine.api.app import app
    from engine.api.routers import chronoflow as router

    monkeypatch.setattr(router, "render_scene", fake)
    return TestClient(app), router


def test_endpoint_routes_wizard_cards_and_returns_the_tail(monkeypatch, tmp_path):
    seen = {}

    async def fake(pipeline, scene, index, **kw):
        seen.update(index=index, mode=scene["start_mode"], tail_name=kw["tail_name"])
        return tmp_path / "shot_2_abc123.mp4", kw["tail_name"]

    client, _ = _client(monkeypatch, fake)
    r = client.post("/api/chronoflow/storyboard/render_shot", json={"scene": {"start_mode": "text", "prompt": "x"}, "shot_index": 2})
    body = r.json()
    assert r.status_code == 200 and body["video_url"] == "/chronoflow/outputs/shot_2_abc123.mp4" and body["tail_frame"] == seen["tail_name"]
    assert seen["index"] == 1 and seen["mode"] == "text"


def test_endpoint_keeps_validation_errors_as_400(monkeypatch):
    async def fake(*a, **kw):
        raise HTTPException(status_code=400, detail="Shot 1 cannot render in 'last' mode, it still needs: last")

    client, _ = _client(monkeypatch, fake)
    r = client.post("/api/chronoflow/storyboard/render_shot", json={"scene": {"start_mode": "last", "prompt": "x"}, "shot_index": 1})
    assert r.status_code == 400 and "still needs: last" in r.json()["detail"]


def test_legacy_cards_without_start_mode_skip_render_scene(monkeypatch):
    async def fake(*a, **kw):
        raise AssertionError("render_scene must not run for legacy cards")

    client, router = _client(monkeypatch, fake)

    async def graph(*a, **kw):
        return {}

    monkeypatch.setattr(router.pipeline, "build_video_graph", graph)

    async def boom(graph, on_step=None):
        raise RuntimeError("legacy path reached ComfyUI")

    monkeypatch.setattr(router.pipeline, "execute_prompt", boom)
    r = client.post("/api/chronoflow/storyboard/render_shot", json={"scene": {"prompt": "old card"}, "shot_index": 1})
    assert r.status_code == 500 and "legacy path reached ComfyUI" in r.json()["detail"]


# ---- review fixes
@pytest.mark.parametrize("bad", ["../x.png", "..", "a/b.png"])
def test_unsafe_picture_names_are_400(env, bad):
    for s in (scene("first", first_frame=bad), scene("first", inherits_tail=True, prev_tail=bad)):
        with pytest.raises(HTTPException) as e:
            run(env, s, index=1 if s["inherits_tail"] else 0)
        assert e.value.status_code == 400


def test_unknown_start_mode_is_400_not_a_500(env):
    with pytest.raises(HTTPException) as e:
        run(env, scene("sideways"))
    assert e.value.status_code == 400 and "sideways" in e.value.detail


def test_legacy_card_with_a_missing_frame_is_400_not_a_silent_text_video(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from engine.api.app import app
    from engine.api.routers import chronoflow as router

    monkeypatch.setattr(router, "COMFY_INPUT_DIR", tmp_path)

    async def boom(graph, on_step=None):
        raise AssertionError("must not render")

    monkeypatch.setattr(router.pipeline, "execute_prompt", boom)
    r = TestClient(app).post("/api/chronoflow/storyboard/render_shot", json={"scene": {"prompt": "old card", "first_frame": "gone.png"}, "shot_index": 1})
    assert r.status_code == 400 and "gone.png" in r.json()["detail"]
