# AI Image Model Research Report — Finding a Better Model than Z-Image

**Date:** 2026-12-11 · **Baseline:** Z-Image Turbo (int8-convrot) + Fun-ControlNet-Union-2.1, ComfyUI 0.48, RTX 5060 Ti 16 GB
**Companion docs:** `COMMERCIAL_LICENSE_AUDIT.md` (gate), `IMAGE_MODEL_BENCHMARK_MATRIX.md` (measured scores), `CONTROLNET_COMPATIBILITY_REPORT.md`, `IMAGE_EDITING_MODELS_REPORT.md`, `FINE_TUNING_RESEARCH.md`, `RECOMMENDED_MODEL_SHORTLIST.md`
**Method:** official HF cards/APIs, vendor docs and GitHub (fetched 2026-12-11); local installs + measured generations for every shortlisted candidate (numbers in the benchmark matrix). Popularity was never used as evidence.

## 1. Headline findings

1. **The mainline has moved to a clean Apache-2.0 cluster.** Z-Image (Turbo *and* Base), Qwen-Image/Edit-2509, FLUX.2-klein-4B, ERNIE-Image, Boogu-Image-0.1, FLUX.1-schnell and Chroma1-HD are all Apache-2.0 with no revenue caps. PanelFlow does not need to compromise its Apache-only policy to gain capability.
2. **Z-Image Turbo's pose weakness is structural, not tuning.** Measured on 20 standardized poses, Turbo + Fun Union renders the *skeleton itself* (literal bone characters, doubled limbs) or ignores complex poses. Turbo is an 8-step distilled model with CFG 1.0 and no negative prompt — there is little sampling headroom for the control branch to steer with. The undistilled **Z-Image Base** (28 steps, CFG 4, real negatives) is the principled fix within the same architecture and controlnet patch.
3. **Instruction editing is the capability gap.** Production editing today is img2img ("does not follow instructions"). Apache-licensed instruction editors exist (Qwen-Image-Edit-2509, Boogu-Edit, FLUX.2-klein native edit) and preserve identity measurably better on background/object swaps.
4. **The famous names are mostly licensing traps.** FLUX.1/2 *dev*, FLUX.2-klein-9B, Qwen-Image-2.1, SD 3.5, HunyuanImage, Krea 2, Anima and Ideogram 4 all fail the commercial gate (see audit). FLUX.1-schnell and FLUX.2-klein-**4B** are the commercially clean Black Forest Labs models.
5. **SDXL's pose ecosystem remains the reference implementation** (xinsir Union, Apache weights) but the base checkpoint is OpenRAIL++, outside the Apache-only production policy. It is benchmarked here under owner exception to quantify exactly what the policy costs in pose accuracy.

## 2. Candidate landscape (discovered beyond the obvious list)

### Text-to-image
| Model | Released | Params | License | Notes |
|---|---|---|---|---|
| Z-Image Turbo / Base (Tongyi-MAI) | Nov 2025 | 6B S3-DiT | Apache-2.0 | Baseline + undistilled sibling; bilingual text rendering; <16 GB by design |
| Qwen-Image / 2512 (Qwen) | Aug–Dec 2025 | 20B | Apache-2.0 | Best prompt adherence/text in class; needs GGUF/fp8 on 16 GB |
| ERNIE-Image / Turbo (Baidu) | Apr 2026 | 8B + 3B prompt-enhancer | Apache-2.0 | Day-0 ComfyUI; typography/layout strength reported; LoRA ecosystem via ai-toolkit |
| Boogu-Image-0.1 Base/Turbo (Boogu) | Jun 2026 | 10B unified | Apache-2.0 | Turbo is 4-step; Base aimed at fine-tuning/2K dense text |
| FLUX.2 klein 4B / Base 4B (BFL) | Jan 2026 | 4B | Apache-2.0 | Sub-second distilled; unified T2I+edit+multiref in one weights file |
| FLUX.1 schnell (BFL) | Aug 2024 | 12B distilled | Apache-2.0 | 4-step; no clean controlnet (dev-targeted unions excluded) |
| Chroma1-HD (lodestones) | 2025 | 8.9B | Apache-2.0 | FLUX-schnell-derived, photoreal lean |
| LongCat-Image (Meituan) | 2025 | 6B | Apache-2.0 (secondary — verify primary before install) | — |
| JoyAI-Image (JD) | 2026 | 8B MLLM + 16B MMDiT (Edit-Plus) | Apache-2.0 (secondary) | Editing-focused; Tier C/D on 16 GB |

### Editing (instruction / img2img / inpaint)
| Model | License | Strength |
|---|---|---|
| Qwen-Image-Edit-2509 / 2511 | Apache-2.0 | Reference-grade open instruction editing; 1–3 refs; native keypoint/sketch conditioning per card |
| Boogu-Image-0.1-Edit (+Turbo) | Apache-2.0 | Unified understanding+generation; smaller (10B) than Qwen-Edit |
| FLUX.2 klein 4B (native edit) | Apache-2.0 | Single weights for T2I + single/multi-ref edit |
| Z-Image Turbo img2img/inpaint (current) | Apache-2.0 | No instruction following; masked redraw works |
| FLUX.1 Kontext/Fill [dev] | **Non-Commercial → reject** | (would otherwise lead this table) |
| FireRed-Image-Edit-1.0 | Apache-2.0 (Comfy-Org tag) | Qwen-Edit-relative from FireRedTeam; newer, less proven |

### Pose / ControlNet stacks (the mission's priority)
| Stack | Base license | Control weights | Types | Verdict |
|---|---|---|---|---|
| Z-Image Turbo + Fun Union 2.1 | Apache | Apache (Alibaba PAI) | canny/depth/pose/hed/mlsd/scribble/inpaint/color | Production today; measured weak (see §4) |
| Z-Image Base + Fun Union 2.1 | Apache | same patch | same | **Hypothesis: undistilled sampling fixes adherence** — benchmarked |
| SDXL + xinsir Union | OpenRAIL++ | Apache (xinsir) | openpose/canny/depth/lineart/scribble/hed/seg/normal/tile/inpaint/outpaint | Reference pose quality; policy-walled |
| Qwen-Image + InstantX Union | Apache | Apache (InstantX) | canny/depth/pose/soft-edge | Viable Apache pose path at 20B cost |
| Qwen-Edit-2509 keypoint mode | Apache | native (no weights) | keypoint/sketch via extra images | Pose-by-reference editing; no separate controlnet |
| FLUX dev + Union Pro (Shakker/InstantX) | **Non-Commercial base** | various | pose/canny/depth… | REJECT (base license poisons outputs) |
| FLUX.2 klein | Apache | none mature yet | — | Pose via edit-reference only (2026 status) |

Preprocessors: DWPose (weights Apache-2.0) is the right production choice; OpenPose (CMU) carries research-use heritage — avoid for shipped pipelines. Ultralytics YOLO-pose is AGPL-3.0 — **never in shipped code**. `comfyui_controlnet_aux` (Apache-2.0) is the standard node pack; PanelFlow's benchmark feeds pre-rendered skeletons directly, so no preprocessor node is needed for measurement, but production pose *extraction from photos* should adopt controlnet_aux + DWPose (roadmap).

### Character consistency
- **Training-free:** IP-Adapter (SDXL/FLUX), PuLID (FLUX — but base-license trap on dev; SDXL PuLID exists), InstantID (SDXL), FLUX.2-klein/Qwen-Edit multi-reference editing (current best Apache route: reference-conditioned generation instead of embeddings).
- **Trained:** character LoRA on Z-Image Base / SDXL / Qwen-Image (ai-toolkit, musubi-tuner, DiffSynth). PanelFlow already trains a gamedev LoRA on Turbo; Base is the correct training target (undistilled).
- PanelFlow's existing Character Vault + reference graphs remain the production consistency mechanism; candidate models plug in via the unified registry (§6).

### Fine-tuning
Covered in `FINE_TUNING_RESEARCH.md`. Headline: ai-toolkit (MIT) and musubi-tuner (Apache-2.0) both cover Z-Image Base, Qwen-Image and FLUX.2-klein on a single 16 GB GPU with gradient checkpointing + quantized bases; ERNIE-Image gained same-day ai-toolkit support (secondary report).

## 3. Hardware classification (RTX 5060 Ti, 16 GB VRAM, 32 GB RAM)

| Tier | Models | Practical notes |
|---|---|---|
| **A — comfortable** | Z-Image Turbo int8 (~9 s @1024² warm), Z-Image Base int8, FLUX.2 klein 4B (~9–10 GB), SDXL base + xinsir union (~10.5 GB), Chroma (fp8) | Load fully resident; batch 1; 1024–1344px sweet spot |
| **B — quantize/offload** | Qwen-Image/Edit GGUF Q4_K_M (~13 GB DiT + transient 9.4 GB fp8 encoder), ERNIE-Image GGUF Q8 (~8.5 GB DiT + Ministral encoder), Boogu fp8 (~10 GB DiT + MLLM offload), Fun-Union tile | ComfyUI streams weights (RAM-backed); first load slow, per-step cost dominated by DiT size. Qwen-Edit measured in this tier |
| **C — heavy compromises** | FLUX.1 schnell fp8 all-in-one (16.05 GB file; measured working @ ~15.5 GB total GPU, 13.6 s @1024² — streams every run), Qwen-Image bf16, ERNIE bf16 set (31 GB) | Works, but no headroom for a second model; RAM pressure (32 GB total) |
| **D — future hardware** | FLUX.2 dev 32B (also license-rejected), Qwen-Image bf16 full, JoyAI-Edit-Plus bf16, HunyuanImage 3.0 | Revisit at 24–32 GB; several are license-rejected regardless |

Quantization landscape on this machine: ComfyUI-GGUF (installed) for Qwen/ERNIE/Boogu; int8-convrot (already the house format for Z-Image/Wan); fp8-scaled Comfy-Org repacks. NVFP4 files exist for Blackwell (5060 Ti is Blackwell — worth a later look for Qwen-Image).

## 4. What the baseline measurements already prove (2026-12-11, this machine)

- **T2I speed (1024², warm):** Z-Image Turbo ~9.1 s · FLUX.1-schnell ~13.6 s (streaming). Both produce production-usable game art (boss/weapon/environment/pixel prompts); Z-Image's cels can miss style (silhouette hero), schnell's text adherence is stronger on the hero/goblin prompts.
- **Pose (20 standard poses, Turbo+Fun Union @ strength 1.0):** simple symmetric poses (T-pose, cross-arms, akimbo) are followed; the control image *leaks literally* (bone-skeleton characters, doubled arms) in most poses and complex poses (kick, lunge, bow, plank, seated) collapse. This is the failure the shortlist must beat — full PCK numbers + overlays in `CONTROLNET_COMPATIBILITY_REPORT.md`.
- **Editing (Z-Image img2img):** object removal, clothes change, scarf→cape, leg repair and wave-pose all succeed as *re-generations*; identity drifts on background replacement. Instruction editors are measured against exactly these six tasks.

## 5. Why not the famous alternatives (one line each)

FLUX.1/2 dev + Kontext/Fill: non-commercial license. Qwen-Image-2.1: research license (PanelFlow already retired it correctly). SD 3.5: <$1M revenue ceiling. HunyuanImage: EU/UK/Korea excluded. Krea 2: revenue/seat thresholds. Anima/Ideogram: non-commercial model terms. Ideogram/Recraft hosted: proprietary. HiDream-I1-Fast: owner-retired over unresolved license (HF now tags MIT — stays retired pending owner re-review, see audit).

## 6. PanelFlow integration shape (implemented)

- `engine/comfyui/image_model_registry.json` — product-level registry (model → license status → workflow per capability), loaded by `engine/comfyui/image_models.py` (`ImageModelRegistry.resolve()` enforces the licensing gate and the Apache-only production policy in code).
- `engine/comfyui/workflow_registry.json` — remains the graph/checksum source of truth; candidates registered with `*_candidate` / `pose_control_candidate` purposes so exactly one `text_to_image` production entry exists (test-enforced).
- `ArtEngine` unchanged in default behavior (`zimage_turbo`); candidates are reachable only by explicit `workflow_id`. GPU budgeting continues through the existing JobManager `gpu_vram_mb` per workflow; one model resident at a time (ComfyUI `/free` between benchmark models).
- Benchmark harness: `tools/model_benchmark/` (prompts/poses/tasks, runner, DWPose scorer, contact sheets, manifests).

Full architecture + roadmap: `PANELFLOW_INTEGRATION_ARCHITECTURE.md`.
