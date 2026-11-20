---
id: guide-youtube-upload
title: Package and upload to YouTube
roles: compliance_publisher, producer
tags: youtube upload publish private public schedule title description tags thumbnail packaging oauth kids rights
verified: 2026-11-20
calls: MCP panelflow_youtube_status; MCP panelflow_generate_youtube_packaging; MCP panelflow_youtube_upload_episode; MCP panelflow_upload_youtube
---
Decision: finished story episode -> `panelflow_youtube_upload_episode` (uses the active channel profile and the agent upload permission). Any other rendered video -> `panelflow_upload_youtube`. Packaging (title, description, tags, chapters, thumbnail prompt) first with `panelflow_generate_youtube_packaging`; connection first with `panelflow_youtube_status`. Always private; public or scheduled needs the owner.

- Tools: `panelflow_youtube_upload_episode` uploads a finished story episode with the active channel profile; `panelflow_upload_youtube` publishes a rendered video through the OAuth API with privacyStatus defaulting to private. [src: engine/mcp/tools/youtube_tools.py | Upload a finished story episode to YouTube using the active channel profile] [src: engine/mcp/tools/motion_render_tools.py | privacyStatus strictly defaults to 'private']
- Packaging: `panelflow_generate_youtube_packaging` writes title, description, SEO tags, timestamped chapters and a thumbnail prompt. [src: engine/mcp/tools/motion_render_tools.py | Generate high-CTR YouTube title, description, SEO tags]
- Everything uploads PRIVATE by default. A public upload or a scheduled release is refused unless `confirm_public` is sent, and a second upload of the same episode needs `force`. [src: docs/ORIGINAL_STORY_STUDIO.md | Everything uploads PRIVATE by default] [src: docs/ORIGINAL_STORY_STUDIO.md | `confirm_public` is sent]
- Public or scheduled releases need the owner's explicit confirmation; "made for kids" is the owner's declaration and has no default. [src: AGENTS.md | public or scheduled releases need explicit confirmation] [src: AGENTS.md | "made for kids" is the owner's declaration and has no default]
- Metadata is checked: title up to 100, description up to 5000 bytes, tags fitted into 500 characters; a custom thumbnail up to 2 MB (failing to set it does not undo the upload). [src: docs/ORIGINAL_STORY_STUDIO.md | title <= 100, description <= 5000 bytes, tags fitted into 500 characters]
- Upload is resumable in 8 MiB chunks; OAuth uses a loopback redirect with PKCE and the scope `youtube.upload`. [src: docs/ORIGINAL_STORY_STUDIO.md | Scope requested: `youtube.upload`]
- The OAuth client secret and tokens live in the app-data config and are never committed. [src: AGENTS.md | OAuth client secret and tokens live in the app-data config]
- Licence: before publishing, the rights gate and the licence status of every model, music and asset used must be clean: HiDream's text encoders and Z-Image are NOT checked for monetised use. [src: AGENTS.md | The rights gate must stay (UNKNOWN is refused)] [src: AGENTS.md | Licences of HiDream's text encoders and of Z-Image were not checked: check before monetising]
- Not measured: Atlas v1 ran no upload; the engine's upload routes are in `engine/api/routers/youtube.py` and `POST /api/original/series/{id}/episodes/{n}/upload`.
