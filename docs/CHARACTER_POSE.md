# Character in a pose (`zimage_character_pose`)

Draws a given character in the pose of a pose map, for example an Animora OpenPose map. Z-Image Turbo with the Fun
ControlNet Union patch, no LoRA. Registered in `engine/comfyui/workflow_registry.json`, graph in
`engine/comfyui/workflows/zimage_character_pose.api.json`, test in `tests/unit/test_zimage_character_pose.py`.

## How it works

The character picture goes on the left of a canvas twice as wide as the output and the pose map on the right. Only the
right half is generated (inpaint with the character beside it), then cropped. The model sees the character while it
draws the new cell, which is what keeps the face, clothes and style.

## Request

`POST /api/projects/{id}/comfyui/image` with `workflow_id: "zimage_character_pose"` and
`reference_asset_ids: [character_asset, pose_map_asset]`. The order matters: character first. Both must be project
assets (`POST /api/browser-bridge/import-asset` with `data_base64` imports one). Exactly two are required.

- `width`/`height`: 512 to 1024, multiples of 16. The picture is fitted inside and padded, so a tall character keeps its
  proportions; the canvas is twice as wide.
- `prompt`: **start with the action**, then describe the character. The prompt continues the sentence "Two views of the
  same character side by side: left standing upright, right", so "jumping high in mid-air, arms raised. Full body side
  view of ..." reads correctly. With the action later in the prompt, arms stayed down and crouches stood up.
- The character picture should be opaque with a plain background. Whatever is behind the character is copied into the
  new cell (a green slope came along in testing).
- No sprite-sheet LoRA: with `zimage_gamedev_sprites_v1` loaded the new half filled with panels and splatter.

## Measured (2026-12-11, seed 4242 and 777, 1024 px, RTX 5060 Ti)

Monkey and human characters, run, jump and landing poses from Animora's planners: every pose followed and the character
stayed recognisable, including a reference that was not made by this model. One hair-colour change in a human landing.
A second pose map of the standing pose on the left made no difference. Not measured: peak VRAM, more than two seeds,
non-humanoid characters.

## Licences

Z-Image Turbo and the Fun ControlNet Union 2.1 patch are tagged Apache 2.0 on their Hugging Face pages; the text
encoder `qwen_3_4b` and `ae` VAE are the ones the other Z-Image workflows already use.
