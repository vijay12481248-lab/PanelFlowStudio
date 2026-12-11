# Apache-only media models: Wan 2.2 and Z-Image replace MiniMax H3, Qwen Image and anime SDXL

Approved by the owner on 2026-12-11 ("make the PanelFlow change as proposed"). Models already deleted from ComfyUI.

## Decisions
- Video: Wan 2.2 14B + LightX2V 4-step. Graphs `wan22_14b_i2v_fast` (first frame) and `wan22_14b_flf2v_fast` (first+last, or last only).
- One module, `engine/comfyui/wan_video.py`: 16 fps, 4k+1 frames, at most 81 (5.06 s). Longer raises; planners split into more shots.
- Wan clips carry a silent audio track, so stitching/muxing keeps working next to imported clips with sound.
- Text-only shot: Z-Image keyframe, then image-to-video. Last-only: first+last graph without the start picture.
- Images: Z-Image Turbo. New graphs `zimage_edit` (image-to-image; does NOT follow instructions) and `zimage_inpaint` (masked redraw).
- Removed, with a clear error where an API still receives the request: anchored voice, reference-to-video, latent chaining,
  face refine, 2K upscale, extra edit references, pose transfer.
- Tail-frame continuation (repeat image-to-video from the previous last frame) stays: it needs no extra model.

## Tasks
1. wan_video module and graphs. 2. Z-Image edit/inpaint graphs and image services. 3. Clip job, animate, routers.
4. ChronoFlow. 5. Original-story pipeline. 6. Registry cleanup, atlas, health, scripts, UI. 7. Tests, real renders, review.

## Baseline (before any change)
38 media-related test files: 702 passed, 2 failed (`test_chronoflow_pipeline.py::test_build_h3_prompt_*`, they need the old UNET file).
