# Performance Benchmarks & Remaining Risks / Limitations

## 1. Measured Benchmarks (RTX 5060 Ti 16 GB, 32 GB RAM, Ryzen CPU, Windows)

| Pipeline Stage | Target | Measured Time | VRAM Usage | Result |
| :--- | :--- | :--- | :--- | :--- |
| **Player POC (`11` clips, `66` frames `64×64` + 13-check OpenCV/NumPy QA + Godot `.tres` + `review.html`)** | `SkeletalProceduralBackend` + `AnimationQA` | **`2,335.05 ms`** (`35.4 ms/frame` incl. I/O & QA) | **`0 MB`** (CPU-only) | **PASS (`11/11` clips)** |
| **Enemy POC (`6` clips, `40` frames `64×64` + 13-check OpenCV/NumPy QA + Godot `.tres` + `review.html`)** | `SkeletalProceduralBackend` + `AnimationQA` | **`2,137.37 ms`** (`53.4 ms/frame` incl. I/O & QA) | **`0 MB`** (CPU-only) | **PASS (`6/6` clips)** |
| **Godot 4.7.2 Live `AnimatedSprite2D` Validation** | `tests/e2e/test_animation_pipeline_godot.gd` | `< 1 s` headless run | Negligible | **PASS (`193/193` assertions, `0` failed)** |
| **PanelFlow Browser Bridge Regression** | `tests/unit/test_universal_browser_bridge.py` | `36.47 s` | `0 MB` | **PASS (`23/23` passed)** |
| **PanelFlow Animation Pipeline Unit Test** | `tests/unit/test_animation_pipeline.py` | `4.74 s` | `0 MB` | **PASS (`1/1` passed)** |

*Comparison vs. Legacy AI Video Pipeline:* Eliminates `30–180 s/clip` browser-tab latency, eliminates `429` rate-limit retries, cuts VRAM contention with ComfyUI/Ollama/ACE-Step from multi-GB to **`0 MB`**, and enforces deterministic ground contact + `0` duplicate/drifting frames.

---

## 2. Remaining Risks & Limitations

1. **Blender 4.x Not Installed Locally**: `Blender3DTo2DBackend.is_available()` accurately reports `"Blender CLI ('blender') not found on PATH"`. Install Blender 4.x to activate 3D-to-2D orthographic rendering.
2. **RTMPose ONNX Weights Not Downloaded**: `onnxruntime 1.31.1` is installed, but `models/rtmpose-m.onnx` (Apache-2.0) is not yet downloaded—required to activate `MocapRetargetBackend`.
3. **Browser Bridge Live-Tab Latency & Persistence**: `browser_bridge.py` `command_history` remains in-memory and `native_host.py` uses a `10s` HTTP timeout (see `03_ARCHITECTURE_AND_PANELFLOW_PLAN.md` Phase 2 for SQLite persistence & `120s` upload timeout).
4. **Skeletal POC Art Fidelity vs. Custom Cut-Out Parts**: The current `SkeletalProceduralBackend` renders crisp geometric articulated sprites as a deterministic POC; next iteration should bind external painted PNG limb/torso/weapon cut-out layers (generated once via PanelFlow/Imagen) onto the same FK/IK bone hierarchy.
5. **Interactive Visual Inspection**: `vesper_anim_poc_review.html` and `sentinel_anim_poc_review.html` were generated and verified structurally; open them in a browser for artistic silhouette/timing sign-off.
