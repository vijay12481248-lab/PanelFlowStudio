"""Unit tests for the Wan 2.2 5B (TI2V) graphs, registry entries and download tooling."""
import hashlib
import json
from pathlib import Path

from engine.comfyui.art import _patch_workflow
from engine.comfyui.download_wan22 import WAN22_MODELS_MANIFEST, inspect_manifest, main as download_main
from engine.comfyui.registry import ComfyWorkflowRegistry

WORKFLOWS = Path(__file__).resolve().parents[2] / "engine" / "comfyui" / "workflows"


def test_wan22_workflows_registered_with_exact_checksums():
    registry = ComfyWorkflowRegistry()
    expected = {
        "wan22_5b_i2v": "5ea8b4f8c3da080d365f4450889c5499be5d10abb0f33370d727edc349512b9c",
        "wan22_5b_t2v": "e979ab2821e8b1b53fe45991070908d8da0d8952bea077aa3eabf4b086219b00",
    }
    for workflow_id, sha in expected.items():
        workflow, checksum = registry.load(workflow_id)
        assert isinstance(workflow, dict)
        assert checksum == sha
        assert checksum == hashlib.sha256((WORKFLOWS / registry.metadata(workflow_id)["filename"]).read_bytes()).hexdigest()


def test_wan22_metadata_and_models():
    registry = ComfyWorkflowRegistry()
    i2v = registry.metadata("wan22_5b_i2v")
    t2v = registry.metadata("wan22_5b_t2v")

    assert i2v["purpose"] == "image_to_video"
    assert t2v["purpose"] == "text_to_video"
    for meta in (i2v, t2v):
        assert meta["requires_gpu"] is True
        assert meta["gpu_vram_mb"] == 12000
        assert set(meta["model_files"]) == {
            "wan2.2_ti2v_5B_fp16.safetensors",
            "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
            "wan2.2_vae.safetensors",
        }
        assert "Wan22ImageToVideoLatent" in meta["required_nodes"]
        assert meta["dimension_policy"] == {"mode": "exact", "min": 256, "max": 1280, "multiple_of": 32}


def test_wan22_i2v_topology_matches_comfyui_template():
    """The graph follows ComfyUI's video_wan2_2_5B_ti2v template: shift 8, 20 steps, cfg 5, uni_pc, 24 fps."""
    registry = ComfyWorkflowRegistry()
    wf, _ = registry.load("wan22_5b_i2v")

    assert wf["1"]["inputs"]["unet_name"] == "wan2.2_ti2v_5B_fp16.safetensors"
    assert wf["2"]["inputs"]["model"] == ["1", 0] and wf["2"]["inputs"]["shift"] == 8.0
    assert wf["3"]["inputs"] == {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}
    assert wf["4"]["inputs"]["vae_name"] == "wan2.2_vae.safetensors"

    latent = wf["8"]["inputs"]
    assert latent["vae"] == ["4", 0]
    assert latent["start_image"] == ["5", 0]
    assert (latent["length"], latent["width"], latent["height"]) == (121, 832, 480)

    sampler = wf["9"]["inputs"]
    assert sampler["model"] == ["2", 0]
    assert sampler["positive"] == ["6", 0] and sampler["negative"] == ["7", 0]
    assert sampler["latent_image"] == ["8", 0]
    assert (sampler["steps"], sampler["cfg"], sampler["sampler_name"], sampler["scheduler"]) == (20, 5.0, "uni_pc", "simple")

    assert wf["10"]["inputs"] == {"samples": ["9", 0], "vae": ["4", 0]}
    assert wf["11"]["inputs"]["fps"] == 24.0
    assert wf["12"]["inputs"]["video"] == ["11", 0]


def test_wan22_patch_slots_substitute_without_mutating_source():
    registry = ComfyWorkflowRegistry()
    wf, _ = registry.load("wan22_5b_i2v")
    slots = registry.metadata("wan22_5b_i2v")["patch_slots"]

    patched = _patch_workflow(
        wf, slots,
        "the warrior turns and lifts the sword, cloth moving in the wind",
        "static frame, jitter, blur",
        832, 480, 424242, "video/panelflow_wan22_test",
        reference_image="panel_001.png",
    )
    assert patched["5"]["inputs"]["image"] == "panel_001.png"
    assert patched["6"]["inputs"]["text"].startswith("the warrior turns")
    assert patched["7"]["inputs"]["text"] == "static frame, jitter, blur"
    assert patched["8"]["inputs"]["width"] == 832 and patched["8"]["inputs"]["height"] == 480
    assert patched["9"]["inputs"]["seed"] == 424242
    assert patched["12"]["inputs"]["filename_prefix"] == "video/panelflow_wan22_test"

    assert wf["5"]["inputs"]["image"] == "panel_input.png"
    assert wf["9"]["inputs"]["seed"] == 0


def test_wan22_t2v_graph_has_no_reference_slot():
    registry = ComfyWorkflowRegistry()
    wf, _ = registry.load("wan22_5b_t2v")
    slots = registry.metadata("wan22_5b_t2v")["patch_slots"]

    assert "reference_image" not in slots
    assert "start_image" not in wf["7"]["inputs"]

    patched = _patch_workflow(wf, slots, "rain on a neon street", "jitter", 832, 480, 7, "video/t2v_test")
    assert patched["5"]["inputs"]["text"] == "rain on a neon street"
    assert patched["8"]["inputs"]["seed"] == 7


def test_wan22_manifest_and_approval_gate(tmp_path):
    assert [m["id"] for m in WAN22_MODELS_MANIFEST] == [
        "wan2.2_ti2v_5b_dit", "wan2.2_vae", "wan2.1_text_encoder_reused",
    ]
    dit = WAN22_MODELS_MANIFEST[0]
    assert dit["size_bytes"] == 9999658848
    assert dit["sha256"] == "456f901338bd9eadbded3828b819109a9b68e8a525ca5cf8d0049a69fcfeca1e"
    assert dit["url"].startswith("https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/")
    assert WAN22_MODELS_MANIFEST[2]["reuse"] is True

    res = inspect_manifest(tmp_path)
    assert res["total_files"] == 2
    assert res["total_bytes"] == 9999658848 + 1409400960

    assert download_main(["--download", "--comfy-dir", str(tmp_path)]) == 2  # no --approve: refused
    assert download_main(["--inspect", "--comfy-dir", str(tmp_path)]) == 0
    assert download_main(["--verify", "--quick", "--comfy-dir", str(tmp_path)]) == 1


def test_wan22_keeps_single_text_to_image_invariant():
    entries = json.loads((WORKFLOWS.parent / "workflow_registry.json").read_text(encoding="utf-8"))
    assert [e["id"] for e in entries if e.get("purpose") == "text_to_image"] == ["zimage_turbo"]
