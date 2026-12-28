# Google Flow Feature Registry

| Feature | Purpose | UI Area | Access | Inputs | Config | Output | Limitations | Tier | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Text-to-Video | Generate clip from text | Composer | Mode pill | Prompt | Model, AR (`9:16`/`16:9`/`1:1`), duration | MP4 clip | Peak-hour throttle on Free | All | `documented` |
| Ingredients to Video | Consistent characters/props/style | Composer | Upload/Attach slot | Up to 3 reference images + prompt | Model, AR, audio | MP4 clip | Verify live slot labels | All (check live) | `documented` |
| Frames to Video | Explicit start/end frame transitions | Composer | Frame slots | Start image and/or end image + prompt | Model, AR | MP4 clip | Web-optimized | All (check live) | `documented` |
| Omni Extend | Extend clip length by 3–10s | Clip toolbar / Scenebuilder | Extend button | Existing clip + continuation prompt | 360p/720p, seconds | Extended MP4 | Blocks simultaneous insert/remove/camera edits | Plus/Pro/Ultra | `documented` |
| Video-to-Video Edit | Conversational edit / restyle clip | Clip editor | Edit prompt | Source clip + edit prompt | Omni Flash | Edited MP4 | Model-restricted & credit-heavy | Check live | `documented` |
| Nano Banana Image Gen | Generate concept/keyframe stills | Image tab | Image mode | Prompt | AR, variations | PNG/JPG | Separate daily cap on Free | All | `documented` |
| Nano Banana Image Edit | Natural-language/mask/doodle editing | Image editor | Edit/Brush/Lasso | Base image + prompt/mask | Reference edits | Edited image | Temporal flicker if applied per frame | Check live | `documented` |
| Scenebuilder + Jump To | Sequence clips & move character to new scene | Timeline / Project | Project toolbar | Clips / frames | Order, transitions | Sequence | Export limits vary | All (check live) | `documented` |
| 1080p Upscaling | Sharpen winning clips | Clip actions | Upscale menu | 1–15s clip | 720p/1080p | 1080p MP4 | Not on Free tier | Plus/Pro/Ultra | `documented` |
| 4K Upscaling | Ultra-high-res export | Clip actions | Upscale menu | 1–15s clip | 4K | 4K MP4 | 50 cr ≤10s | Ultra only | `documented` |
| Flow Agent | Multi-shot scripting & prompt helper | Sidebar | Agent panel | Natural language | Project context | Plans/prompts | Verify live UI availability | All | `documented` |
| Flow Tools | Custom reusable generation tools | Tools gallery | Tools tab | Prompt/remix | Parameters | Saved tool | Custom creation requires subscription | Sub for create | `documented` |
| SynthID Provenance | Invisible AI watermark | Automatic | Built-in | Any generation | None | Embedded | Cannot/must not be stripped | All | `documented` |
