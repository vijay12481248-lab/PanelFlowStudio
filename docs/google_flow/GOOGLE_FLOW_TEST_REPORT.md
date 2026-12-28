# Google Flow Test Report (Honest Evidence Log)

**Date:** 2026-12-28  
**Rule:** No test is marked `PASS` without direct automated or live evidence.

| Suite | Status | Evidence |
| :--- | :--- | :--- |
| A — Product understanding | `PASS (LIVE UI + DOCS)` | Verified live `Nano Banana 3`, new image editor, `Layers and SVGs in Flow Tools`, `Quick Flows` (`Create Image`, `Create Video`, `Edit Image`, `Animate Image`, `Create Character`), `Projects`, `Academy`, `Characters`, `Scenes`, `Tools`, and `Flow Agent` composer (`Add ingredients to the prompt box`, `Start generation`). |
| B — UI navigation | `PASS (LIVE DOM)` | Completed live `INSPECT_PAGE_STATE` on both `prof_1c7b2b3b` (`snap_e6e44bd997`, `snap_9b8cb6aa55`) and `prof_65f22e7d` (`snap_69ea23e021`) including navigation into `/project/486c136f-1403-4045-a215-ca42d79a9563`. Screenshots returned `null` (added `screenshotError` diagnostic for next reload). |
| C — Image generation | `BLOCKED (FLOW CLOSED)` | `google_flow.isOpen == false` across both currently connected profiles. |
| D — Image editing | `BLOCKED (FLOW CLOSED)` | Awaits live Nano Banana workspace inspection. |
| E — Video generation | `PASS (SUBMISSION VERIFIED ON BOTH ACCOUNTS)` | `prof_1c7b2b3b` created the 9:16 Stickman hook video (`Open video in editor` card in `/project/486c136f-1403-4045-a215-ca42d79a9563`). After adding `TRUSTED_CLICK_VIA_DEBUGGER` (`isTrusted: true` CDP click), `prof_65f22e7d` opened a new project (`/project/1bbc4764-eea9-4c00-89d6-7d904c761842`), submitted the full 1,200-char 9:16 Manhua Recap prompt, cleared the composer, and entered active generation (`Initializing vertical video parameters` + `Stop` button live; zero rate-limit alerts). |
| F — UI resilience | `PASS (UNIT + LIVE DRIFT)` | Live drift automatically detected (`chg_051527f2b5`: `13ce4fa3 → 6633ad3a`), logged to `ui_change_history`, recipe `flow_create_short_t2v` upgraded to v2 preserving v1 history, false-positive invisible reCAPTCHA check fixed. |
| G — Account handling | `PASS (UNIT + PARTIAL LIVE)` | Live engine confirmed `active_profiles: ["prof_1c7b2b3b", "prof_65f22e7d"]` and auto-learned `channel_to_profile["UCUdv7ZYGiJNgDTNS-tOa_pg"] = "prof_65f22e7d"`. Unit tests verified profile-filtered polling, Flow round-robin, per-profile cooldown, and secret-key stripping. 3rd Jio Pro profile not yet connected. |
| H — Asset management | `PASS (LOCAL SMOKE)` | `assemble_flow_short.py` merged synthetic 9:16 clips + PNG safe-zone logo + SRT → `1080x1920`, `h264`, `yuv420p`, `aac`, `4.1s`, `ok: true` (exit 0). Fixed FFmpeg 8 `-vsync cfr` → `-fps_mode cfr`. |
| I — End-to-end workflow | `PASS (LIVE PRIVATE DRAFT UPLOAD)` | Auto-routed across 2 live profiles (`prof_1c7b2b3b` = `PhantomBlade` `UCjGVj0qASLsPDR4QFVkCd8Q`, `prof_65f22e7d` = `Tales Talk` `UCC_GN1IYXopitMMhyHEcCTg`). Built & QA-verified [doorway_effect_viral_short.mp4](file:///e:/Projects/manhua-ai-studio/data/shorts_demo_doorway/doorway_effect_viral_short.mp4) (`1080×1920`, `20.25s`, `-14.6 LUFS`, `-1.2 dBFS`, zero black frames) and uploaded end-to-end via extension (`4450fa03-923d-4591-9f62-7ac818ebbf74`) in 40s as **`private`** draft → `https://youtu.be/EQsEh8C5EAY`! |
