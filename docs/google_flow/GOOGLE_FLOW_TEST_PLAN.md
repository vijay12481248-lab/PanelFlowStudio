# Google Flow Test Plan (Suites A–I)

| Suite | Scope | Acceptance Criteria | Mode |
| :--- | :--- | :--- | :--- |
| A | Product understanding | Documented features checked against live UI inside each profile | Live |
| B | UI navigation | Dashboard → Project → Collection editor verified via `INSPECT_PAGE_STATE` + screenshot | Live |
| C | Image generation | Controlled Nano Banana/Imagen test image generated, imported, visually inspected | Live |
| D | Image editing | Single surgical edit verified against original image | Live |
| E | Video generation | Controlled 9:16 short clip generated, imported, playable, duration/AR verified | Live |
| F | UI resilience | Fingerprint drift triggers `ui_change_history` log & safe pause; modal/alert detection verified | Unit + Live |
| G | Account handling | Auto `profile_id` isolation, `channel_to_profile` learning, per-profile cooldown, secret stripping | Unit + Live |
| H | Asset management | `assemble_flow_short.py` normalizes/merges/brands/captions & passes `ffprobe` QA | Local + Live |
| I | End-to-end workflow | Flow generation → assembly/QA → `private` YouTube draft upload verified with URL | Live |
