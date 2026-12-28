# YouTube Production Workflow (Multi-Channel Daily Shorts)

## End-to-End Pipeline
1. **Commercial Content Planning:** Select topic with curiosity gap, emotional/humor payoff, and audience fit (`data/flow_shorts_plan.json`).
2. **Pre-Production:** Lock 3-shot 9:16 storyboard (Hook 0–7s → Escalation 7–14s → Payoff/Loop 14–21s) + safe-zone caption script + voiceover.
3. **Generation (Google Flow via Bridge):** Route shots across healthy authorized profiles (`prof_*`) using `POST /api/browser-bridge/execute-video` (draft at 360p or Veo 3.1 Lite 10 cr flat; stop immediately on rate limit).
4. **Quality Gate:** Inspect each clip for motion quality, continuity, artifacts, and safe-zone framing.
5. **Post-Production Assembly:** Run `e:\Projects\manhua-ai-studio\scripts\assemble_flow_short.py` (`1080×1920`, 30fps CFR, `-14.0 LUFS`, `-1.5 dBTP`, optional safe-zone logo overlay, soft `.srt`, `ffprobe` QA).
6. **Two-Level Upload Routing:** Call `youtube_upload_via_panelflow_extension` with `channel_key` (`stickman`, `manhua_recap`, `style_image_1`, etc.). Resolves `{profile_id, channel_id, channel_handle, defaults}` from `data/youtube_channels.json` or `channel_to_profile`.
7. **Compliance & Authorization Gate:**
   - Set `altered_content: true` for realistic AI media/voices.
   - Set `made_for_kids` explicitly.
   - **Always upload as `visibility: "private"` first for human review.** Publish publicly (`confirm_public: true`) only after explicit approval.
8. **Post-Publish Tracking:** Record final YouTube URL, retention (swipe rate / AVD), and lessons back into `flow_knowledge_base.json`.
