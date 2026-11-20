---
id: guide-image-model
title: Which image model for which shot
roles: image_artist, director
tags: image picture model workflow hidream zimage z-image stickman doodle style stray text lettering scene shot edit pose reference character
verified: 2026-11-20
calls: workflow id hidream_i1_fast (default); workflow id zimage_turbo (per-job alternative); workflow id minimax_h3_image_edit (edit / pose transfer); all submitted through engine/comfyui/art.py ArtEngine
---
Decision: stickman or doodle scene, or any shot where stray lettering would ruin the picture -> `zimage_turbo`. Other story pictures -> `hidream_i1_fast` (the default) and let the text check judge every picture. Editing or posing an existing picture -> `minimax_h3_image_edit` (check its licence first). Never `qwen_image_21` or `flux2_klein_4b*` (retired).

- The default art workflow is `hidream_i1_fast`; `zimage_turbo` is the per-job alternative (owner's choice 2026-11-16). [src: AGENTS.md | (Z-Image Turbo) the per-job alternative]
- Both are text to image only: no reference pictures, so there is no Character Lock until a reference-capable model is added. [src: AGENTS.md | text to image only (no reference pictures, so no Character Lock]
- Measured 2026-11-16 at 768x1344 on the RTX 5060 Ti: HiDream 49 s (one run 126 s), Z-Image 88-90 s. [src: AGENTS.md | HiDream 49 s (one run 126 s), Z-Image 88-90 s]
- HiDream drew stray lettering despite "no text" (cfg 1 ignores negatives: state things positively, check pictures). [src: AGENTS.md | HiDream drew stray lettering despite]
- Z-Image kept the stickman style and drew no stray text. [src: AGENTS.md | Z-Image kept the stickman style and drew none]
- Reels draw ALL pictures with Z-Image by default (one look; the HiDream plus fallback mix looked like two videos). Measured cost: about 2.7x the drawing time. [src: AGENTS.md | Reels draw ALL pictures with Z-Image by default] [src: AGENTS.md | about 2.7x the drawing time]
- HiDream fixes in `engine/comfyui/art.py`: text negations are stripped from its prompt and the bottom-right signature corner is trimmed; `tools/reels/make_reel.py` judges every HiDream picture with qwen3.5:9b (caught 12/12 text pictures, 3/18 clean flagged) and redraws. [src: AGENTS.md | caught 12/12 text pictures, 3/18 clean flagged]
- Editing an existing picture: `minimax_h3_image_edit` copies pose and camera from a second picture; `<Picture 1>` is the artwork and `<Picture 2>` is the pose. Its licence excludes the US, EU, UK and South Korea. [src: docs/H3_IMAGE_EDIT.md | `<Picture 1>` is the artwork (kept at its own size, ComfyUI scales it)] [src: AGENTS.md | licence excludes the US, EU, UK and South Korea]
- Retired and not to be chosen: Qwen Image 2.1 (non-commercial licence) and FLUX.2 klein (removed 2026-11-16 at the owner's request). [src: AGENTS.md | Qwen Image 2.1 was retired earlier (non-commercial licence)] [src: AGENTS.md | retired on 2026-11-16 at the owner's request]
- Licence: the licences of HiDream's text encoders and of Z-Image were NOT checked for monetised use. Check before monetising; do not call either cleared. [src: AGENTS.md | Licences of HiDream's text encoders and of Z-Image were not checked: check before monetising]
- Not measured: HiDream against Z-Image on any style other than the stickman reels, and any Character Lock result (no reference-capable model is installed).
