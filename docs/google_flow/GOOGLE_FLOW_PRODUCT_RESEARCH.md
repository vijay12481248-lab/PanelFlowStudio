# Google Flow Product Research

**Discovery Date:** 2026-12-28  
**Verification Note:** Facts below are labeled `documented` (from Google Help Center / Google Blog / public pricing & docs) vs `verified_live` (verified directly in PanelFlow code or connected browser sessions). Live UI confirmation on all 3 user accounts requires reloading the updated extension with `INSPECT_PAGE_STATE`.

## 1. What Google Flow Is
Google Flow (`https://flow.google.com/`, formerly `https://labs.google/fx/tools/video-fx`) is Google's integrated AI filmmaking and creative studio combining:
- **Video models:** Gemini Omni Flash 1.2 & Veo 3.1 / Veo 3.1 Lite
- **Image & editing models:** Nano Banana family & Imagen
- **Orchestration:** Flow Agent (scene/prompt assistant) & Flow Tools (reusable/custom workflows)
- **Timeline/Continuity:** Scenebuilder, Ingredients to Video, Frames to Video, Omni Extend, Jump To

## 2. Subscription Tiers & Credit Matrix (`documented`)
| Tier | Daily Free Credits | Monthly Bonus | Video Cap | Upscaling | Peak-Hour Throttling |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Free | 50/day (no rollover) | 0 | ≤10s (360p/720p) | None | Possible (~14:00–17:00 UTC) |
| Google AI Plus | 50/day | +200/mo | ≤15s + Extend | 720p/1080p | Reduced |
| Google AI Pro (incl. eligible Jio 5G promo) | 50/day | +1,000/mo | ≤15s + Extend | 720p/1080p | Reduced |
| Google AI Ultra | 50/day | +10,000 to +25,000/mo | ≤15s + Extend | 720p/1080p/4K | Priority |

## 3. Credit Cost Per Generation (`documented`)
- **Gemini Omni Flash 1.2:** 360p = 1 cr/s (11–15s = 2 cr/extra s); 720p = 3 cr/s (11–15s = 6 cr/extra s).
- **Veo 3.1 Lite:** 720p (4s, 6s, or 8s) = flat **10 cr/clip** (5 cr on Ultra).
- **Omni Extend (3–10s, Plus/Pro/Ultra):** 360p = 1 cr/s; 720p = 3 cr/s.
- **Upscaling (Plus/Pro/Ultra):** 720p/1080p = **0 credits** for 1–10s (+1 cr/extra s for 11–15s). 4K = Ultra only (50 cr ≤10s, +5 cr/extra s).

**Cost-efficiency insight for Shorts:** Draft clips at 360p (1 cr/s) or Veo 3.1 Lite 8s (10 cr flat), then upscale winning clips to 1080p for **0 credits**.

## 4. Watermarking & Commercial Terms (`documented`)
- **Ownership:** Under paid Google AI Pro terms, Google does not claim ownership over original outputs and permits commercial use (user remains responsible for prompt IP, likenesses, and third-party rights).
- **SynthID & C2PA:** All Flow outputs embed invisible SynthID provenance markers. Do **not** attempt to remove or evade SynthID.
- **Visible badges:** Use official plan/region export settings where provided; apply separate channel branding logos in Shorts safe zones.
- **Sources:** `https://labs.google/fx/tools/flow`, `https://support.google.com/labs/`, `https://blog.google/technology/google-labs/`.
