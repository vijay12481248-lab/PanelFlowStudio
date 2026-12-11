---
id: guide-image-model
title: Which image model for which shot
roles: image_artist, director
tags: image picture model workflow zimage z-image stickman doodle style stray text lettering scene shot edit pose reference character
verified: 2026-12-04
calls: workflow id zimage_turbo (the only text-to-image model); workflow id minimax_h3_image_edit (edit / pose transfer); all submitted through engine/comfyui/art.py ArtEngine
---
Decision: any picture that is drawn from text -> `zimage_turbo`. Editing or posing an existing picture -> `minimax_h3_image_edit` (check its licence first). Never `hidream_i1_fast`, `qwen_image_21` or `flux2_klein_4b*` (removed or retired; the weights are gone).

- `zimage_turbo` is the only text-to-image model: HiDream-I1 Fast was removed on 2026-12-04 at the owner's request (weights, registry entry and graph deleted; licence unresolved). [src: AGENTS.md | HiDream-I1 Fast was removed on 2026-12-04 at the owner's request]
- It is text to image only: no reference pictures, so there is no Character Lock until a reference-capable model is added. Keep a recurring character by repeating the same character sentence in every prompt. [src: AGENTS.md | text to image only (no reference pictures, so no Character Lock]
- Measured (768x1344, RTX 5060 Ti): 9-14 s per picture on 2026-12-04; it keeps the stickman style and draws no stray lettering. [src: AGENTS.md | Z-Image 9-14 s on 2026-12-04] [src: AGENTS.md | Z-Image keeps the stickman style and draws no stray lettering]
- Reels draw ALL pictures with Z-Image (one look, no stray text). [src: AGENTS.md | Reels draw ALL pictures with Z-Image]
- Editing an existing picture: `minimax_h3_image_edit` copies pose and camera from a second picture; `<Picture 1>` is the artwork and `<Picture 2>` is the pose. Its licence excludes the US, EU, UK and South Korea. [src: docs/H3_IMAGE_EDIT.md | `<Picture 1>` is the artwork (kept at its own size, ComfyUI scales it)] [src: AGENTS.md | licence excludes the US, EU, UK and South Korea]
- Retired and not to be chosen: HiDream-I1 Fast (removed 2026-12-04), Qwen Image 2.1 (non-commercial licence) and FLUX.2 klein (removed 2026-11-16 at the owner's request). [src: AGENTS.md | Qwen Image 2.1 was retired earlier (non-commercial licence)] [src: AGENTS.md | retired on 2026-11-16 at the owner's request]
- Licence: Z-Image was NOT checked for monetised use. Check before monetising; do not call it cleared. [src: AGENTS.md | Licence of Z-Image was not checked: check before monetising]
- Not measured: any Character Lock result (no reference-capable model is installed).
