"""The Shorts animation and thumbnail stages run on the models that are still installed (Wan 2.2, Z-Image)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "reels"))
import make_reel as mr  # noqa: E402
import thumb_viral  # noqa: E402
import thumbs  # noqa: E402

from engine.comfyui import wan_video  # noqa: E402
from engine.comfyui.art import ART_WORKFLOW_ID  # noqa: E402


@pytest.mark.parametrize("mode", ["turbo4", "fast8"])
def test_every_clip_mode_renders_the_picture_with_wan(tmp_path, monkeypatch, mode):
    calls = []
    monkeypatch.setattr(wan_video, "make_clip", lambda prompt, **kw: calls.append((prompt, kw)) or b"mp4")
    monkeypatch.setattr("engine.original.animate.release_ollama", lambda: None)
    reel = {"slug": "t", "chars": "a round cat", "scenes": [{"act": "the cat blinks"}]}
    monkeypatch.setattr(mr, "ridx", lambda r: 0)
    panel = mr.rdir(reel, "panels", "s1.png", out=tmp_path)
    panel.parent.mkdir(parents=True)
    panel.write_bytes(b"png")
    out = mr.do_animation(reel, out=tmp_path, mode=mode)
    assert out["files"] == ["s1.mp4"] and mr.rdir(reel, "clips", "s1.mp4", out=tmp_path).read_bytes() == b"mp4"
    prompt, kw = calls[0]
    assert "the cat blinks" in prompt and kw["first"] == panel and kw["size"] == (480, 832) and kw["seed"] == 2001


def test_thumbnail_scripts_draw_with_an_installed_art_model():
    assert thumbs.IMG_WF == thumb_viral.IMG_WF == ART_WORKFLOW_ID
