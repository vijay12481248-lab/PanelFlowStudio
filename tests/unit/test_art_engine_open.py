"""Z-Image Turbo is the only PRODUCTION art model; HiDream-I1 Fast (removed 2026-12-04) and Qwen Image 2.1 are gone.
FLUX.2 klein returned 2026-12-11 as a benchmark CANDIDATE (owner-approved re-download, Apache-2.0 verified) -
selectable by explicit workflow_id for measurement, never the default. See docs/IMAGE_MODEL_RESEARCH_REPORT.md."""
import hashlib
import json
from pathlib import Path

import pytest

from engine.comfyui import art as art_mod
from engine.comfyui.art import ART_WORKFLOW_ID, LEGACY_QWEN_WORKFLOW_ID, ZIMAGE_WORKFLOW_ID, ArtEngine, ComfyImageGenerationError

COMFY = Path(art_mod.__file__).parent
REGISTRY = {e["id"]: e for e in json.loads((COMFY / "workflow_registry.json").read_text(encoding="utf-8"))}
TEXT_TO_IMAGE = (ZIMAGE_WORKFLOW_ID,)


def test_zimage_is_the_art_model_and_hidream_klein_and_qwen_are_not_selectable():
    assert ART_WORKFLOW_ID == "zimage_turbo" and ZIMAGE_WORKFLOW_ID == "zimage_turbo"
    assert REGISTRY[ZIMAGE_WORKFLOW_ID]["purpose"] == "text_to_image"
    assert "hidream_i1_fast" not in REGISTRY  # weights and entry removed at the owner's request
    assert not (COMFY / "workflows" / "hidream_i1_fast.api.json").exists()
    for wid in TEXT_TO_IMAGE:
        assert wid in art_mod.IMAGE_WORKFLOW_IDS
    assert LEGACY_QWEN_WORKFLOW_ID not in REGISTRY  # Qwen Image 2.1 weights deleted (research licence)
    # klein is a benchmark candidate again (2026-12-11): selectable by explicit id, purpose is
    # *_candidate (not text_to_image), and the production default is still zimage_turbo.
    for candidate, purpose in (("flux2_klein_4b", "text_to_image_candidate"), ("flux2_klein_4b_ref", "image_edit_candidate")):
        assert candidate in art_mod.IMAGE_WORKFLOW_IDS and REGISTRY[candidate]["purpose"] == purpose
    assert ART_WORKFLOW_ID == "zimage_turbo"


def test_only_one_text_to_image_entry_is_left():
    purposes = [e["purpose"] for e in REGISTRY.values()]
    assert purposes.count("text_to_image") == 1 and purposes.count("text_to_image_alt") == 0


@pytest.mark.parametrize("workflow_id", TEXT_TO_IMAGE)
def test_graphs_have_matching_checksums_and_real_slots(workflow_id):
    entry = REGISTRY[workflow_id]
    raw = (COMFY / "workflows" / entry["filename"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
    graph = json.loads(raw)
    for name, slot in entry["patch_slots"].items():
        node = graph[slot["node_id"]]
        assert node["class_type"] == slot["class_type"] and slot["input"] in node["inputs"], name


class _Registry:
    def preflight(self, workflow_id):
        return {"ready": True, "missing_nodes": [], "missing_models": []}

    def load(self, workflow_id):
        return json.loads((COMFY / "workflows" / REGISTRY[workflow_id]["filename"]).read_text(encoding="utf-8")), "0" * 64

    def metadata(self, workflow_id):
        e = REGISTRY[workflow_id]
        return {"patch_slots": e["patch_slots"], "dimension_policy": e["dimension_policy"], "model_files": e["model_files"]}


class _Client:
    def __init__(self):
        self.submitted = []

    def submit_prompt(self, workflow, client_id=None):
        self.submitted.append(workflow)
        raise RuntimeError("stop after submit")


def _submit(**kw):
    client = _Client()
    with pytest.raises(RuntimeError, match="stop after submit"):
        ArtEngine(client=client, registry=_Registry()).generate("the dad whistles", width=768, height=1344, seed=5, **kw)
    return client.submitted[0]


@pytest.mark.parametrize("workflow_id,text_node,latent_node,seed_node", [(ZIMAGE_WORKFLOW_ID, "5", "7", "8")])
def test_prompt_size_and_seed_reach_the_graph(workflow_id, text_node, latent_node, seed_node):
    graph = _submit(workflow_id=workflow_id)
    assert graph[text_node]["inputs"]["text"] == "the dad whistles"
    assert (graph[latent_node]["inputs"]["width"], graph[latent_node]["inputs"]["height"], graph[seed_node]["inputs"]["seed"]) == (768, 1344, 5)


@pytest.mark.parametrize("workflow_id", TEXT_TO_IMAGE)
def test_text_to_image_models_refuse_reference_pictures_before_any_gpu_time(workflow_id):
    with pytest.raises(ComfyImageGenerationError, match="text to image only"):
        ArtEngine(client=_Client(), registry=_Registry()).generate("x", width=768, height=1344, reference_image=b"a", workflow_id=workflow_id)


def test_the_prompt_reaches_zimage_exactly_as_written():
    styled = "flat cartoon, thick outlines, no text, no letters. Scene: a guy"
    graph = _submit(workflow_id=ZIMAGE_WORKFLOW_ID)
    client = _Client()
    with pytest.raises(RuntimeError, match="stop after submit"):
        ArtEngine(client=client, registry=_Registry()).generate(styled, width=768, height=1344, seed=5)
    assert client.submitted[0]["5"]["inputs"]["text"] == styled
    assert graph["5"]["inputs"]["text"] == "the dad whistles"
