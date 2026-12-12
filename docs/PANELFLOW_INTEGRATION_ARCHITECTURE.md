# PanelFlow Integration Architecture — Multi-Model Image Generation

**Date:** 2026-12-11 · Implements mission §9 (unified registry + adapter, existing GPU job architecture, no simultaneous VRAM-heavy loads).

## 1. Layers (what exists, what was added)

```
Callers (Original Stories · ChronoFlow · GameStudio · Comfy image screen · benchmark harness)
        │  ArtEngine.generate(prompt, …, workflow_id=…)          [default: zimage_turbo]
        ▼
engine/comfyui/image_models.py  ImageModelRegistry               [ADDED 2026-12-11]
        │  resolve("z-image-turbo", "text_to_image") → workflow_id
        │  licensing gate: refuses non-commercial; benchmark_only needs explicit opt-in
        ▼
engine/comfyui/art.py  ArtEngine                                 [extended: candidate ids]
        │  _patch_workflow (slots incl. CLIPTextEncodeFlux clip_l→t5xxl mirror)
        ▼
engine/comfyui/workflow_registry.json + workflows/*.api.json     [source of truth: graphs, sha256, patch slots, gpu_vram_mb]
        │  ComfyWorkflowRegistry.load/preflight (checksum + nodes + model files)
        ▼
ComfyUI 0.48 @127.0.0.1:8188  →  JobManager GPU gate (gpu_vram_mb per workflow)
```

- **Workflow registry** stays the safety core: every graph is a checked-in `.api.json` with a SHA-256 in `workflow_registry.json`; `load()` refuses mismatches. Candidates use distinct purposes (`text_to_image_candidate`, `image_edit_candidate`, `pose_control_candidate`) so the test-enforced invariant *"exactly one production `text_to_image`"* (`zimage_turbo`) still holds.
- **Image model registry** (`image_model_registry.json`) maps product names → capabilities → workflow ids, with license status, VRAM tier, weights/repo/install pointers. `production_allowed` is true only for `status=production ∧ commercial_ok`.
- **Adapter behavior:** switching models = `ImageModelRegistry.resolve(name, capability)` + pass `workflow_id`. No caller changes. `ArtEngine.generate` accepts the candidate ids (added to `IMAGE_WORKFLOW_IDS`); defaults are untouched, so all existing production paths (stories, reels, chronoflow, game sprites) keep running Z-Image Turbo.

## 2. GPU discipline

- Per-workflow `gpu_vram_mb` budgets already feed the JobManager; candidate budgets: klein 9–10 GB, zimage_base 12 GB, pose stacks 10.5–14 GB, flux1-schnell 15 GB, qwen-edit-gguf 15 GB.
- One heavy model resident at a time is ComfyUI's model manager default; the benchmark harness additionally POSTs `/free` (unload) between model groups and samples peak VRAM externally.
- Ollama (qwen3.5:9b) shares the card by design (~13 GB combined when both active); the job manager's VRAM gate remains the arbiter — benchmark numbers in the matrix were taken with the desktop baseline resident and say so.

## 3. Registry contents (status as of 2026-12-11)

| Model | Status | Text-to-image | Edit | Pose | License |
|---|---|---|---|---|---|
| z-image-turbo | **production** | `zimage_turbo` | `zimage_edit` (+inpaint) | `zimage_turbo_pose` (+gamedev/character graphs) | Apache-2.0 |
| z-image-base | candidate | `zimage_base` | (graph reuse) | `zimage_base_pose` | Apache-2.0 |
| flux1-schnell | candidate | `flux1_schnell` | — | — | Apache-2.0 |
| flux2-klein-4b | candidate | `flux2_klein_4b` | `flux2_klein_4b_ref` | via edit refs | Apache-2.0 |
| qwen-image-edit-2509 | candidate | — | `qwen_image_edit_2509` | keypoint-mode edits | Apache-2.0 |
| sdxl-base | **benchmark_only** | `sdxl_base` | — | `sdxl_pose` | OpenRAIL++ (policy-walled) |
| qwen-image-21, FLUX dev family, SD3.5/Hunyuan/Krea/Anima | rejected/retired | — | — | — | non-commercial / capped |

Rejected models are recorded *in the registry* with `commercial_ok=false` so the gate is data, not folklore; `resolve()` raises for them (unit-tested).

## 4. Job types & surfaces

Long-running generation stays on the durable JobManager (`engine/jobs/workflow.py` registrations carry `gpu_vram_mb` from the workflow entry). The benchmark harness is deliberately *not* a job type — it's an offline measurement tool (`tools/model_benchmark/`) using the same registry + `ArtEngine.run`, so measurements reflect production plumbing.

MCP/API exposure (unchanged): existing `/api/...` image endpoints keep their Z-Image defaults. Exposing candidate selection in the desktop UI is a roadmap item (§6), gated on benchmark winners.

## 5. Failure behavior

- Missing weights/nodes ⇒ registry `preflight` names them; `ArtEngine.require_ready` raises a clear error (benchmark runner records `skipped_not_ready`).
- Truncated downloads ⇒ checksum (registry graph sha) or ComfyUI tensor errors — both surfaced, never silent (observed live with the partial flux2-vae).
- Licensing gate ⇒ `ImageModelError` before any GPU work (unit-tested).

## 6. Roadmap (also in RECOMMENDED_MODEL_SHORTLIST.md)

1. Finish candidate installs (hash-verified); complete T2I/pose/edit benchmark matrix; DWPose PCK + visual rubric scoring.
2. Promote winners by owner decision: flip `status` + workflow `purpose` (one-line registry change, test-guarded), never by silent default swap.
3. Install `comfyui_controlnet_aux` (Apache-2.0) for photo→DWPose extraction in production pose workflows; keep pre-rendered-skeleton path for synthetic poses.
4. Train Z-Image Base gamedev + character LoRAs (ai-toolkit/musubi); evaluate a custom Base pose ControlNet (DiffSynth) against Fun Union PCK.
5. Desktop UI: model picker sourced from `ImageModelRegistry` (production default pinned; candidates behind the existing settings surface).
6. Continuous watch: ERNIE-Image GGUF, Boogu-Edit, JoyAI-Edit-Plus, Qwen-Image-2512 — re-run this harness when a candidate's license + ComfyUI support both clear.
