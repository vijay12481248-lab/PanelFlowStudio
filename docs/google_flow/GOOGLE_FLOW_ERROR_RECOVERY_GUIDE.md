# Google Flow Error Recovery Guide

| Failure Pattern | Detection Signal | Required Action | Never Do |
| :--- | :--- | :--- | :--- |
| Rate limit / Out of credits | HTTP `429`, `rateLimitDetected: true`, alert text (`quota`, `limit reached`, `out of credits`) | Set per-profile `google_flow_cooldown_until`, **hard stop** that profile, log observation | Retry-loop or spam Generate |
| CAPTCHA / Anti-bot challenge | `captchaDetected: true` (reCAPTCHA / hCaptcha / Turnstile iframe) | **STOP immediately**, notify user for manual completion | Solve, wait out, or bypass |
| Signed-out / Session expired | `authState: "unauthenticated"` or URL contains `accounts.google.com` | **STOP**, ask user to sign in inside that Chrome profile | Store or inject credentials |
| UI layout drift / Renamed button | `drift_detected: true` or selector miss | Re-run `INSPECT_PAGE_STATE`, rediscover semantic control (`role`/`aria-label`/text), update recipe version | Repeatedly click stale selector or hardcoded coordinates |
| Generation timeout | Elapsed > timeout without new `<video>`/`<img>` | Inspect collection grid/history **before** re-submitting | Blindly duplicate job (wastes credits) |
| Wrong YouTube Brand Channel | `channelMatches()` fails after URL nav + Switch Account menu | Abort with `CHANNEL_MISMATCH` | Upload to unverified channel |
| Browser disconnect / Engine restart | `extension_active: false` or command stuck `DISPATCHED` | Keep `command_id` history, wait for reconnect, inspect tab state before resuming | Lose task state or double-enqueue |
| Extension not yet reloaded | `INSPECT_PAGE_STATE` returns unknown message or no response | Ask user to click Reload in `chrome://extensions` | Fake a screenshot/pass result |
