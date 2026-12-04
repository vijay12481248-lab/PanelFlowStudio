# Unified Animation Backend Architecture, PanelFlow Bridge Audit & Integration Plan

## 1. Workstream A: Audit of Existing PanelFlow Browser Bridge

Inspected:
- `engine/api/routers/browser_bridge.py` (1,755 lines)
- `engine/browser_bridge/native_host.py` (217 lines)
- `apps/browser-extension/src/background/service_worker.ts` (1,110 lines) & `manifest.json`
- `apps/browser-extension/src/providers/google_flow_adapter.ts` (473 lines)
- `tests/unit/test_universal_browser_bridge.py` — **Verified `23 passed in 36.47s`**

### Identified Bottlenecks & Failure Modes (Preserving Video Generation Intact)
1. **Volatile In-Memory Command History (`browser_bridge.py`)**: `state_manager.command_history` and `command_queue` live only in RAM. Any FastAPI restart drops active animation jobs and partial results.
2. **Native Host `10.0s` HTTP Timeout (`native_host.py:78`)**: `forward_to_engine(..., timeout=10.0)` applies equally to tiny `STATUS_UPDATE` pings and multi-megabyte base64 `EXECUTION_RESULT` video payloads, risking timeouts on large clips.
3. **MV3 Service Worker Sleep vs. 1-Minute Keepalive (`service_worker.ts:1092`)**: Chrome MV3 suspends idle workers after ~30s; the 1-minute `chrome.alarms` check leaves a 30s window where `nativePort` is disconnected and `extension_active_timestamp` (`< 20.0s` threshold) reports offline.
4. **Silent Tab-Retry Context Loss (`service_worker.ts:933`)**: `failedOnExistingTab` launches a fresh tab on failure, discarding prior character/style chat context.
5. **Extension `dist/providers/` Drift**: `dist/providers/` contains only `base_adapter.js`, `index.js`, `meta_adapter.js` while `src/providers/` defines `google_flow_adapter.ts`, `gemini_adapter.ts`, `chatgpt_adapter.ts`, `claude_adapter.ts`, `portal_adapters.ts` (requires consistent extension build step before packaging).
6. **Provider-Specific Limits**: `GoogleFlowAdapter` (`negativePromptSupport: false`, `maxPromptLength: 2000`, `429` rate-limiting) cannot enforce bone pivots, exact frame counts, or ground contact.

---

## 2. Workstream B: Unified `AnimationPackage` Architecture

All 5 animation backends implement `AnimationBackend` (`engine/animation_pipeline/backends/base.py`) and emit a single validated `AnimationPackage`:

1. **`SkeletalBackend`** *(Primary Local 2D — extends `AnimoraAssetBridge`)*: Deterministic hierarchical FK/IK bone rigs, multi-part character sprites, cosine/cubic easing, ground-contact pinning, and event markers.
2. **`ProceduralBackend`** *(Primary Local Secondary Motion)*: Physics-driven squash/stretch, cape/pendulum sway, recoil, hurt flash, death collapse, vine swing, and item-collect arcs.
3. **`Blender3DTo2DBackend`** *(High-Consistency 3D-to-2D)*: Headless `blender -b -P` orthographic multi-angle / pixel-quantized sprite-sheet renderer (auto-detects `blender` binary).
4. **`MocapRetargetBackend`** *(Local Video-to-Rig)*: Extracts 2D keypoints via local `RTMPose` (`onnxruntime` / OpenCV) from reference clips and retargets joint angles onto `SkeletalBackend` rigs (zero DeepMotion fees).
5. **`AIVideoChromaBackend`** *(Existing PanelFlow Bridge + ChromaSprite Adapter)*: Wraps existing `browser_bridge.py` + `chromasprite` cleanly into `AnimationPackage` without altering existing video endpoints.

### Common `AnimationPackage` Contract (`engine/animation_pipeline/schemas.py`)
- `character_id`, `character_name`, `rig_type`, `source_backend`
- `skeleton`: bone hierarchy (`name`, `parent`, `length_px`, `rest_x`, `rest_y`, `rest_rotation_deg`, `part_asset`)
- `animations`: list of `AnimationClipSpec` (`name`, `fps`, `frame_width`, `frame_height`, `frame_count`, `pivot` `[x, y]`, `loop`, `events` `[{frame, name, payload}]`, `sheet_path`, `frames_dir`)
- `exported_assets`: Godot `.spriteframes.tres`, sprite sheets, metadata JSON
- `qa_report`: automated metrics + pass/fail verdict (`0` blockers required for production)

---

## 3. Workstream C & D: AI Animation Director + Automated QA

- **AI Animation Director (`engine/animation_pipeline/director.py`)**:
  1. Inspects character artwork (dimensions, alpha bounds, body-part inventory).
  2. Recommends backend (`Skeletal + Procedural` for articulated 2D characters; `Blender 3D-to-2D` when `.blend`/3D asset exists; `MocapRetarget` for complex human motion; `AI Video + Chroma` only for non-articulated FX/reference).
  3. Generates rig & animation specs for all Player (`idle`, `walk`, `run`, `jump`, `fall`, `land`, `attack`, `hurt`, `death`, `collect_item`, `vine_swing`) and Enemy (`idle`, `patrol`, `run`, `attack`, `hurt`, `death`) states.
  4. Renders frames, runs `AnimationQA`, repairs auto-fixable defects (loop-end closure, pivot normalization, frame trimming), exports Godot `SpriteFrames`, and generates `review.html`.

- **Automated Animation QA (`engine/animation_pipeline/qa.py`)**:
  Checks 13 defect classes via OpenCV (`cv2`), NumPy, and Pillow:
  `identity_consistency`, `missing_limbs`, `duplicate_parts`, `frame_alignment`, `sprite_dimensions`, `transparency`, `foot_sliding`, `ground_contact`, `loop_continuity`, `incorrect_pivot`, `frame_duplication`, `sudden_movement_jump`, `inconsistent_proportions`.

---

## 4. Hardware & VRAM Scheduling (RTX 5060 Ti 16 GB)
- **Tier 0 (0 MB VRAM — CPU Only)**: `SkeletalBackend`, `ProceduralBackend`, `AnimationQA` (`OpenCV`/`NumPy`), `Godot 4.7.2` headless validation. Leaves **100% of 16 GB VRAM** free for ComfyUI / Ollama / ACE-Step.
- **Tier 1 (< 1.5 GB VRAM — On-Demand)**: `MocapRetargetBackend` (`RTMPose` ONNX) or `Practical-RIFE` interpolation, acquiring a lightweight GPU lock and releasing VRAM immediately after batch inference.
- **Tier 2 (Cloud/Browser — 0 Local VRAM)**: `AIVideoChromaBackend` via PanelFlow Browser Bridge.

---

## 5. Phased PanelFlow Studio Integration Plan
1. **Phase 1 (Current POC — Non-Breaking)**: Add `engine/animation_pipeline/` as an isolated module + optional FastAPI router (`/api/animation-pipeline/*`) without modifying `browser_bridge.py` video endpoints.
2. **Phase 2 (Bridge Hardening)**: Persist `command_history` in SQLite (`panelflow.db`), split `native_host.py` timeouts (`10s` control vs `120s` binary upload), and rebuild `apps/browser-extension/dist/`.
3. **Phase 3 (MCP & UI Exposure)**: Expose `panelflow_anim_generate_package`, `panelflow_anim_run_qa`, and `panelflow_anim_export_godot` in `engine/mcp/tools/` and embed `review.html` inside PanelFlow Desktop.
