"""Z-Image image-to-image editing and masked redraw (they replace the MiniMax H3 edit and Qwen inpaint graphs)."""
import pytest

from engine.comfyui import ComfyWorkflowRegistry
from engine.comfyui.art import EDIT_WORKFLOW_ID, IMAGE_WORKFLOW_IDS, ComfyImageGenerationError, _patch_workflow
from engine.comfyui.service import INPAINT_WORKFLOW_ID, edit_size


def test_ids():
    assert EDIT_WORKFLOW_ID == "zimage_edit" and EDIT_WORKFLOW_ID in IMAGE_WORKFLOW_IDS
    assert INPAINT_WORKFLOW_ID == "zimage_inpaint"


@pytest.mark.parametrize("workflow_id", ["zimage_edit", "zimage_inpaint"])
def test_graphs_verify_and_use_only_z_image_files(workflow_id):
    registry = ComfyWorkflowRegistry()
    registry.load(workflow_id)
    assert registry.metadata(workflow_id)["model_files"] == ["z_image_turbo_int8_convrot.safetensors", "qwen_3_4b.safetensors", "ae.safetensors"]


def test_edit_graph_encodes_the_picture_and_keeps_its_default_strength():
    registry = ComfyWorkflowRegistry()
    graph, _ = registry.load("zimage_edit")
    slots = registry.metadata("zimage_edit")["patch_slots"]
    out = _patch_workflow(graph, slots, "a red coat", None, 768, 1344, 5, "x", reference_image="in.png")
    assert out["13"]["inputs"]["image"] == "in.png"
    assert out["8"]["inputs"]["denoise"] == pytest.approx(0.9)
    assert (out["16"]["inputs"]["width"], out["16"]["inputs"]["height"]) == (768, 1344)


def test_edit_size_keeps_the_shape_on_the_16_grid_within_the_model_range():
    assert edit_size(1024, 1024) == (1024, 1024)
    assert edit_size(4000, 2000) == (2048, 1024)
    assert edit_size(1000, 700) == (992, 704)
    with pytest.raises(ComfyImageGenerationError):
        edit_size(0, 100)
    with pytest.raises(ComfyImageGenerationError, match="too wide or too tall"):
        edit_size(4000, 200)
