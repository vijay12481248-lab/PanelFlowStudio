# PanelFlow Studio - context for coding agents

Local-first desktop app (Tauri + React in `apps/desktop`, Python FastAPI engine in `engine/`) that turns manga/comics, anime
episodes and original stories into narrated YouTube videos. Everything runs on the owner's Windows PC (RTX 5060 Ti 16 GB, 32 GB RAM).

## Run and test
- Python: `.venv\Scripts\python.exe` (Python 3.14). Tests: `.venv\Scripts\python.exe -m pytest tests/unit -p no:cacheprovider`
  (some old suites under `tests/integration` fail to collect for unrelated reasons).
- Desktop type check: `cd apps/desktop && npx tsc --noEmit -p .`
- Engine API on `127.0.0.1:8765`. Tests isolate state through `tests/conftest.py` (temp app-data dir and database).
- Local LLM: Ollama `qwen3.5:9b` (text + vision) on `:11434`. Local-first: never fall back silently to cloud or mock.
- Images: ComfyUI in `E:\VIJAY SEKAR\ComfyUI` (own venv), start with `venv\Scripts\python.exe main.py --listen 127.0.0.1 --port 8188`;
  set `PANELFLOW_COMFYUI_WORKFLOW_DIR=E:\VIJAY SEKAR\ComfyUI\workflow` so PanelFlow finds the models.
- **Art workflow (owner's choice): `zimage_turbo` (Z-Image Turbo) is the only text-to-image model.** It runs only through
  `engine/comfyui/art.py` (`ArtEngine`) and is text to image only (no reference pictures, so no Character Lock until a reference-capable
  model is added). **HiDream-I1 Fast was removed on 2026-12-04 at the owner's request** (weights deleted, registry entry and
  `hidream_i1_fast.api.json` gone, art-engine special cases removed; licence unresolved). FLUX.2 klein was removed from disk and
  retired on 2026-11-16 at the owner's request (`flux2_klein_4b*` stay in the registry as `retired_*`); Qwen Image 2.1 was retired
  earlier (non-commercial licence). Do not add a private submit/poll loop - extend `ArtEngine`. The registry keeps exactly one
  `text_to_image` entry (Z-Image, `tests/unit/test_art_engine.py`). An image job may name `minimax_h3_image_edit` as its
  `workflow_id` (same registered H3-Image graph, no picture bound = text to image; licence excludes the US, EU, UK and South Korea).
  Measured (768x1344, RTX 5060 Ti): Z-Image 9-14 s on 2026-12-04 (the 2026-11-16 figure of 88-90 s was a cold-model run); Z-Image
  keeps the stickman style and draws no stray lettering. Reels draw ALL pictures with Z-Image (`REEL_IMG_WORKFLOW`, owner 2026-11-17:
  one look, no stray text). Licence of Z-Image was not checked: check before monetising. `ae.safetensors` is its VAE. The SDXL entries
  (`purpose: sdxl_conditioning`, `inpaint`, `matting`) are the legacy substrate of the ControlNet / IP-Adapter / inpaint / matting
  tools, not art workflows. `PANELFLOW_IMAGE_ENGINE` is `qwen` (default) or `sdxl` (for those tools' tests).
- ComfyUI and Ollama together use ~13 GB of VRAM; the job manager holds GPU jobs back when memory is not free (by design).

## What exists (read these docs first)
- `docs/ANIME_REVIEW.md` - anime episode review videos (ingest, rights gate, analysis, script, voice, sync, render, packaging, queue).
- `docs/H3_LONG_VIDEO.md` - videos longer than one H3 clip: `engine/original/chain.py` chains clips between storyboard pictures (measured results and limits).
- `docs/ORIGINAL_STORY_STUDIO.md` - original stories: story engine, shot director, prompt composer, ComfyUI art, image reviewer,
  voiced video, comic pages, series + daily queue, YouTube upload, with the measured results and the known weaknesses of each step.
- `.claude/skills/shorts-reels-production/SKILL.md` - vertical Shorts/Reels (20-32 s, 9:16): concept formula, `tools/reels/` pipeline (Qwen3-TTS, ACE-Step,
  MiniMax-H3-Image, FastH3, ffmpeg), thumbnails, upload copy, gotchas. Any agent making short-form content reads it first (the file is plain Markdown);
  H3 clip prompting lives in `.claude/skills/minimax-h3-video-production/`.
- `docs/SCENE_DIRECTOR.md` - brief -> scene plan (who stands where, what each body does, camera, light, depth) -> Qwen -> check against the plan -> correct; `engine/original/scene_*.py`, MCP `panelflow_scene_*`. Measured there: the Qwen workflow ignores negative prompts (state everything positively), the 9B vision model's yes/no check is too agreeable (use a blind classification read), and pictures must not be shrunk before the check. Pictures are then judged by two vision models that cross-check each other (`engine/original/judges.py`, `crosscheck.py`; Qwen3-VL 8B runs through ComfyUI `TextGenerate`, which needs ComfyUI started with `--disable-dynamic-vram`), saved in the app database with the owner's feedback from the Scene page (`scene_store.py`, desktop `features/scene/`), and queryable through `/api/original/scene/knowledge/*` and the `panelflow_scene_knowledge_*` MCP tools.
- `docs/ANATOMY_REVIEW.md` - checks a picture for extra hands, doubled objects, stray text and missing poses with zoomed tiles and the two judges, redraws on confirmed defects and learns prompt rules (`engine/original/anatomy/`, `tools/anatomy/`, `REEL_ANATOMY_CHECK=1`, MCP `panelflow_anatomy_*`). Measured there: asking a judge for a NUMBER of arms is wrong (it said 2 for four); make it LIST each hand and count the lines; never judge anatomy from thumbnails.
- `docs/ONE_SERVER.md` - one engine (port 8765) serves PanelFlow and ChronoFlow (API + studio UI), and one MCP server (`scripts/run_mcp_server.py`, profiles `all`
  / `creative` / `chronoflow`) drives both. The old standalone ChronoFlow server (7860) and its two extra MCP servers are gone; do not bring them back.
- `docs/superpowers/specs/2026-11-15-video-start-modes-design.md` - ChronoFlow "New Video": wizard (text / first / first+last / last / reference / from a video) -> storyboard of N cards -> each card renders in its own mode, approve or redo before the next continues from its tail frame (`engine/chronoflow/start_modes.py`, `scene_render.py`, `static/nle/newvideo.js`). Real clips per mode were NOT yet rendered (page-file limit); see its Measured section.
- `docs/COMIC_INTELLIGENCE.md` - Comic Intelligence Engine (manhwa/webtoon panels): repo audit and root causes, model/licence
  comparison, hybrid detector+geometry architecture, QA states, dual rect/polygon extraction with pixel proof, editor/API/training
  integration, and the measured chapter-928 and synthetic results (`tools/cie_benchmark.py`, `tools/cie_synthetic_benchmark.py`).
- `docs/STUDIO_TEAM.md` - Studio Team brain layer (`engine/studio_team/`, `/api/team/*`): nine role brains, providers + write-only keys, cloud gate, fallback/escalation, token ledger, `tools/studio_team/brain_smoke.py` real-Ollama check. Spec: `docs/superpowers/specs/2026-11-20-studio-team-agents-design.md`.
- `docs/UNIVERSAL_WEB_AI_BRIDGE.md` - Universal Web AI Frontier Bridge (`engine/browser_bridge/`, `engine/api/routers/browser_bridge.py`, `apps/browser-extension/`): zero-cost, zero-VRAM multi-modal pipeline connecting consumer browser tabs (ChatGPT, Google Gemini, Meta AI, Google Flow / VideoFX) for art, video, screenplays, and multimodal vision checks directly into Script Director, ChronoFlow NLE, Studio Team brains (`Backend.WEB_BRIDGE`), and `tools/reels/frontier_reel.py`.
- Code map: `engine/anime/review/` (anime), `engine/original/` (stories), `engine/youtube/` (OAuth + upload), `engine/comfyui/`
  (approved workflows, bundled in `engine/comfyui/workflows/`), `engine/api/routers/{anime_review,original,youtube}.py`,
  desktop screens `AnimeReviewScreen.tsx` and `OriginalStoriesScreen.tsx`. Long jobs run through the durable `JobManager`
  (`engine/jobs`), registered in `engine/jobs/workflow.py`.

## Owner's rules (follow them)
- **Verify on real data.** Diagnose with real output (run it, look at the images/video/audio) before claiming something works or is fixed;
  say plainly what was not verified. Do not grade your own work from tests alone.
- **Generic solutions only.** Fixes must work for any future story/genre/series, never be tuned to one chapter. The system writes the
  prompts (shot director -> prompt composer); do not hand-write prompts per story. The agent guides and corrects the tool.
- **Rights.** Never download or scrape from piracy sites. The rights gate must stay (UNKNOWN is refused); no Content-ID evasion.
  Anime reviews keep clips short and capped, narration is the main content.
- **Picture models.** Stills are drawn with Z-Image Turbo (`zimage_turbo`) only (HiDream-I1 Fast was removed on 2026-12-04).
  MiniMax-H3-Image (`minimax_h3_image_edit`) and Qwen Image 2.1 must not be used to draw stills at all
  (licence; owner, 2026-12-04).
- **Publishing.** YouTube uploads are PRIVATE by default; public or scheduled releases need explicit confirmation; "made for kids" is
  the owner's declaration and has no default. Never commit secrets (OAuth client secret and tokens live in the app-data config).
- Downloads of models/files need the owner's approval with the exact file, size and source first.
- Commit per milestone with tests; do not commit unrelated files other work has left in the tree (`git status` shows several).

## Pitfalls
- Shell heredocs can mangle backslashes and `'''`: write non-trivial files with an editor tool, spell regexes as raw strings.
- Windows refuses to replace a file another process holds open: series/episode JSON is written under a lock with retries.
- The 9B local model is a noisy judge: use agreement between independent witnesses (see `engine/original/review.py`), deterministic rules for
  hard requirements, and surface low confidence instead of hiding it.
- Not done yet: Shorts (vertical cut), channel watermark on original-story videos, FLUX face-pinning, real-anime and Japanese-audio runs,
  a listening test of the voices, opening the desktop UI in a real window.


## Game Music Default — ACE-Step 1.5 (`acestep-v15-sft`)

- **Default Music Generator**: All game BGM generation (`generate_game_music`, `ACEStepProvider`, `/api/game-assets/generate-music`, MCP `panelflow_generate_game_music`, and `studio_audio`) defaults to **ACE-Step 1.5 SFT** (`model="acestep-v15-sft"`, `inference_steps=50`, `use_adg=True`, `guidance_scale=7.5`, `thinking=True` with `acestep-5Hz-lm-1.7B` CoT planning + `lyrics` structure support) installed at `D:\Tools\ACE-Step-1.5\checkpoints\`.
- **Fast Draft Override**: `acestep-v15-turbo` (`inference_steps=8`) is optional only for rapid scratch previews (`ACESTEP_ON_DEMAND_MODEL_LOAD=true` is enabled when `ACEStepProvider` starts the daemon). Do not make `acestep-v15-turbo` the default.
- **Prompt Hygiene for Game Loops**: Prefer warm, cohesive, loop-friendly prompts (`warm cello, soft cathedral choir hum, gentle frame drum, smooth analog synth pad`). Avoid descriptors such as `harsh`, `screech`, `dissonant`, `aggressive`, or `steam hiss`, which push high-frequency energy above 2–3 kHz.
- **Mastering & QA**: Always master BGM/ambience `.ogg` loops with `master_game_audio` (`-14.0 LUFS`, `true_peak_db <= -1.0 dBTP`, `loop_delta <= 0.05`, `44100 Hz`) and validate via `panelflow_game_audio_qa`.
