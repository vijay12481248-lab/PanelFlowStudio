# Google Flow Video Production Workflows (Daily 3 Shorts)

## Pre-Production (Mandatory Enjoyment Checklist)
Before spending Flow credits on any Short:
1. Audience + topic + single curiosity-gap premise.
2. **0–2 s Hook** (mid-action visual + punchy first sentence + text beat).
3. **3-shot storyboard:** Hook (0–7s) → Escalation/Twist (7–14s) → Payoff/Seamless Loop (14–21s).
4. Style lock + reference images (`Ingredients` or `Frames`) prepared for recurring characters.
5. Check credit budget: target **≤30 credits per Short** on Pro (3 × Veo 3.1 Lite 8s = 30 cr, or 3 × Omni Flash 360p 7s = 21 cr + free 1080p upscale!).

## Production (Per Shot)
1. Run `INSPECT_PAGE_STATE` on the chosen healthy profile.
2. Select mode (`text_to_video`, `frames_to_video`, or `ingredients_to_video`) + `9:16`.
3. Submit prompt, monitor progress (never duplicate a timed-out job without checking history first).
4. Inspect clip for: motion smoothness, character continuity, artifacts, framing inside Shorts safe zones.
5. Accept or regenerate **at most once** if defective. Stop immediately on any rate-limit banner.

## Post-Production (Use Existing Studio Tools)
Assemble clips with `e:\Projects\manhua-ai-studio\scripts\assemble_flow_short.py`:
- Normalizes to `1080×1920`, `30 fps` CFR (`-fps_mode cfr`), `h264`, `yuv420p`, `+faststart`, `aac` 48 kHz stereo
- Masters audio to `-14.0 LUFS`, `-1.5 dBTP` (optional voiceover with -16 dB clip ducking)
- Optional safe-zone channel logo overlay (never strips SynthID)
- Optional soft `.srt` captions (`mov_text`)
- Automatic `ffprobe` QA gate before exit 0

*(Note: Extended clips in Flow cannot simultaneously use standard local insert/remove/camera edits — finish structural edits before using `Omni Extend`.)*
