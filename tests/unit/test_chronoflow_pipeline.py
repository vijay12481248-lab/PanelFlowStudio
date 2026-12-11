import pytest
from unittest.mock import patch, MagicMock
from pathlib import Path
from engine.chronoflow.pipeline import ChronoFlowPipeline


def _classes(graph):
    return {n["class_type"] for n in graph.values()}


def test_video_graph_uses_wan22_with_the_given_first_and_last_picture(monkeypatch):
    import asyncio

    async def boom(*a, **kw):
        raise AssertionError("no keyframe is needed when a picture is given")

    pipeline = ChronoFlowPipeline()
    monkeypatch.setattr(pipeline, "generate_art_image_ex", boom)
    graph = asyncio.run(pipeline.build_video_graph("a fox runs", 832, 480, 3.0, first_frame_filename="a.png", last_frame_filename="b.png", seed=7))
    pictures = {n["inputs"]["image"] for n in graph.values() if n["class_type"] == "LoadImage"}
    assert pictures == {"a.png", "b.png"} and "WanFirstLastFrameToVideo" in _classes(graph)
    assert all("minimax" not in str(n["inputs"]).lower() for n in graph.values())


def test_a_text_only_shot_draws_a_z_image_keyframe_first(monkeypatch):
    import asyncio

    drawn = []

    async def keyframe(prompt, negative_prompt, width, height, seed):
        drawn.append((prompt, width, height))
        return "art_1.png", None

    pipeline = ChronoFlowPipeline()
    monkeypatch.setattr(pipeline, "generate_art_image_ex", keyframe)
    graph = asyncio.run(pipeline.build_video_graph("detailed_description:\na fox runs", 1344, 768, 5.06, seed=7))
    (prompt, width, height), = drawn
    assert prompt == "a fox runs" and width * height <= 832 * 480
    assert {n["inputs"]["image"] for n in graph.values() if n["class_type"] == "LoadImage"} == {"art_1.png"}


def test_chronoflow_has_no_graphs_of_its_own_for_text_to_image():
    # one text-to-image workflow for all of PanelFlow: engine/comfyui/art.py
    assert not hasattr(ChronoFlowPipeline, "build_qwen_image_prompt")
    assert not hasattr(ChronoFlowPipeline, "build_flux_image_prompt")


def test_generate_art_image_uses_the_central_art_engine_and_saves_into_the_input_folder(tmp_path, monkeypatch):
    import asyncio

    from engine.chronoflow import pipeline as pl

    seen = []

    class FakeArt:
        def generate(self, prompt, negative, width, height, seed, prefix, **kwargs):
            seen.append((prompt, negative, width, height, seed, prefix))
            return type("Img", (), {"png": b"png-bytes"})()

    monkeypatch.setattr(pl, "ArtEngine", FakeArt)
    monkeypatch.setattr(pl, "COMFY_INPUT_DIR", tmp_path)
    name = asyncio.run(ChronoFlowPipeline().generate_art_image("a fox", "blurry", "1344", 768, 5))
    assert seen == [("a fox", "blurry", 1344, 768, 5, "chronoflow_art")]
    assert (tmp_path / name).read_bytes() == b"png-bytes" and name.startswith("art_") and name.endswith(".png")


def test_build_inpaint_prompt():
    pipeline = ChronoFlowPipeline()
    graph = pipeline.build_inpaint_prompt(
        image_filename="source.png",
        mask_filename="mask.png",
        prompt="glowing cyan visor",
        denoise=0.85,
        steps=4,
        seed=999,
    )

    assert graph["3"]["inputs"]["image"] == "source.png"
    assert graph["4"]["inputs"]["image"] == "mask.png"
    assert graph["6"]["class_type"] == "SetLatentNoiseMask"
    assert graph["9"]["class_type"] == "ImageCompositeMasked"


@patch("subprocess.run")
def test_extract_tail_frame(mock_run, tmp_path):
    pipeline = ChronoFlowPipeline()
    video_file = tmp_path / "test_chunk.mp4"
    video_file.write_bytes(b"fake_video")
    out_img = tmp_path / "tail.png"

    # Simulate success
    def fake_run(cmd, **kwargs):
        out_img.write_bytes(b"fake_image")
        mock_res = MagicMock()
        mock_res.returncode = 0
        return mock_res

    mock_run.side_effect = fake_run

    success = pipeline.extract_tail_frame(video_file, out_img)
    assert success is True
    assert out_img.exists()
