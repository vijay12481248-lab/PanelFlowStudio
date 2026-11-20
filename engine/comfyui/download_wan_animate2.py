"""PanelFlow Studio - Wan Animate 2 (Wan2.2-Animate-2-14B) model downloader.

Per AGENTS.md, downloads need the owner's approval with the exact file, size and source first.
Reuses the resumable, checksum-verifying helpers of `download_wan21.py`.

  --inspect : print the exact manifest for approval (default).
  --verify  : check presence, size and SHA-256 of local files.
  --download: fetch the missing files (needs --approve or an interactive yes).

Only the ComfyUI-native files are pulled: ComfyUI 0.45 already ships
`WanAnimate2ToVideo` / `WanAnimate2Cache`, so no custom nodes are involved.
The UMT5 text encoder and the Wan2.1 VAE are already installed for Wan2.1 I2V and are reused.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

from engine.comfyui.download_wan21 import (
    DEFAULT_COMFY_ROOT,
    download_model,
    print_approval_report,
    verify_models,
)

HF_BASE_URL = "https://huggingface.co/Comfy-Org/Wan-Animate-2/resolve/main"
REUSED_TEXT_ENCODER = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
REUSED_VAE = "wan_2.1_vae.safetensors"  # the Wan2.1 VAE already on disk; Wan Animate 2 uses the same one

WAN_ANIMATE2_MANIFEST: List[Dict[str, Any]] = [
    {
        "id": "wan_animate_2_diffusion_int8",
        "name": "Wan Animate 2 14B DiT (INT8 convrot)",
        "subfolder": "diffusion_models",
        "filename": "wan_animate_2_int8_convrot.safetensors",
        "repo": "Comfy-Org/Wan-Animate-2",
        "rel_path": "diffusion_models/wan_animate_2_int8_convrot.safetensors",
        "url": f"{HF_BASE_URL}/diffusion_models/wan_animate_2_int8_convrot.safetensors",
        "size_bytes": 16653175528,
        "sha256": "0580ecdd65e47e97c30df9670d13a6c4a131d26de5a1faf2ccc78392d5167584",
        "required": True,
        "resolution": "480p",
        "description": "End-to-end character animation DiT: reference image + driving video in, 81-frame clip out. "
        "The official ComfyUI workflow's default (bf16 is 32.8 GB and does not fit the 16 GB card well).",
    },
    {
        "id": "wan_animate_2_lightx2v_lora",
        "name": "LightX2V I2V 14B 480p 4-Step LoRA",
        "subfolder": "loras",
        "filename": "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
        "repo": "Comfy-Org/Wan-Animate-2",
        "rel_path": "loras/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
        "url": f"{HF_BASE_URL}/loras/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors",
        "size_bytes": 738005744,
        "sha256": "85c4a61c30e0497aa44b91d93a893b624708461a56fe5485183b28fa07e2dfb3",
        "required": True,
        "resolution": "480p",
        "description": "Step-distillation LoRA the official workflow loads on the model: 6 steps, LCM sampler, shift 5.",
    },
    {
        "id": "wan_animate_2_clip_vision",
        "name": "CLIP Vision H (reference-image encoder)",
        "subfolder": "clip_vision",
        "filename": "clip_vision_h.safetensors",
        "repo": "Comfy-Org/Wan-Animate-2",
        "rel_path": "clip_vision/clip_vision_h.safetensors",
        "url": f"{HF_BASE_URL}/clip_vision/clip_vision_h.safetensors",
        "size_bytes": 1264219396,
        "sha256": "64a7ef761bfccbadbaa3da77366aac4185a6c58fa5de5f589b42a65bcc21f161",
        "required": True,
        "resolution": "all",
        "description": "CLIPVisionEncode of the character picture; the installed CLIP-ViT-H-14-laion2B file is a different "
        "packaging for IP-Adapter, so this exact file is pulled.",
    },
    {
        "id": "wan_animate_2_text_encoder",
        "name": "UMT5-XXL Text Encoder (FP8 scaled) - already installed for Wan2.1",
        "subfolder": "text_encoders",
        "filename": REUSED_TEXT_ENCODER,
        "repo": "Comfy-Org/Wan2.1 (already on disk)",
        "rel_path": f"text_encoders/{REUSED_TEXT_ENCODER}",
        "url": "",
        "size_bytes": 6735906897,
        "sha256": "c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68",
        "required": True,
        "resolution": "all",
        "description": "Loaded by CLIPLoader(type='wan'). Not downloaded again.",
    },
    {
        "id": "wan_animate_2_vae",
        "name": "Wan2.1 VAE - already installed for Wan2.1 I2V",
        "subfolder": "vae",
        "filename": REUSED_VAE,
        "repo": "Comfy-Org/Wan2.1 (already on disk)",
        "rel_path": f"vae/{REUSED_VAE}",
        "url": "",
        "size_bytes": 253815318,
        "sha256": "2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b",
        "required": True,
        "resolution": "all",
        "description": "The template's Wan2_1_VAE_bf16 is the same Wan2.1 VAE; the installed copy is reused.",
    },
]

_DOWNLOADABLE = [m for m in WAN_ANIMATE2_MANIFEST if m["url"]]


def manifest(comfy_root: Path) -> Dict[str, Any]:
    """The approval report: only files with a URL count towards the download size."""
    items = []
    for m in WAN_ANIMATE2_MANIFEST:
        target = comfy_root / "models" / m["subfolder"] / m["filename"]
        items.append({
            "name": m["name"],
            "filename": m["filename"],
            "subfolder": m["subfolder"],
            "target_path": str(target),
            "size_bytes": m["size_bytes"],
            "size_gb": round(m["size_bytes"] / (1024 ** 3), 2),
            "expected_sha256": m["sha256"],
            "source_repo": m["repo"],
            "url": m["url"],
            "description": m["description"],
            "exists": target.exists(),
            "reused": not m["url"],
        })
    total = sum(i["size_bytes"] for i in items if not i["reused"] and not i["exists"])
    report = {
        "family": "wan_animate_2",
        "variant": "int8",
        "items": items,
        "total_files": len(items),
        "total_bytes": total,
        "total_gb": round(total / (1024 ** 3), 2),
        "comfy_root": str(comfy_root),
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wan Animate 2 model downloader and verifier")
    parser.add_argument("--comfy-dir", type=Path, default=DEFAULT_COMFY_ROOT)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--approve", action="store_true")
    args = parser.parse_args(argv)

    report = manifest(args.comfy_dir)
    if args.inspect or (not args.verify and not args.download):
        print_approval_report(report)
        return 0

    if args.verify:
        res = verify_models(args.comfy_dir, quick=args.quick)
        for r in res["results"]:
            print(f" - {r['filename']}: {r['status']}")
        return 0 if res["ready"] else 1

    if args.download:
        print_approval_report(report)
        if not args.approve:
            if not sys.stdin.isatty():
                print("\n[ERROR] Non-interactive download requires explicit --approve (AGENTS.md).")
                return 2
            try:
                if input("\nDo you approve downloading these exact files? [y/N]: ").strip().lower() not in ("y", "yes"):
                    print("Download cancelled: owner approval was not granted.")
                    return 0
            except (EOFError, KeyboardInterrupt):
                return 2
        for item in report["items"]:
            if item["reused"]:
                continue
            dest = Path(item["target_path"])
            if not download_model(item, dest):
                print(f"[FAILED] {item['filename']}")
                return 1
        print("\n[SUCCESS] Wan Animate 2 models downloaded and verified.")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
