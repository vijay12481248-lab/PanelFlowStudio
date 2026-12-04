"""Unified Chrome Browser Bridge client (in-process inside :8765 OR HTTP proxy from CLI/workers)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import io
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Set, Tuple

import httpx

from engine.mcp.client_bridge import DEFAULT_ENGINE_URL, get_engine_token

log = logging.getLogger("panelflow.studio_team.viral.bridge_client")

_TEXT_PRIORITY = ("chatgpt", "gemini", "claude", "perplexity", "deepseek", "grok", "qwen")
_IMG_9_16_PRIORITY = ("gemini", "chatgpt", "qwen", "grok")
_IMG_16_9_PRIORITY = ("gemini", "chatgpt", "qwen", "grok")
_VISION_PRIORITY = ("gemini", "chatgpt", "claude", "perplexity", "grok", "qwen")
DEFAULT_IMAGE_PROVIDER = "gemini"
DEFAULT_VIDEO_PROVIDER = "google_flow"


def _headers() -> Dict[str, str]:
    h = {"Accept": "application/json", "Content-Type": "application/json"}
    tok = get_engine_token()
    if tok:
        h["X-PanelFlow-Token"] = tok
        h["X-PanelFlow-Control"] = "1"
    return h


def _in_process_active() -> bool:
    from engine.api.routers.browser_bridge import state_manager  # noqa: PLC0415

    return (time.time() - state_manager.extension_active_timestamp) < 20.0


def should_proxy_http() -> bool:
    """Use HTTP proxy to :8765 when running outside the live engine process (never during pytest)."""
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("PANELFLOW_DISABLE_BRIDGE_PROXY"):
        return False
    return not _in_process_active()


def get_bridge_status() -> Dict[str, Any]:
    """Return {extension_active, providers} from local state_manager or live :8765 engine."""
    from engine.api.routers.browser_bridge import state_manager  # noqa: PLC0415

    if _in_process_active() or not should_proxy_http():
        return {
            "extension_active": _in_process_active(),
            "providers": state_manager.providers,
            "proxied": False,
        }
    try:
        with httpx.Client(timeout=2.5) as client:
            r = client.get(f"{DEFAULT_ENGINE_URL.rstrip('/')}/api/browser-bridge/status", headers=_headers())
            if r.status_code == 200:
                data = r.json()
                return {
                    "extension_active": bool(data.get("extension_active")),
                    "providers": data.get("providers") or {},
                    "proxied": True,
                }
    except Exception:  # noqa: BLE001
        pass
    return {"extension_active": False, "providers": state_manager.providers, "proxied": False}


def pick_open_provider(modality: str, *, aspect_ratio: str = "9:16", status: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Pick the best open, non-cooldown portal for modality ('text'|'image'|'video'|'vision')."""
    st = status or get_bridge_status()
    providers = st.get("providers") or {}
    now = time.time()

    if modality == "text":
        order = _TEXT_PRIORITY
    elif modality == "image":
        order = _IMG_9_16_PRIORITY if aspect_ratio == "9:16" else _IMG_16_9_PRIORITY
    elif modality == "vision":
        order = _VISION_PRIORITY
    elif modality == "video":
        order = ("google_flow",)
    else:
        order = _TEXT_PRIORITY

    for pid in order:
        pdata = providers.get(pid)
        if not isinstance(pdata, dict) or not pdata.get("isOpen"):
            continue
        cd = pdata.get("cooldownUntil")
        if isinstance(cd, (int, float)) and cd > now:
            continue
        if pdata.get("authState") == "unauthenticated":
            continue
        caps = pdata.get("capabilities") or {}
        if modality == "image" and not caps.get("textToImage", True):
            continue
        if modality == "video" and not caps.get("videoGeneration", False):
            continue
        if modality == "vision" and not caps.get("multimodalVision", True):
            continue
        return pid
    return None


def _has_extractable_media(cmd: Dict[str, Any]) -> bool:
    if cmd.get("imported_assets") or cmd.get("imported_videos"):
        return True
    for group in (cmd.get("images") or [], cmd.get("videos") or []):
        for item in group:
            if isinstance(item, dict) and (item.get("dataBase64") or item.get("data_base64")):
                return True
    return False


async def _poll_http_command(
    cmd_id: str,
    timeout_s: float,
    *,
    wait_for_media: bool = False,
) -> Optional[Dict[str, Any]]:
    base = DEFAULT_ENGINE_URL.rstrip("/")
    deadline = time.monotonic() + max(1.0, float(timeout_s))
    media_grace_until: Optional[float] = None
    async with httpx.AsyncClient(timeout=10.0) as client:
        while time.monotonic() < deadline:
            r = await client.get(f"{base}/api/browser-bridge/command-status/{cmd_id}", headers=_headers())
            if r.status_code == 200:
                cmd = (r.json() or {}).get("command")
                if cmd and cmd.get("status") in ("FAILED", "CANCELLED"):
                    return cmd
                if cmd and cmd.get("status") == "COMPLETED":
                    has_media = _has_extractable_media(cmd)
                    steps_blob = " ".join(str(s) for s in (cmd.get("steps") or []))
                    zero_scraped = "Scraped 0 image" in steps_blob or "Scraped 0 video" in steps_blob
                    if not wait_for_media or has_media or zero_scraped:
                        return cmd
                    if media_grace_until is None:
                        media_grace_until = time.monotonic() + 12.0
                    elif time.monotonic() >= media_grace_until:
                        return cmd
            await asyncio.sleep(0.4)
        try:
            await client.post(f"{base}/api/browser-bridge/cancel-command/{cmd_id}", headers=_headers())
        except Exception:  # noqa: BLE001
            pass
    return None


_HTML_FRAGMENT_RE = re.compile(r"<(?:div|span|p|pre|code|message-content|code-block)\b", re.IGNORECASE)


def extract_clean_bridge_text(cmd: Dict[str, Any]) -> str:
    """Extract plain text from a Bridge command, avoiding raw DOM HTML (e.g., Gemini code-block HTML in markdown)."""
    payload = cmd.get("payload") if isinstance(cmd.get("payload"), dict) else {}
    candidates = [
        cmd.get("text"),
        cmd.get("markdown"),
        payload.get("raw_text"),
        payload.get("markdown"),
    ]
    cleaned: list[str] = [str(c).strip() for c in candidates if isinstance(c, str) and c.strip()]
    for c in cleaned:
        if not _HTML_FRAGMENT_RE.search(c):
            return c
    if cleaned:
        return html.unescape(re.sub(r"<[^>]+>", "", cleaned[0])).strip()
    return ""


async def execute_bridge_text(
    prompt: str,
    *,
    provider: str = "auto",
    system_persona: str = "screenwriter",
    project_id: str = "studio_team",
    timeout_s: float = 145.0,
    reset_session: bool = False,
) -> Dict[str, Any]:
    """Queue and await automated text generation via in-process bridge or :8765 HTTP proxy."""
    st = get_bridge_status()
    if provider == "auto":
        provider = pick_open_provider("text", status=st) or "auto"

    if st.get("proxied") and st.get("extension_active"):
        base = DEFAULT_ENGINE_URL.rstrip("/")
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(
                f"{base}/api/browser-bridge/execute-text",
                headers=_headers(),
                json={
                    "provider_id": provider,
                    "prompt": prompt,
                    "system_persona": system_persona,
                    "project_id": project_id,
                    "reset_session": reset_session,
                },
            )
            r.raise_for_status()
            cmd_id = (r.json() or {}).get("command_id")
        if not cmd_id:
            raise RuntimeError("failed to queue HTTP browser bridge text command")
        cmd = await _poll_http_command(cmd_id, timeout_s)
        if not cmd:
            raise TimeoutError(f"HTTP WebBridge timeout ({timeout_s:.1f}s)")
        return cmd

    from engine.api.routers.browser_bridge import (  # noqa: PLC0415
        ExecuteTextRequest,
        execute_automated_text_generation,
        state_manager,
    )

    ext_active = _in_process_active()
    wait_timeout = float(timeout_s) if ext_active else min(float(timeout_s), 4.0)
    res = execute_automated_text_generation(
        ExecuteTextRequest(
            provider_id=provider,
            prompt=prompt,
            system_persona=system_persona,
            project_id=project_id,
            reset_session=reset_session,
        )
    )
    cmd_id = res.get("command_id")
    if not cmd_id:
        raise RuntimeError("failed to queue browser bridge text command")
    cmd = await state_manager.wait_for_command(cmd_id, timeout_seconds=wait_timeout)
    if not cmd or cmd.get("status") not in ("COMPLETED", "FAILED", "CANCELLED"):
        state_manager.cancel_command(cmd_id)
        reason = "extension inactive" if not ext_active else f"timeout ({wait_timeout:.1f}s)"
        raise TimeoutError(f"WebBridge unavailable ({reason})")
    return cmd


async def execute_bridge_image(
    prompt: str,
    *,
    aspect_ratio: str = "9:16",
    style_preset: str = "manga_cinematic",
    provider: str = DEFAULT_IMAGE_PROVIDER,
    project_id: str = "studio_team_viral",
    timeout_s: float = 135.0,
    exclude_hashes: Optional[Set[str]] = None,
    allow_provider_fallback: bool = True,
    reset_session: bool = False,
) -> Optional[Tuple[bytes, str]]:
    """Generate an image via Chrome Browser Bridge (defaults to Meta AI; falls back to other open portals) and return (bytes, provider)."""
    st = get_bridge_status()
    if not st.get("extension_active"):
        return None
    req_prov = (provider or DEFAULT_IMAGE_PROVIDER).strip()
    if req_prov == "auto":
        chosen = pick_open_provider("image", aspect_ratio=aspect_ratio, status=st) or DEFAULT_IMAGE_PROVIDER
    else:
        chosen = req_prov

    candidate_providers: list[str] = [chosen]
    if allow_provider_fallback:
        priority = _IMG_9_16_PRIORITY if aspect_ratio == "9:16" else _IMG_16_9_PRIORITY
        providers_map = st.get("providers") or {}
        now = time.time()
        for pid in priority:
            if pid in candidate_providers:
                continue
            pdata = providers_map.get(pid)
            if not isinstance(pdata, dict) or not pdata.get("isOpen"):
                continue
            cd = pdata.get("cooldownUntil")
            if isinstance(cd, (int, float)) and cd > now:
                continue
            if pdata.get("authState") == "unauthenticated":
                continue
            if not (pdata.get("capabilities") or {}).get("textToImage", True):
                continue
            candidate_providers.append(pid)

    for prov in candidate_providers:
        pdata = (st.get("providers") or {}).get(prov) or {}
        cd = pdata.get("cooldownUntil")
        if (isinstance(cd, (int, float)) and cd > time.time()) or pdata.get("authState") == "unauthenticated":
            continue

        effective_prompt = prompt.strip()
        if prov == "meta_ai":
            low = effective_prompt.lower()
            if not low.startswith(("generate ", "create ", "draw ", "illustrate ", "/imagine")):
                orient = "vertical 9:16" if aspect_ratio == "9:16" else ("wide 16:9" if aspect_ratio == "16:9" else aspect_ratio)
                effective_prompt = f"Generate a {orient} illustration image: {effective_prompt}"
            if len(effective_prompt) > 950:
                effective_prompt = effective_prompt[:950].strip()
        elif prov in ("gemini", "chatgpt"):
            orient = "wide 16:9 cinematic frame" if aspect_ratio == "16:9" else ("vertical 9:16 illustration" if aspect_ratio == "9:16" else aspect_ratio)
            effective_prompt = f"Generate an image ({orient}): {effective_prompt}"

        max_attempts = 2 if prov == "meta_ai" else 1
        for attempt in range(max_attempts):
            attempt_prompt = effective_prompt
            if attempt == 1 and prov == "meta_ai":
                core = prompt.split("Scene:")[-1].strip() if "Scene:" in prompt else prompt.split(". ")[-1].strip()
                orient = "vertical 9:16" if aspect_ratio == "9:16" else ("wide 16:9" if aspect_ratio == "16:9" else aspect_ratio)
                attempt_prompt = f"Generate a {orient} atmospheric illustration scene: {core}"[:950].strip()
            if st.get("proxied"):
                base = DEFAULT_ENGINE_URL.rstrip("/")
                async with httpx.AsyncClient(timeout=20.0) as client:
                    r = await client.post(
                        f"{base}/api/browser-bridge/execute-automated",
                        headers=_headers(),
                        json={
                            "provider_id": prov,
                            "prompt": attempt_prompt,
                            "modality": "image",
                            "aspect_ratio": aspect_ratio,
                            "style_preset": style_preset,
                            "project_id": project_id,
                            "reset_session": reset_session,
                        },
                    )
                    r.raise_for_status()
                    cmd_id = (r.json() or {}).get("command_id")
                if not cmd_id:
                    continue
                cmd = await _poll_http_command(cmd_id, timeout_s, wait_for_media=True)
            else:
                from engine.api.routers.browser_bridge import (  # noqa: PLC0415
                    ExecuteAutomatedRequest,
                    execute_automated_browser_generation,
                    state_manager,
                )

                res = execute_automated_browser_generation(
                    ExecuteAutomatedRequest(
                        provider_id=prov,
                        prompt=attempt_prompt,
                        modality="image",
                        aspect_ratio=aspect_ratio,
                        style_preset=style_preset,
                        project_id=project_id,
                        reset_session=reset_session,
                    )
                )
                cmd_id = res.get("command_id")
                if not cmd_id:
                    continue
                cmd = await state_manager.wait_for_command(cmd_id, timeout_seconds=timeout_s)
                if not cmd or cmd.get("status") not in ("COMPLETED", "FAILED", "CANCELLED"):
                    state_manager.cancel_command(cmd_id)
                    continue
                if cmd.get("status") == "COMPLETED" and not _has_extractable_media(cmd):
                    grace_end = time.monotonic() + 12.0
                    while time.monotonic() < grace_end:
                        cur = state_manager.command_history.get(cmd_id) or cmd
                        steps_blob = " ".join(str(s) for s in (cur.get("steps") or []))
                        if _has_extractable_media(cur) or "Scraped 0 image" in steps_blob:
                            cmd = cur
                            break
                        await asyncio.sleep(0.25)

            if cmd and cmd.get("status") == "COMPLETED":
                img_bytes = await _extract_image_bytes(
                    cmd,
                    proxied=bool(st.get("proxied")),
                    exclude_hashes=exclude_hashes,
                    aspect_ratio=aspect_ratio,
                )
                if img_bytes:
                    return img_bytes, f"web_bridge:{prov}"
            if attempt + 1 < max_attempts:
                await asyncio.sleep(3.0)
    return None


def _image_matches_aspect(raw: bytes, aspect_ratio: str) -> bool:
    """Reject tiny web-search square icons/logos (e.g. 720x720) when an explicit widescreen/vertical frame was requested."""
    if not aspect_ratio or aspect_ratio == "1:1":
        return True
    try:
        from PIL import Image  # noqa: PLC0415

        with Image.open(io.BytesIO(raw)) as im:
            w, h = im.size
        if w < 512 or h < 512:
            return False
        if aspect_ratio == "16:9":
            return w >= h * 1.15
        if aspect_ratio == "9:16":
            return h >= w * 1.15
    except Exception:  # noqa: BLE001
        return True
    return True


async def _extract_image_bytes(
    cmd: Dict[str, Any],
    *,
    proxied: bool,
    exclude_hashes: Optional[Set[str]] = None,
    aspect_ratio: str = "",
) -> Optional[bytes]:
    candidates: list[bytes] = []

    for item in cmd.get("imgs_override") or cmd.get("images") or []:
        if isinstance(item, dict):
            b64 = item.get("dataBase64") or item.get("data_base64")
            if b64:
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                try:
                    candidates.append(base64.b64decode(b64))
                except Exception:  # noqa: BLE001
                    pass

    from engine.chronoflow.pipeline import STUDIO_OUTPUT_DIR  # noqa: PLC0415

    for item in cmd.get("imported_assets") or []:
        if not isinstance(item, dict):
            continue
        fname = item.get("filename")
        if fname:
            candidate = STUDIO_OUTPUT_DIR / fname
            if candidate.is_file():
                candidates.append(candidate.read_bytes())
                continue
        asset_id = item.get("asset_id")
        if asset_id and proxied:
            base = DEFAULT_ENGINE_URL.rstrip("/")
            async with httpx.AsyncClient(timeout=15.0) as client:
                r = await client.get(f"{base}/api/browser-bridge/assets/{asset_id}/file", headers=_headers())
                if r.status_code == 200 and r.content:
                    candidates.append(r.content)

    seen_set = exclude_hashes or set()
    # Prefer the newest non-duplicate image matching the requested aspect ratio; fall back to any non-duplicate only if needed
    for raw in reversed(candidates):
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen_set:
            continue
        if _image_matches_aspect(raw, aspect_ratio):
            return raw

    for raw in reversed(candidates):
        digest = hashlib.sha256(raw).hexdigest()
        if digest not in seen_set and (not aspect_ratio or aspect_ratio == "1:1"):
            return raw

    if not seen_set and not aspect_ratio and candidates:
        return candidates[0]
    return None


async def execute_bridge_video(
    prompt: str,
    *,
    first_frame_bytes: bytes,
    aspect_ratio: str = "9:16",
    provider: str = DEFAULT_VIDEO_PROVIDER,
    project_id: str = "studio_team_viral",
    timeout_s: float = 120.0,
) -> Optional[Tuple[bytes, str]]:
    """Generate a video clip via Google Flow VideoFX (default; auto-launches tab if needed); return (mp4_bytes, provider) or None."""
    st = get_bridge_status()
    if not st.get("extension_active"):
        return None
    chosen = (provider or DEFAULT_VIDEO_PROVIDER).strip()
    if chosen == "auto":
        chosen = DEFAULT_VIDEO_PROVIDER
    pdata = (st.get("providers") or {}).get(chosen) or {}
    cd = pdata.get("cooldownUntil")
    if (isinstance(cd, (int, float)) and cd > time.time()) or pdata.get("authState") == "unauthenticated":
        return None

    b64_img = base64.b64encode(first_frame_bytes).decode("ascii")
    if st.get("proxied"):
        base = DEFAULT_ENGINE_URL.rstrip("/")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/api/browser-bridge/execute-video",
                headers=_headers(),
                json={
                    "provider_id": chosen,
                    "prompt": prompt,
                    "aspect_ratio": aspect_ratio,
                    "flow_mode": "frames_to_video",
                    "reference_image_base64": b64_img,
                    "project_id": project_id,
                },
            )
            r.raise_for_status()
            cmd_id = (r.json() or {}).get("command_id")
        if not cmd_id:
            return None
        cmd = await _poll_http_command(cmd_id, timeout_s, wait_for_media=True)
    else:
        from engine.api.routers.browser_bridge import (  # noqa: PLC0415
            ExecuteVideoRequest,
            execute_automated_video_generation,
            state_manager,
        )

        res = execute_automated_video_generation(
            ExecuteVideoRequest(
                provider_id=chosen,
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                flow_mode="frames_to_video",
                reference_image_base64=b64_img,
                project_id=project_id,
            )
        )
        cmd_id = res.get("command_id")
        if not cmd_id:
            return None
        cmd = await state_manager.wait_for_command(cmd_id, timeout_seconds=timeout_s)
        if not cmd or cmd.get("status") not in ("COMPLETED", "FAILED", "CANCELLED"):
            state_manager.cancel_command(cmd_id)
            return None

    if not cmd or cmd.get("status") != "COMPLETED":
        return None

    vids = cmd.get("videos") or []
    if vids and isinstance(vids[0], dict):
        b64 = vids[0].get("dataBase64") or vids[0].get("data_base64")
        if b64:
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            return base64.b64decode(b64), f"web_bridge:{chosen}"
    imported = cmd.get("imported_videos") or []
    if imported and isinstance(imported[0], dict):
        fname = imported[0].get("filename")
        if fname:
            from engine.chronoflow.pipeline import STUDIO_OUTPUT_DIR  # noqa: PLC0415

            p = STUDIO_OUTPUT_DIR / fname
            if p.is_file():
                return p.read_bytes(), "web_bridge:google_flow"
    return None


async def execute_bridge_vision(
    image_bytes: bytes,
    prompt: str,
    *,
    provider: str = "auto",
    project_id: str = "studio_team_viral",
    timeout_s: float = 135.0,
) -> Optional[Dict[str, Any]]:
    """Run multimodal vision review via open Gemini / ChatGPT tab."""
    st = get_bridge_status()
    if not st.get("extension_active"):
        return None
    chosen = provider if provider != "auto" else pick_open_provider("vision", status=st)
    if not chosen:
        return None
    b64 = base64.b64encode(image_bytes).decode("ascii")

    if st.get("proxied"):
        base = DEFAULT_ENGINE_URL.rstrip("/")
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                f"{base}/api/browser-bridge/inspect-image",
                headers=_headers(),
                json={
                    "provider_id": chosen,
                    "image_base64": b64,
                    "prompt": prompt,
                    "project_id": project_id,
                },
            )
            r.raise_for_status()
            cmd_id = (r.json() or {}).get("command_id")
        if not cmd_id:
            return None
        cmd = await _poll_http_command(cmd_id, timeout_s)
    else:
        from engine.api.routers.browser_bridge import (  # noqa: PLC0415
            InspectImageRequest,
            queue_vision_inspection,
            state_manager,
        )

        res = queue_vision_inspection(
            InspectImageRequest(
                provider_id=chosen,
                image_base64=b64,
                prompt=prompt,
                project_id=project_id,
            )
        )
        cmd_id = res.get("command_id")
        if not cmd_id:
            return None
        cmd = await state_manager.wait_for_command(cmd_id, timeout_seconds=timeout_s)
        if not cmd or cmd.get("status") not in ("COMPLETED", "FAILED", "CANCELLED"):
            state_manager.cancel_command(cmd_id)
            return None

    if not cmd or cmd.get("status") != "COMPLETED":
        return None
    return {
        "provider": f"web_bridge:{chosen}",
        "verdict": cmd.get("verdict") or "PASS",
        "defects": cmd.get("defects") or [],
        "text": extract_clean_bridge_text(cmd),
    }
