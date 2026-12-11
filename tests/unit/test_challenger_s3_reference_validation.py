"""Reference picture slots across the approved workflows: a workflow that binds a picture through LoadImage must refuse to run without one."""
import json
from pathlib import Path

import pytest

from engine.comfyui import art as art_mod
from engine.comfyui.art import ComfyImageGenerationError, _patch_workflow
from engine.comfyui.registry import ComfyWorkflowRegistry

REGISTRY = json.loads((Path(art_mod.__file__).parent / "workflow_registry.json").read_text(encoding="utf-8"))
OPTIONAL_PICTURES = {"wan22_14b_flf2v_fast"}  # first and/or last picture: each end may be left out
REFERENCE_IDS = [w["id"] for w in REGISTRY if "reference_image" in w["patch_slots"] and w["id"] not in OPTIONAL_PICTURES]


def test_the_expected_workflows_take_a_picture():
    assert {"zimage_edit", "zimage_inpaint", "wan22_14b_i2v", "wan22_14b_i2v_fast"} <= set(REFERENCE_IDS)
    assert "zimage_turbo" not in REFERENCE_IDS


@pytest.mark.parametrize("workflow_id", REFERENCE_IDS)
def test_omitting_the_picture_is_refused(workflow_id):
    registry = ComfyWorkflowRegistry()
    graph, _ = registry.load(workflow_id)
    slots = registry.metadata(workflow_id)["patch_slots"]
    assert slots["reference_image"]["class_type"] == "LoadImage"
    with pytest.raises(ComfyImageGenerationError, match="required patch slot"):
        _patch_workflow(graph, slots, "a prompt", None, 1024, 1024, 1, "x")
