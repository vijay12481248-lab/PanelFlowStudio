# Commercial License Audit — AI Image Models for PanelFlow Studio

**Date:** 2026-12-11 · **Gate:** mandatory. A model that fails this audit cannot be a production recommendation, regardless of quality.
**Method:** primary sources only for verdicts — official Hugging Face model cards (`cardData.license` via HF API, fetched 2026-12-11), official GitHub LICENSE files, vendor docs (docs.bfl.ml), and license text inside the weight files themselves. Secondary sources are marked as such and never carry a verdict alone.

## The gate (mission §2, owner policy)

Reject if any of: non-commercial/research-only terms · Creative Commons NC · prohibited commercial output use · unacceptable output-ownership terms · unclear/unverifiable commercial permission · **revenue ceilings, seat thresholds, mandatory subscriptions or output quotas** (the owner wants the broadest legally permitted usage) · geographic exclusions.

PanelFlow's own policy (owner-approved 2026-12-11, commit `0ef607e` "Apache-only media models"): **production models must be Apache-2.0** (MIT/BSD utilities acceptable). A legally-commercial-but-not-Apache model (SDXL/OpenRAIL) may be benchmarked only under an explicit owner exception and is walled off from production.

Two standing cautions applied throughout:
1. **Open weights ≠ commercial permission.** Code license and weights license are audited separately.
2. **Training-data provenance is flagged separately from output rights.** Almost no vendor discloses full training data; absence of disclosure is recorded as AMBER-PROVENANCE, not hidden.

Attribution baseline for Apache-2.0/MIT: keep the license + copyright/patent notices when *redistributing weights*; generated images shipped inside a game carry no license attribution duty (no output clause exists in Apache-2.0 or MIT). Output *ownership* is likewise not restricted by Apache/MIT text.

---

## PASS — Apache-2.0 (production-eligible)

### Z-Image Turbo / Z-Image Base — Tongyi-MAI (Alibaba), Nov 2025
- **Weights + code:** Apache-2.0. Evidence: HF `Tongyi-MAI/Z-Image-Turbo` and `Tongyi-MAI/Z-Image` both carry `license:apache-2.0` (HF API, 2026-12-11); GitHub repo ships a verbatim Apache License 2.0 file.
- **Commercial outputs / games / Steam / YouTube / ads:** permitted; no output restrictions, no revenue cap, no geo restrictions, no subscription.
- **Redistribution / derivatives / fine-tuning:** permitted (Apache §2–4; NOTICE retention on redistribution; patent grant §3).
- **Training data:** not released → **AMBER-PROVENANCE** (same for nearly every model below).
- **Verdict: PASS.** Current production default (Turbo); Base is a candidate.

### Z-Image-Turbo-Fun-Controlnet-Union-2.1 — Alibaba PAI
- **Weights:** Apache-2.0 (HF API `alibaba-pai/Z-Image-Turbo-Fun-Controlnet-Union-2.1`, verified 2026-12-11). Modes: canny, depth, pose, color, scribble, inpaint (+hed/mlsd in 2.1).
- **Verdict: PASS.** Already in production use (model_patches).

### FLUX.1 [schnell] — Black Forest Labs, Aug 2024
- **Weights:** Apache-2.0. Evidence: HF tag; on-disk file `modelspec.license = "Apache License 2.0"` embedded in `flux1-schnell-fp8.safetensors` itself (read 2026-12-11); BFL docs confirm schnell is the Apache sibling. HF repo is `gated: auto` (click-through) — gating does not change the license.
- **Verdict: PASS.** Note the *dev* sibling is non-commercial (below) — the family split is the trap.

### FLUX.2 [klein] 4B and [klein] Base 4B — Black Forest Labs, Jan 2026
- **Weights:** Apache-2.0. Evidence: BFL `flux2` GitHub README license table ("klein 4B … apache-2.0"); HF tags on `black-forest-labs/FLUX.2-klein-4B` and `-base-4B`; docs.bfl.ml overview ("klein 4B is fully open under Apache 2.0"). FLUX.2 VAE also Apache-2.0 (separate repo, deliberate).
- **Verdict: PASS** for the 4B pair only. 9B klein = FLUX Non-Commercial → reject (below).

### Qwen-Image / Qwen-Image-2512 / Qwen-Image-Edit / -Edit-2509 / -Edit-2511 — Alibaba Qwen, 2025
- **Weights:** Apache-2.0. Evidence: HF `cardData.license=apache-2.0` on all three verified repos; Edit-2509 card footer: *"Qwen-Image is licensed under Apache 2.0."* (No LICENSE file in the 2509 repo per secondary check — preserve the card + tag as evidence.)
- **Quantized derivatives** (QuantStack GGUF, Comfy-Org fp8/int8): inherit Apache-2.0 (tags verified).
- **Verdict: PASS.** Distinct from **Qwen-Image-2.1** (Research License → reject) — same family name, opposite terms. PanelFlow's earlier retirement targeted 2.1 and was correct.

### ERNIE-Image / ERNIE-Image-Turbo — Baidu, Apr 2026
- **Weights:** Apache-2.0 (HF tags on `baidu/ERNIE-Image[-Turbo]` and `Comfy-Org/ERNIE-Image`, verified). 8B DiT + Ministral-3B prompt enhancer.
- **Verdict: PASS** (license). Not yet benchmarked locally — roadmap candidate.

### Boogu-Image-0.1 family (Base / Turbo / Edit + fp8) — Boogu project, Jun 2026
- **Weights:** Apache-2.0 (HF tags verified on all six repos incl. `-fp8` variants, created 2026-06-16).
- **Verdict: PASS** (license). ComfyUI-native via blueprints. Roadmap/fallback edit candidate.

### Chroma1-HD — lodestones, 2025
- **Weights:** Apache-2.0 (HF tag verified). Derived from FLUX.1 schnell (Apache) — clean chain.
- **Verdict: PASS** (license). Photoreal-leaning; not game-art focused.

### ControlNet weights: xinsir SDXL Union / OpenPose — xinsir
- **Weights:** Apache-2.0 (HF tags verified for `xinsir/controlnet-union-sdxl-1.0`, `xinsir/controlnet-openpose-sdxl-1.0`).
- **Verdict: PASS** for the weights. (The SDXL *base* they were trained on is OpenRAIL++ — see conditional section; the combination inherits the stricter base terms for outputs, which is precisely why SDXL stays benchmark-only here.)

### InstantX Qwen-Image-ControlNet-Union — InstantX, Aug 2025
- **Weights:** Apache-2.0 (HF tag + file inventory verified incl. `conds/pose.png` sample; 3.54 GB).
- **Verdict: PASS** (license). Relevant if Qwen-Image T2I is ever adopted for pose work.

### Utilities (measurement + production-adjacent)
| Tool | License (primary evidence) | Verdict |
|---|---|---|
| SAM 2.1 (`facebook/sam2.1-hiera-large`) | Apache-2.0 (HF tag) | PASS |
| BiRefNet (`ZhengPeng7/BiRefNet`) | MIT (HF tag) | PASS — validates current `anime_alpha_matting` choice |
| DWPose ONNX (`yzd-v/DWPose`) | Apache-2.0 (HF tag) | PASS — used for benchmark measurement only |
| Depth-Anything-V2 weights on HF (`depth-anything/*-hf`) | **CC-BY-NC-4.0 on the HF card** despite Apache-2.0 code on GitHub | **AMBER/FAIL until pinned to an Apache artifact.** Do not ship the `-hf` weights commercially; prefer MiDaS (MIT) or verify a GitHub-release artifact's terms first |
| Real-ESRGAN / SwinIR upscalers | BSD-3-Clause / MIT (repos) | PASS with per-file check at install time |
| MediaPipe Pose | Apache-2.0 | PASS (not installed; DWPose used instead) |
| Ultralytics YOLO pose | **AGPL-3.0** | **FAIL for shipped product code** (copyleft). Measurement-only use still discouraged; not used in this benchmark |

### Fine-tuning toolkits (training on our own datasets)
| Toolkit | License | Notes |
|---|---|---|
| ai-toolkit (ostris) | MIT (GitHub LICENSE fetched verbatim) | Supports Z-Image Base/Turbo (Turbo via training adapter), Qwen-Image, FLUX.1/2 klein, SDXL, ERNIE (day-0 reports) |
| musubi-tuner (kohya-ss) | Apache-2.0 (repo; `hunyuan_model` subdirs carry Tencent terms — excluded paths) | Z-Image, Qwen-Image, FLUX.2 klein/dev, Kontext support documented in README |
| sd-scripts (kohya-ss) | Apache-2.0 (repo-stated) | SDXL-first; derivative-LoRA legality then follows the *base* model's license |
| DiffSynth-Studio (ModelScope) | Apache-2.0 (repo-stated) | Full + LoRA + ControlNet training for Z-Image/Qwen/FLUX families |

**Derivative rule of thumb:** a LoRA trained on an Apache base is yours to use/sell under Apache terms (keep notices if redistributed). A LoRA trained on OpenRAIL/SD-family bases inherits those bases' restrictions downstream. Training on our own game-art datasets is unproblematic license-wise (we own the dataset); the *base* license governs the result.

---

## CONDITIONAL — commercial-legal but outside production policy / broadest-usage bar

### Stable Diffusion XL base 1.0 — Stability AI (CreativeML OpenRAIL++-M)
- **Weights:** OpenRAIL++ (HF tag; `LICENSE.md` in repo). Commercial use, modification and distribution **permitted with Use Restrictions** (prohibited output uses: illegal content, CSAM, defamation/harassment, etc.), no revenue cap, derivatives under same terms.
- **Provenance flag (separate):** trained on LAION-5B subsets → **AMBER-PROVENANCE (high scrutiny)**.
- **Owner-policy conflict:** not Apache-2.0 ⇒ violates the 2026-12-11 Apache-only production policy.
- **Verdict: CONDITIONAL — benchmark_only** (owner exception granted 2026-12-11 for measurement; never a production default). thibaud's SDXL OpenPose controlnet (`license: other`, "refers to the OpenPose's one") is additionally **unclear → avoid**; xinsir's Apache union is the clean path.

### Krea 2 (Raw/Turbo) — Krea.ai, Jun 2026
- **Weights:** Krea 2 Community License (HF card `license_name: krea-2-community-license`, gated auto; card verified 2026-12-11). Outputs explicitly owned by the user ("Krea does not claim copyright…over content generated by users") — the cleanest output clause in this audit.
- **Why conditional:** secondary reporting (license PDF + launch coverage) describes free use below thresholds (≈<$1M revenue / <50 seats) with paid enterprise terms above, plus a deployer duty to implement content filtering. A revenue/seat ceiling fails the mission's broadest-usage requirement.
- **Verdict: CONDITIONAL-REJECT for production** unless/until an enterprise license is bought (subscription = also against mission). Training-data provenance is comparatively well documented (licensed + synthetic + public data, card-stated).

---

## REJECT — fail the mandatory gate

| Model | License (evidence) | Failing clause |
|---|---|---|
| FLUX.1 [dev], FLUX.1 Fill [dev], FLUX.1 Kontext [dev], FLUX.1 Krea [dev] | FLUX.1-dev Non-Commercial License (BFL GitHub/docs; gated HF repos) | Commercial use requires separate paid BFL license; derivatives restricted |
| FLUX.2 [dev], FLUX.2 [klein] 9B (+Base 9B, KV) | FLUX Non-Commercial License v2.1 / FLUX.2-dev Non-Commercial (BFL flux2 README table) | Same as above |
| Qwen-Image-2.1 | **Qwen Research License** — card: *"This model is licensed under the Qwen Research License Agreement"* (README fetched verbatim) | Research/evaluation only |
| Stable Diffusion 3.5 Large/Medium/Turbo | Stability AI Community License | Free commercial only **< $1M annual revenue** (+ registration); enterprise above |
| HunyuanImage 2.1 / 3.0 | Tencent Hunyuan Community License (secondary; verify primary before any use) | **Excludes EU, UK, South Korea**; MAU threshold |
| Anima | CircleStone Non-Commercial v1.2 (+ NVIDIA Open MDW via Cosmos derivation) (secondary) | Model non-commercial; "building into a paid product is out" even though outputs may be sold |
| Ideogram 4.0 | Ideogram non-commercial (secondary) | Commercial needs paid license |
| Bria RMBG / GenFill / Eraser (ComfyUI partner nodes) | Proprietary commercial license | Paid license required; cloud/API economics |
| Pony / Animagine / Illustrious XL fine-tunes | Mixed: OpenRAIL base + Danbooru-derived datasets; per-file output-sell flags vary | Provenance + per-file terms unclear ⇒ not production bases without file-level audit |

### Special case — HiDream-I1 Fast
Removed from PanelFlow 2026-12-04 at the owner's request over an unresolved license. HF `HiDream-ai/HiDream-I1-Fast` now tags `license: mit` (verified via HF API 2026-12-11). **Status: stays retired.** If ever reconsidered: verify the GitHub LICENSE file and the exact artifact chain first, with owner sign-off. (A May-2026 successor, HiDream-O1-Image, is reported MIT — also unverified-primary here; roadmap only.)

---

## Gate summary

| Model | Weights | Commercial outputs | Revenue cap | Geo limits | Provenance | Gate |
|---|---|---|---|---|---|---|
| Z-Image Turbo/Base + Fun Union | Apache-2.0 | ✔ unrestricted | none | none | undisclosed (amber) | **PASS** |
| FLUX.1 schnell | Apache-2.0 | ✔ | none | none | undisclosed (amber) | **PASS** |
| FLUX.2 klein 4B pair | Apache-2.0 | ✔ | none | none | undisclosed (amber) | **PASS** |
| Qwen-Image + Edit-2509/2511 | Apache-2.0 | ✔ | none | none | undisclosed (amber) | **PASS** |
| ERNIE-Image/Turbo | Apache-2.0 | ✔ | none | none | undisclosed (amber) | **PASS** |
| Boogu-Image-0.1 (all) | Apache-2.0 | ✔ | none | none | undisclosed (amber) | **PASS** |
| Chroma1-HD | Apache-2.0 | ✔ | none | none | undisclosed (amber) | **PASS** |
| xinsir SDXL ControlNets | Apache-2.0 | ✔ (weights) | none | none | — | **PASS** (weights) |
| SDXL base 1.0 | OpenRAIL++-M | ✔ w/ use restrictions | none | none | LAION (amber-high) | **CONDITIONAL** (policy) |
| Krea 2 | Community | ✔ owned by user | **yes** | none stated | documented (better) | **CONDITIONAL-REJECT** |
| FLUX dev family / 9B klein | Non-Commercial | ✘ paid license | — | — | undisclosed | **REJECT** |
| Qwen-Image-2.1 | Research | ✘ | — | — | undisclosed | **REJECT** |
| SD 3.5 | Stability Community | < $1M only | **yes** | — | undisclosed | **REJECT** |
| HunyuanImage | Tencent Community | geo-excluded | MAU | **EU/UK/KR out** | undisclosed | **REJECT** |
| Anima / Ideogram 4 | Non-Commercial | model NC | — | — | — | **REJECT** |

*Evidence URLs are recorded per-model in `engine/comfyui/image_model_registry.json` (`license_url`). Re-verify tags at install time — licenses have been re-tagged before (HiDream case).*
