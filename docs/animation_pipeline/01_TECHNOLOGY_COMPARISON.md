# AI Game Animation Pipeline — Technology Comparison Report

**Target Studio:** PanelFlow Studio (`E:\VIJAY SEKAR\PanelFlow Studio`) → Godot 4.7.2  
**Target Hardware:** NVIDIA RTX 5060 Ti (16 GB VRAM), 32 GB RAM, AMD Ryzen CPU, Windows 11  
**Local Software Observed:** Godot `4.7.2.stable`, Python `3.15` + PanelFlow `.venv` (`torch 2.14.1+cu130`, `cv2 5.0.0`, `PIL 13.0.0`, `numpy 2.5.4`, `scipy 1.18.1`, `onnxruntime 1.31.1`, `fastapi 0.146.0`), FFmpeg `9.0.1`, Node.js, ChromaSprite Studio (`E:\Projects\chromasprite_studio`). (`blender` and `mediapipe` are not currently installed.)

---

## 1. Executive Comparison Matrix

| Technology | Status & Source | Commercial License | GPU / RAM | Windows & Python API | MCP | Godot 4 Integration | Sprite-Sheet Export | Character Consistency | Quality | Recurring Cost |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Rigby2D** (`jaisurya-dev-art/rigby2d`) | Active open-source | **MIT / Apache-2.0** | CPU/Low GPU; <1 GB RAM | Windows; embedded Python | Yes (built-in MCP) | Official Godot runtime + export | Yes (raster bake / runtime) | **High** (rigged parts) | High | \$0 |
| **OpenBone** (`UXCentury/open-bone`) | Active open-source | **MIT** | CPU/Low GPU; <1 GB RAM | Windows; TypeScript/Node | Yes (`@openbone/mcp`) | Native Godot plugin/runtime | Yes | **High** (rigged parts) | High | \$0 |
| **Blender 4.x** (CLI + Grease Pencil / 3D-to-2D) | Mature open-source | **GPL-3.0** (outputs 100% yours) | 2–6 GB VRAM (Cycles/EEVEE); 4+ GB RAM | Windows; `blender -b -P script.py` | Community MCPs | GLTF/Sprite-sheet PNG + `.tres` | Native via Python CLI | **Very High** (locked 3D mesh/rig) | Very High | \$0 |
| **DeepMotion** (Animate 3D / SayMotion) | Commercial SaaS | Paid plans only (Free = **personal**) | Cloud | Web / Custom Enterprise API | No | FBX/GLB → Blender/Godot | Indirect (via Blender) | High (retains target rig) | High | \$9–\$15+/mo; custom API |
| **Sloyd AI** (3D & Pixel Sprite Sheets) | Commercial SaaS | Paid plans / API credits (Free = **personal**) | Cloud | Web / REST API | No | PNG sprite sheet / GLB | Yes | Medium–High | Medium | \$15/mo or ~\$12 / 900 credits |
| **AnimoraAssetBridge** *(Already in PanelFlow!)* | In-repo (`engine/render/motion/bridge/animora_bridge.py`) | In-house | CPU (`PIL`); <200 MB RAM | Native Python in PanelFlow | Wrappable in `panelflow-studio` | Exports PNG frames + Godot `.tres` | Yes | **High** (deterministic FK rig) | Medium–High (upgradeable with IK/easing) | \$0 |
| **Godot 4 `Skeleton2D` + FABRIK/CCDIK** | Built into Godot 4.7.2 | **MIT** | Minimal (<100 MB) | GDScript + headless CLI | Via Godot tools | **Native** | Runtime skeletal or baked | **100% deterministic** | High | \$0 |
| **RTMPose / MMPose** (OpenMMLab) | Mature open-source | **Apache-2.0** | ~1–2 GB VRAM (`onnxruntime` / PyTorch) | Windows; Python API | Wrappable | Extracts 2D keypoints for retargeting | N/A (pose extraction) | N/A (drives target rig) | High | \$0 |
| **MediaPipe Pose** | Mature open-source | **Apache-2.0** | CPU or light GPU; <500 MB RAM | Windows Python (`mediapipe` wheel) | Wrappable | Extracts 33-landmark pose | N/A (pose extraction) | N/A (drives target rig) | Medium–High | \$0 |
| **Practical-RIFE** | Open-source | **MIT** | 2–4 GB VRAM | Windows; Python / ONNX | Wrappable | Frame interpolation (`2×`/`4×`) | Post-process frames | Preserves input frames (can blur fast limbs) | Medium–High | \$0 |
| **DragonBones** | Legacy open-source | **MIT** (runtimes) | CPU | Legacy desktop / runtime | No | Community Godot 4 plugins | Yes | High | Medium–High | \$0 |
| **Spine 2D** | Commercial standard | **Proprietary** (every dev needs paid Editor license) | CPU | CLI export (`spine -i -o`) | Community (`spine2d-animation-mcp`) | Official GDExtension | Yes | **Very High** | **Industry Gold** | Paid per-seat license |

---

## 2. Why the Current Pipeline Fails (and What Replaces It)

Current pipeline: `PanelFlow Browser Bridge → AI Video (Google Flow) → ChromaSprite → Sprite Sheet → Godot`.

1. **Identity & Proportion Drift**: Diffusion video models regenerate every pixel per frame—limbs disappear, weapons morph, silhouettes jitter.
2. **Foot Sliding & Ground Contact Failure**: Video generators have no concept of a ground plane (`y = foot_pivot`) or contact locking.
3. **Loop & Timing Unpredictability**: Variable frame counts, non-looping end poses, and lack of deterministic hit/parry/footstep event markers break tight 60 Hz action-platformers.
4. **Slow Turnaround & Bridge Fragility**: Browser-tab automation takes `30–180s` per clip and is vulnerable to Chrome MV3 sleep, rate limits (`429`), and selector drift.

**Recommended Hybrid Strategy:**
- Use **AI image/part generation** (PanelFlow / ComfyUI) to generate *consistent character parts / keyframe turnarounds*, NOT raw frame-by-frame videos for core locomotion.
- Use **Deterministic Skeletal + Procedural Animation** (`AnimoraAssetBridge` / Rigby2D / OpenBone / Godot `Skeleton2D`) for 2D articulated characters, **Blender CLI 3D-to-2D** for heavy/boss characters, and **RTMPose (`onnxruntime`)** for local video-to-rig motion retargeting—all unified under one `AnimationPackage` contract and gated by automated OpenCV/Godot QA.
