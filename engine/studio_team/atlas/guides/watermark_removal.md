---
id: guide-watermark-removal
title: Remove a watermark from a video
roles: editor, compliance_publisher
tags: watermark logo remove removal video inpaint detect box rights lawful
verified: 2026-11-20
calls: API POST /api/video/watermark/upload; API POST /api/video/watermark/detect; API POST /api/video/watermark/preview; API POST /api/video/watermark/remove; API GET /api/video/watermark/models-status
---
Decision: use the watermark API (there is no MCP tool for it): detect the box, preview it, then enqueue `remove` as a background job. Only for footage the owner has the rights to use: the rights gate stays, and the Editor removes watermarks only where lawful.

- Endpoints under `/api/video/watermark`: `upload`, `stream`, `detect`, `preview`, `remove`, `models-status`, `save-as`, `open-folder`. [src: engine/api/routers/video_watermark.py | prefix="/api/video/watermark"]
- `remove` enqueues a durable, non-blur background job (poll the job); its request takes `video_path`, `box`, `mode` (default auto), `feather_px`, `context_margin_px`, `alpha_estimate`, `use_gpu`. [src: engine/api/routers/video_watermark.py | Enqueues a durable, non-blur video watermark removal background job] [src: engine/api/routers/video_watermark.py | context_margin_px: int = Field(32, ge=8, le=128)]
- Method: exact algebraic inverse-alpha recovery for semi-transparent watermarks, bidirectional DIS optical-flow propagation with Criminisi exemplar synthesis for opaque ones, scene-cut boundary enforcement, feathered compositing. [src: engine/video/watermark/pipeline.py | Exact algebraic inverse-alpha recovery for semi-transparent watermarks] [src: engine/video/watermark/pipeline.py | Bidirectional DIS optical flow propagation + zero-blur Criminisi exemplar synthesis for opaque watermarks]
- The audio track passes through losslessly and the output is encoded with NVENC when the GPU supports it, otherwise x264. [src: engine/video/watermark/pipeline.py | Lossless audio track passthrough and NVENC / x264 encoding]
- Rights: the Editor removes watermarks only where lawful; the rights gate stays (UNKNOWN is refused) and nothing is downloaded or scraped from piracy sites. [src: docs/superpowers/specs/2026-11-20-studio-team-agents-design.md | watermark removal where lawful] [src: AGENTS.md | The rights gate must stay (UNKNOWN is refused)]
- This is removal. Adding a channel watermark to original-story videos is not done yet. [src: AGENTS.md | channel watermark on original-story videos]
- Not measured: removal quality, speed or failure rate on any real video (the repo docs hold no result), and the licences of any model the optical-flow path loads (check `GET /api/video/watermark/models-status`).
