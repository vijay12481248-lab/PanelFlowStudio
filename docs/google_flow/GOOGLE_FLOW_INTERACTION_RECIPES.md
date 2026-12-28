# Google Flow Interaction Recipes (Versioned)

> Canonical runtime versions live in `%LOCALAPPDATA%\PanelFlow Studio\flow_knowledge_base.json` (`recipes` map).

## Recipe `flow_create_short_t2v` (v1 — `documented`)
- **Preconditions:** `authenticated`, `flow_collection_open` (or project dashboard)
- **Steps:**
  1. Call `INSPECT_PAGE_STATE` → verify `authState != unauthenticated`, `captchaDetected == false`, `rateLimitDetected == false`.
  2. Navigate into `/project/{id}/collection/{id}` (reuse existing collection before creating new).
  3. Select `Text to Video` pill strictly inside composer container.
  4. Select `9:16` portrait pill strictly inside composer container.
  5. Verify selected model & credit budget (`Veo 3.1 Lite` 10 cr flat or `Omni Flash 1.2` 360p draft).
  6. Populate composer textbox with structured 9:16 prompt.
  7. Click Generate/Submit button inside composer container only.
  8. Monitor progress indicator; hard-stop immediately on rate limit/quota banner.
  9. Verify new `<video>` element count increased → fetch/import MP4 → run QA inspection.
- **Postconditions:** `new_video_candidate_present`, `mp4_saved_to_disk`.
- **Fallback:** On selector failure, re-run `INSPECT_PAGE_STATE`, locate control by `role`/`aria-label`/text, update recipe via `POST /api/browser-bridge/knowledge/recipes` (preserves v1 history).

## Recipe `youtube_upload_verified_channel` (v1 — `verified_live` in unit tests)
- **Preconditions:** Approved MP4 on disk, `made_for_kids` explicitly set, `visibility="private"` (unless `confirm_public=true`).
- **Steps:**
  1. Resolve `channel_key` → `{profile_id, channel_id, channel_handle, defaults}` from `data/youtube_channels.json` (or auto-route via `channel_to_profile`).
  2. Open `studio.youtube.com/channel/<channelId>`.
  3. Verify active `UC...` channel; if mismatched on same login, fall back to **Avatar → Switch account**.
  4. Abort with `CHANNEL_MISMATCH` if still wrong.
  5. Upload MP4 via debugger file input, set title/description/tags/COPPA/altered_content/visibility.
  6. Stop on private draft / verify video URL returned.
