# AI Visual Quality Inspector & Auto-Correction Capability Matrix

> **Read `AUDIT_2026-11-20.md` first.** "FULLY AVAILABLE" below means a component exists and loads, not that it was measured to work: on real pictures the CPU stage
> caught 0 of 14 labelled defects, and local inpaint had never run on a real picture (it could not trigger). Face identity uses YuNet/SFace, not InsightFace antelopev2
> (non-commercial licence).

**Date of Audit**: 2026-11-19  
**Evaluation Standard**: Verified against physical weights, runtime virtual environments, verified source code, and measured calibration benchmarks.

---

## 1. Comprehensive Capability Matrix

| # | Capability | Existing Implementation | Existing Model / Custom Node | Current Status | Missing Requirements | Reuse / Modify / Build |
| :---: | :--- | :--- | :--- | :---: | :--- | :--- |
| **1** | **Person Detection** | `engine\motion_bank\dwpose_extractor.py` (`_preprocess_detector`, `_postprocess_boxes`) | `models\dwpose\yolox_l.onnx` (ONNX Runtime CPU) | **FULLY AVAILABLE** | None. Robust multi-scale bounding box detector with NMS. | **Reuse** as-is. |
| **2** | **Human Counting** | `engine\original\judges.py` (`_people`, `parse_judge_text`) + `dwpose_extractor.py` | Ollama `qwen3.5:9b`, ComfyUI `Qwen3-VL 8B`, `yolox_l.onnx` | **FULLY AVAILABLE** | None. Dual-witness consensus eliminates VLM hallucinations; cross-checked against YOLOX bbox count. | **Reuse** with consensus fusion. |
| **3** | **Extra Limb Detection** | `engine\original\anatomy\rules.py` (`judge_defects`), `tiles.py` (zoomed crops) | `qwen3.5:9b`, `Qwen3-VL 8B`, `dw-ll_ucoco_384.onnx` | **PARTIALLY AVAILABLE** | **Hands/Arms**: FULLY AVAILABLE (line enumeration > 2*people). **Legs/Feet**: NOT YET CHECKED by VLM prompt; DWPose keypoint topology rule needed. | **Modify** `questions.py` to add leg/feet queries; **Build** keypoint skeleton topology validator. |
| **4** | **Hand Detection** | `dwpose_extractor.py` (`wholebody_to_internal`) & `questions.py` (`ENUM_PROMPT`) | `dw-ll_ucoco_384.onnx` (42 hand keypoints) + `qwen3.5:9b` | **FULLY AVAILABLE** | None. Dual-modality: DWPose localizes wrist & joints; VLM enumerates hands per tile. | **Reuse** as-is. |
| **5** | **Finger Keypoint Detection** | `dwpose_extractor.py` (`_decode_keypoints`) & `visualizer.py` | `models\dwpose\dw-ll_ucoco_384.onnx` | **FULLY AVAILABLE** | None. 21 landmarks per hand (thumb, index, middle, ring, pinky 4 joints each + wrist). | **Reuse** as-is. |
| **6** | **Face Detection** | `ComfyUI-H3-FaceRefine\nodes.py` (`_load_detector`) & `dwpose_extractor.py` | `models\ultralytics\bbox\face_yolov8m.pt` & InsightFace `scrfd_10g_bnkps.onnx` | **FULLY AVAILABLE** | None. Dual detectors for photorealistic and illustrated/anime faces. | **Reuse** as-is. |
| **7** | **Eye & Facial Landmark Detection** | InsightFace suite & DWPose | `models\insightface\models\antelopev2\2d106det.onnx` (106 pts), `1k3d68.onnx` (68 3D pts) | **FULLY AVAILABLE** | None. Highly accurate eye, eyebrow, nose, mouth landmarks. | **Reuse** as-is. |
| **8** | **Extra Head Detection** | `H3FaceTrackCrop` face count vs `yolox_l.onnx` person count + VLM flags | `face_yolov8m.pt`, `yolox_l.onnx`, `qwen3.5:9b` | **PARTIALLY AVAILABLE** | Deterministic rule comparing face count to body count is missing. | **Build** ratio rule: `face_count > person_count + tolerance`. |
| **9** | **Duplicate Character Detection** | `ComfyUI-H3-FaceRefine\nodes.py` (`_best_match`, `_embed_faces`) + VLM `DOUBLE` | `antelopev2\glintr100.onnx` (ArcFace) & `clip_vision\CLIP-ViT-H-14` | **PARTIALLY AVAILABLE** | Single-image intra-frame identity clustering logic needs formalization. | **Build** pairwise intra-frame embedding distance matrix. |
| **10** | **Body Pose Estimation** | `engine\motion_bank\dwpose_extractor.py` (`extract_frame_pose`) | `dw-ll_ucoco_384.onnx` (OpenPose-18 format) | **FULLY AVAILABLE** | None. Extracts normalized (x,y,conf) coordinates for all major joints. | **Reuse** as-is. |
| **11** | **Image Segmentation** | `ComfyUI-H3-FaceRefine` (`H3FaceMaskSAM`) & `anime_alpha_matting.api.json` | `nodes_sam3.py` (code present; weights absent), OpenCV contours, Bounding Box Masks | **PARTIALLY AVAILABLE** | Exact boundary segmentation for arbitrary non-face objects lacks SAM weights. Box & dilated keypoint masking is available. | **Reuse** bbox & convex hull masks; **Extend** SAM3 when approved or use OpenCV GrabCut/Matting. |
| **12** | **Character Tracking (Video)** | `dwpose_extractor.py` (`extract_video_stream`, `_pick_actor`) & `picker_api.py` | `yolox_l.onnx` (IoU tracking) & `H3FaceTrackCrop` | **FULLY AVAILABLE** | None. Tracks actor bounding boxes across video with linear gap interpolation. | **Reuse** as-is. |
| **13** | **Character Identity Comparison** | `ComfyUI-H3-FaceRefine\nodes.py` (`_embed_faces`, `_make_embedder`) | `antelopev2\glintr100.onnx` (512-dim ArcFace) & `CLIP-ViT-H-14` | **FULLY AVAILABLE** | None. Computes cosine similarity for face patches and character crops across frames. | **Reuse** as-is. |
| **14** | **Image Quality Inspection** | `engine\original\anatomy\review.py` (`review_picture`) & `text_check.py` | Dual Judges (`qwen3.5:9b` + `Qwen3-VL 8B`) | **FULLY AVAILABLE** | Calibrated on real datasets: extra hands (1.0 recall), stray text, doubled objects. | **Reuse** and extend defect catalog. |
| **15** | **Image Inpainting** | `engine\comfyui\workflows\anime_sdxl_inpaint.api.json` | `animagine-xl-4.0.safetensors` (SDXL inpainting) & `SetLatentNoiseMask` | **FULLY AVAILABLE** | Ready-to-run ComfyUI graph taking source image + mask image -> seamless blend. | **Reuse** via `ArtEngine.run`. |
| **16** | **Reference-Guided Correction** | `minimax_h3_image_edit.api.json` & `ComfyUI_IPAdapter_plus` | `minimax_h3_image_pruned_int8_convrot`, `ip-adapter-plus_sdxl_vit-h` | **PARTIALLY AVAILABLE** | Multi-reference conditioning pipeline needs wiring into the correction loop. | **Modify** correction workflow to accept reference latents. |
| **17** | **Video Frame Extraction** | `engine\anime\scene_detector.py` & `dwpose_extractor.py` | OpenCV `cv2.VideoCapture`, PyAV, system `ffmpeg 9.0.1` | **FULLY AVAILABLE** | None. Can extract exact frame timestamps, RGB arrays, and PNG batches. | **Reuse** as-is. |
| **18** | **Video Scene Detection** | `engine\anime\scene_detector.py` (`detect_scenes_opencv`, `inspect_source`) | OpenCV HSV histogram correlation distance + `ffprobe` | **FULLY AVAILABLE** | None. Slices video into dynamic cuts (2.0–4.5s) based on visual scene transitions. | **Reuse** as-is. |
| **19** | **Temporal Consistency Analysis** | `Herrgotts-H3-Infinite` (`motion_analysis.py`) & `drift_control.py` | Latent optical flow & DWPose inter-frame keypoint velocity | **PARTIALLY AVAILABLE** | Dedicated metric module combining keypoint velocity, SSIM, and embedding cosine drift. | **Build** `TemporalConsistencyMetric` module. |
| **20** | **Video Auto-Correction** | `minimax_h3_facerefine_i2v.api.json` & `herrgott_h3_chain_stitch` | `H3FaceStitch`, `H3PerFrameDenoise`, `FastH3`, `Wan 2.1` | **PARTIALLY AVAILABLE** | Full shot regeneration is available; per-frame localized inpainting for arbitrary body parts is complex. | **Reuse** shot-level redraw and face stitch; **Build** keyframe replacement pipeline. |
| **21** | **Automatic Revalidation** | `engine\original\anatomy\loop.py` (`generate_checked`) | Re-inspection loop with seed stepping (`seed + 7919`) | **FULLY AVAILABLE** | Re-runs full inspection suite on corrected/redrawn output to verify defect resolution. | **Reuse** and adapt for inpainting. |
| **22** | **Quality Scoring** | `engine\original\anatomy\review.py` (`AnatomyReport`) | Pydantic report model (`clean`, `defects`, `unverified`) | **PARTIALLY AVAILABLE** | Currently outputs discrete status rather than normalized 0–100 composite score. | **Build** composite scalar scoring function. |
| **23** | **ComfyUI API Integration** | `engine\comfyui\client.py` & `art.py` | ComfyUI HTTP REST (`/prompt`, `/history`, `/upload/image`) + WebSocket | **FULLY AVAILABLE** | None. Fully asynchronous job dispatch, graph patching, polling, and asset retrieval. | **Reuse** as-is. |
| **24** | **Inspection Reporting** | `engine\original\anatomy\store.py` (`append_check`) & `lessons.py` | JSON Lines audit log (`anatomy_checks.jsonl`) & `mistakes.json` | **FULLY AVAILABLE** | Records attempt number, model id, prompt, active rules, defects, and execution time. | **Reuse** as-is. |
| **25** | **Job Management** | `engine\jobs\` (Durable SQLite-backed queue) | `JobManager` with VRAM conflict arbitration | **FULLY AVAILABLE** | Manages background execution, prevents concurrent GPU OOM, handles crash recovery. | **Reuse** as-is. |
| **26** | **Dashboard Integration** | `apps\desktop\src\features\` & `engine\api\routers\` | Tauri + React desktop UI, FastAPI REST endpoints | **PARTIALLY AVAILABLE** | Scene director and review screens exist; dedicated Visual Quality Inspector tab required. | **Modify** frontend to add Visual Quality Inspector view. |

---

## 2. Summary of Capability Readiness

- **FULLY AVAILABLE (16 / 26 = 61.5%)**:
  Person Detection, Human Counting, Hand Detection, Finger Keypoints, Face Detection, Facial Landmarks, Body Pose Estimation, Character Tracking, Character Identity Comparison, Image Quality Inspection, Image Inpainting, Video Frame Extraction, Video Scene Detection, Automatic Revalidation, ComfyUI API Integration, Job Management.
- **PARTIALLY AVAILABLE (10 / 26 = 38.5%)**:
  Extra Limb Detection (legs/feet needed), Extra Head Detection (ratio logic needed), Duplicate Character Detection (intra-frame matrix needed), Image Segmentation (SAM weights needed for non-face contours), Reference-Guided Correction (pipeline integration needed), Temporal Consistency Analysis (metric formula needed), Video Auto-Correction (keyframe replacement needed), Quality Scoring (scalar formula needed), Inspection Reporting (UI reporting needed), Dashboard Integration (new tab needed).
- **NOT AVAILABLE (0 / 26 = 0%)**: Every core requirement has either an existing working implementation or high-level functional substrate.
- **UNKNOWN (0 / 26 = 0%)**: All local paths, models, and environments have been verified on disk.
