# Image Model Benchmark Matrix — Measured Results (RTX 5060 Ti 16 GB)

**Date:** 2026-12-11 · **Harness:** `tools/model_benchmark/` (prompts.json, poses.json, run_benchmark.py, pose_score.py) · **Raw artifacts:** `tools/model_benchmark/results/` (manifest.jsonl per run + PNGs + contact sheets)

## Protocol

- **T2I:** 8 game-art prompts (`prompts.json`), 1024×1024, seed 42, per-model template sampler settings. Scored visually (prompt adherence, game-art fitness, anatomy) 0–5 by the author viewing full images/contact sheets; times are wall-clock per generation (first run per model flagged cold — model load included).
- **Pose:** 20 poses (`poses.json`), 1024², fixed prompt/seed 1234, strength 1.0, identical pre-rendered skeletons. Objective: YOLOX person-detection rate + DWPose PCK@0.2 (pelvis-aligned, torso-normalized); visual rubric 1–3 (ignored/partial/exact) + literal-skeleton leakage flag.
- **Edit:** 6 tasks (remove object, change clothes, change background, replace object, repair pixels, identity+pose) on production-generated sources; img2img baseline uses finished-picture prompts, instruction models use instructions. Scored: instruction success 0–2, identity preservation 0–2.
- VRAM = peak total-GPU during run (nvidia-smi sampler); desktop/Ollama baseline (~10.6 GB used pre-run) is included in every number — comparisons are relative within this table.
- Weights/sampler settings per model are in `workflow_registry.json` notes; every image is saved with its manifest row (prompt, seed, elapsed, peak VRAM).

## Text-to-image (1024², seed 42)

| Prompt | Z-Image Turbo (baseline) | FLUX.1 schnell | Z-Image Base | FLUX.2 klein 4B | SDXL base* |
|---|---|---|---|---|---|
| t01 hero side-view | 3 — black silhouette pictogram (style miss) | **5 — proper cel-shaded runner** | 3 — silhouette again (same seed bias) | 4 — clean side walker, scarf+goggles ✔ | 2 — sprite-sheet collage + dog |
| t02 lava boss | **5 — excellent** | 4 — strong, darker | 4 — good, smaller/darker | 4 — strong boss | **5 — superb** |
| t03 sword | **5 — clean profile** | 3 — diagonal, runes as glyphs | **5 — perfect profile** | 4 — diagonal but detailed | 3 — three swords |
| t04 environment platform | 4 — signpost+mushrooms ✔ | 4 — rock chunk, signpost ✔ | 4 — nice platform (top-down-ish) | 4 — great platform | 3 — full scene, wrong asset type |
| t05 knight concept | 4 — good armor/shield | 4 — anime shield glyphs | 3 — front+back pair (adherence miss, useful sheet) | 4 — clean knight | 4 — good knight |
| t06 pixel slime | **5 — true pixel art** | 3 — pixel but horror face | 4 — big pixel blob | 4 — cute pixel slime | 1 — pixel glitch stripes (fail) |
| t07 goblin | 3 — baby-like, pan ✔ | **4 — proper goblin** | 4 — proper goblin (stray UI icons) | 4 — cute goblin | 4 — great goblin |
| t08 chef anchor | 4 — clean, ladle ✔ | 4 — clean, ladle ✔ | 4 — semi-realistic drift | **5 — perfect chef** | 4 — good chef (invented beard) |
| **Mean (visual /5)** | **4.1** | **3.9** | **3.9** | **4.1** | **3.3** |
| Warm time @1024² | ~9.1 s | ~13.6 s (streams 16 GB ckpt) | ~38 s (28 steps) | **~6.1 s (fastest)** | ~13.6 s |
| Peak VRAM (total GPU) | ~15.5 GB | ~15.4 GB | ~15.7 GB | ~14.7 GB | ~10.2 GB (lowest) |

\* SDXL = benchmark_only (OpenRAIL policy wall). Visual scores are the author's rubric on saved PNGs — re-scorable from `results/run2_t2i/`.

\* SDXL = benchmark_only (OpenRAIL policy wall). Visual scores are the author's rubric on saved PNGs — re-scorable from `results/run1_t2i/`.

## Pose control (20 poses, strength 1.0)

| Stack | Person detected | PCK@0.2 (mean) | Visual rubric (mean /3) | Literal skeleton leak | Warm time |
|---|---|---|---|---|---|
| Z-Image Turbo + Fun Union (baseline) | **1/20** | **0.000** | ~1.2 (directions partially followed; complex poses ignored) | **Yes — bone characters in most poses** | ~14–28 s |
| Z-Image Base + **Turbo** Fun Union | 0/8 | 0.000 | 1 — pure noise (patch/weight mismatch) | n/a (noise) | ~160 s (aborted) |
| Z-Image Base + **Base** Fun Union 2.1 | 5/20 | 0.004 | ~1.1 (ghost/erased bodies; direction hints on simple poses) | Partial (translucent limbs) | ~135 s contended (~47 s smoke) |
| SDXL + xinsir Union (openpose)* | 15/20 | 0.011 | ~1.3 (T-pose/akimbo followed; rest standing skeletons) | **Yes — skeleton characters in coats** | ~17 s |

Confound (measured): suite prompt contained "skeleton pose" (primes bone characters — neutral wording removes them on SDXL, `results/sensitivity_sdxl_pose/`) and inputs are synthetic renders, not DWPose-preprocessor output (strength sweep 0.7/1.5 still ignored, `results/strength_probe/`). Conclusion: input format dominates; stacks not proven incapable with native preprocessor inputs, but none is production-ready untuned. Per-pose PCK/overlays in each run's `pose_scores.json`.

Per-pose rows + overlays: `results/run1_pose/pose_scores.json`, `results/run1_pose/pose_overlays/`. Baseline contact sheet viewed in full: T-pose/cross-arms/akimbo arm directions ≈ followed (as skeletons); kick/lunge/bow/plank/seated/kneel ≈ standing figures.

## Editing (6 tasks)

| Task | Z-Image img2img (baseline) | FLUX.2 klein ref | Qwen-Edit-2509 GGUF |
|---|---|---|---|
| e1 remove ladle | success 2 · identity 2 | 2 · 2 | 2 · 2 |
| e2 change clothes | success 2 · identity 2 | 2 · 2 | 2 · 2 |
| e3 change background | success 2 · identity **0** (character replaced) | **2 · 2** (same character) | **2 · 2** (pixel-same; minor seam) |
| e4 replace scarf→cape | success 2 · identity 1 | 2 · 2 | 2 · 1 (scarf remnant at neck) |
| e5 repair legs | success 2 · identity 1 | 1 · 1 (boots restored, black void remains) | **2 · 2** (void fully repaired) |
| e6 pose wave (identity) | success 2 · identity 2 | 2 · 2 | 2 · 2 (trousers darkened) |
| **Totals /12** | **11 · 8** | **11 · 11** | **12 · 11** |
| Warm time | ~10.5 s @1024² | ~10.6 s | **~225 s (e6: 413 s)** — 20B GGUF streaming, Tier B/C |

Reading: both instruction editors fix the baseline's identity failures (e3/e4). Klein matches Qwen on success+identity totals at **21× the speed**; Qwen is the quality ceiling for one-off hero edits (only full repair on e5).

## Hardware notes (measured)

- FLUX.1-schnell fp8 all-in-one (16.05 GB file) **runs** on the 16 GB card via streaming (~15.5 GB peak total GPU incl. desktop baseline) — Tier C confirmed working, no OOM in 9 generations.
- Z-Image Turbo pose runs slowed from ~13.7 s to ~27 s mid-suite (sustained load/thermals or co-resident processes) — recorded per-run in manifests; medians should be computed, not means.
- No candidate OOM'd yet; Qwen-Edit GGUF (20B) is the remaining risk (Tier B expectation).

## Weighted scores (mission §8) — after candidate runs

Weights: licensing = gate (audit doc) · image quality 20% · pose/ControlNet 25% · character consistency 15% · editing 10% · fine-tuning 10% · 16 GB performance 10% · integration/ecosystem 10%. To be filled when pending cells complete; see `RECOMMENDED_MODEL_SHORTLIST.md` for the decision logic.
