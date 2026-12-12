"""Download the approved benchmark candidate weights (owner-approved 2026-12-11) via
huggingface_hub (Xet-accelerated), verify SHA-256 against the HF LFS oid, and place each
file flat in its ComfyUI models folder. Idempotent: a file whose hash already matches is skipped.
"""
from __future__ import annotations

import hashlib
import shutil
import sys
from pathlib import Path

COMFY_MODELS = Path(r"E:\VIJAY SEKAR\ComfyUI\models")
HERE = Path(__file__).parent
STAGING = HERE / "assets" / "downloads_staging"

# (repo, repo_path, dest_path, expected_sha256)
FILES = [
    ("Comfy-Org/Flux-2-Klein-4B", "split_files/diffusion_models/flux-2-klein-4b.safetensors",
     COMFY_MODELS / "diffusion_models" / "flux-2-klein-4b.safetensors",
     "ec3d4e733a771f61c052fb4856c48b336c55eaf2c65487c2a1faeb9bbda7a343"),
    ("Comfy-Org/Flux-2-Klein-4B", "split_files/vae/flux2-vae.safetensors",
     COMFY_MODELS / "vae" / "flux2-vae.safetensors",
     "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3"),
    ("Comfy-Org/Z-Image", "split_files/diffusion_models/z_image_int8_convrot.safetensors",
     COMFY_MODELS / "diffusion_models" / "z_image_int8_convrot.safetensors",
     "eb2b470694fbd9778f15efd309000ea0091312c018c10a352c120b1da9bf4279"),
    ("QuantStack/Qwen-Image-Edit-2509-GGUF", "Qwen-Image-Edit-2509-Q4_K_M.gguf",
     COMFY_MODELS / "diffusion_models" / "Qwen-Image-Edit-2509-Q4_K_M.gguf",
     "08f27cdf3e760edef5136ab0afdb9d3ed7a2799bd730b8d5cd9ecb291d808425"),
    ("Comfy-Org/Qwen-Image", "split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors",
     COMFY_MODELS / "text_encoders" / "qwen_2.5_vl_7b_fp8_scaled.safetensors",
     "cb5636d852a0ea6a9075ab1bef496c0db7aef13c02350571e388aea959c5c0b4"),
    ("Comfy-Org/Qwen-Image", "split_files/vae/qwen_image_vae.safetensors",
     COMFY_MODELS / "vae" / "qwen_image_vae.safetensors",
     "a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f"),
    ("stabilityai/stable-diffusion-xl-base-1.0", "sd_xl_base_1.0.safetensors",
     COMFY_MODELS / "checkpoints" / "sd_xl_base_1.0.safetensors",
     "31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b"),
    ("xinsir/controlnet-union-sdxl-1.0", "diffusion_pytorch_model.safetensors",
     COMFY_MODELS / "controlnet" / "xinsir-controlnet-union-sdxl.safetensors",
     "a9e13fd61f3193887791c8a0dd07a07202174dc47d5ddaea94ea1344f07c7467"),
    ("yzd-v/DWPose", "dw-ll_ucoco_384.onnx",
     HERE / "assets" / "dwpose" / "dw-ll_ucoco_384.onnx",
     "724f4ff2439ed61afb86fb8a1951ec39c6220682803b4a8bd4f598cd913b1843"),
    ("yzd-v/DWPose", "yolox_l.onnx",
     HERE / "assets" / "dwpose" / "yolox_l.onnx",
     "7860ae79de6c89a3c1eb72ae9a2756c0ccfbe04b7791bb5880afabd97855a411"),
]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    from huggingface_hub import hf_hub_download

    STAGING.mkdir(parents=True, exist_ok=True)
    failures = []
    for repo, repo_path, dest, expected in FILES:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and sha256_of(dest) == expected:
            print(f"OK (already present, hash matches) {dest.name}", flush=True)
            continue
        print(f"DOWNLOADING {repo}/{repo_path} -> {dest}", flush=True)
        try:
            got = hf_hub_download(repo_id=repo, filename=repo_path, local_dir=str(STAGING))
        except Exception as exc:  # noqa: BLE001 - report and continue with the rest
            print(f"FAILED {repo}/{repo_path}: {exc}", flush=True)
            failures.append(str(dest))
            continue
        src = Path(got)
        if sha256_of(src) != expected:
            print(f"HASH MISMATCH {src} (expected {expected})", flush=True)
            failures.append(str(dest))
            continue
        shutil.move(str(src), str(dest))
        print(f"OK {dest} ({dest.stat().st_size / 1e9:.2f} GB, sha256 verified)", flush=True)
    if failures:
        print("FAILURES:\n" + "\n".join(failures), flush=True)
        return 1
    print("ALL DOWNLOADS COMPLETE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
