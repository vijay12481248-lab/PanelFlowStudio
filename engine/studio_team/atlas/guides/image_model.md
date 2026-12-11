---
id: guide-image-model
title: Which image model for which shot
roles: image_artist, director
tags: image picture model workflow zimage z-image stickman doodle style stray text lettering scene shot edit pose reference character
verified: 2026-12-11
calls: workflow id zimage_turbo (draw from text); workflow id zimage_edit (redraw an existing picture); workflow id zimage_inpaint (masked repair); all submitted through engine/comfyui/art.py ArtEngine
---
Decision: any picture that is drawn from text -> `zimage_turbo`. Redrawing an existing picture -> `zimage_edit` with a description of the finished picture. Repairing one area -> `zimage_inpaint` with a mask.

- `zimage_turbo` is the only text-to-image model: HiDream-I1 Fast was removed on 2026-12-04 at the owner's request (weights, registry entry and graph deleted; licence unresolved). [src: AGENTS.md | HiDream-I1 Fast was removed on 2026-12-04 at the owner's request]
- It is text to image only: no reference pictures, so there is no Character Lock. Keep a recurring character by repeating the same character sentence in every prompt. [src: AGENTS.md | text to image only (no reference pictures, so no Character Lock]
- Measured (768x1344, RTX 5060 Ti): 9-14 s per picture on 2026-12-04; it keeps the stickman style and draws no stray lettering. [src: AGENTS.md | Z-Image 9-14 s on 2026-12-04] [src: AGENTS.md | Z-Image keeps the stickman style and draws no stray lettering]
- Reels draw ALL pictures with Z-Image (one look, no stray text). [src: AGENTS.md | Reels draw ALL pictures with Z-Image]
- Editing takes exactly one picture; there is no pose or reference transfer. [src: engine/comfyui/art.py | Z-Image edits exactly one picture]
- Not to be chosen: the MiniMax H3, Qwen Image and anime SDXL workflows were removed on 2026-12-11 for licence reasons. [src: engine/original/art.py | SDXL, FLUX and Qwen were removed]
- Licence: Z-Image was NOT checked for monetised use by the owner (its model card says Apache-2.0), so do not call it cleared. [src: AGENTS.md | Licence of Z-Image was not checked: check before monetising]
- Not measured: any edit or inpaint quality with Z-Image.
