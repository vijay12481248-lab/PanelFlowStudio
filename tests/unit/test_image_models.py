"""Unified image-model registry (engine/comfyui/image_models.py) + candidate workflow integrity."""
import hashlib
import json
from pathlib import Path

import pytest

from engine.comfyui import art as art_mod
from engine.comfyui.art import _patch_workflow
from engine.comfyui.image_models import ImageModelError, ImageModelRegistry

COMFY = Path(art_mod.__file__).parent
WORKFLOWS = {e["id"]: e for e in json.loads((COMFY / "workflow_registry.json").read_text(encoding="utf-8"))}
REG = ImageModelRegistry()

CANDIDATE_IDS = ("flux1_schnell", "sdxl_base", "sdxl_pose", "zimage_base",
                 "zimage_turbo_pose", "zimage_base_pose", "qwen_image_edit_2509")


def test_production_default_is_zimage_turbo_and_the_only_text_to_image_purpose():
    assert REG.production_default().name == "z-image-turbo"
    assert [e["id"] for e in WORKFLOWS.values() if e["purpose"] == "text_to_image"] == ["zimage_turbo"]
    assert art_mod.ART_WORKFLOW_ID == "zimage_turbo"


def test_every_registry_workflow_reference_exists_and_checksums_match():
    assert REG.validate_against(set(WORKFLOWS)) == []
    for wid in CANDIDATE_IDS + ("flux2_klein_4b", "flux2_klein_4b_ref"):
        entry = WORKFLOWS[wid]
        raw = (COMFY / "workflows" / entry["filename"]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"], wid
        graph = json.loads(raw)
        for slot_name, slot in entry["patch_slots"].items():
            node = graph[slot["node_id"]]
            assert node["class_type"] == slot["class_type"] and slot["input"] in node["inputs"], (wid, slot_name)
        assert wid in art_mod.IMAGE_WORKFLOW_IDS


def test_candidate_purposes_never_collide_with_production_purposes():
    for wid in CANDIDATE_IDS:
        assert WORKFLOWS[wid]["purpose"] not in ("text_to_image", "image_edit", "inpaint")


def test_licensing_gate_refuses_noncommercial_models():
    for name in ("qwen-image-21", "flux1-dev-family", "sd35-hunyuan-krea-anima"):
        with pytest.raises(ImageModelError, match="commercial licensing gate"):
            REG.resolve(name, "text_to_image")


def test_benchmark_only_model_requires_explicit_opt_in():
    with pytest.raises(ImageModelError, match="benchmark_only"):
        REG.resolve("sdxl-base", "pose_control")
    assert REG.resolve("sdxl-base", "pose_control", allow_benchmark_only=True) == "sdxl_pose"
    assert not REG.get("sdxl-base").production_allowed  # OpenRAIL: commercial OK but outside Apache-only policy


def test_resolve_and_unknown_model():
    assert REG.resolve("z-image-turbo", "text_to_image") == "zimage_turbo"
    assert REG.resolve("qwen-image-edit-2509", "image_edit") == "qwen_image_edit_2509"
    with pytest.raises(ImageModelError, match="Unknown image model"):
        REG.get("midjourney")
    with pytest.raises(ImageModelError, match="no workflow for capability"):
        REG.resolve("flux1-schnell", "image_edit")


def test_flux_prompt_slot_mirrors_clip_l_into_t5xxl():
    entry = WORKFLOWS["flux1_schnell"]
    graph = json.loads((COMFY / "workflows" / entry["filename"]).read_text(encoding="utf-8"))
    patched = _patch_workflow(graph, entry["patch_slots"], "a fox", "", 1024, 768, 7, "bench_flux")
    inputs = patched["3"]["inputs"]
    assert inputs["clip_l"] == "a fox" and inputs["t5xxl"] == "a fox"
    assert graph["3"]["inputs"]["clip_l"] == "prompt"  # approved graph not mutated
