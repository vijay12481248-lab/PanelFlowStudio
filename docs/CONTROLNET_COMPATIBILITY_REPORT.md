# ControlNet Compatibility Report — Pose Control Deep-Dive

**Date:** 2026-12-11 · **Question:** which commercially-clean stack actually puts the character in the pose we specify (left/right arms, hands, legs, head, torso, silhouette)?

## 1. Compatibility matrix (verified, not assumed)

| Base (license) | Control weights | License | Types | Verified how |
|---|---|---|---|---|
| Z-Image Turbo (Apache) | Fun-Controlnet-Union-2.1 patch (Alibaba PAI) | Apache-2.0 | canny, depth, pose, color, scribble, hed, mlsd, inpaint, gray | In production (`zimage_gamedev_controlnet`, `zimage_character_pose`); benchmarked §2 |
| Z-Image Base (Apache) | Same Fun Union patch | Apache-2.0 | same | Benchmarked §2 (patch was trained on Turbo weights — compatibility is the test) |
| SDXL base (OpenRAIL++) | xinsir ControlNet Union 1.0 | Apache-2.0 (weights) | openpose, canny, depth, lineart, anime_lineart, mlsd, hed/scribble/ted, normal, segment, tile, inpaint, outpaint (+ProMax) | Benchmarked §2 via `SetUnionControlNetType=openpose`; nodes present in ComfyUI 0.48 core |
| SDXL base | thibaud OpenPose XL2 / ControlNet-LoRA | **other / unclear** | openpose | Avoided — xinsir is the clean path |
| Qwen-Image (Apache) | InstantX Qwen-Image-ControlNet-Union | Apache-2.0 | canny, depth, pose, soft-edge | HF-verified (card + pose sample); **not installed** (20B base cost) — roadmap |
| Qwen-Image-Edit-2509 (Apache) | native conditioning (no weights) | Apache-2.0 | keypoint, sketch (per card) | Card-verified; pose-by-reference edits in edit suite |
| FLUX.1 dev (Non-Commercial) | Shakker/InstantX unions | base-poisoned | pose/canny/depth… | **REJECT** — controlnet quality is irrelevant under a non-commercial base |
| FLUX.2 klein 4B (Apache) | none mature (2026) | — | — | Pose only via multi-ref edit graph |
| FLUX.1 schnell (Apache) | none clean | — | — | No pose control; T2I only |

Preprocessors (photo→map): DWPose via `comfyui_controlnet_aux` (not installed; benchmark supplies pre-rendered skeletons) or ComfyUI-core `SDPoseKeypointExtractor` (needs SDPose weights — not downloaded). DWPose *weights* are Apache-2.0 (verified) and run in the scorer (`tools/model_benchmark/pose_score.py`).

## 2. Measured pose adherence (20 standard poses, fixed prompt/seed, 1024²)

Protocol: `tools/model_benchmark/poses.json` (20 challenging COCO-18 poses) → `render_pose.py` (colored-limb skeletons on black, identical input for every stack) → candidate workflow @ strength 1.0 → DWPose PCK@0.2 (pelvis-aligned, torso-normalized) + person-detection rate + visual rubric (1=ignored, 2=partial/distorted, 3=exact; literal-skeleton leakage flagged). Full per-pose data: `IMAGE_MODEL_BENCHMARK_MATRIX.md`.

### Baseline: Z-Image Turbo + Fun Union (`zimage_turbo_pose`)
Measured 2026-12-11 (`results/run1_pose/`):
- **Person detected: 1/20** (YOLOX @0.25) — the outputs are mostly *literal bone-skeleton characters*, which a person detector rejects. Detection rate is reported as a first-class metric ("valid clothed character rate").
- **PCK@0.2: 0.00** (only detected pose scored ~0).
- Visual: T-pose/cross-arms/akimbo/reach-up arm *directions* are followed, but rendered as skeletons with doubled limbs; kick/lunge/bow/plank/seated/kneel poses collapse to standing figures. Identity anchors (scarf/goggles) persist.
- **Diagnosis:** 8-step distilled CFG-1 sampling + a control patch trained for that regime copies the *appearance* of the skeleton instead of using it as structure. This is the owner's reported inconsistency, now quantified.

### Candidates (measured 2026-12-12, `results/run2_pose*`, `run3_pose_base/`)
- **Z-Image Base + Turbo Fun Union patch: FAIL by incompatibility.** Pure noise on all 8 tested poses (patch is trained on Turbo-distilled weights; applying it to Base weights destroys sampling). Patches are weight-specific — a load-bearing integration fact recorded in the registry notes.
- **Z-Image Base + Base Fun Union 2.1** (`alibaba-pai/Z-Image-Fun-Controlnet-Union-2.1`, the correct patch): renders solid-ish characters but with ghost/erased bodies (floating head+scarf in most poses), poses mostly ignored. Detected 5/20, **PCK@0.2 = 0.004**. Simple arm directions occasionally follow (T-pose, lunge reach). Verdict: **not production-usable as-is** — node/strength/schedule for the Base patch likely differs (DiffSynth node reuse from the Turbo graph may be wrong for Base); unresolved within this benchmark's scope, flagged for the training roadmap (custom Base controlnet) rather than more patch archaeology.
- **SDXL + xinsir Union (openpose):** detected 15/20 but **PCK@0.2 = 0.011** — outputs are bone-skeleton characters in coats, standing still for most poses (T-pose and akimbo followed). The reference ecosystem does **not** rescue pose accuracy under this harness (synthetic skeletons @ strength 1.0); see confound note below.
- **Confound (measured, two parts):** (1) *Prompt wording:* the suite prompt said *"reference skeleton pose"* — with neutral wording ("positioned exactly as in the control image") the literal bone characters vanish on SDXL (fully clothed characters), proving wording priming. (2) *Render format:* even with neutral wording, poses are still ignored at strength 0.7 **and** 1.5 (p02 cross-arms ×3 strengths, `results/strength_probe/`) — the synthetic colored-limb renders are evidently outside the unions' training distribution (controlnet_aux/OpenPose-style renders are the expected input). **Bounded verdict:** this harness proves *input-format sensitivity dominates* and that no stack demonstrated usable precise pose control under synthetic inputs; it does **not** prove the stacks incapable with preprocessor-native inputs. Production pose work must either (a) adopt `comfyui_controlnet_aux` DWPose renders and retest, or (b) train a custom controlnet on our own skeleton↔art pairs (roadmap). Near-term pose needs are better served by reference+instruction editing (klein/Qwen e6 = 2/2).
- Qwen-Edit keypoint-mode pose edits: not run as a dedicated pose suite (edit-suite e6 covers identity+pose change via instruction, scored 2/2 — the pragmatic near-term pose path is reference+instruction editing, see editing report).

## 3. What "good" looks like for production pose work

1. Pre-rendered or DWPose-extracted skeleton @ 1024², strength swept 0.6–1.2 per stack (benchmark used 1.0 fixed for comparability; winner gets a strength sweep).
2. Character reference: pose-only controlnet changes pose but not identity — pair with reference conditioning (klein/Qwen-Edit edit graphs, or IP-Adapter on SDXL) for cast consistency.
3. Turnaround discipline: front/side/back are different skeletons — the 20-pose set spans these; per-pose rubric in the matrix records failures by view.
4. Body-part independence: unions condition globally; true per-limb regional control needs masked multi-condition passes (pose + inpaint) — roadmap, not benchmarked here.

## 4. Recommendation logic

- If **Z-Image Base + Fun Union** fixes leakage (expected mechanism: 28 steps × CFG 4 steering), it becomes the production pose path — same patch, same license, no new ecosystem.
- If only **SDXL** achieves exact poses, the decision is the owner's: accept OpenRAIL benchmarking→production exception, or invest in a **custom Z-Image Base ControlNet training run** (DiffSynth; `FINE_TUNING_RESEARCH.md` §3) to close the gap inside Apache.
- Qwen-Image + InstantX Union is the Apache fallback if Base patch compatibility fails.
