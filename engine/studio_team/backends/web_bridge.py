"""WebBridge backend: queries frontier models (ChatGPT, Gemini, Meta AI) via the Universal Browser Bridge.

Provides zero-cloud-token and zero-VRAM natural language and screenplay generation
through the user's active Chrome browser sessions.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from decimal import Decimal
from typing import Optional

from engine.studio_team.json_extract import extract_json, strip_think
from engine.studio_team.schemas import (
    Backend,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainResult,
    BrainSchemaError,
    BrainTarget,
)

log = logging.getLogger("panelflow.studio_team.backends.web_bridge")

_TEXT_PORTAL_PRIORITY = (
    "chatgpt",
    "gemini",
    "claude",
    "perplexity",
    "deepseek",
    "grok",
    "qwen",
    "meta_ai",
)


def _pick_active_text_provider(providers_map: dict, now: float) -> str:
    """Choose the best open, non-cooldown text-capable browser portal when target is 'auto'."""
    for pid in _TEXT_PORTAL_PRIORITY:
        pdata = providers_map.get(pid)
        if not isinstance(pdata, dict):
            continue
        if not pdata.get("isOpen"):
            continue
        cd = pdata.get("cooldownUntil")
        if isinstance(cd, (int, float)) and cd > now:
            continue
        if pdata.get("authState") == "unauthenticated":
            continue
        return pid
    return "auto"


class WebBridgeBackend:
    """Dispatches text and screenplay queries to frontier web sessions via the Browser Bridge."""

    def __init__(self, timeout_seconds: float = 145.0) -> None:
        self.timeout_seconds = timeout_seconds

    async def complete(
        self,
        target: BrainTarget,
        profile: BrainProfile,
        req: BrainRequest,
    ) -> BrainResult:
        """Execute a text query via the Browser Bridge command queue and await extension scraping."""
        from engine.api.routers.browser_bridge import (
            ExecuteTextRequest,
            execute_automated_text_generation,
            state_manager,
        )

        started = time.monotonic()
        provider = (target.model or "auto").lower().strip()

        # Normalize common provider model names
        if provider in ("gpt-4o", "chatgpt-4o", "openai", "gpt4", "chatgpt"):
            provider = "chatgpt"
        elif provider in ("claude", "claude-3-5", "claude-sonnet", "anthropic"):
            provider = "claude"
        elif provider in ("gemini-pro", "gemini-2.0", "google", "gemini_pro", "gemini"):
            provider = "gemini"
        elif provider in ("perplexity", "pplx", "sonar"):
            provider = "perplexity"
        elif provider in ("deepseek", "deepseek-r1", "deepseek-v3", "deepseek-chat"):
            provider = "deepseek"
        elif provider in ("grok", "xai", "grok-3"):
            provider = "grok"
        elif provider in ("qwen", "qwen3", "tongyi", "chat-qwen"):
            provider = "qwen"
        elif provider in ("llama", "meta", "imagine", "meta_ai"):
            provider = "meta_ai"
        elif provider != "auto":
            provider = "auto"

        if provider == "auto":
            provider = _pick_active_text_provider(state_manager.providers, time.time())
        else:
            cd = state_manager.providers.get(provider, {}).get("cooldownUntil")
            if isinstance(cd, (int, float)) and cd > time.time():
                raise BrainError(f"HTTP 429 rate limited: {provider} in cooldown")

        effective_prompt = req.prompt
        if req.system:
            effective_prompt = f"SYSTEM INSTRUCTIONS:\n{req.system}\n\nUSER TASK:\n{effective_prompt}"
        if req.output_schema is not None and "json" not in effective_prompt.lower():
            effective_prompt += (
                "\n\nReturn ONLY one valid JSON object matching this schema:\n"
                + json.dumps(req.output_schema, ensure_ascii=False)
            )

        try:
            from engine.studio_team.viral.bridge_client import (  # noqa: PLC0415
                execute_bridge_text,
                extract_clean_bridge_text,
                should_proxy_http,
            )

            if should_proxy_http():
                cmd = await execute_bridge_text(
                    effective_prompt,
                    provider=provider,
                    system_persona=req.agent_id or "screenwriter",
                    project_id="studio_team",
                    timeout_s=min(self.timeout_seconds, float(req.timeout_seconds)),
                )
            else:
                ext_active = (time.time() - state_manager.extension_active_timestamp) < 20.0
                wait_timeout = (
                    min(self.timeout_seconds, float(req.timeout_seconds))
                    if ext_active
                    else min(self.timeout_seconds, 4.0)
                )

                text_req = ExecuteTextRequest(
                    provider_id=provider,
                    prompt=effective_prompt,
                    system_persona=req.agent_id or "screenwriter",
                    project_id="studio_team",
                )

                res = execute_automated_text_generation(text_req)
                cmd_id = res.get("command_id")
                if not cmd_id:
                    raise BrainError("failed to queue browser bridge text command")

                try:
                    from engine.memory.orchestrator import _track_thread_command, _untrack_thread_command  # noqa: PLC0415

                    _track_thread_command(cmd_id)
                except Exception:
                    _untrack_thread_command = None  # type: ignore[assignment]
                try:
                    cmd = await state_manager.wait_for_command(cmd_id, timeout_seconds=wait_timeout)
                except asyncio.CancelledError:
                    state_manager.cancel_command(cmd_id)
                    raise
                finally:
                    if _untrack_thread_command is not None:
                        _untrack_thread_command(cmd_id)
                if cmd and (cmd.get("status") == "CANCELLED" or cmd.get("cancelled")):
                    raise BrainError("Stopped by user")
                if cmd and cmd.get("status") == "FAILED":
                    err = cmd.get("error") or "browser bridge text generation failed"
                    if cmd.get("rate_limited") or cmd.get("http_status") == 429:
                        raise BrainError(f"HTTP 429 rate limited ({provider}): {err}")
                    raise BrainError(f"WebBridge error: {err}")

                if not cmd or cmd.get("status") != "COMPLETED":
                    state_manager.cancel_command(cmd_id)
                    reason = "extension inactive" if not ext_active else f"timeout ({wait_timeout:.1f}s)"
                    raise BrainError(f"WebBridge unavailable ({reason}): browser tab did not complete in time")

            if cmd and cmd.get("status") == "FAILED":
                err = cmd.get("error") or "browser bridge text generation failed"
                if cmd.get("rate_limited") or cmd.get("http_status") == 429:
                    raise BrainError(f"HTTP 429 rate limited ({provider}): {err}")
                raise BrainError(f"WebBridge error: {err}")

            raw_text = extract_clean_bridge_text(cmd)

            text = strip_think(raw_text).strip()
            if not text:
                raise BrainError("empty text response from browser bridge")

            data: Optional[dict] = None
            if req.output_schema is not None:
                data = extract_json(text)
                if data is None:
                    raise BrainSchemaError("browser bridge model output was not a valid JSON object")

            latency_ms = int((time.monotonic() - started) * 1000)
            tokens_in = max(1, len(req.prompt) // 4)
            tokens_out = max(1, len(text) // 4)

            used_model = (
                cmd.get("providerId")
                if (target.model in (None, "", "auto") and cmd.get("providerId"))
                else (target.model or f"web_{provider}")
            )
            return BrainResult(
                text=text,
                data=data,
                backend=Backend.WEB_BRIDGE,
                model=str(used_model),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost_usd=Decimal("0.0"),  # Free web session tier
                latency_ms=latency_ms,
            )

        except BrainError:
            raise
        except Exception as exc:
            log.exception("WebBridge completion unexpected failure: %s", exc)
            raise BrainError(f"WebBridge error ({type(exc).__name__})") from exc


def web_bridge_backend(timeout_seconds: float = 145.0) -> WebBridgeBackend:
    """Factory for WebBridgeBackend."""
    return WebBridgeBackend(timeout_seconds=timeout_seconds)
