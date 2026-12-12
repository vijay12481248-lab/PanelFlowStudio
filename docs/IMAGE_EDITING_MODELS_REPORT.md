# Image Editing Models Report

**Date:** 2026-12-11 · Categories: instruction editing, img2img, inpaint/outpaint, object remove/replace, background swap/removal, face restore, upscale, segmentation/depth, relighting, transparency/layers, character decomposition.

## 1. Dedicated editors vs general models (license-gated)

| Model | Type | License | Gate | Role here |
|---|---|---|---|---|
| **Qwen-Image-Edit-2509 / 2511** | Instruction edit (1–3 refs) | Apache-2.0 | PASS | Primary editor candidate; native keypoint/sketch conditioning |
| **Boogu-Image-0.1-Edit (+Turbo)** | Instruction edit | Apache-2.0 | PASS | Smaller unified editor; fallback/roadmap |
| **FLUX.2 klein 4B** | Native edit (same weights) | Apache-2.0 | PASS | Multi-ref edit without a second model |
| **JoyAI-Image-Edit-Plus** | Multi-image instruction edit (1–6 refs) | Apache-2.0 (secondary) | PASS* | Tier C/D on 16 GB; roadmap |
| Z-Image Turbo img2img/inpaint (current) | img2img + masked redraw | Apache-2.0 | PASS | Production today; no instruction following |
| FLUX.1 Kontext [dev], Fill [dev] | Instruction/inpaint | **Non-Commercial** | REJECT | Would-be leaders; excluded |
| Bria GenFill/Eraser/Rembg (Comfy partner nodes) | cloud API | Proprietary | REJECT | Paid service, not local weights |
| IC-Light | Relighting | Apache-2.0 (repo) | PASS (utility) | Optional relight utility; verify artifact at install |
| LayerDiffusion / Qwen-Image-Layered | Transparency/layers | Apache-2.0 (Qwen-Layered repo tag) | PASS* | Transparent PNG / layer extraction candidate |

\* verify primary card at install time.

## 2. Measured baseline — Z-Image img2img (`zimage_edit`, denoise 0.9, finished-picture prompts)

Sources generated with the production model (chef portrait, hero). Tasks from `tools/model_benchmark/run_benchmark.py` EDIT_TASKS; images in `results/run1_edit/zimage_edit/`:

| Task | Result | Identity preserved? |
|---|---|---|
| e1 remove ladle (object removal) | ✔ ladle gone, hands empty | ✔ |
| e2 change clothes (jacket→apron/shirt) | ✔ exact change | ✔ |
| e3 change background (→sunset beach) | ✔ background correct | ✘ character redrawn smaller/different |
| e4 replace scarf with cape | ✔ cape present | ~ mostly (outfit redrawn) |
| e5 repair missing legs | ✔ legs/boots restored naturally | ~ proportions drift |
| e6 pose change (wave, full body) | ✔ waving full-body chef | ✔ good |

**Reading:** img2img-with-description is a competent *re-generator* anchored by the source at denoise 0.9 — it fails precisely where instruction editing matters: "keep everything else *exactly* the same" (e3). Candidate editors are scored on identity preservation (same face/outfit/pose geometry) + instruction success per task in the benchmark matrix.

## 3. Task coverage map (production utilities)

- **Object remove/replace, clothes/background change, identity-preserving edits:** Qwen-Edit-2509 (primary), klein-ref / Boogu-Edit (alternates).
- **Masked repair/inpaint:** `zimage_inpaint` (current, Apache) remains production; Qwen-Edit instruction repair measured on e5.
- **Background removal → transparent PNG:** BiRefNet (MIT) via existing `anime_alpha_matting` graph — keep. (RMBG-2.0/Bria = commercial license → excluded.)
- **Segmentation:** SAM 2.1 (Apache) — ComfyUI-core SAM3 nodes exist locally; SAM2 weights install is a roadmap utility.
- **Depth:** Depth-Anything-V2 HF weights are CC-BY-NC on their card (**do not ship**); MiDaS (MIT) or a verified-Apache DA-V2 artifact only. Needed for depth ControlNets (Fun Union depth mode, xinsir depth).
- **Upscale:** Real-ESRGAN (BSD) / SwinIR (MIT) ESRGAN-class models; tile upscalers in xinsir union (promax) for SDXL path.
- **Face restore:** CodeFormer/GFPGAN-class (verify per-artifact MIT/Apache at install); not benchmarked (no candidate weights approved this round).
- **Relighting:** IC-Light (Apache repo) — roadmap utility.
- **Character decomposition (layers/parts):** Qwen-Image-Layered (RGBA + layer extraction, Apache tag) is the modern route; classic decomposition = matting (BiRefNet) + SAM segmentation + manual slicing. Qwen-Image-2.1's native RGBA is license-rejected despite being technically ideal.

## 4. Candidate results (measured 2026-12-12, `results/run2_edit/`)

Scoring: instruction success (0–2), identity preservation (0–2). Full table in `IMAGE_MODEL_BENCHMARK_MATRIX.md`.

- **FLUX.2 klein 4B ref (~10.6 s/gen):** success **11/12**, identity **11/12**. Fixes baseline's e3 identity failure (same character on beach), perfect clothes/cape swaps; only e5 partial (boots back, black void remains). **Recommended production editor** — near-ceiling quality at interactive speed, same weights as its T2I mode.
- **Qwen-Image-Edit-2509 GGUF Q4_K_M (~225 s/gen, e6 413 s):** success **12/12**, identity **11/12** — the quality ceiling (only full leg repair; pixel-faithful identity). Cost: 20B streaming on 16 GB. Role: occasional hero edits / maximum-fidelity repairs, not iteration. First GGUF load failed on a corrupt resume-downloaded file; fresh download (verified sha256) works — download hygiene lesson recorded in the matrix.
- **Baseline Z-Image img2img:** success 11/12 but identity **8/12** — re-generation, not editing.

**Verdict:** promote **klein-ref** as the editing graph (candidate → production-track after owner decision); keep Qwen-Edit as a registered escape hatch for fidelity-critical edits. Pose-by-instruction (e6) also works on both — currently a more reliable pose path than any ControlNet stack measured (§CONTROLNET report).
