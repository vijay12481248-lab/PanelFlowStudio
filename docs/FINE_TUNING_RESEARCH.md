# Fine-Tuning Research — Training on Our Own Game-Art Datasets

**Date:** 2026-12-11 · Scope: LoRA / full fine-tune / DreamBooth-style character training / ControlNet training for the shortlisted Apache bases, on RTX 5060 Ti 16 GB + 32 GB RAM, and the licensing of the resulting derivatives (see `COMMERCIAL_LICENSE_AUDIT.md` for the legal gate detail).

## 1. Toolkits (all license-clean)

| Toolkit | License | Summary | Covers (this shortlist) |
|---|---|---|---|
| **ai-toolkit** (ostris) | MIT | Browser UI training manager; fastest path for character LoRAs | Z-Image Base (native) + Z-Image Turbo (via training adapter), Qwen-Image family, FLUX.1/2 (klein), SDXL, ERNIE-Image (reported day-0) |
| **musubi-tuner** (kohya-ss) | Apache-2.0 (main) | CLI trainer, ComfyUI-native workflows, int8-convrot conversion for Z-Image/Qwen | Z-Image, Qwen-Image, FLUX.2 dev/klein, FLUX.1 Kontext, Wan (out of scope) |
| **sd-scripts** (kohya-ss) | Apache-2.0 | The SDXL workhorse; deepest LoRA/ControlNet/AI-Toolkit-format support | SDXL (benchmark-only base here) |
| **DiffSynth-Studio** (ModelScope) | Apache-2.0 | Full fine-tune + LoRA + **ControlNet training** recipes in-repo | Z-Image (incl. Fun-Union ControlNet LoRA/full training scripts), Qwen-Image, FLUX |

None are installed yet (roadmap §6). All are pip/clone installs — no model downloads needed beyond bases already approved.

## 2. Per-base feasibility on 16 GB

### Z-Image Base — recommended training target (already our ecosystem)
- Undistilled base ⇒ standard LoRA/full training applies directly (CFG + negatives behave normally). Turbo LoRA training exists via ai-toolkit's adapter trick, but Base is the clean target — PanelFlow's current `zimage_gamedev_sprites_v1` LoRA was trained on *Turbo*; retraining on Base is a roadmap item with better expected controlnet interplay.
- LoRA (rank 32–64, bf16 base + gradient checkpointing) fits 16 GB comfortably; full fine-tune of the 6B DiT needs optimizer-state offloading (adapters/LoRA strongly preferred).
- **ControlNet training:** DiffSynth ships `Z-Image-Turbo-Fun-Controlnet-Union-2.1` LoRA/full training example (controlnet_image extra input). A *PanelFlow-specific* pose controlnet — trained on our own rendered skeletons + game-art pairs — is feasible and would directly attack the measured pose-leakage failure. This is the highest-leverage training project in this report.
- Musubi-tuner converts Z-Image to int8-convrot — the format PanelFlow already deploys.

### Qwen-Image / Qwen-Image-Edit-2509 (20B)
- LoRA training documented (musubi-tuner QIE, community trainers). On 16 GB: GGUF/fp8 frozen base + LoRA on DiT with checkpointing, small batches, short sequences — feasible but slow (hours per character set). Full fine-tune: not practical on 16 GB.
- Derivative legality: Apache base ⇒ our LoRA is ours (keep notices if redistributed). ✓

### FLUX.2 klein Base 4B (undistilled)
- Musubi lists FLUX.2 klein support; ai-toolkit FLUX path applies. 4B base trains fast on 16 GB. Train on **Base** (undistilled), deploy LoRA on distilled klein or Base per benchmark. ⚠ Only the 4B pair is Apache — 9B/dev LoRAs would inherit non-commercial terms.
- ERNIE-Image: ai-toolkit support reported same-day (secondary). Treat as promising, verify at install.

### SDXL (benchmark_only — training produces OpenRAIL-encumbered derivatives)
- Technically the easiest (sd-scripts, endless presets, ControlNet training mature: train an OpenPose controlnet on our skeleton/game-art pairs in ~1–2 GB VRAM-scaled runs).
- Legally: derivatives inherit OpenRAIL++ use-restrictions; using SDXL-trained assets in shipped games is *commercially permitted* under OpenRAIL but violates the owner's Apache-only policy ⇒ **do not production-train on SDXL** unless the policy changes. Documented here for completeness of the pose-stack comparison.

## 3. Dataset preparation (our own commercial game-art)

1. **Character LoRA sets:** 15–40 images per character (turnarounds, expressions, outfit variants), captions with a unique trigger token (`ohwx_character` style), legal provenance = our own/generated-with-Apache-models art. ⚠ Never train on copyrighted third-party art for commercial models — dataset rights are ours to warrant.
2. **Style LoRAs:** consistent multi-image sets per style; caption the *subject*, leave style implicit.
3. **Pose/ControlNet sets (the valuable one):** pairs of (game-art character render, DWPose/OpenPose skeleton) — generate skeletons from our own renders with DWPose (Apache weights, measured working) or render synthetic skeletons programmatically (this benchmark's `render_pose.py` pattern). Balanced left/right, front/side/back views to teach silhouette control (§5 of mission).
4. **Validation:** hold out 4–8 images; evaluate trigger fidelity + pose PCK with `tools/model_benchmark/pose_score.py`.

## 4. What training cannot fix

- Turbo's distilled sampling ceiling: a LoRA cannot give an 8-step CFG-1 model true negative-prompt or strong-control behavior. Train on Base.
- License encumbrance of the base (above).
- Anatomy at small scales: pose controlnets + more steps help; no trainer fixes hands at 128px — generate large, downscale.

## 5. Recommended training roadmap (feeds the implementation roadmap)

1. **Install ai-toolkit + musubi-tuner** (both license-clean) beside ComfyUI; verify Z-Image Base LoRA smoke-train on the existing gamedev dataset (replaces Turbo-trained LoRA).
2. **Character LoRAs on Z-Image Base** for the studio's recurring cast; keep the Character Vault reference flow as the zero-training fallback.
3. **Custom pose ControlNet for Z-Image Base** via DiffSynth training (skeleton↔game-art pairs) — directly targets the measured Fun-Union leakage; validate with the 20-pose PCK harness before any promotion.
4. Qwen-Edit LoRA only if the editing benchmark shows a capability worth the 20B training cost.
