"""PanelFlow Studio - Wan2.2 5B (TI2V) model downloader and verifier.

The fast Wan 2.2 model: one 10 GB DiT that does text-to-video and image-to-video at
720p/24 fps, small enough for the RTX 5060 Ti's 16 GB. ComfyUI template
`video_wan2_2_5B_ti2v.json` is the reference for the graph and the settings.

Comports with AGENTS.md: "Downloads of models/files need the owner's approval with the
exact file, size and source first."

  --inspect : exact file, size, source and hash report for owner approval (default)
  --verify  : local presence, size and SHA-256 verification
  --download: download missing files (requires --approve or an interactive "yes")
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

from engine.comfyui.download_wan21 import compute_sha256, download_model

DEFAULT_COMFY_ROOT = Path(r"E:\VIJAY SEKAR\ComfyUI")
HF_BASE_URL = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main"

# Wan2.2 TI2V-5B. The text encoder is the one Wan2.1 already installed; it is verified
# here but never downloaded twice.
WAN22_MODELS_MANIFEST: List[Dict[str, Any]] = [
    {
        "id": "wan2.2_ti2v_5b_dit",
        "name": "Wan2.2 TI2V-5B DiT (FP16)",
        "subfolder": "diffusion_models",
        "filename": "wan2.2_ti2v_5B_fp16.safetensors",
        "repo": "Comfy-Org/Wan_2.2_ComfyUI_Repackaged",
        "rel_path": "split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors",
        "url": f"{HF_BASE_URL}/split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors",
        "size_bytes": 9999658848,
        "sha256": "456f901338bd9eadbded3828b819109a9b68e8a525ca5cf8d0049a69fcfeca1e",
        "reuse": False,
        "description": "The 5B text+image-to-video DiT (native 1280x704 @ 24 fps). Apache-2.0.",
    },
    {
        "id": "wan2.2_vae",
        "name": "Wan2.2 3D Video VAE",
        "subfolder": "vae",
        "filename": "wan2.2_vae.safetensors",
        "repo": "Comfy-Org/Wan_2.2_ComfyUI_Repackaged",
        "rel_path": "split_files/vae/wan2.2_vae.safetensors",
        "url": f"{HF_BASE_URL}/split_files/vae/wan2.2_vae.safetensors",
        "size_bytes": 1409400960,
        "sha256": "e40321bd36b9709991dae2530eb4ac303dd168276980d3e9bc4b6e2b75fed156",
        "reuse": False,
        "description": "Wan2.2's own VAE. The Wan2.1 VAE is not interchangeable with the 5B DiT.",
    },
    {
        "id": "wan2.1_text_encoder_reused",
        "name": "UMT5-XXL Text Encoder (FP8 Scaled) - already installed",
        "subfolder": "text_encoders",
        "filename": "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        "repo": "Comfy-Org/Wan_2.1_ComfyUI_repackaged (already on disk)",
        "rel_path": "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        "url": "https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors",
        "size_bytes": 6735906897,
        "sha256": "c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68",
        "reuse": True,
        "description": "Loaded by CLIPLoader(type='wan'); Wan2.1 installed it already, so it is verified but not downloaded again.",
    },
]


def _target(comfy_root: Path, item: Dict[str, Any]) -> Path:
    return comfy_root / "models" / item["subfolder"] / item["filename"]


def inspect_manifest(comfy_root: Path) -> Dict[str, Any]:
    items = []
    for m in WAN22_MODELS_MANIFEST:
        path = _target(comfy_root, m)
        items.append({
            "id": m["id"],
            "name": m["name"],
            "filename": m["filename"],
            "subfolder": m["subfolder"],
            "target_path": str(path),
            "size_bytes": m["size_bytes"],
            "size_gb": round(m["size_bytes"] / (1024 ** 3), 2),
            "expected_sha256": m["sha256"],
            "source_repo": m["repo"],
            "url": m["url"],
            "reuse": m["reuse"],
            "description": m["description"],
            "exists": path.exists(),
        })
    needed = [i for i in items if not i["reuse"] and not i["exists"]]
    total = sum(i["size_bytes"] for i in needed)
    return {
        "comfy_root": str(comfy_root),
        "total_files": len(needed),
        "total_bytes": total,
        "total_gb": round(total / (1024 ** 3), 2),
        "items": items,
    }


def verify_models(comfy_root: Path, quick: bool = False) -> Dict[str, Any]:
    results = []
    ready = True
    for m in WAN22_MODELS_MANIFEST:
        path = _target(comfy_root, m)
        entry = {"name": m["name"], "filename": m["filename"], "path": str(path),
                 "expected_bytes": m["size_bytes"], "expected_sha256": m["sha256"], "status": "UNKNOWN"}
        if not path.exists():
            entry["status"] = "MISSING"
            ready = False
        elif path.stat().st_size != m["size_bytes"]:
            entry["status"] = f"SIZE_MISMATCH (got {path.stat().st_size}, expected {m['size_bytes']})"
            ready = False
        elif quick:
            entry["status"] = "OK (size matched)"
        else:
            actual = compute_sha256(path)
            entry["actual_sha256"] = actual
            if actual.lower() == m["sha256"].lower():
                entry["status"] = "VERIFIED_OK"
            else:
                entry["status"] = f"HASH_MISMATCH (got {actual})"
                ready = False
        results.append(entry)
    return {"ready": ready, "results": results}


def print_approval_report(manifest: Dict[str, Any]) -> None:
    print("=" * 80)
    print(" PANELFLOW STUDIO - WAN 2.2 5B (FAST) MODEL DOWNLOAD APPROVAL REPORT")
    print(" (AGENTS.md: downloads need the owner's approval with the exact file,")
    print("  size and source first)")
    print("=" * 80)
    print(f"ComfyUI Root:    {manifest['comfy_root']}")
    print(f"Files to fetch:  {manifest['total_files']}")
    print(f"Total download:  {manifest['total_gb']} GB ({manifest['total_bytes']:,} bytes)")
    print("-" * 80)
    for i, item in enumerate(manifest["items"], 1):
        if item["reuse"]:
            status = "[REUSED - already on disk]" if item["exists"] else "[MISSING - must be fetched by download_wan21.py]"
        else:
            status = "[INSTALLED]" if item["exists"] else "[NOT DOWNLOADED]"
        print(f"{i}. {item['name']} {status}")
        print(f"   Target:          models/{item['subfolder']}/{item['filename']}")
        print(f"   Exact size:      {item['size_bytes']:,} bytes ({item['size_gb']} GB)")
        print(f"   Expected SHA256: {item['expected_sha256']}")
        print(f"   Source:          {item['source_repo']}")
        print(f"   Direct URL:      {item['url']}")
        print(f"   Licence/notes:   {item['description']}")
        print("-" * 80)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wan2.2 5B (TI2V) model downloader and verifier")
    parser.add_argument("--comfy-dir", type=Path, default=DEFAULT_COMFY_ROOT, help="ComfyUI installation path")
    parser.add_argument("--inspect", action="store_true", help="print the exact approval report")
    parser.add_argument("--verify", action="store_true", help="verify presence, size and checksums")
    parser.add_argument("--quick", action="store_true", help="size-only verification (skip SHA-256)")
    parser.add_argument("--download", action="store_true", help="download missing files")
    parser.add_argument("--approve", action="store_true", help="explicit owner approval for non-interactive download")
    args = parser.parse_args(argv)

    manifest = inspect_manifest(args.comfy_dir)

    if args.verify:
        print(f"Verifying Wan2.2 models in {args.comfy_dir / 'models'}...")
        res = verify_models(args.comfy_dir, quick=args.quick)
        for r in res["results"]:
            print(f" - {r['filename']}: {r['status']}")
        print("\n[ALL MODELS READY]" if res["ready"] else "\n[MODELS MISSING OR INCOMPLETE]")
        return 0 if res["ready"] else 1

    if not args.download:
        print_approval_report(manifest)
        return 0

    print_approval_report(manifest)
    if not args.approve:
        if not sys.stdin.isatty():
            print("\n[ERROR] Non-interactive download requires the explicit --approve flag (AGENTS.md).")
            return 2
        try:
            if input("\nDo you approve downloading these exact files? [y/N]: ").strip().lower() not in ("y", "yes"):
                print("Download cancelled: owner approval was not granted.")
                return 0
        except (EOFError, KeyboardInterrupt):
            print("\nDownload cancelled: input stream closed.")
            return 2

    for m in WAN22_MODELS_MANIFEST:
        if m["reuse"]:
            path = _target(args.comfy_dir, m)
            if not path.exists():
                print(f"[ERROR] {m['filename']} is not on disk; fetch it with "
                      "engine.comfyui.download_wan21 --download first.")
                return 1
            print(f"[REUSED] {m['filename']} already installed.")
            continue
        item = next(i for i in manifest["items"] if i["id"] == m["id"])
        if not download_model(item, Path(item["target_path"])):
            print(f"[FAILED] {m['filename']}")
            return 1
    print("\n[SUCCESS] Wan2.2 5B models downloaded and verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
