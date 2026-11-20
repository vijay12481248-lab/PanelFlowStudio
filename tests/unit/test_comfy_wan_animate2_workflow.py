"""Wan Animate 2 (Wan2.2-Animate-2-14B): registry entry, graph wiring, motion-transfer prompts, driver validation and the
gated downloader manifest. No GPU, no ComfyUI: the graph is checked against the registry's own rules."""
import hashlib
import json
from pathlib import Path

import pytest

from engine.comfyui import art as comfy_art
from engine.comfyui.download_wan_animate2 import WAN_ANIMATE2_MANIFEST, main as download_main, manifest
from engine.comfyui.registry import ComfyWorkflowRegistry
from engine.original import animate
from engine.original.models import Bible, Character, Location, OriginalStory, Panel, Premise, Scene
from engine.original.shotspec import CharPose, ShotSpec

COMFY = Path(comfy_art.__file__).parent
ENTRY = next(e for e in json.loads((COMFY / "workflow_registry.json").read_text(encoding="utf-8")) if e["id"] == "wan_animate_2")
GRAPH = json.loads((COMFY / "workflows" / ENTRY["filename"]).read_text(encoding="utf-8"))


def story():
    bible = Bible(premise=Premise(title="T", genre="vox", logline="l", tone="t", setting="s"),
                  characters=[Character(id="biscuit", name="Biscuit", role="protagonist", age_group="adult",
                                        look="chubby orange tabby, white paws, green eyes, blue collar", personality="p", species="cat")],
                  locations=[Location(id="room", name="Room", look="dark room")])
    spec = ShotSpec(shot="medium", camera="eye_level", setting="a dark living room", lighting="blue moonlight", mood="tense",
                    key_visuals=["a phone"], characters=[CharPose(id="biscuit", side="center", pose="crouching",
                                                                  expression="focused", action="picks up the phone")])
    panel = Panel(id="p01_1", scene_id="sc1", shot=spec.shot, angle="eye_level", location_id="room", character_ids=["biscuit"],
                  action="a cat", caption="Biscuit hears a noise.", director=spec.model_dump())
    return OriginalStory(bible=bible, scenes=[Scene(id="sc1", location_id="room", character_ids=["biscuit"], summary="s", mood="m")],
                         panels=[panel])


def test_registry_entry_is_the_approved_graph_with_the_native_animate_nodes():
    assert hashlib.sha256((COMFY / "workflows" / ENTRY["filename"]).read_bytes()).hexdigest() == ENTRY["sha256"]
    assert ENTRY["purpose"] == "character_animation"
    assert {n["class_type"] for n in GRAPH.values()} == set(ENTRY["required_nodes"])
    assert {"WanAnimate2ToVideo", "WanAnimate2Cache"} <= set(ENTRY["required_nodes"])
    assert "wan_animate_2_int8_convrot.safetensors" in ENTRY["model_files"]
    ComfyWorkflowRegistry._validate_patch_slots("wan_animate_2", GRAPH, ENTRY)
    ComfyWorkflowRegistry()  # the registry parses with the new entry in place
    ComfyWorkflowRegistry().metadata("wan_animate_2")


def test_graph_wiring_is_the_official_motion_transfer_graph():
    # the character picture and the driving clip are the two inputs
    assert GRAPH["1"]["class_type"] == "LoadImage" and GRAPH["2"]["class_type"] == "LoadVideo"
    assert GRAPH["17"]["inputs"]["reference_image"] == ["1", 0]
    assert GRAPH["17"]["inputs"]["pose_video"] == ["3", 0]  # frames from GetVideoComponents
    assert GRAPH["17"]["inputs"]["positive_pose"] == ["7", 0]  # separate motion prompt
    assert GRAPH["17"]["inputs"]["clip_vision_output_pose"] == ["11", 0]  # CLIP vision of the first driving frame
    # distilled sampling: 6 steps, LCM, shift 5, cfg 1, with the pose branch cached
    assert GRAPH["14"]["inputs"]["lora_name"].startswith("lightx2v_I2V_14B_480p")
    assert GRAPH["15"]["class_type"] == "WanAnimate2Cache"
    assert GRAPH["18"]["inputs"]["steps"] == 6 and GRAPH["18"]["inputs"]["scheduler"] == "simple"
    assert GRAPH["19"]["inputs"]["sampler_name"] == "lcm"
    assert GRAPH["20"]["inputs"]["cfg"] == 1.0
    assert GRAPH["16"]["inputs"]["shift"] == 5.0
    # latent trimming and the video chain
    assert GRAPH["21"]["inputs"]["trim_amount"] == ["17", 3]
    assert GRAPH["22"]["inputs"]["samples"] == ["21", 0]
    assert GRAPH["23"]["inputs"]["images"] == ["22", 0]
    assert GRAPH["24"]["inputs"]["video"] == ["23", 0]


def test_patching_sets_looks_prompt_pose_prompt_driver_and_size():
    before = json.dumps(GRAPH, sort_keys=True)
    out = comfy_art._patch_workflow(GRAPH, ENTRY["patch_slots"], "Character Description: a cat\nBackground description: a room",
                                    "neg", 640, 368, 7, "video/beat", reference_image="pic.png",
                                    pose_image="drive.mp4", pose_prompt="a person waving")
    assert out["5"]["inputs"]["text"].startswith("Character Description: a cat")
    assert out["7"]["inputs"]["text"] == "a person waving"
    assert out["2"]["inputs"]["file"] == "drive.mp4"
    assert out["1"]["inputs"]["image"] == "pic.png"
    assert out["17"]["inputs"]["width"] == 640 and out["17"]["inputs"]["height"] == 368
    assert out["20"]["inputs"]["noise_seed"] == 7
    assert out["24"]["inputs"]["filename_prefix"] == "video/beat"
    assert json.dumps(GRAPH, sort_keys=True) == before  # the approved graph is never mutated


def test_prompts_split_looks_from_motion():
    s = story()
    looks = animate.animate2_looks_prompt(s, s.panels[0])
    pose = animate.animate2_pose_prompt(s, s.panels[0])
    assert "Character Description: Biscuit (chubby orange tabby, white paws, green eyes, blue collar)" in looks
    assert "Background description: a dark living room" in looks
    assert "picks up the phone" not in looks  # motion words belong to the pose prompt
    assert pose == "a person crouching, picks up the phone"


def test_animate2_refuses_to_run_without_a_driving_clip(tmp_path):
    s = story()
    (tmp_path / "panels").mkdir()
    (tmp_path / "panels" / "p01_1.png").write_bytes(b"png")
    with pytest.raises(ValueError, match="needs a driving clip"):
        animate.animate_beats(s, tmp_path, workflow_id=animate.WAN_ANIMATE2_ID)
    with pytest.raises(ValueError, match="driving clip not found"):
        animate.animate_beats(s, tmp_path, workflow_id=animate.WAN_ANIMATE2_ID, driver=tmp_path / "missing.mp4")


def test_animate2_driver_resolution_supports_one_clip_or_a_map():
    one = Path("a.mp4")
    assert animate._driver_for("p01_1", one) == one
    assert animate._driver_for("p01_1", {"p01_1": "b.mp4"}) == Path("b.mp4")
    assert animate._driver_for("p02_1", {"p01_1": "b.mp4", "*": "c.mp4"}) == Path("c.mp4")
    assert animate._driver_for("p02_1", {"p01_1": "b.mp4"}) is None
    assert animate._driver_for("p01_1", None) is None


def test_download_manifest_is_exact_and_never_re_downloads_installed_models(tmp_path):
    by_id = {m["id"]: m for m in WAN_ANIMATE2_MANIFEST}
    dit = by_id["wan_animate_2_diffusion_int8"]
    assert dit["filename"] == "wan_animate_2_int8_convrot.safetensors"
    assert dit["size_bytes"] == 16653175528
    assert dit["sha256"] == "0580ecdd65e47e97c30df9670d13a6c4a131d26de5a1faf2ccc78392d5167584"
    assert dit["url"].startswith("https://huggingface.co/Comfy-Org/Wan-Animate-2/resolve/main/")
    assert by_id["wan_animate_2_text_encoder"]["url"] == ""  # already installed: no download
    assert by_id["wan_animate_2_vae"]["url"] == ""
    assert sum(1 for m in WAN_ANIMATE2_MANIFEST if m["url"]) == 3
    report = manifest(tmp_path)
    assert report["total_bytes"] == 16653175528 + 738005744 + 1264219396
    assert [i["filename"] for i in report["items"] if i["reused"]] == ["umt5_xxl_fp8_e4m3fn_scaled.safetensors", "wan_2.1_vae.safetensors"]


def test_downloader_requires_explicit_approval(tmp_path):
    assert download_main(["--download", "--comfy-dir", str(tmp_path)]) == 2
    assert download_main(["--inspect", "--comfy-dir", str(tmp_path)]) == 0
    assert download_main(["--verify", "--quick", "--comfy-dir", str(tmp_path)]) == 1
