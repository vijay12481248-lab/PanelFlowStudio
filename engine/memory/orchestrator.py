"""Cross-provider ChatOrchestrator with rate-limit failover, 2nd-opinion consults, and broadcast compare."""
from __future__ import annotations

import asyncio
import contextvars
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set

import httpx
from sqlalchemy.orm import Session

from engine.game_studio.profiles import (
    clear_live_chat_agent,
    resolve_ai_studio_workspace,
    resolve_turn_agent,
    set_live_chat_agent,
)
from engine.memory.capsule import CompiledPrompt, apply_state_delta, compile_prompt_for_provider, extract_state_delta
from engine.memory.media_analysis import (
    analyze_video_metrics,
    build_video_contact_sheet,
    ollama_vision_inspect,
    resolve_asset_file,
    resolve_media_file,
    save_uploaded_media,
)
from engine.memory.models import ChatThreadRecord
from engine.memory.store import (
    DEFAULT_FALLBACK_CHAIN,
    append_turn,
    clear_provider_cooldown,
    get_capsule,
    get_provider_cursor,
    get_thread,
    list_turns,
    set_provider_cooldown,
    update_provider_cursor,
)

OLLAMA_CHAT_URL = "http://127.0.0.1:11434/v1/chat/completions"
DEFAULT_OLLAMA_MODEL = "qwen3.5:9b"


@dataclass
class ProviderCallResult:
    success: bool
    provider_id: str
    text: str = ""
    markdown: str = ""
    model_label: str = ""
    tab_url: str = ""
    latency_ms: int = 0
    rate_limited: bool = False
    cancelled: bool = False
    http_status: Optional[int] = None
    retry_after_seconds: Optional[int] = None
    images: List[Dict[str, Any]] = field(default_factory=list)
    videos: List[Dict[str, Any]] = field(default_factory=list)
    verdict: Optional[str] = None
    defects: List[str] = field(default_factory=list)
    error: Optional[str] = None


_CURRENT_THREAD_ID: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("uc_thread_id", default=None)
_CURRENT_MODEL_ID: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("uc_model_id", default=None)
_ACTIVE_THREAD_COMMANDS: Dict[str, Set[str]] = {}


def _track_thread_command(cmd_id: Optional[str]) -> None:
    tid = _CURRENT_THREAD_ID.get()
    if tid and cmd_id:
        _ACTIVE_THREAD_COMMANDS.setdefault(tid, set()).add(cmd_id)


def _untrack_thread_command(cmd_id: Optional[str]) -> None:
    tid = _CURRENT_THREAD_ID.get()
    if tid and cmd_id and tid in _ACTIVE_THREAD_COMMANDS:
        _ACTIVE_THREAD_COMMANDS[tid].discard(cmd_id)
        if not _ACTIVE_THREAD_COMMANDS[tid]:
            _ACTIVE_THREAD_COMMANDS.pop(tid, None)


def cancel_thread_commands(thread_id: str) -> int:
    """Cancel active browser bridge commands and CLI subprocesses belonging to a thread."""
    try:
        from engine.studio_team.process_cancel import cancel_scope_processes

        cancel_scope_processes(thread_id)
    except Exception:
        pass
    cids = list(_ACTIVE_THREAD_COMMANDS.pop(thread_id, set()))
    if not cids:
        return 0
    try:
        from engine.api.routers.browser_bridge import state_manager
    except Exception:
        return 0
    count = 0
    for cid in cids:
        if state_manager.cancel_command(cid):
            count += 1
    return count


ProviderDispatcher = Callable[
    [str, str, str, bool, float],
    Awaitable[ProviderCallResult],
]
EventCallback = Callable[[Dict[str, Any]], Awaitable[None]]


async def ensure_ollama_running() -> bool:
    """If local Ollama (:11434) is unreachable outside unit tests, attempt to launch `ollama serve`."""
    import os
    import shutil
    import socket
    import subprocess
    import sys

    def _is_up() -> bool:
        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=0.35):
                return True
        except OSError:
            return False

    if _is_up():
        return True
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False

    exe = shutil.which("ollama")
    if not exe:
        return False
    try:
        kwargs: Dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "stdin": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0x8) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
        subprocess.Popen([exe, "serve"], **kwargs)
    except Exception:
        return False

    for _ in range(16):
        await asyncio.sleep(0.35)
        if _is_up():
            return True
    return False


async def _dispatch_brain_target(chosen_pid: str, req_obj: Any, svc: Any) -> Any:
    """Resolve and invoke the configured Studio Team backend for an AI Studio provider id."""
    from types import SimpleNamespace

    from engine.studio_team.backends.openai_compat import OpenAICompatBackend
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF
    from engine.studio_team.schemas import Backend, BrainError, BrainProfile, BrainTarget, Tier

    def _resolve_backend(target_obj: Any) -> Any:
        if hasattr(svc.router, "_backend_for"):
            return svc.router._backend_for(target_obj)
        entry = svc.router._backends[target_obj.backend]
        return entry if hasattr(entry, "complete") else entry(target_obj)

    pid = (chosen_pid or "gemini").strip()
    override_model = (_CURRENT_MODEL_ID.get() or "").strip()
    if pid in ("antigravity", "agy"):
        if not svc.settings.agy_enabled:
            raise BrainError("Antigravity subscription backend is OFF — enable it in AI Studio Settings (⚙️ Settings).")
        agy_model = override_model or getattr(svc.settings, "agy_model", "gemini-4-hydrogen-high")
        agy_effort = getattr(svc.settings, "agy_effort", "medium")
        target = BrainTarget(backend=Backend.AGY, model=agy_model, effort=agy_effort)
        profile = BrainProfile(agent_id="director", tier=Tier.T3, targets=[target], escalation=[], allow_cloud=True)
        return await _resolve_backend(target).complete(target, profile, req_obj)

    if pid == "opencode" or pid.startswith("opencode:"):
        if not svc.settings.opencode_enabled:
            raise BrainError("OpenCode CLI backend is OFF — enable it in AI Studio Settings (⚙️ Settings).")
        oc_model = override_model or (pid.split(":", 1)[1].strip() if ":" in pid else getattr(svc.settings, "opencode_model", "freellmapi/auto"))
        target = BrainTarget(backend=Backend.OPENCODE, model=oc_model or "freellmapi/auto")
        profile = BrainProfile(agent_id="director", tier=Tier.T3, targets=[target], escalation=[], allow_cloud=True)
        return await _resolve_backend(target).complete(target, profile, req_obj)

    if pid in ("sdk", "antigravity_sdk"):
        if svc.secrets.has(GEMINI_SECRET_REF):
            sdk_model = override_model or getattr(svc.settings, "sdk_model", "gemini-2.5-pro")
            target = BrainTarget(backend=Backend.SDK, model=sdk_model)
            profile = BrainProfile(agent_id="director", tier=Tier.T3, targets=[target], escalation=[], allow_cloud=True)
            return await _resolve_backend(target).complete(target, profile, req_obj)
        if getattr(svc.settings, "agy_enabled", False):
            # google-antigravity SDK requires an API key/Vertex; when absent, honor the signed-in Antigravity Subscription via agy.
            agy_model = override_model or getattr(svc.settings, "agy_model", "gemini-4-hydrogen-high")
            agy_effort = getattr(svc.settings, "agy_effort", "medium")
            target = BrainTarget(backend=Backend.AGY, model=agy_model, effort=agy_effort)
            profile = BrainProfile(agent_id="director", tier=Tier.T3, targets=[target], escalation=[], allow_cloud=True)
            return await _resolve_backend(target).complete(target, profile, req_obj)
        raise BrainError(
            "Antigravity SDK requires either a Gemini API key or an enabled Antigravity Subscription (agy) — configure either in AI Studio Settings (⚙️ Settings)."
        )

    gw_id = pid.split(":", 1)[1].strip() if pid.startswith("gateway:") else pid
    gw_entry = svc.providers.get(gw_id) if gw_id else None
    async def _call_gateway_resilient(backend_obj: Any, target_obj: Any, prof_obj: Any, req_inner: Any) -> Any:
        try:
            return await backend_obj.complete(target_obj, prof_obj, req_inner)
        except BrainError as exc:
            msg = str(exc)
            if ("HTTP 502" in msg or "HTTP 503" in msg or "HTTP 504" in msg or "HTTP 400" in msg or "HTTP 422" in msg) and getattr(req_inner, "output_schema", None) is not None:
                # Some free/proxy endpoints reject strict response_format json_schema or flake on upstream routing:
                # retry once cleanly without response_format and parse JSON via extract_json.
                await asyncio.sleep(0.4)
                plain_req = req_inner.model_copy(update={"output_schema": None}) if hasattr(req_inner, "model_copy") else req_inner
                res_plain = await backend_obj.complete(target_obj, prof_obj, plain_req)
                if res_plain.data is None and res_plain.text:
                    from engine.studio_team.json_extract import extract_json

                    parsed = extract_json(res_plain.text)
                    if parsed is not None:
                        res_plain = res_plain.model_copy(update={"data": parsed})
                return res_plain
            if "HTTP 502" in msg or "HTTP 503" in msg or "HTTP 504" in msg:
                await asyncio.sleep(0.6)
                return await backend_obj.complete(target_obj, prof_obj, req_inner)
            raise

    if gw_entry is None and pid == "cloud_llm":
        from engine.studio_team.auto_config import _safe_read_cloud_config

        cfg = _safe_read_cloud_config()
        ep = str(cfg.get("endpoint_url") or "").strip()
        if not ep:
            raise BrainError("Cloud LLM provider is not configured — open AI Studio Settings (⚙️ Settings).")
        mdl = override_model or str(cfg.get("model_name") or "auto").strip() or "auto"
        api_key = str(cfg.get("api_key") or "").strip() or None
        target = BrainTarget(backend=Backend.GATEWAY, model=mdl, provider_id="cloud_llm")
        profile = BrainProfile(agent_id="director", tier=Tier.T3, targets=[target], escalation=[], allow_cloud=True, max_tokens=4096)
        return await _call_gateway_resilient(OpenAICompatBackend(ep, api_key), target, profile, req_obj)

    if gw_entry is not None or pid.startswith("gateway:") or pid in ("openrouter", "opencode_go", "opencode_zen", "groq"):
        from engine.studio_team.auto_config import PROVIDER_PRESETS
        from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF

        ep = gw_entry.endpoint if gw_entry is not None else ""
        default_mdl = gw_entry.models[0] if (gw_entry is not None and gw_entry.models) else "auto"
        api_key = svc.providers.api_key(gw_entry.provider_id) if gw_entry is not None else None
        if gw_entry is None:
            preset = next((p for p in PROVIDER_PRESETS.values() if p.get("provider_id") == gw_id), None)
            if preset:
                ep = str(preset.get("endpoint") or "")
                default_mdl = str(preset.get("default_model") or (preset.get("models") or ["auto"])[0])
        if not api_key and gw_id in ("opencode_go", "opencode_zen"):
            try:
                api_key = svc.secrets.get(OPENCODE_SECRET_REF)
            except Exception:
                api_key = None
        if not ep:
            raise BrainError(f"Custom provider '{gw_id}' not found — add it in AI Studio Settings (⚙️ Settings).")
        if gw_id in ("openrouter", "opencode_go", "groq") and not api_key:
            raise BrainError(f"{gw_id} API key is not stored — add it in AI Studio Settings (⚙️ Settings).")
        mdl = override_model or default_mdl
        target = BrainTarget(backend=Backend.GATEWAY, model=mdl, provider_id=gw_id)
        profile = BrainProfile(agent_id="director", tier=Tier.T3, targets=[target], escalation=[], allow_cloud=True, max_tokens=4096)
        return await _call_gateway_resilient(OpenAICompatBackend(ep, api_key), target, profile, req_obj)

    if pid == "ollama":
        target = BrainTarget(backend=Backend.OLLAMA, model=DEFAULT_OLLAMA_MODEL)
        profile = SimpleNamespace(agent_id="director", allow_cloud=False, targets=[target], escalation=[], max_tokens=4096)
        return await _resolve_backend(target).complete(target, profile, req_obj)

    target = BrainTarget(backend=Backend.WEB_BRIDGE, model=pid)
    profile = SimpleNamespace(agent_id="director", allow_cloud=True, targets=[target], escalation=[], max_tokens=4096)
    return await _resolve_backend(target).complete(target, profile, req_obj)


async def default_provider_dispatcher(
    provider_id: str,
    compiled_prompt: str,
    project_id: str,
    reset_session: bool = False,
    timeout_seconds: float = 110.0,
) -> ProviderCallResult:
    """Dispatch prompt via Antigravity, OpenCode, SDK, Custom/Free Gateway, Ollama, or Chrome Web Bridge."""
    started = time.monotonic()

    _brain_only_prefixes = (
        "auto",
        "antigravity",
        "agy",
        "opencode",
        "opencode_go",
        "opencode_zen",
        "openrouter",
        "groq",
        "sdk",
        "antigravity_sdk",
        "cloud_llm",
        "freellmapi",
        "gateway:",
    )
    _is_brain_pid = provider_id in _brain_only_prefixes or any(provider_id.startswith(p) for p in ("opencode:", "gateway:"))
    if not _is_brain_pid and provider_id not in ("ollama", "chatgpt", "claude", "gemini", "perplexity", "deepseek", "grok", "qwen", "meta_ai", "google_flow", "zimage_turbo"):
        try:
            from engine.api.routers.team import get_services

            if get_services().providers.get(provider_id) is not None:
                _is_brain_pid = True
        except Exception:
            pass

    if _is_brain_pid:
        try:
            from engine.api.routers.team import get_services
            from engine.studio_team.schemas import BrainRequest
            from engine.studio_team.smart_router import resolve_smart_route

            svc = get_services()
            target_pid = provider_id
            model_tok = None
            if provider_id == "auto":
                decision = resolve_smart_route(
                    svc=svc,
                    requested_provider="auto",
                    requested_model=_CURRENT_MODEL_ID.get(),
                    prompt=compiled_prompt,
                    has_schema=False,
                    crew_mode=False,
                )
                target_pid = decision.provider_id
                if decision.model:
                    model_tok = _CURRENT_MODEL_ID.set(decision.model)

            sys_hint = (
                "Reply directly in plain text or Markdown. Do NOT invoke CLI, shell, Bash, file, or IDE tools; all context needed is already provided."
                if target_pid in ("antigravity", "agy", "sdk", "antigravity_sdk")
                else ""
            )
            req = BrainRequest(
                agent_id="director",
                prompt=compiled_prompt,
                system=sys_hint,
                temperature=0.2,
                timeout_seconds=max(30, int(timeout_seconds)),
            )
            try:
                res = await _dispatch_brain_target(target_pid, req, svc)
            finally:
                if model_tok is not None:
                    _CURRENT_MODEL_ID.reset(model_tok)
            return ProviderCallResult(
                success=bool(res.text),
                provider_id=target_pid,
                text=res.text,
                markdown=res.text,
                model_label=f"{res.backend.value}:{res.model}",
                latency_ms=res.latency_ms,
                error=None if res.text else f"{target_pid} returned empty response",
            )
        except Exception as exc:
            from engine.studio_team.process_cancel import is_scope_cancelled

            err_msg = str(exc) if type(exc).__name__.startswith(("Brain", "Backend")) else f"{provider_id} error: {type(exc).__name__}"
            is_cancelled = is_scope_cancelled(_CURRENT_THREAD_ID.get()) or "Stopped by user" in err_msg
            return ProviderCallResult(
                success=False,
                provider_id=provider_id,
                latency_ms=int((time.monotonic() - started) * 1000),
                cancelled=is_cancelled,
                error="Stopped by user" if is_cancelled else err_msg,
            )

    if provider_id == "ollama":
        payload = {
            "model": DEFAULT_OLLAMA_MODEL,
            "messages": [{"role": "user", "content": compiled_prompt}],
            "temperature": 0.3,
        }
        try:
            await ensure_ollama_running()
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(OLLAMA_CHAT_URL, json=payload)
            elapsed_ms = int((time.monotonic() - started) * 1000)
            if resp.status_code == 429:
                return ProviderCallResult(
                    success=False,
                    provider_id="ollama",
                    latency_ms=elapsed_ms,
                    rate_limited=True,
                    http_status=429,
                    error="Ollama HTTP 429 rate limited",
                )
            if resp.status_code >= 400:
                return ProviderCallResult(
                    success=False,
                    provider_id="ollama",
                    latency_ms=elapsed_ms,
                    http_status=resp.status_code,
                    error=f"Ollama HTTP {resp.status_code}",
                )
            data = resp.json()
            text = (
                data.get("choices", [{}])[0].get("message", {}).get("content", "")
                if isinstance(data, dict)
                else ""
            ).strip()
            return ProviderCallResult(
                success=bool(text),
                provider_id="ollama",
                text=text,
                markdown=text,
                model_label=DEFAULT_OLLAMA_MODEL,
                latency_ms=elapsed_ms,
                error=None if text else "Ollama returned empty response",
            )
        except Exception as exc:
            return ProviderCallResult(
                success=False,
                provider_id="ollama",
                latency_ms=int((time.monotonic() - started) * 1000),
                error=f"Ollama connection error: {type(exc).__name__}",
            )

    from engine.api.routers.browser_bridge import (
        ExecuteTextRequest,
        execute_automated_text_generation,
        state_manager,
    )

    queued = execute_automated_text_generation(
        ExecuteTextRequest(
            provider_id=provider_id,
            prompt=compiled_prompt,
            project_id=project_id,
            reset_session=reset_session,
        )
    )
    cmd_id = queued.get("command_id")
    if not cmd_id:
        return ProviderCallResult(
            success=False,
            provider_id=provider_id,
            error="Failed to enqueue browser bridge command",
        )

    _track_thread_command(cmd_id)
    try:
        cmd = await state_manager.wait_for_command(cmd_id, timeout_seconds=timeout_seconds)
    except asyncio.CancelledError:
        state_manager.cancel_command(cmd_id)
        raise
    finally:
        _untrack_thread_command(cmd_id)

    elapsed_ms = int((time.monotonic() - started) * 1000)
    if cmd and (cmd.get("status") == "CANCELLED" or cmd.get("cancelled")):
        return ProviderCallResult(
            success=False,
            provider_id=provider_id,
            latency_ms=elapsed_ms,
            cancelled=True,
            error="Stopped by user",
        )
    if not cmd or cmd.get("status") not in ("COMPLETED", "FAILED"):
        state_manager.cancel_command(cmd_id)
        return ProviderCallResult(
            success=False,
            provider_id=provider_id,
            latency_ms=elapsed_ms,
            error=f"Timed out waiting for {provider_id} browser response",
        )

    prov_state = state_manager.providers.get(provider_id, {})
    tab_url = str(prov_state.get("url") or "")
    if cmd.get("status") == "FAILED":
        return ProviderCallResult(
            success=False,
            provider_id=provider_id,
            tab_url=tab_url,
            latency_ms=elapsed_ms,
            rate_limited=bool(cmd.get("rate_limited")),
            http_status=cmd.get("http_status"),
            retry_after_seconds=cmd.get("retry_after_seconds"),
            error=cmd.get("error") or f"{provider_id} failed",
        )

    text = (cmd.get("text") or "").strip()
    markdown = (cmd.get("markdown") or text).strip()
    imported = cmd.get("imported_assets") or []
    imgs = [
        {
            "asset_id": a.get("asset_id"),
            "url": a.get("asset_url") or a.get("url") or (f"/api/browser-bridge/assets/{a['asset_id']}/file" if a.get("asset_id") else ""),
            "width": a.get("width"),
            "height": a.get("height"),
            "provider": a.get("provider_id") or provider_id,
        }
        for a in imported
        if a.get("asset_id") or a.get("asset_url") or a.get("url")
    ]
    if not imgs and cmd.get("images"):
        for cand in cmd.get("images") or []:
            src_u = cand.get("sourceUrl") or ""
            if src_u.startswith(("http://", "https://", "data:")):
                imgs.append({
                    "asset_id": None,
                    "url": src_u,
                    "width": cand.get("width"),
                    "height": cand.get("height"),
                    "provider": cand.get("providerId") or provider_id,
                })
    if not text and imgs:
        text = f"Generated {len(imgs)} image(s)."
    return ProviderCallResult(
        success=bool(text or imgs),
        provider_id=provider_id,
        text=text,
        markdown=markdown or text,
        images=imgs,
        tab_url=tab_url,
        latency_ms=elapsed_ms,
        error=None if (text or imgs) else f"{provider_id} returned empty response",
    )


def _is_in_cooldown(db: Session, thread_id: str, provider_id: str) -> bool:
    cur = get_provider_cursor(db, thread_id, provider_id)
    if cur and cur.get("cooldown_until"):
        until = datetime.fromisoformat(cur["cooldown_until"])
        if until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
        if until > datetime.now(timezone.utc):
            return True
    try:
        from engine.api.routers.browser_bridge import state_manager

        cd = state_manager.providers.get(provider_id, {}).get("cooldownUntil")
        if isinstance(cd, (int, float)) and cd > time.time():
            return True
    except Exception:
        pass
    return False


def _is_tab_open(provider_id: str) -> bool:
    if provider_id in ("auto", "antigravity", "agy", "opencode", "sdk", "antigravity_sdk", "freellmapi", "openrouter", "opencode_go", "opencode_zen", "groq", "cloud_llm"):
        try:
            from engine.api.routers.team import get_services
            from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF
            from engine.studio_team.backends.sdk import GEMINI_SECRET_REF

            svc = get_services()
            if provider_id == "auto":
                return True
            if provider_id in ("antigravity", "agy"):
                return bool(svc.settings.agy_enabled)
            if provider_id == "opencode":
                return bool(svc.settings.opencode_enabled)
            if provider_id in ("sdk", "antigravity_sdk"):
                return bool(svc.secrets.has(GEMINI_SECRET_REF) or svc.settings.agy_enabled)
            if provider_id in ("opencode_go", "opencode_zen"):
                return bool(svc.providers.get(provider_id) is not None or svc.secrets.has(OPENCODE_SECRET_REF))
            return svc.providers.get(provider_id) is not None
        except Exception:
            return False
    if provider_id == "ollama":
        return False
    try:
        from engine.api.routers.browser_bridge import state_manager

        return bool(state_manager.providers.get(provider_id, {}).get("isOpen"))
    except Exception:
        return False


def _current_tab_url(provider_id: str) -> str:
    if provider_id in ("ollama", "antigravity", "agy"):
        return ""
    try:
        from engine.api.routers.browser_bridge import state_manager

        prov = state_manager.providers.get(provider_id, {})
        if not prov.get("isOpen"):
            return ""
        return str(prov.get("url") or "")
    except Exception:
        return ""


class ChatOrchestrator:
    """Coordinates unified multi-provider turns, failover retries, 2nd-opinion critiques, and broadcasts."""

    def __init__(
        self,
        dispatcher: Optional[ProviderDispatcher] = None,
        *,
        timeout_seconds: float = 240.0,
    ) -> None:
        self._dispatch = dispatcher or default_provider_dispatcher
        self._timeout_seconds = timeout_seconds

    async def _emit(self, on_event: Optional[EventCallback], payload: Dict[str, Any]) -> None:
        if on_event is not None:
            await on_event(payload)

    def _candidate_chain(
        self,
        db: Session,
        thread: Dict[str, Any],
        requested_provider: Optional[str],
        auto_failover: Optional[bool],
    ) -> List[str]:
        primary = (requested_provider or thread.get("active_provider") or "chatgpt").strip()
        _dedicated = ("auto", "antigravity", "agy", "opencode", "opencode_go", "opencode_zen", "openrouter", "groq", "sdk", "antigravity_sdk", "freellmapi", "cloud_llm", "ollama")
        if requested_provider and (primary in _dedicated or primary.startswith(("opencode:", "gateway:"))):
            # Dedicated subscriptions, SDKs, local models, and custom gateways never silently redirect to ChatGPT/Claude web tabs.
            if auto_failover is not True:
                return [primary]
        allow_failover = thread.get("auto_failover", True) if auto_failover is None else bool(auto_failover)
        if not allow_failover:
            return [primary]

        raw_chain = [primary] + list(thread.get("fallback_chain") or DEFAULT_FALLBACK_CHAIN)
        ordered: List[str] = []
        for pid in raw_chain:
            if pid and pid not in ordered:
                ordered.append(pid)

        healthy = [pid for pid in ordered if not _is_in_cooldown(db, thread["id"], pid)]
        cooled = [pid for pid in ordered if pid not in healthy]
        if not healthy:
            return cooled

        # Keep primary first, then prefer already-open browser tabs before closed portals / ollama
        rest = healthy[1:]
        open_tabs = [pid for pid in rest if _is_tab_open(pid)]
        if open_tabs:
            other = [pid for pid in rest if pid not in open_tabs]
            return [healthy[0], *open_tabs, *other]
        return healthy

    async def send_message(
        self,
        db: Session,
        *,
        thread_id: str,
        user_message: str,
        provider_id: Optional[str] = None,
        model: Optional[str] = None,
        auto_failover: Optional[bool] = None,
        reset_session: bool = False,
        switch_active_on_failover: bool = True,
        modality: str = "text",
        media_id: Optional[str] = None,
        asset_id: Optional[str] = None,
        aspect_ratio: str = "16:9",
        style_preset: str = "manga_cinematic",
        flow_project_id: Optional[str] = None,
        flow_mode: Optional[str] = None,
        camera_motion: Optional[str] = None,
        outputs_count: int = 1,
        thumb_count: int = 0,
        thumb_provider: Optional[str] = None,
        thumb_style: str = "high_contrast",
        variation_prompts: Optional[List[str]] = None,
        agent_mode: bool = False,
        crew_mode: bool = False,
        workspace_dir: Optional[str] = None,
        append_user_turn: bool = True,
        on_event: Optional[EventCallback] = None,
    ) -> Dict[str, Any]:
        """Record user turn, compile context per target provider, dispatch text or media, and auto-failover cleanly."""
        thread = get_thread(db, thread_id)
        if thread is None:
            raise KeyError(f"Unknown chat thread: {thread_id}")

        from engine.studio_team.process_cancel import enter_cancel_scope, exit_cancel_scope

        tok = _CURRENT_THREAD_ID.set(thread_id)
        model_tok = _CURRENT_MODEL_ID.set((model or "").strip() or None)
        scope_tok = enter_cancel_scope(thread_id)
        try:
            return await self._send_message_impl(
                db,
                thread=thread,
                user_message=user_message,
                provider_id=provider_id,
                auto_failover=auto_failover,
                reset_session=reset_session,
                switch_active_on_failover=switch_active_on_failover,
                modality=modality,
                media_id=media_id,
                asset_id=asset_id,
                aspect_ratio=aspect_ratio,
                style_preset=style_preset,
                flow_project_id=flow_project_id,
                flow_mode=flow_mode,
                camera_motion=camera_motion,
                outputs_count=outputs_count,
                thumb_count=thumb_count,
                thumb_provider=thumb_provider,
                thumb_style=thumb_style,
                variation_prompts=variation_prompts,
                agent_mode=agent_mode,
                crew_mode=crew_mode,
                workspace_dir=workspace_dir,
                append_user_turn=append_user_turn,
                on_event=on_event,
            )
        finally:
            cancel_thread_commands(thread_id)
            exit_cancel_scope(scope_tok, thread_id)
            _CURRENT_MODEL_ID.reset(model_tok)
            _CURRENT_THREAD_ID.reset(tok)

    async def _send_message_impl(
        self,
        db: Session,
        *,
        thread: Dict[str, Any],
        user_message: str,
        provider_id: Optional[str] = None,
        auto_failover: bool = True,
        reset_session: bool = False,
        switch_active_on_failover: bool = True,
        modality: str = "text",
        media_id: Optional[str] = None,
        asset_id: Optional[str] = None,
        aspect_ratio: str = "16:9",
        style_preset: str = "manga_cinematic",
        flow_project_id: Optional[str] = None,
        flow_mode: Optional[str] = None,
        camera_motion: Optional[str] = None,
        outputs_count: int = 1,
        thumb_count: int = 0,
        thumb_provider: Optional[str] = None,
        thumb_style: str = "high_contrast",
        variation_prompts: Optional[List[str]] = None,
        agent_mode: bool = False,
        crew_mode: bool = False,
        workspace_dir: Optional[str] = None,
        append_user_turn: bool = True,
        on_event: Optional[EventCallback] = None,
    ) -> Dict[str, Any]:
        thread_id = thread["id"]

        if crew_mode:
            return await self._send_crew_mode(
                db,
                thread=thread,
                user_message=user_message,
                provider_id=provider_id,
                workspace_dir=workspace_dir,
                append_user_turn=append_user_turn,
                on_event=on_event,
            )

        if agent_mode:
            return await self._send_agent_mode(
                db,
                thread=thread,
                user_message=user_message,
                provider_id=provider_id,
                workspace_dir=workspace_dir,
                append_user_turn=append_user_turn,
                on_event=on_event,
            )

        eff_modality = (modality or "text").strip().lower()
        if eff_modality in ("image", "video", "image_analysis", "video_analysis", "video_thumbnail"):
            return await self._send_multimodal(
                db,
                thread=thread,
                user_message=user_message,
                provider_id=provider_id,
                modality=eff_modality,
                media_id=media_id,
                asset_id=asset_id,
                aspect_ratio=aspect_ratio,
                style_preset=style_preset,
                flow_project_id=flow_project_id,
                flow_mode=flow_mode,
                camera_motion=camera_motion,
                outputs_count=outputs_count,
                thumb_count=thumb_count,
                thumb_provider=thumb_provider,
                thumb_style=thumb_style,
                variation_prompts=variation_prompts,
                append_user_turn=append_user_turn,
                on_event=on_event,
            )

        if append_user_turn:
            user_turn = append_turn(
                db,
                thread_id=thread_id,
                role="user",
                provider_id="owner",
                content=user_message.strip(),
            )
            await self._emit(on_event, {"event": "user_turn_saved", "turn": user_turn})
        else:
            existing = [t for t in list_turns(db, thread_id) if t["role"] == "user"]
            user_turn = existing[-1] if existing else append_turn(
                db, thread_id=thread_id, role="user", provider_id="owner", content=user_message.strip()
            )

        candidates = self._candidate_chain(db, thread, provider_id, auto_failover)
        turn_agent = resolve_turn_agent(thread.get("project_id"), user_message, "text")
        attempts: List[Dict[str, Any]] = []

        try:
            for idx, pid in enumerate(candidates):
                tab_url = _current_tab_url(pid)
                compiled: CompiledPrompt = compile_prompt_for_provider(
                    db,
                    thread_id=thread_id,
                    target_provider=pid,
                    user_message=user_message.strip(),
                    current_tab_url=tab_url,
                    exclude_turn_id=user_turn["id"],
                    include_delta_hint=(pid != "ollama"),
                )
                set_live_chat_agent(
                    thread_id,
                    role=turn_agent.get("role"),
                    title=turn_agent.get("title"),
                    crew_id=str(turn_agent.get("crew_id") or "none"),
                    provider_id=pid,
                )
                await self._emit(
                    on_event,
                    {
                        "event": "dispatching",
                        "provider_id": pid,
                        "compile_mode": compiled.mode,
                        "attempt": idx + 1,
                        "agent_role": turn_agent.get("role"),
                        "agent_title": turn_agent.get("title"),
                        "crew_id": turn_agent.get("crew_id"),
                    },
                )

                res = await self._dispatch(
                    pid,
                    compiled.compiled_text,
                    thread["project_id"],
                    reset_session and idx == 0,
                    self._timeout_seconds,
                )

                attempts.append(
                    {
                        "provider_id": pid,
                        "mode": compiled.mode,
                        "success": res.success,
                        "rate_limited": res.rate_limited,
                        "http_status": res.http_status,
                        "error": res.error,
                        "latency_ms": res.latency_ms,
                    }
                )

                if res.cancelled:
                    cancelled_res = {
                        "success": False,
                        "cancelled": True,
                        "thread_id": thread_id,
                        "user_turn": user_turn,
                        "attempts": attempts,
                        "error": "Stopped by user",
                    }
                    await self._emit(on_event, {"event": "cancelled", **cancelled_res})
                    return cancelled_res

                if res.success and (res.text or res.images or res.videos):
                    clean_text, delta = extract_state_delta(res.text)
                    turn_meta: Dict[str, Any] = {
                        "compile_mode": compiled.mode,
                        "used_fts_turn_ids": compiled.used_fts_turn_ids,
                        "markdown": res.markdown or clean_text,
                        "agent_role": turn_agent.get("role"),
                        "agent_title": turn_agent.get("title"),
                        "crew_id": turn_agent.get("crew_id"),
                    }
                    if res.images:
                        turn_meta["images"] = res.images
                    if res.videos:
                        turn_meta["videos"] = res.videos
                    assistant_turn = append_turn(
                        db,
                        thread_id=thread_id,
                        role="assistant",
                        provider_id=pid,
                        model_label=res.model_label,
                        external_session_url=res.tab_url or tab_url,
                        status="ok",
                        latency_ms=res.latency_ms,
                        content=clean_text,
                        metadata=turn_meta,
                    )
                    clear_provider_cooldown(db, thread_id, pid)
                    update_provider_cursor(
                        db,
                        thread_id=thread_id,
                        provider_id=pid,
                        tab_url=res.tab_url or tab_url,
                        last_synced_seq=assistant_turn["seq"],
                        last_error="",
                    )
                    if delta:
                        capsule = apply_state_delta(
                            db,
                            thread_id,
                            delta,
                            last_turn_seq=assistant_turn["seq"],
                            provider_id=pid,
                        )
                    else:
                        capsule = get_capsule(db, thread_id)
                        if capsule is not None:
                            from engine.memory.store import upsert_capsule

                            capsule = upsert_capsule(db, thread_id=thread_id, last_turn_seq=assistant_turn["seq"])

                    if switch_active_on_failover or pid == (provider_id or thread["active_provider"]):
                        row = db.get(ChatThreadRecord, thread_id)
                        if row is not None and row.active_provider != pid:
                            row.active_provider = pid
                            db.commit()

                    payload = {
                        "success": True,
                        "thread_id": thread_id,
                        "user_turn": user_turn,
                        "assistant_turn": assistant_turn,
                        "capsule": capsule,
                        "provider_used": pid,
                        "compile_mode": compiled.mode,
                        "agent_role": turn_agent.get("role"),
                        "agent_title": turn_agent.get("title"),
                        "failover_count": idx,
                        "attempts": attempts,
                    }
                    await self._emit(on_event, {"event": "completed", **payload})
                    return payload

                # Failure path: record rate-limit cooldown so future turns skip immediately, then continue chain
                if res.rate_limited or res.http_status == 429:
                    set_provider_cooldown(
                        db,
                        thread_id=thread_id,
                        provider_id=pid,
                        retry_after_seconds=res.retry_after_seconds or 300,
                        reason=res.error or "HTTP 429 rate limited",
                    )
                    # Ensure this provider resets cursor on next retry if thread wasn't synced
                    update_provider_cursor(
                        db,
                        thread_id=thread_id,
                        provider_id=pid,
                        tab_url=res.tab_url or tab_url,
                        last_error=res.error or "rate_limited",
                    )
                next_pid = candidates[idx + 1] if idx + 1 < len(candidates) else None
                await self._emit(
                    on_event,
                    {
                        "event": "failover",
                        "from_provider": pid,
                        "to_provider": next_pid,
                        "rate_limited": res.rate_limited,
                        "reason": res.error or "provider failed",
                    },
                )
        finally:
            clear_live_chat_agent(thread_id)

        # Every candidate failed -> log failed placeholder turn cleanly so user prompt isn't stranded silently
        append_turn(
            db,
            thread_id=thread_id,
            role="system",
            provider_id="orchestrator",
            status="error",
            content=f"All providers failed for turn #{user_turn['seq']}: " + "; ".join(
                f"{a['provider_id']}: {a['error']}" for a in attempts
            ),
            metadata={"attempts": attempts},
        )
        fail_payload = {
            "success": False,
            "thread_id": thread_id,
            "user_turn": user_turn,
            "assistant_turn": None,
            "attempts": attempts,
            "error": "All candidate providers failed or were rate limited.",
        }
        await self._emit(on_event, {"event": "failed", **fail_payload})
        return fail_payload

    def _find_latest_video_in_thread(
        self, db: Session, thread_id: str
    ) -> Optional[Tuple[Dict[str, Any], Path, str]]:
        """Locate the most recently generated or attached video (entry dict, file path, original prompt) in a thread."""
        turns = list_turns(db, thread_id)
        for i in range(len(turns) - 1, -1, -1):
            t = turns[i]
            meta = t.get("metadata") or {}
            orig_prompt = ""
            if i > 0 and turns[i - 1].get("role") == "user":
                orig_prompt = str(turns[i - 1].get("content") or "")

            for v in meta.get("videos") or []:
                aid = v.get("asset_id")
                if aid:
                    try:
                        p, _ = resolve_asset_file(aid)
                        return dict(v), p, orig_prompt or str(t.get("content") or "")
                    except Exception:
                        pass
                vurl = str(v.get("url") or "")
                if "/api/chat/media/" in vurl:
                    mid = vurl.split("/api/chat/media/")[1].split("?")[0]
                    try:
                        return dict(v), resolve_media_file(mid), orig_prompt
                    except Exception:
                        pass

            for a in meta.get("attachments") or []:
                if a.get("kind") == "video":
                    mid = a.get("media_id")
                    aid = a.get("asset_id")
                    if mid:
                        try:
                            return dict(a), resolve_media_file(mid), str(t.get("content") or orig_prompt)
                        except Exception:
                            pass
                    if aid:
                        try:
                            p, _ = resolve_asset_file(aid)
                            return dict(a), p, str(t.get("content") or orig_prompt)
                        except Exception:
                            pass
        return None

    _THUMB_STYLE_DESCRIPTIONS: Dict[str, str] = {
        "high_contrast": "High-Contrast Dramatic Action: dynamic hero focal subject, intense rim lighting, expressive motion energy background, punchy vibrant color contrast",
        "character_closeup": "Expressive Character Close-Up: tight waist-up/face shot of main hero reacting intensely, shallow depth of field, cinematic glowing highlights",
        "bold_poster": "Bold Poster Composition: rule-of-thirds key art silhouette with clean open framing, crisp rim light, vivid storytelling prop focus",
        "cinematic_split": "Cinematic Tension Split: dramatic two-tone warm-vs-cool studio lighting, cliffhanger action freeze-frame, sharp ultra-clean silhouette",
    }

    async def _ollama_text_complete(
        self,
        *,
        prompt: str,
        timeout_seconds: float = 40.0,
    ) -> Tuple[bool, str, Optional[str]]:
        """Run local Ollama (`qwen3.5:9b`) text completion for prompt enhancement."""
        import httpx

        payload = {
            "model": "qwen3.5:9b",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.45,
        }
        try:
            await ensure_ollama_running()
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(OLLAMA_CHAT_URL, json=payload)
            if resp.status_code >= 400:
                return False, "", f"Ollama HTTP {resp.status_code}"
            data = resp.json()
            txt = (data.get("choices", [{}])[0].get("message", {}).get("content", "") or "").strip()
            return bool(txt), txt, None if txt else "Ollama returned empty response"
        except Exception as exc:
            return False, "", f"Ollama error: {type(exc).__name__}"

    @staticmethod
    def _deterministic_elaborate_prompts(
        *,
        abstract_prompt: str,
        summary_text: str,
        thumb_style: str,
        aspect_ratio: str,
        count: int,
    ) -> List[str]:
        """Expand an abstract idea (+ optional scene summary) into distinct elaborated image generation prompts."""
        style_desc = ChatOrchestrator._THUMB_STYLE_DESCRIPTIONS.get(
            thumb_style, ChatOrchestrator._THUMB_STYLE_DESCRIPTIONS["high_contrast"]
        )
        core = (abstract_prompt or "").strip()
        scene = (summary_text or "").strip()
        if core and scene and core.lower() not in scene.lower():
            subject = f"{core}, grounded in the scene ({scene})"
        else:
            subject = core or scene or "Dramatic key-art action protagonist in a vivid cinematic showdown"

        templates = [
            (
                f"Ultra-detailed YouTube key-art thumbnail ({aspect_ratio}): tight hero close-up capturing {subject}. "
                f"Intense expressive eyes and dynamic body lean, electric rim light carving the foreground silhouette, "
                f"deep glowing bokeh background, crisp ultra-clean focal clarity, {style_desc}."
            ),
            (
                f"Low-angle 35mm dynamic freeze-frame thumbnail ({aspect_ratio}): full-energy mid-motion capture of {subject}. "
                f"Sweeping perspective lines, dramatic volumetric light beams piercing atmospheric haze, bold complementary "
                f"warm-amber vs electric-cyan color contrast, cinematic depth of field, {style_desc}."
            ),
            (
                f"Bold rule-of-thirds poster composition thumbnail ({aspect_ratio}): iconic silhouette and storytelling "
                f"staging of {subject}. Clean atmospheric negative space for eye-catching composition, crisp studio "
                f"backlighting, sharp foreground subject separation, rich saturation and filmic contrast, {style_desc}."
            ),
            (
                f"Dramatic cliffhanger over-the-shoulder tension thumbnail ({aspect_ratio}): high-stakes confrontation framing "
                f"of {subject}. Two-tone spotlight contrast, environmental motion particles, expressive lighting falloff, "
                f"razor-sharp subject focus, {style_desc}."
            ),
        ]
        return [templates[idx % len(templates)] for idx in range(max(1, count))]

    async def enhance_thumbnail_prompts(
        self,
        db: Session,
        *,
        thread_id: str,
        abstract_prompt: str = "",
        count: int = 3,
        thumb_style: str = "high_contrast",
        aspect_ratio: str = "16:9",
        asset_id: Optional[str] = None,
        media_id: Optional[str] = None,
        video_path: Optional[Path] = None,
        source_prompt: str = "",
    ) -> Dict[str, Any]:
        """Elaborate an abstract prompt (+ optional video frame inspection) into N rich image generation variation prompts."""
        import base64
        import re

        target_count = max(1, min(int(count or 1), 6))
        style_desc = self._THUMB_STYLE_DESCRIPTIONS.get(thumb_style, self._THUMB_STYLE_DESCRIPTIONS["high_contrast"])

        resolved_path = video_path
        src_hint = (source_prompt or "").strip()
        if resolved_path is None:
            if media_id:
                try:
                    resolved_path = resolve_media_file(media_id)
                except Exception:
                    resolved_path = None
            elif asset_id:
                try:
                    resolved_path, _kind = resolve_asset_file(asset_id)
                except Exception:
                    resolved_path = None
        if resolved_path is None:
            found = self._find_latest_video_in_thread(db, thread_id)
            if found:
                _entry, resolved_path, orig_p = found
                if orig_p and not src_hint:
                    src_hint = orig_p

        clean_src = re.sub(r"^(Generated \d+ video\(s\) for:\s*)+", "", src_hint, flags=re.I).strip()
        clean_abs = re.sub(
            r"^Analyze video and generate \d+ attractive thumbnail variation\(s\).*$",
            "",
            (abstract_prompt or "").strip(),
            flags=re.I,
        ).strip()

        summary_text = ""
        variation_prompts: List[str] = []
        used_llm = False
        used_video = False

        if resolved_path is not None:
            try:
                sheet_bytes, frame_meta = build_video_contact_sheet(resolved_path, num_frames=4)
                b64 = base64.b64encode(sheet_bytes).decode("ascii")
                used_video = True
                vision_prompt = (
                    f"You are an expert YouTube thumbnail art director and image prompt engineer.\n"
                    f"Inspect this 4-frame video storyboard grid (duration={frame_meta.get('duration_s')}s, "
                    f"{frame_meta.get('width')}x{frame_meta.get('height')}).\n"
                    f"Original video concept: {clean_src or 'N/A'}.\n"
                    f"User abstract prompt / hook idea: {clean_abs or 'Attractive eye-catching high-CTR thumbnail'}.\n"
                    f"Target visual style: {style_desc}. Target aspect ratio: {aspect_ratio}.\n\n"
                    "1. Write a concise 2-sentence visual SUMMARY describing the hero subject, action, colors, and mood in the frames.\n"
                    f"2. Elaborate the user's abstract idea + video visuals into {target_count} richly detailed image generation prompts. "
                    "Each PROMPT must specify camera angle, framing, focal subject pose/expression, lighting, color palette, background depth, "
                    "and artistic style positively with clean visual composition.\n"
                    "Format strictly as:\nSUMMARY: <2 sentences>\nPROMPT 1: <elaborated prompt>\n"
                    + "".join(f"PROMPT {k}: <distinct elaborated variation prompt>\n" for k in range(2, target_count + 1))
                )
                ok, vision_out, _err = await ollama_vision_inspect(
                    image_base64=b64,
                    mime_type="image/jpeg",
                    prompt=vision_prompt,
                    timeout_seconds=min(float(self._timeout_seconds), 60.0),
                )
                if ok and vision_out:
                    used_llm = True
                    sm = re.search(r"SUMMARY:\s*(.+?)(?=\nPROMPT\s*1:|\Z)", vision_out, flags=re.S | re.I)
                    if sm:
                        summary_text = sm.group(1).strip()
                    for pm in re.finditer(r"PROMPT\s*\d+\s*:\s*(.+?)(?=\nPROMPT\s*\d+\s*:|\Z)", vision_out, flags=re.S | re.I):
                        p_txt = pm.group(1).strip()
                        if p_txt:
                            variation_prompts.append(p_txt)
            except Exception:
                used_video = False
        else:
            text_prompt = (
                f"You are an expert thumbnail art director and image generation prompt engineer.\n"
                f"User abstract idea: {clean_abs or clean_src or 'Dramatic anime action showdown'}.\n"
                f"Target visual style: {style_desc}. Target aspect ratio: {aspect_ratio}.\n\n"
                f"Elaborate this abstract idea into {target_count} distinct, vivid, high-CTR image generation prompts "
                "with different camera angles, lighting moods, and compositions described positively.\n"
                "Format strictly as:\nSUMMARY: <1 sentence scene concept>\nPROMPT 1: <elaborated prompt>\n"
                + "".join(f"PROMPT {k}: <distinct elaborated variation prompt>\n" for k in range(2, target_count + 1))
            )
            ok, txt_out, _err = await self._ollama_text_complete(
                prompt=text_prompt,
                timeout_seconds=min(float(self._timeout_seconds), 40.0),
            )
            if ok and txt_out:
                used_llm = True
                sm = re.search(r"SUMMARY:\s*(.+?)(?=\nPROMPT\s*1:|\Z)", txt_out, flags=re.S | re.I)
                if sm:
                    summary_text = sm.group(1).strip()
                for pm in re.finditer(r"PROMPT\s*\d+\s*:\s*(.+?)(?=\nPROMPT\s*\d+\s*:|\Z)", txt_out, flags=re.S | re.I):
                    p_txt = pm.group(1).strip()
                    if p_txt:
                        variation_prompts.append(p_txt)

        if not summary_text:
            summary_text = clean_src or clean_abs or "Key scene extracted from generated video."

        deterministic = self._deterministic_elaborate_prompts(
            abstract_prompt=clean_abs,
            summary_text=summary_text,
            thumb_style=thumb_style,
            aspect_ratio=aspect_ratio,
            count=target_count,
        )
        while len(variation_prompts) < target_count:
            variation_prompts.append(deterministic[len(variation_prompts)])

        return {
            "success": True,
            "summary": summary_text,
            "variation_prompts": variation_prompts[:target_count],
            "used_video": used_video,
            "used_llm": used_llm,
            "style": thumb_style,
            "aspect_ratio": aspect_ratio,
        }

    async def _generate_video_thumbnails(
        self,
        *,
        db: Session,
        thread_id: str,
        video_path: Path,
        user_hint: str,
        source_prompt: str,
        count: int,
        thumb_provider: str,
        aspect_ratio: str,
        thumb_style: str,
        project_id: str,
        custom_prompts: Optional[List[str]] = None,
        on_event: Optional[EventCallback],
    ) -> Tuple[List[Dict[str, Any]], str, List[str], Optional[str]]:
        """Analyze a video (or apply elaborated variation prompts) and generate 1..N attractive thumbnail images."""
        from engine.api.routers.browser_bridge import (
            ExecuteAutomatedRequest,
            execute_automated_browser_generation,
            state_manager,
        )

        target_count = max(1, min(int(count or 1), 6))
        cleaned_custom = [str(p).strip() for p in (custom_prompts or []) if str(p).strip()]
        if cleaned_custom:
            summary_text = source_prompt or user_hint or "Enhanced variation prompts applied."
            fallback = self._deterministic_elaborate_prompts(
                abstract_prompt=user_hint,
                summary_text=summary_text,
                thumb_style=thumb_style,
                aspect_ratio=aspect_ratio,
                count=target_count,
            )
            while len(cleaned_custom) < target_count:
                cleaned_custom.append(fallback[len(cleaned_custom)])
            variation_prompts = cleaned_custom[:target_count]
        else:
            await self._emit(
                on_event,
                {"event": "dispatching", "provider_id": "ollama", "compile_mode": "prompt_enhancer", "attempt": 1},
            )
            enhanced = await self.enhance_thumbnail_prompts(
                db,
                thread_id=thread_id,
                abstract_prompt=user_hint,
                count=target_count,
                thumb_style=thumb_style,
                aspect_ratio=aspect_ratio,
                video_path=video_path,
                source_prompt=source_prompt,
            )
            summary_text = enhanced["summary"]
            variation_prompts = enhanced["variation_prompts"]

        img_pid = (thumb_provider or "gemini").strip()
        if img_pid not in ("gemini", "chatgpt", "grok", "qwen", "google_flow", "meta_ai", "auto"):
            img_pid = "gemini"

        await self._emit(
            on_event,
            {"event": "dispatching", "provider_id": img_pid, "compile_mode": "video_thumbnail", "attempt": 1},
        )

        collected: List[Dict[str, Any]] = []
        dispatched_prompts: List[str] = []
        seen_urls = set()
        use_per_variation = bool(cleaned_custom and len(variation_prompts) > 1 and img_pid != "google_flow")
        for idx, v_prompt in enumerate(variation_prompts[:target_count]):
            if len(collected) >= target_count:
                break
            dispatched_prompts.append(v_prompt)
            queued = execute_automated_browser_generation(
                ExecuteAutomatedRequest(
                    provider_id=img_pid,
                    prompt=v_prompt,
                    modality="image",
                    project_id=project_id,
                    aspect_ratio=aspect_ratio,
                    style_preset="manga_cinematic",
                    outputs_count=target_count if img_pid == "google_flow" else 1,
                )
            )
            _track_thread_command(queued["command_id"])
            try:
                cmd = await state_manager.wait_for_command(queued["command_id"], timeout_seconds=120.0)
            finally:
                _untrack_thread_command(queued["command_id"])

            if cmd and (cmd.get("status") == "CANCELLED" or cmd.get("cancelled")):
                return collected, summary_text, dispatched_prompts, "CANCELLED"

            remaining = target_count - len(collected)
            is_last_prompt = idx >= len(variation_prompts[:target_count]) - 1
            prompt_take_cap = 1 if (use_per_variation and not is_last_prompt) else remaining
            taken_this_prompt = 0
            if cmd and cmd.get("status") == "COMPLETED":
                for a in cmd.get("imported_assets") or []:
                    if taken_this_prompt >= prompt_take_cap:
                        break
                    u = a.get("asset_url") or a.get("url") or (f"/api/browser-bridge/assets/{a['asset_id']}/file" if a.get("asset_id") else "")
                    if not u or u in seen_urls:
                        continue
                    seen_urls.add(u)
                    taken_this_prompt += 1
                    collected.append({
                        "asset_id": a.get("asset_id"),
                        "url": u,
                        "width": a.get("width"),
                        "height": a.get("height"),
                        "provider": a.get("provider_id") or img_pid,
                        "caption": f"Thumbnail {len(collected) + 1}",
                        "prompt_used": v_prompt,
                    })
                if taken_this_prompt == 0 and not (cmd.get("imported_assets") or []) and cmd.get("images"):
                    for cand in cmd.get("images") or []:
                        if taken_this_prompt >= prompt_take_cap:
                            break
                        src_u = cand.get("sourceUrl") or ""
                        if src_u.startswith(("http://", "https://", "data:")) and src_u not in seen_urls:
                            seen_urls.add(src_u)
                            taken_this_prompt += 1
                            collected.append({
                                "asset_id": None,
                                "url": src_u,
                                "width": cand.get("width"),
                                "height": cand.get("height"),
                                "provider": cand.get("providerId") or img_pid,
                                "caption": f"Thumbnail {len(collected) + 1}",
                                "prompt_used": v_prompt,
                            })

            # Only stop early when a single multi-image call already filled target_count without explicit per-variation prompts
            if len(collected) >= target_count:
                break

        return collected[:target_count], summary_text, dispatched_prompts, None

    async def _send_agent_mode(
        self,
        db: Session,
        *,
        thread: Dict[str, Any],
        user_message: str,
        provider_id: Optional[str],
        workspace_dir: Optional[str],
        append_user_turn: bool,
        on_event: Optional[EventCallback],
    ) -> Dict[str, Any]:
        """Run an autonomous multi-step tool loop (filesystem, shell, MCP, Godot) directly from AI Studio Chat."""
        from decimal import Decimal
        from types import SimpleNamespace

        from engine.api.routers.team import get_services
        from engine.game_studio.tools import build_ai_studio_agent_registry
        from engine.studio_team.agents import AgentDef
        from engine.studio_team.bus import MessageBus
        from engine.studio_team.json_extract import extract_json, strip_think
        from engine.studio_team.runtime import AgentRuntime
        from engine.studio_team.schemas import Backend, BrainError, BrainResult, BrainSchemaError

        thread_id = thread["id"]
        if append_user_turn:
            user_turn = append_turn(
                db,
                thread_id=thread_id,
                role="user",
                provider_id="owner",
                content=user_message.strip(),
                metadata={"agent_mode": True, "workspace_dir": workspace_dir or ""},
            )
            await self._emit(on_event, {"event": "user_turn_saved", "turn": user_turn})
        else:
            existing = [t for t in list_turns(db, thread_id) if t["role"] == "user"]
            user_turn = existing[-1] if existing else append_turn(
                db, thread_id=thread_id, role="user", provider_id="owner", content=user_message.strip()
            )

        ws_root = resolve_ai_studio_workspace(thread.get("project_id"), workspace_dir)
        turn_agent = resolve_turn_agent(thread.get("project_id"), user_message, "text")
        agent_role = str(turn_agent.get("role") or "engineer")
        agent_title = str(turn_agent.get("title") or "AI Studio Agent")
        chosen_pid = (provider_id or thread.get("active_provider") or "gemini").strip()

        bus = MessageBus()
        registry, tool_names = build_ai_studio_agent_registry(bus, ws_root)
        agent_def = AgentDef(
            role=agent_role,
            title=agent_title,
            job=f"Execute workspace actions inside {ws_root} (create folders/files, patch code, search, run commands, call MCP).",
            system_prompt=(
                f"You are {agent_title} working directly inside workspace '{ws_root}'. "
                "You can create folders (fs_mkdir), write/overwrite files (fs_write), write up to 10 files at once "
                "(fs_batch_write — prefer fs_batch_write when creating multiple scripts/scenes/assets to save tokens "
                "and avoid single-turn truncation), patch files (fs_patch), move/delete files (fs_move, fs_delete), "
                "search (fs_grep), run safe commands (run_shell), and call configured MCP servers "
                "(mcp_list_servers, mcp_list_tools, mcp_call). "
                "Create real files in the workspace with tool calls instead of printing guides in chat, and verify before concluding."
            ),
            tools=tool_names,
            atlas_roles=(agent_role,),
            atlas_guides=(),
            handoff_to=(),
            ask_when_stuck=None,
            max_steps=20,
        )

        # Route AgentRuntime completions through the selected chat provider (or custom test dispatcher)
        router_proxy = self._build_chat_provider_router(chosen_pid, thread["project_id"], agent_role)
        wants_write = any(
            w in user_message.lower()
            for w in ("create", "build", "write", "make", "generate", "scaffold", "implement", "fix", "edit", "game")
        )
        set_live_chat_agent(
            thread_id,
            role=agent_role,
            title=agent_title,
            crew_id=str(turn_agent.get("crew_id") or "none"),
            provider_id=chosen_pid,
        )
        await self._emit(
            on_event,
            {
                "event": "dispatching",
                "provider_id": chosen_pid,
                "compile_mode": "agent_tools",
                "attempt": 1,
                "agent_role": agent_role,
                "agent_title": agent_title,
                "workspace_dir": str(ws_root),
            },
        )

        step_logs: List[Dict[str, Any]] = []

        async def _on_step(_rec, info: Dict[str, Any]) -> None:
            step_logs.append(info)
            await self._emit(
                on_event,
                {
                    "event": "agent_step",
                    "thread_id": thread_id,
                    "provider_id": chosen_pid,
                    "agent_role": agent_role,
                    "agent_title": agent_title,
                    **info,
                },
            )

        try:
            rt = AgentRuntime(router_proxy, registry, agents={agent_role: agent_def}, bus=bus, default_max_steps=20)
            run_res = await rt.run(
                agent_role,
                user_message.strip(),
                channel_id=thread["project_id"],
                memory_thread_id=thread_id,
                memory_project_id=thread["project_id"],
                compact_tools=True,
                keep_full_steps=2,
                max_invalid_in_a_row=4,
                require_mutation=wants_write,
                on_step=_on_step,
            )
        finally:
            clear_live_chat_agent(thread_id)

        if run_res.status == "error" or (run_res.status == "invalid_action" and not step_logs):
            err = run_res.error or f"Agent run ended with status={run_res.status}"
            append_turn(db, thread_id=thread_id, role="system", provider_id=chosen_pid, status="error", content=err)
            fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err}
            await self._emit(on_event, {"event": "failed", **fail})
            return fail

        summary_body = str(run_res.result or "").strip() or f"Completed {len(step_logs)} agent step(s) in `{ws_root}`."
        tool_steps = [s for s in step_logs if s.get("action") == "tool"]
        if tool_steps:
            trace_lines = "\n".join(
                f"- `{s.get('tool')}` ({'ok' if s.get('ok', True) else s.get('note', 'err')}): `{s.get('call')}`"
                for s in tool_steps
            )
            full_text = f"{summary_body}\n\n**Workspace:** `{ws_root}`\n\n**Executed Actions ({len(tool_steps)}):**\n{trace_lines}"
        else:
            full_text = f"{summary_body}\n\n**Workspace:** `{ws_root}`"

        turn_meta: Dict[str, Any] = {
            "compile_mode": "agent_tools",
            "agent_mode": True,
            "agent_role": agent_role,
            "agent_title": agent_title,
            "crew_id": turn_agent.get("crew_id"),
            "workspace_dir": str(ws_root),
            "agent_steps": step_logs,
            "markdown": full_text,
        }
        assistant_turn = append_turn(
            db,
            thread_id=thread_id,
            role="assistant",
            provider_id=chosen_pid,
            status="ok",
            latency_ms=run_res.latency_ms,
            content=full_text,
            metadata=turn_meta,
        )
        capsule = get_capsule(db, thread_id)
        payload = {
            "success": True,
            "thread_id": thread_id,
            "user_turn": user_turn,
            "assistant_turn": assistant_turn,
            "capsule": capsule,
            "provider_used": chosen_pid,
            "compile_mode": "agent_tools",
            "agent_role": agent_role,
            "agent_title": agent_title,
            "workspace_dir": str(ws_root),
            "agent_steps": step_logs,
            "failover_count": 0,
            "attempts": [{"provider_id": chosen_pid, "mode": "agent_tools", "success": True, "latency_ms": run_res.latency_ms}],
        }
        await self._emit(on_event, {"event": "completed", **payload})
        return payload

    def _build_chat_provider_router(self, chosen_pid: str, project_id: str, default_role: str, *, crew_mode: bool = False):
        """Build an AgentRuntime-compatible router forwarding completions via Smart Auto / per-agent routes."""
        from decimal import Decimal

        from engine.api.routers.team import get_services
        from engine.studio_team.json_extract import extract_json, strip_think
        from engine.studio_team.schemas import Backend, BrainError, BrainResult, BrainSchemaError
        from engine.studio_team.smart_router import resolve_smart_route

        svc = get_services()
        orch_dispatch = self._dispatch
        self_timeout = self._timeout_seconds
        explicit_model = _CURRENT_MODEL_ID.get()

        class _ChatProviderRouter:
            def __init__(self) -> None:
                self._step_counter = 0

            async def complete(self, req, **_kwargs):
                self._step_counter += 1
                agent_role = getattr(req, "agent_id", default_role) or default_role
                decision = resolve_smart_route(
                    svc=svc,
                    requested_provider=chosen_pid,
                    requested_model=explicit_model,
                    prompt=req.prompt,
                    agent_role=agent_role,
                    has_schema=(getattr(req, "output_schema", None) is not None),
                    step_index=self._step_counter - 1,
                    crew_mode=crew_mode,
                )
                eff_pid = decision.provider_id or chosen_pid
                prompt_text = req.prompt
                if req.system:
                    prompt_text = f"SYSTEM:\n{req.system}\n\n{prompt_text}"
                if orch_dispatch is not default_provider_dispatcher:
                    res = await orch_dispatch(eff_pid, prompt_text, project_id, False, self_timeout)
                    if not res.success:
                        raise BrainError(res.error or f"{eff_pid} failed")
                    clean = strip_think(res.text).strip()
                    data = extract_json(clean)
                    if data is None:
                        raise BrainSchemaError("model reply was not a JSON object")
                    return BrainResult(
                        text=clean,
                        data=data,
                        backend=Backend.WEB_BRIDGE,
                        model=decision.model or eff_pid,
                        tokens_in=max(1, len(prompt_text) // 4),
                        tokens_out=max(1, len(clean) // 4),
                        cost_usd=Decimal("0"),
                        latency_ms=res.latency_ms,
                    )
                tok = _CURRENT_MODEL_ID.set(decision.model) if decision.model else None
                try:
                    return await _dispatch_brain_target(eff_pid, req, svc)
                finally:
                    if tok is not None:
                        _CURRENT_MODEL_ID.reset(tok)

        return _ChatProviderRouter()

    async def _send_crew_mode(
        self,
        db: Session,
        *,
        thread: Dict[str, Any],
        user_message: str,
        provider_id: Optional[str],
        workspace_dir: Optional[str],
        append_user_turn: bool,
        on_event: Optional[EventCallback],
    ) -> Dict[str, Any]:
        """Run collaborative CrewAI-style multi-agent orchestration live inside the AI Studio thread."""
        from engine.game_studio.tools import build_ai_studio_agent_registry
        from engine.studio_team.agents import AgentDef
        from engine.studio_team.bus import MessageBus
        from engine.studio_team.runtime import AgentRuntime
        from engine.studio_team.tools import ToolSpec

        started = time.monotonic()
        thread_id = thread["id"]
        if append_user_turn:
            user_turn = append_turn(
                db,
                thread_id=thread_id,
                role="user",
                provider_id="owner",
                content=user_message.strip(),
                metadata={"crew_mode": True, "agent_mode": True, "workspace_dir": workspace_dir or ""},
            )
            await self._emit(on_event, {"event": "user_turn_saved", "turn": user_turn})
        else:
            existing = [t for t in list_turns(db, thread_id) if t["role"] == "user"]
            user_turn = existing[-1] if existing else append_turn(
                db, thread_id=thread_id, role="user", provider_id="owner", content=user_message.strip()
            )

        ws_root = resolve_ai_studio_workspace(thread.get("project_id"), workspace_dir)
        lead_meta = resolve_turn_agent(thread.get("project_id"), user_message, "text")
        crew_id = str(lead_meta.get("crew_id") or "game_studio")
        chosen_pid = (provider_id or thread.get("active_provider") or "antigravity").strip()

        bus = MessageBus()
        registry, base_tools = build_ai_studio_agent_registry(bus, ws_root)
        shared_board: List[Dict[str, str]] = []
        comms_log: List[Dict[str, str]] = []
        all_step_logs: List[Dict[str, Any]] = []

        def _share_knowledge(ctx, topic: str, summary: str) -> dict:
            entry = {"from": ctx.agent_id, "topic": topic[:100], "summary": summary[:800]}
            shared_board.append(entry)
            comms_log.append({"from": ctx.agent_id, "to": "shared_knowledge", "subject": topic[:100], "body": summary[:400]})
            return {"ok": True, "entries": len(shared_board), "topic": topic[:100]}

        def _crew_message(ctx, to_role: str, subject: str, message: str) -> dict:
            msg_id = bus.send(
                kind="handoff",
                sender=ctx.agent_id,
                recipient=to_role,
                channel_id=thread["project_id"],
                subject=subject[:120],
                body={"message": message[:1500]},
            )
            comms_log.append({"from": ctx.agent_id, "to": to_role, "subject": subject[:120], "body": message[:400]})
            return {"ok": True, "message_id": msg_id, "to_role": to_role}

        if registry.get("share_knowledge") is None:
            registry.register(
                ToolSpec(
                    "share_knowledge",
                    "Post a concise architectural/design decision to the shared crew knowledge blackboard.",
                    {
                        "type": "object",
                        "required": ["topic", "summary"],
                        "properties": {
                            "topic": {"type": "string", "minLength": 1, "maxLength": 120},
                            "summary": {"type": "string", "minLength": 1, "maxLength": 2000},
                        },
                    },
                    _share_knowledge,
                )
            )
        if registry.get("crew_message") is None:
            registry.register(
                ToolSpec(
                    "crew_message",
                    "Send a direct message/handoff to another employee role (e.g. level_designer, godot_architect, godot_gameplay_dev, qa_verifier, game_director).",
                    {
                        "type": "object",
                        "required": ["to_role", "subject", "message"],
                        "properties": {
                            "to_role": {"type": "string", "minLength": 1, "maxLength": 64},
                            "subject": {"type": "string", "minLength": 1, "maxLength": 120},
                            "message": {"type": "string", "minLength": 1, "maxLength": 2000},
                        },
                    },
                    _crew_message,
                )
            )

        crew_tools = tuple(dict.fromkeys([*base_tools, "share_knowledge", "crew_message"]))

        if crew_id == "video_crew":
            stages = [
                ("producer", "Producer", "Review brief, inspect workspace, post production plan via share_knowledge, and assign director.", False, 6),
                ("director", "Creative Director", "Write story/shot specs & deliverables in workspace using fs_batch_write and notify quality_reviewer.", True, 10),
                ("quality_reviewer", "Quality Reviewer", "Verify workspace deliverables via fs_list/fs_read and report final sign-off to producer.", False, 6),
            ]
        elif crew_id == "none":
            stages = [
                ("architect", "Lead Architect", "Inspect workspace, design modular file structure, share plan via share_knowledge, and assign builder.", False, 6),
                ("builder", "Senior Builder", "Create all requested folders and working files using fs_mkdir and fs_batch_write, then notify reviewer.", True, 14),
                ("reviewer", "QA Reviewer", "Verify created files in workspace via fs_list/fs_read and send final QA status to architect.", False, 6),
            ]
        else:
            stages = [
                ("game_director", "Game Director (CEO)", "Inspect workspace via fs_list, lock 3 original Game Pillars + folder layout via share_knowledge, and hand off to level_designer & godot_architect via crew_message.", False, 6),
                ("level_designer", "Lead Game & Level Designer", "Create docs/GDD.md, docs/MECHANICS.md, data/physics_config.json, and levels/level_01.json via fs_batch_write, share physics contract via share_knowledge, and notify godot_architect.", True, 8),
                ("godot_architect", "Godot Engineering Architect", "Create project.godot, docs/TECH_SPEC.md, and core autoload/component scripts via fs_batch_write, publish script contracts via share_knowledge, and assign godot_gameplay_dev.", True, 10),
                ("godot_gameplay_dev", "Gameplay & World Dev", "Write runnable player, enemy/hazard, HUD, and main scene scripts (.gd/.tscn) using fs_batch_write until complete, then notify qa_verifier via crew_message.", True, 14),
                ("qa_verifier", "QA & Craft Verifier", "Verify workspace files with fs_list/fs_read (and run_shell Godot check if available), fix any missing file gaps or report blockers, and send final QA sign-off to game_director.", False, 8),
            ]

        from engine.api.routers.team import get_services
        from engine.studio_team.smart_router import resolve_smart_route

        svc = get_services()
        stage_summaries: List[str] = []

        try:
            for idx, (role_id, role_title, role_goal, req_mut, step_cap) in enumerate(stages, start=1):
                stage_route = resolve_smart_route(
                    svc=svc,
                    requested_provider=chosen_pid,
                    requested_model=_CURRENT_MODEL_ID.get(),
                    prompt=f"{user_message}\n{role_goal}",
                    agent_role=role_id,
                    has_schema=True,
                    step_index=0,
                    crew_mode=True,
                )
                stage_pid = stage_route.provider_id or chosen_pid
                router_proxy = self._build_chat_provider_router(chosen_pid, thread["project_id"], role_id, crew_mode=True)
                set_live_chat_agent(
                    thread_id,
                    role=role_id,
                    title=role_title,
                    crew_id=crew_id,
                    provider_id=stage_pid,
                )
                await self._emit(
                    on_event,
                    {
                        "event": "dispatching",
                        "provider_id": stage_pid,
                        "model": stage_route.model,
                        "route_tier": stage_route.tier,
                        "route_reason": stage_route.reason,
                        "compile_mode": "crew_orchestration",
                        "attempt": idx,
                        "agent_role": role_id,
                        "agent_title": role_title,
                        "stage_index": idx,
                        "stages_total": len(stages),
                        "workspace_dir": str(ws_root),
                    },
                )

                board_txt = "\n".join(f"- [{b['from']}] {b['topic']}: {b['summary']}" for b in shared_board[-10:]) or "(none yet)"
                inbox_msgs = [c for c in comms_log if c["to"] in (role_id, "shared_knowledge", "all")][-6:]
                inbox_txt = "\n".join(f"- From {m['from']} -> {m['to']} ({m['subject']}): {m['body']}" for m in inbox_msgs) or "(none yet)"

                next_role = stages[idx][0] if idx < len(stages) else stages[0][0]
                role_def = AgentDef(
                    role=role_id,
                    title=role_title,
                    job=role_goal,
                    system_prompt=(
                        f"You are {role_title} ({role_id}) in a collaborative CrewAI-style company inside workspace '{ws_root}'. "
                        "Use fs_mkdir / fs_batch_write / fs_patch / run_shell to create real working files on disk (NEVER print code guides as chat text). "
                        f"Collaborate actively: read the Shared Knowledge Board, use share_knowledge to record key specs, and call crew_message to hand off to '{next_role}' before returning final."
                    ),
                    tools=crew_tools,
                    atlas_roles=(role_id,),
                    atlas_guides=(),
                    handoff_to=(next_role,),
                    ask_when_stuck=stages[0][0] if idx > 1 else None,
                    max_steps=step_cap,
                )

                role_prompt = (
                    f"OWNER REQUEST:\n{user_message.strip()}\n\n"
                    f"SHARED KNOWLEDGE BOARD:\n{board_txt}\n\n"
                    f"RECENT TEAM MESSAGES:\n{inbox_txt}\n\n"
                    f"YOUR ASSIGNMENT ({role_title}):\n{role_goal}\n"
                    f"When done writing files in `{ws_root}`, post a handoff note to `{next_role}` via crew_message or share_knowledge, then return final."
                )

                async def _on_crew_step(_rec, info: Dict[str, Any], _rid=role_id, _rtitle=role_title) -> None:
                    enriched = {**info, "agent_role": _rid, "agent_title": _rtitle}
                    all_step_logs.append(enriched)
                    await self._emit(
                        on_event,
                        {
                            "event": "agent_step",
                            "thread_id": thread_id,
                            "provider_id": chosen_pid,
                            **enriched,
                        },
                    )
                    if info.get("tool") in ("share_knowledge", "crew_message") and comms_log:
                        latest = comms_log[-1]
                        await self._emit(
                            on_event,
                            {
                                "event": "agent_comm",
                                "thread_id": thread_id,
                                **latest,
                            },
                        )

                rt = AgentRuntime(router_proxy, registry, agents={role_id: role_def}, bus=bus, default_max_steps=step_cap)
                run_res = await rt.run(
                    role_id,
                    role_prompt,
                    channel_id=thread["project_id"],
                    memory_thread_id=thread_id,
                    memory_project_id=thread["project_id"],
                    max_steps=step_cap,
                    compact_tools=True,
                    keep_full_steps=2,
                    max_invalid_in_a_row=4,
                    require_mutation=req_mut,
                    on_step=_on_crew_step,
                )

                if run_res.status == "error" and idx == 1:
                    err = run_res.error or f"Crew failed at {role_title}"
                    append_turn(db, thread_id=thread_id, role="system", provider_id=chosen_pid, status="error", content=err)
                    fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err}
                    await self._emit(on_event, {"event": "failed", **fail})
                    return fail

                stage_note = str(run_res.result or run_res.error or f"Completed {len(run_res.steps)} step(s)").strip()
                stage_summaries.append(f"- **{role_title}** (`{run_res.status}`, {len(run_res.steps)} steps): {stage_note}")

                # Ensure explicit inter-agent handoff message is recorded between adjacent stages
                if not any(c["from"] == role_id and c["to"] == next_role for c in comms_log):
                    handoff_msg = {
                        "from": role_id,
                        "to": next_role,
                        "subject": f"Stage {idx}/{len(stages)} handoff",
                        "body": stage_note[:300],
                    }
                    comms_log.append(handoff_msg)
                    await self._emit(on_event, {"event": "agent_comm", "thread_id": thread_id, **handoff_msg})
                if not any(b["from"] == role_id for b in shared_board):
                    kb_entry = {"from": role_id, "topic": f"{role_title} Deliverable", "summary": stage_note[:400]}
                    shared_board.append(kb_entry)
                    await self._emit(on_event, {"event": "knowledge_shared", "thread_id": thread_id, **kb_entry})
        finally:
            clear_live_chat_agent(thread_id)

        latency_ms = int((time.monotonic() - started) * 1000)
        tool_steps = [s for s in all_step_logs if s.get("action") == "tool"]
        comms_md = "\n".join(
            f"- **{c['from']} → {c['to']}** (*{c['subject']}*): {c['body']}"
            for c in comms_log
        ) or "- (No messages recorded)"
        kb_md = "\n".join(
            f"- **[{b['from']}] {b['topic']}:** {b['summary']}"
            for b in shared_board
        ) or "- (No shared notes)"
        stages_md = "\n".join(stage_summaries)
        actions_md = "\n".join(
            f"- `{s.get('agent_role')}` · `{s.get('tool')}` ({'ok' if s.get('ok', True) else s.get('note', 'err')}): `{s.get('call')}`"
            for s in tool_steps
        ) or "- (No filesystem actions executed)"

        full_text = (
            f"### 👥 CrewAI Multi-Agent Run Complete ({len(stages)} Employees · `{crew_id}`)\n\n"
            f"**Workspace:** `{ws_root}`\n\n"
            f"**Stages & Specialists:**\n{stages_md}\n\n"
            f"**Inter-Agent Communication Log ({len(comms_log)}):**\n{comms_md}\n\n"
            f"**Shared Knowledge Board ({len(shared_board)}):**\n{kb_md}\n\n"
            f"**Executed Tool Actions ({len(tool_steps)}):**\n{actions_md}"
        )

        turn_meta: Dict[str, Any] = {
            "compile_mode": "crew_orchestration",
            "crew_mode": True,
            "agent_mode": True,
            "agent_role": stages[0][0],
            "agent_title": f"Crew ({len(stages)} Agents)",
            "crew_id": crew_id,
            "workspace_dir": str(ws_root),
            "crew_comms": comms_log,
            "shared_knowledge": shared_board,
            "agent_steps": all_step_logs,
            "markdown": full_text,
        }
        assistant_turn = append_turn(
            db,
            thread_id=thread_id,
            role="assistant",
            provider_id=chosen_pid,
            status="ok",
            latency_ms=latency_ms,
            content=full_text,
            metadata=turn_meta,
        )
        capsule = get_capsule(db, thread_id)
        payload = {
            "success": True,
            "thread_id": thread_id,
            "user_turn": user_turn,
            "assistant_turn": assistant_turn,
            "capsule": capsule,
            "provider_used": chosen_pid,
            "compile_mode": "crew_orchestration",
            "agent_role": stages[0][0],
            "agent_title": f"Crew ({len(stages)} Agents)",
            "workspace_dir": str(ws_root),
            "crew_comms": comms_log,
            "shared_knowledge": shared_board,
            "agent_steps": all_step_logs,
            "failover_count": 0,
            "attempts": [{"provider_id": chosen_pid, "mode": "crew_orchestration", "success": True, "latency_ms": latency_ms}],
        }
        await self._emit(on_event, {"event": "completed", **payload})
        return payload

    async def _send_multimodal(
        self,
        db: Session,
        *,
        thread: Dict[str, Any],
        user_message: str,
        provider_id: Optional[str],
        modality: str,
        media_id: Optional[str],
        asset_id: Optional[str],
        aspect_ratio: str,
        style_preset: str,
        flow_project_id: Optional[str] = None,
        flow_mode: Optional[str] = None,
        camera_motion: Optional[str] = None,
        outputs_count: int = 1,
        thumb_count: int = 0,
        thumb_provider: Optional[str] = None,
        thumb_style: str = "high_contrast",
        variation_prompts: Optional[List[str]] = None,
        append_user_turn: bool = True,
        on_event: Optional[EventCallback],
    ) -> Dict[str, Any]:
        """Execute image/video generation, video-to-thumbnail, or image/video analysis inside a canonical chat thread."""
        import base64

        from engine.api.routers.browser_bridge import (
            ExecuteAutomatedRequest,
            ExecuteVideoRequest,
            InspectImageRequest,
            execute_automated_browser_generation,
            execute_automated_video_generation,
            queue_vision_inspection,
            state_manager,
        )

        thread_id = thread["id"]
        pid = (provider_id or thread.get("active_provider") or "chatgpt").strip()
        user_attachments: List[Dict[str, Any]] = []
        source_path = None
        source_kind = ""
        if media_id:
            source_path = resolve_media_file(media_id)
            source_kind = "video" if modality in ("video_analysis", "video_thumbnail") else "image"
            user_attachments.append({"kind": source_kind, "url": f"/api/chat/media/{media_id}", "media_id": media_id})
        elif asset_id:
            source_path, source_kind = resolve_asset_file(asset_id)
            ep = "video" if source_kind == "video" else "file"
            user_attachments.append({"kind": source_kind, "url": f"/api/browser-bridge/assets/{asset_id}/{ep}", "asset_id": asset_id})

        if append_user_turn:
            user_turn = append_turn(
                db,
                thread_id=thread_id,
                role="user",
                provider_id="owner",
                content=user_message.strip(),
                metadata={"modality": modality, "attachments": user_attachments},
            )
            await self._emit(on_event, {"event": "user_turn_saved", "turn": user_turn})
        else:
            existing = [t for t in list_turns(db, thread_id) if t["role"] == "user"]
            user_turn = existing[-1] if existing else append_turn(
                db,
                thread_id=thread_id,
                role="user",
                provider_id="owner",
                content=user_message.strip(),
                metadata={"modality": modality, "attachments": user_attachments},
            )
        turn_agent = resolve_turn_agent(thread.get("project_id"), user_message, modality)
        set_live_chat_agent(
            thread_id,
            role=turn_agent.get("role"),
            title=turn_agent.get("title"),
            crew_id=str(turn_agent.get("crew_id") or "none"),
            provider_id=pid,
        )
        await self._emit(
            on_event,
            {
                "event": "dispatching",
                "provider_id": pid,
                "compile_mode": modality,
                "attempt": 1,
                "agent_role": turn_agent.get("role"),
                "agent_title": turn_agent.get("title"),
                "crew_id": turn_agent.get("crew_id"),
            },
        )

        started = time.monotonic()
        assistant_content = ""
        asst_meta: Dict[str, Any] = {
            "modality": modality,
            "compile_mode": modality,
            "agent_role": turn_agent.get("role"),
            "agent_title": turn_agent.get("title"),
            "crew_id": turn_agent.get("crew_id"),
        }

        if modality == "image":
            explicit_pid = (provider_id or "").strip()
            _LOCAL_IMAGE_IDS = {"", "auto", "local", "comfyui", "zimage_turbo", "minimax_h3_image_edit"}
            if explicit_pid in _LOCAL_IMAGE_IDS:
                from engine.comfyui.art import ART_WORKFLOW_ID, IMAGE_WORKFLOW_IDS, ArtEngine  # noqa: PLC0415
                from .media_analysis import save_uploaded_media  # noqa: PLC0415

                wf_id = explicit_pid if explicit_pid in IMAGE_WORKFLOW_IDS else ART_WORKFLOW_ID
                ar = (aspect_ratio or "16:9").strip()
                w, h = (768, 1344) if ar == "9:16" else ((1024, 1024) if ar == "1:1" else (1344, 768))
                imgs: List[Dict[str, Any]] = []
                n_out = max(1, min(int(outputs_count or 1), 4))
                try:
                    for idx_img in range(n_out):
                        art_img = await asyncio.to_thread(
                            ArtEngine().generate,
                            user_message.strip(),
                            "",
                            w,
                            h,
                            None,
                            f"uc_{wf_id}_{idx_img + 1}",
                            workflow_id=wf_id,
                        )
                        saved = save_uploaded_media(
                            art_img.png,
                            filename=f"local_{wf_id}_{idx_img + 1}.png",
                            mime_type="image/png",
                        )
                        imgs.append({
                            "asset_id": None,
                            "media_id": saved["media_id"],
                            "url": saved["url"],
                            "width": art_img.width,
                            "height": art_img.height,
                            "provider": wf_id,
                        })
                except Exception as exc:  # noqa: BLE001
                    err = f"Local {wf_id} image generation failed: {exc}"
                    append_turn(db, thread_id=thread_id, role="system", provider_id="orchestrator", status="error", content=err)
                    fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err}
                    await self._emit(on_event, {"event": "failed", **fail})
                    return fail
                asst_meta["images"] = imgs
                assistant_content = f"Generated {len(imgs)} image(s) locally ({wf_id}) for: {user_message.strip()}"
                pid = wf_id
            else:
                img_pid = explicit_pid if explicit_pid in ("gemini", "chatgpt", "grok", "qwen", "google_flow", "meta_ai") else "gemini"
                queued = execute_automated_browser_generation(
                    ExecuteAutomatedRequest(
                        provider_id=img_pid,
                        prompt=user_message.strip(),
                        modality="image",
                        project_id=thread["project_id"],
                        aspect_ratio=aspect_ratio,
                        style_preset=style_preset,
                        flow_project_id=flow_project_id,
                        flow_mode=flow_mode or "text_to_image",
                        camera_motion=camera_motion,
                        outputs_count=outputs_count,
                    )
                )
                _track_thread_command(queued["command_id"])
                try:
                    cmd = await state_manager.wait_for_command(queued["command_id"], timeout_seconds=120.0)
                finally:
                    _untrack_thread_command(queued["command_id"])
                if cmd and (cmd.get("status") == "CANCELLED" or cmd.get("cancelled")):
                    cancel_res = {"success": False, "cancelled": True, "thread_id": thread_id, "user_turn": user_turn, "error": "Stopped by user"}
                    await self._emit(on_event, {"event": "cancelled", **cancel_res})
                    return cancel_res
                if not cmd or cmd.get("status") != "COMPLETED":
                    err = (cmd or {}).get("error") or "Image generation failed or timed out"
                    append_turn(db, thread_id=thread_id, role="system", provider_id="orchestrator", status="error", content=err)
                    fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err}
                    await self._emit(on_event, {"event": "failed", **fail})
                    return fail
                imported = cmd.get("imported_assets") or []
                imgs = [
                    {
                        "asset_id": a.get("asset_id"),
                        "url": a.get("asset_url") or a.get("url") or (f"/api/browser-bridge/assets/{a['asset_id']}/file" if a.get("asset_id") else ""),
                        "width": a.get("width"),
                        "height": a.get("height"),
                        "provider": a.get("provider_id") or img_pid,
                    }
                    for a in imported
                    if a.get("asset_id") or a.get("asset_url") or a.get("url")
                ]
                # Preserve remote/data fallback references if browser reported candidates whose disk import failed
                if not imgs and cmd.get("images"):
                    for cand in cmd.get("images") or []:
                        src_u = cand.get("sourceUrl") or ""
                        if src_u.startswith(("http://", "https://", "data:")):
                            imgs.append({
                                "asset_id": None,
                                "url": src_u,
                                "width": cand.get("width"),
                                "height": cand.get("height"),
                                "provider": cand.get("providerId") or img_pid,
                            })
                asst_meta["images"] = imgs
                assistant_content = f"Generated {len(imgs)} image(s) for: {user_message.strip()}"
                pid = (imgs[0].get("provider") if imgs else img_pid) or pid

        elif modality == "video":
            explicit_pid = (provider_id or "").strip()
            vid_pid = explicit_pid if explicit_pid in ("google_flow", "custom") else "google_flow"
            queued = execute_automated_video_generation(
                ExecuteVideoRequest(
                    provider_id=vid_pid,
                    prompt=user_message.strip(),
                    aspect_ratio=aspect_ratio,
                    camera_motion=camera_motion,
                    flow_project_id=flow_project_id,
                    flow_mode=flow_mode or "text_to_video",
                    outputs_count=outputs_count,
                    project_id=thread["project_id"],
                )
            )
            _track_thread_command(queued["command_id"])
            try:
                cmd = await state_manager.wait_for_command(queued["command_id"], timeout_seconds=210.0)
            finally:
                _untrack_thread_command(queued["command_id"])
            if cmd and (cmd.get("status") == "CANCELLED" or cmd.get("cancelled")):
                cancel_res = {"success": False, "cancelled": True, "thread_id": thread_id, "user_turn": user_turn, "error": "Stopped by user"}
                await self._emit(on_event, {"event": "cancelled", **cancel_res})
                return cancel_res
            if not cmd or cmd.get("status") != "COMPLETED":
                err = (cmd or {}).get("error") or "Video generation failed or timed out"
                append_turn(db, thread_id=thread_id, role="system", provider_id="orchestrator", status="error", content=err)
                fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err}
                await self._emit(on_event, {"event": "failed", **fail})
                return fail
            imported_vids = cmd.get("imported_videos") or []
            vids = [
                {
                    "asset_id": v.get("asset_id"),
                    "url": v.get("video_url") or (f"/api/browser-bridge/assets/{v['asset_id']}/video" if v.get("asset_id") else ""),
                    "width": v.get("width"),
                    "height": v.get("height"),
                    "duration": v.get("duration_seconds"),
                    "provider": v.get("provider_id") or vid_pid,
                }
                for v in imported_vids
                if v.get("asset_id") or v.get("video_url")
            ]
            asst_meta["videos"] = vids
            assistant_content = f"Generated {len(vids)} video(s) for: {user_message.strip()}"
            pid = (vids[0].get("provider") if vids else vid_pid) or pid

            if thumb_count > 0 and vids:
                vid_aid = vids[0].get("asset_id")
                if vid_aid:
                    try:
                        vid_path, _ = resolve_asset_file(vid_aid)
                        thumbs, thumb_summary, used_prompts, cancel_sig = await self._generate_video_thumbnails(
                            db=db,
                            thread_id=thread_id,
                            video_path=vid_path,
                            user_hint=user_message.strip(),
                            source_prompt=user_message.strip(),
                            count=thumb_count,
                            thumb_provider=thumb_provider or "gemini",
                            aspect_ratio=aspect_ratio,
                            thumb_style=thumb_style,
                            project_id=thread["project_id"],
                            custom_prompts=variation_prompts,
                            on_event=on_event,
                        )
                        if cancel_sig == "CANCELLED":
                            cancel_res = {"success": False, "cancelled": True, "thread_id": thread_id, "user_turn": user_turn, "error": "Stopped by user"}
                            await self._emit(on_event, {"event": "cancelled", **cancel_res})
                            return cancel_res
                        if thumbs:
                            asst_meta["images"] = thumbs
                            asst_meta["elaborated_prompts"] = used_prompts
                            assistant_content += f"\n\n**Thumbnail Analysis:** {thumb_summary}\nGenerated {len(thumbs)} thumbnail variation(s)."
                    except Exception as exc:
                        assistant_content += f"\n\n*(Thumbnail generation skipped: {exc})*"

        elif modality == "video_thumbnail":
            src_video_entry: Optional[Dict[str, Any]] = None
            src_prompt = user_message.strip()
            if source_path is not None:
                src_video_entry = user_attachments[0] if user_attachments else {"kind": "video", "asset_id": asset_id, "media_id": media_id}
            else:
                found = self._find_latest_video_in_thread(db, thread_id)
                if not found:
                    err = "No generated or attached video found in this thread to create a thumbnail from."
                    append_turn(db, thread_id=thread_id, role="system", provider_id="orchestrator", status="error", content=err)
                    fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err}
                    await self._emit(on_event, {"event": "failed", **fail})
                    return fail
                src_video_entry, source_path, orig_p = found
                if orig_p:
                    src_prompt = orig_p

            if not src_video_entry.get("url"):
                if src_video_entry.get("asset_id"):
                    src_video_entry["url"] = f"/api/browser-bridge/assets/{src_video_entry['asset_id']}/video"
                elif src_video_entry.get("media_id"):
                    src_video_entry["url"] = f"/api/chat/media/{src_video_entry['media_id']}"

            desired = thumb_count if thumb_count > 0 else max(1, min(outputs_count or 1, 6))
            chosen_prov = thumb_provider or (pid if pid in ("gemini", "chatgpt", "grok", "qwen", "google_flow", "meta_ai") else "gemini")
            thumbs, thumb_summary, used_prompts, cancel_sig = await self._generate_video_thumbnails(
                db=db,
                thread_id=thread_id,
                video_path=source_path,
                user_hint=user_message.strip(),
                source_prompt=src_prompt,
                count=desired,
                thumb_provider=chosen_prov,
                aspect_ratio=aspect_ratio,
                thumb_style=thumb_style,
                project_id=thread["project_id"],
                custom_prompts=variation_prompts,
                on_event=on_event,
            )
            if cancel_sig == "CANCELLED":
                cancel_res = {"success": False, "cancelled": True, "thread_id": thread_id, "user_turn": user_turn, "error": "Stopped by user"}
                await self._emit(on_event, {"event": "cancelled", **cancel_res})
                return cancel_res
            asst_meta["videos"] = [src_video_entry]
            asst_meta["images"] = thumbs
            asst_meta["thumbnail_for_video"] = True
            asst_meta["elaborated_prompts"] = used_prompts
            prompts_md = "\n".join(f"- **Prompt {i + 1}:** {p}" for i, p in enumerate(used_prompts[:len(thumbs) or len(used_prompts)]))
            assistant_content = (
                f"**Video Scene Analysis:** {thumb_summary}\n\n"
                f"Generated **{len(thumbs)}** thumbnail variation(s) paired with your video.\n\n"
                f"{prompts_md}"
            )
            pid = (thumbs[0].get("provider") if thumbs else chosen_prov) or pid

        elif modality in ("image_analysis", "video_analysis"):
            if source_path is None:
                raise ValueError(f"{modality} requires an attached image/video (media_id or asset_id)")
            inspect_mime = "image/png"
            telemetry: Dict[str, Any] = {}
            contact_sheet_info: Optional[Dict[str, Any]] = None

            if modality == "video_analysis":
                telemetry = analyze_video_metrics(source_path)
                sheet_bytes, frame_meta = build_video_contact_sheet(source_path, num_frames=4)
                contact_sheet_info = save_uploaded_media(
                    sheet_bytes, filename=f"sheet_{source_path.stem}.jpg", mime_type="image/jpeg"
                )
                b64 = base64.b64encode(sheet_bytes).decode("ascii")
                inspect_mime = "image/jpeg"
                analysis_prompt = (
                    f"{user_message.strip()}\n\n"
                    "This image is a chronological 2x2 storyboard grid of 4 evenly spaced frames from the video "
                    f"(duration={frame_meta.get('duration_s')}s, {frame_meta.get('width')}x{frame_meta.get('height')}, {frame_meta.get('fps')}fps). "
                    "Analyze visual continuity, subject consistency, framing, lighting, text/artifacts, and overall flow."
                )
                asst_meta["images"] = [{"url": contact_sheet_info["url"], "caption": "Extracted 4-frame video grid"}]
                asst_meta["video_telemetry"] = telemetry
            else:
                raw_img = source_path.read_bytes()
                b64 = base64.b64encode(raw_img).decode("ascii")
                ext = source_path.suffix.lower()
                inspect_mime = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/webp" if ext == ".webp" else "image/png"
                analysis_prompt = user_message.strip()

            vision_text = ""
            verdict = ""
            defects: List[str] = []
            if pid == "ollama":
                ok, vision_text, err = await ollama_vision_inspect(
                    image_base64=b64, mime_type=inspect_mime, prompt=analysis_prompt, timeout_seconds=self._timeout_seconds
                )
                if not ok:
                    append_turn(db, thread_id=thread_id, role="system", provider_id="ollama", status="error", content=err or "Ollama vision failed")
                    fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err or "Ollama vision failed"}
                    await self._emit(on_event, {"event": "failed", **fail})
                    return fail
            else:
                vision_pid = pid if pid in ("chatgpt", "gemini", "claude", "perplexity", "deepseek", "grok", "qwen") else "auto"
                queued = queue_vision_inspection(
                    InspectImageRequest(
                        provider_id=vision_pid,
                        asset_id=asset_id,
                        image_base64=b64,
                        image_mime_type=inspect_mime,
                        prompt=analysis_prompt,
                        project_id=thread["project_id"],
                    )
                )
                _track_thread_command(queued["command_id"])
                try:
                    cmd = await state_manager.wait_for_command(queued["command_id"], timeout_seconds=130.0)
                finally:
                    _untrack_thread_command(queued["command_id"])
                if cmd and (cmd.get("status") == "CANCELLED" or cmd.get("cancelled")):
                    cancel_res = {"success": False, "cancelled": True, "thread_id": thread_id, "user_turn": user_turn, "error": "Stopped by user"}
                    await self._emit(on_event, {"event": "cancelled", **cancel_res})
                    return cancel_res
                if not cmd or cmd.get("status") != "COMPLETED":
                    err = (cmd or {}).get("error") or "Vision inspection failed or timed out"
                    append_turn(db, thread_id=thread_id, role="system", provider_id="orchestrator", status="error", content=err)
                    fail = {"success": False, "thread_id": thread_id, "user_turn": user_turn, "error": err}
                    await self._emit(on_event, {"event": "failed", **fail})
                    return fail
                vision_text = (cmd.get("text") or cmd.get("markdown") or "").strip()
                verdict = str(cmd.get("verdict") or "")
                defects = list(cmd.get("defects") or [])
                pid = cmd.get("providerId") or vision_pid

            if telemetry and telemetry.get("measured"):
                obs = "\n".join(f"- {o}" for o in (telemetry.get("observations") or []))
                m = telemetry.get("metrics") or {}
                metric_line = (
                    f"Clip Verdict: **{telemetry.get('verdict')}** | Duration: {m.get('seconds', '?')}s | "
                    f"Zoom: {m.get('camera_zoom_pct', '?')}% | Audio: {m.get('has_audio', False)}"
                )
                assistant_content = f"### Vision & Frame Analysis\n{vision_text}\n\n### Signal Measurements\n{metric_line}\n{obs}"
            else:
                assistant_content = vision_text
            if verdict:
                asst_meta["verdict"] = verdict
                asst_meta["defects"] = defects

        latency_ms = int((time.monotonic() - started) * 1000)
        asst_turn = append_turn(
            db,
            thread_id=thread_id,
            role="assistant",
            provider_id=pid,
            status="ok",
            latency_ms=latency_ms,
            content=assistant_content,
            metadata=asst_meta,
        )
        try:
            payload = {
                "success": True,
                "thread_id": thread_id,
                "user_turn": user_turn,
                "assistant_turn": asst_turn,
                "capsule": get_capsule(db, thread_id),
                "provider_used": pid,
                "compile_mode": modality,
                "agent_role": turn_agent.get("role"),
                "agent_title": turn_agent.get("title"),
                "failover_count": 0,
                "attempts": [{"provider_id": pid, "mode": modality, "success": True, "latency_ms": latency_ms}],
            }
            await self._emit(on_event, {"event": "completed", **payload})
            return payload
        finally:
            clear_live_chat_agent(thread_id)

    async def ask_second_opinion(
        self,
        db: Session,
        *,
        thread_id: str,
        target_provider: str,
        question: str = "",
        switch_active: bool = False,
        on_event: Optional[EventCallback] = None,
    ) -> Dict[str, Any]:
        """Ask another provider (e.g. Claude or Gemini) for a synced critique stored in the same thread."""
    async def ask_second_opinion(
        self,
        db: Session,
        *,
        thread_id: str,
        target_provider: str,
        question: str = "",
        switch_active: bool = False,
        on_event: Optional[EventCallback] = None,
    ) -> Dict[str, Any]:
        """Ask another provider (e.g. Claude or Gemini) for a synced critique stored in the same thread."""
        thread = get_thread(db, thread_id)
        if thread is None:
            raise KeyError(f"Unknown chat thread: {thread_id}")

        prompt_text = (question or "").strip() or (
            f"Review the latest architecture/proposal in this session as an independent {target_provider.upper()} peer reviewer. "
            "Point out hidden failure modes, edge cases, simpler alternatives, and confirm what already looks solid."
        )
        return await self.send_message(
            db,
            thread_id=thread_id,
            user_message=f"[2ND OPINION REQUEST -> {target_provider.upper()}] {prompt_text}",
            provider_id=target_provider,
            auto_failover=False,
            switch_active_on_failover=switch_active,
            on_event=on_event,
        )

    async def broadcast_compare(
        self,
        db: Session,
        *,
        thread_id: str,
        user_message: str,
        providers: List[str],
        on_event: Optional[EventCallback] = None,
    ) -> Dict[str, Any]:
        """Send one prompt with individualized Capsule/Delta context to multiple providers concurrently."""
        thread = get_thread(db, thread_id)
        if thread is None:
            raise KeyError(f"Unknown chat thread: {thread_id}")

        tok = _CURRENT_THREAD_ID.set(thread_id)
        try:
            clean_providers = [p.strip() for p in providers if p and p.strip()]
            return await self._broadcast_compare_impl(
                db,
                thread=thread,
                user_message=user_message,
                clean_providers=clean_providers,
                on_event=on_event,
            )
        finally:
            cancel_thread_commands(thread_id)
            _CURRENT_THREAD_ID.reset(tok)

    async def _broadcast_compare_impl(
        self,
        db: Session,
        *,
        thread: Dict[str, Any],
        user_message: str,
        clean_providers: List[str],
        on_event: Optional[EventCallback] = None,
    ) -> Dict[str, Any]:
        thread_id = thread["id"]
        if not clean_providers:
            raise ValueError("At least one target provider must be specified")

        user_turn = append_turn(
            db,
            thread_id=thread_id,
            role="user",
            provider_id="owner",
            content=user_message.strip(),
            metadata={"broadcast_targets": clean_providers},
        )
        await self._emit(on_event, {"event": "user_turn_saved", "turn": user_turn})

        # Compile each provider's context deterministically before parallel dispatch (DB Session is not thread-safe)
        compiled_map: Dict[str, CompiledPrompt] = {}
        tab_urls: Dict[str, str] = {}
        for pid in clean_providers:
            turl = _current_tab_url(pid)
            tab_urls[pid] = turl
            compiled_map[pid] = compile_prompt_for_provider(
                db,
                thread_id=thread_id,
                target_provider=pid,
                user_message=user_message.strip(),
                current_tab_url=turl,
                exclude_turn_id=user_turn["id"],
                include_delta_hint=False,
            )

        async def _run_one(pid: str) -> ProviderCallResult:
            await self._emit(
                on_event,
                {"event": "dispatching", "provider_id": pid, "compile_mode": compiled_map[pid].mode},
            )
            return await self._dispatch(
                pid,
                compiled_map[pid].compiled_text,
                thread["project_id"],
                False,
                self._timeout_seconds,
            )

        raw_results = await asyncio.gather(*(_run_one(pid) for pid in clean_providers))
        saved_responses: List[Dict[str, Any]] = []
        for res in raw_results:
            pid = res.provider_id
            if res.success and res.text:
                clean_text, delta = extract_state_delta(res.text)
                turn = append_turn(
                    db,
                    thread_id=thread_id,
                    role="assistant",
                    provider_id=pid,
                    model_label=res.model_label,
                    external_session_url=res.tab_url or tab_urls[pid],
                    status="ok",
                    latency_ms=res.latency_ms,
                    content=clean_text,
                    metadata={"compile_mode": compiled_map[pid].mode, "broadcast": True},
                )
                update_provider_cursor(
                    db,
                    thread_id=thread_id,
                    provider_id=pid,
                    tab_url=res.tab_url or tab_urls[pid],
                    last_synced_seq=turn["seq"],
                )
                if delta:
                    apply_state_delta(db, thread_id, delta, last_turn_seq=turn["seq"], provider_id=pid)
                saved_responses.append({"provider_id": pid, "success": True, "turn": turn, "compile_mode": compiled_map[pid].mode})
            else:
                if res.rate_limited or res.http_status == 429:
                    set_provider_cooldown(
                        db,
                        thread_id=thread_id,
                        provider_id=pid,
                        retry_after_seconds=res.retry_after_seconds or 300,
                        reason=res.error or "rate_limited",
                    )
                saved_responses.append(
                    {
                        "provider_id": pid,
                        "success": False,
                        "rate_limited": res.rate_limited,
                        "error": res.error or "failed",
                    }
                )

        payload = {
            "success": any(r["success"] for r in saved_responses),
            "thread_id": thread_id,
            "user_turn": user_turn,
            "responses": saved_responses,
            "capsule": get_capsule(db, thread_id),
        }
        await self._emit(on_event, {"event": "completed", **payload})
        return payload
