"""zimage_character_pose: draw a given character in the pose of a pose map (side-by-side in-context inpaint)."""
import hashlib
import json
from pathlib import Path

import pytest

from engine.comfyui import art as art_mod
from engine.comfyui.art import CHARACTER_POSE_WORKFLOW_ID, IMAGE_WORKFLOW_IDS, ArtEngine, ComfyImageGenerationError

COMFY = Path(art_mod.__file__).parent
ENTRY = {e["id"]: e for e in json.loads((COMFY / "workflow_registry.json").read_text(encoding="utf-8"))}[CHARACTER_POSE_WORKFLOW_ID]
RAW = (COMFY / "workflows" / ENTRY["filename"]).read_bytes()


class _Registry:
    def preflight(self, workflow_id):
        return {"ready": True, "missing_nodes": [], "missing_models": []}

    def load(self, workflow_id):
        return json.loads(RAW), ENTRY["sha256"]

    def metadata(self, workflow_id):
        return {key: ENTRY[key] for key in ("patch_slots", "dimension_policy", "model_files")}


class _Client:
    submitted = None

    def submit_prompt(self, workflow, client_id=None):
        self.submitted = workflow
        raise RuntimeError("stop after submit")


def _generate(client, references):
    ArtEngine(client=client, registry=_Registry()).generate(
        "a navy monkey running fast", width=768, height=1024, seed=5,
        workflow_id=CHARACTER_POSE_WORKFLOW_ID, reference_images=references)


def test_registry_entry_matches_the_graph():
    assert CHARACTER_POSE_WORKFLOW_ID in IMAGE_WORKFLOW_IDS
    assert hashlib.sha256(RAW).hexdigest() == ENTRY["sha256"]
    graph = json.loads(RAW)
    assert sorted({node["class_type"] for node in graph.values()}) == sorted(ENTRY["required_nodes"])
    for name, slot in ENTRY["patch_slots"].items():
        node = graph[slot["node_id"]]
        assert node["class_type"] == slot["class_type"] and slot["input"] in node["inputs"], name


def test_the_sprite_sheet_lora_stays_out():
    """With zimage_gamedev_sprites_v1 loaded, the in-context cell filled with panels and splatter (measured 2026-12-11)."""
    assert not [n for n in json.loads(RAW).values() if n["class_type"].startswith("LoraLoader")]


def test_character_then_pose_map_size_prompt_and_seed_reach_the_graph():
    client = _Client()
    with pytest.raises(RuntimeError, match="stop after submit"):
        _generate(client, ["hero.png", "pose.png"])
    graph = client.submitted
    assert graph["5"]["inputs"]["image"] == "hero.png"
    assert graph["6"]["inputs"]["image"] == "pose.png"
    assert graph["16"]["inputs"]["string_b"] == "a navy monkey running fast"
    assert (graph["8"]["inputs"]["target_width"], graph["8"]["inputs"]["target_height"]) == (768, 1024)
    assert graph["21"]["inputs"]["seed"] == 5


def test_the_prompt_continues_the_sentence_about_the_right_hand_figure():
    """The action has to lead: with it only later in the prompt, arms stayed down and crouches stood up (2026-12-11)."""
    lead = json.loads(RAW)["16"]["inputs"]
    assert lead["string_a"].endswith("right") and lead["delimiter"] == " "


@pytest.mark.parametrize("references", [["hero.png"], ["hero.png", "pose.png", "extra.png"]])
def test_needs_exactly_a_character_and_a_pose_map(references):
    with pytest.raises(ComfyImageGenerationError):
        _generate(_Client(), references)


def test_reference_is_scaled_down_in_its_cell_and_the_new_half_starts_white():
    """The full-height reference made the model draw the character that big (clipped at the edge); the grey outpaint
    fill made the background grey. Measured on real generations: background 227 -> 254, no clipping."""
    graph = json.loads(RAW)
    scaled = [n for n in graph.values() if n["class_type"] == "ImageScaleBy"]
    assert len(scaled) == 1 and 0.5 <= scaled[0]["inputs"]["scale_by"] < 1.0
    fill = [n for n in graph.values() if n["class_type"] == "EmptyImage" and n["inputs"]["color"] == 0xFFFFFF]
    assert fill, "the half that is generated must start white, not the outpaint grey"
    inpaint = graph[graph["14"]["inputs"]["inpaint_image"][0]]
    assert inpaint["class_type"] == "ImageStitch" and inpaint["inputs"]["direction"] == "right"
    assert graph["19"]["inputs"]["pixels"] == graph["14"]["inputs"]["inpaint_image"]
