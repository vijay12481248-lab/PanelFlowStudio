# Recommended Model Shortlist & Implementation Roadmap

**Date:** 2026-12-11 · Evidence: `COMMERCIAL_LICENSE_AUDIT.md` (gate), `IMAGE_MODEL_BENCHMARK_MATRIX.md` (measured), `CONTROLNET_COMPATIBILITY_REPORT.md`, `IMAGE_EDITING_MODELS_REPORT.md`, `FINE_TUNING_RESEARCH.md`.

> Status note: all candidates measured 2026-12-12 (hash-verified installs; matrix doc has the tables). Production default does not change until a candidate demonstrably wins **and** the owner promotes it in the registry.

## Ranking (weighted: quality 20 · pose 25 · consistency 15 · editing 10 · fine-tune 10 · 16 GB perf 10 · ecosystem 10; licensing = gate)

Measured 2026-12-12 (matrix doc). Scores are 0–10 category estimates from the measured tables; pose scores are near-zero for every stack (see confound note) — the *relative* order there is weak evidence, the *absolute* failure is the finding.

| Rank | Model | Role | Weighted verdict |
|---|---|---|---|
| 1 (production, stays) | **Z-Image Turbo** | Default T2I + game sprites | Quality 8 · pose 1 · consistency 5 · editing 4 · fine-tune 6 · perf 9 · ecosystem 9 → **5.9**. Fast (9.1 s), best pixel/boss; pose/editing caps are documented, not hidden. No challenger beats it overall. |
| 2 (promote for editing) | **FLUX.2 klein 4B** | T2I alternate + **instruction editing** | Quality 8 · pose 3 (edit-ref) · consistency 8 · editing **9** · fine-tune 7 · perf **10** · ecosystem 7 → **7.0 as editor; 6.4 overall**. Ties Turbo T2I (4.1/5) at 6 s/gen; editing 11/12+11/12 at 10.6 s. **Recommended: register as production edit graph.** |
| 3 (quality ceiling, slow) | **Qwen-Image-Edit-2509 GGUF** | Hero edits | Editing **10**, perf 2 (225 s/gen) → niche tool, keep registered as escape hatch |
| 4 | **FLUX.1 schnell** | Alternate T2I | 3.9/5, 13.6 s, Tier C, no controlnet → style-specific alternate at best |
| 5 | **Z-Image Base** | Training base | T2I 3.9/5 @38 s; pose patch saga measured (Turbo patch = noise on Base; Base patch = ghosting, PCK 0.004). Value = **fine-tuning target**, not inference |
| benchmark_only | **SDXL + xinsir Union** | Pose reference | T2I 3.3/5; pose PCK 0.011 (skeleton leakage under harness). Quantifies that the Apache-only policy costs little here — SDXL didn't solve pose either. OpenRAIL-walled |
| roadmap | ERNIE-Image-Turbo · Boogu-Edit · Qwen-Image-2512 · InstantX-Qwen-Union | Future | License-pass; same harness when promoted |

## Category winners (measured)

- **Best image generation (game art):** tie — Z-Image Turbo ≈ FLUX.2 klein 4B (4.1/5); klein wins on speed (6.1 s vs 9.1 s), Turbo wins pixel-art/boss peaks.
- **Best pose control:** **none production-ready untuned.** All stacks PCK ≤0.011 under the harness (skeleton leakage; prompt-wording confound probe in results/sensitivity_*). Pragmatic near-term pose path = reference+instruction editing (klein/Qwen e6 scored 2/2). Strategic fix = custom-trained Z-Image Base ControlNet (roadmap Phase 3).
- **Best image editing:** FLUX.2 klein ref for production (11/12 + 11/12 @10.6 s); Qwen-Edit-2509 for maximum fidelity (12/12 @225 s).
- **Best character consistency:** reference-conditioned editing (klein/Qwen) over seed-only T2I (measured drift on all T2I models); Character Vault remains the zero-training mechanism.
- **Best fine-tuning candidate:** Z-Image Base (undistilled; ai-toolkit/musubi/DiffSynth; int8-convrot house format).
- **Best for current GPU (16 GB):** FLUX.2 klein 4B (fastest overall, Tier A) with Z-Image Turbo close behind.
- **Best future-upgrade candidate:** Qwen-Image-2512 + InstantX Union (Apache pose at 20B scale) and ERNIE-Image (typography); revisit at 24 GB+.

## Honest negatives (measured, not spun)

1. Turbo+Fun Union pose output is **not production-usable** for precise poses (bone-skeleton leakage). Production pose workarounds until a winner promotes: prompt-described poses (no controlnet), `zimage_character_pose` side-by-side graph (known splatter issue), or manual correction.
2. FLUX.1-schnell does **not** beat Turbo overall (3.9 vs 4.1 visual; slower; Tier C) despite winning individual prompts.
3. Seed-only consistency is weak on every T2I model (measured) — consistency must come from references/LoRAs, not prompts.
4. The best raw-quality models (FLUX dev family, Qwen-Image-2.1) are **license-rejected**; no benchmark result can promote them.

## Implementation roadmap

**Phase 0 — done (2026-12-11):** license audit; unified registry + gate (`image_models.py`); candidate workflows registered (checksums/preflight-tested); benchmark harness (T2I/pose/edit suites, DWPose scorer, manifests); baseline + schnell measurements.

**Phase 1 — finish measurement (in progress):** hash-verified installs → smoke → T2I (5 models × 8 prompts), pose (3 stacks × 20 poses), edit (3 editors × 6 tasks); strength sweep on the winning pose stack; fill matrix + this shortlist's verdicts.

**Phase 2 — first promotion (owner decision):** promote the pose winner (likely Z-Image Base path) to a production graph alongside Turbo for game-asset creation; keep Turbo default for story/reel art. One-line registry purpose/status flip, test-guarded.

**Phase 3 — training:** ai-toolkit/musubi install; Z-Image Base gamedev + character LoRAs; custom Base pose ControlNet (DiffSynth) only if Fun Union-on-Base still leaks.

**Phase 4 — production polish:** `comfyui_controlnet_aux` (DWPose extraction from photos); desktop model picker from `ImageModelRegistry`; ERNIE/Boogu benchmark pass via the same harness; quarterly re-audit of license tags (they change — see HiDream note in the audit).

## Decision rule (standing)

No model replaces a working production model on novelty. Promotion requires: license PASS (audit) + measured win on the category it would own (matrix) + smoke pass in PanelFlow's registry/preflight + owner sign-off recorded in the registry `status`.
