"""OpenAI-compatible chat backend: serves local Ollama and any gateway (OpenRouter, LM Studio, Groq ...).

Error messages raised from here are sanitized by construction: only an exception class name or an HTTP
status code, never a response body, request body, prompt, system text or the API key.
"""
from __future__ import annotations

import asyncio
import re
import time
from decimal import Decimal
from typing import Optional
from urllib.parse import urlparse

import httpx

from engine.studio_team.json_extract import extract_json, strip_think
from engine.studio_team.stores import _is_loopback_endpoint
from engine.studio_team.schemas import (
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainResult,
    BrainSchemaError,
    BrainTarget,
)

OLLAMA_BASE_URL = "http://127.0.0.1:11434/v1"

_BAD_URL_CHARS = re.compile(r"[\s\\\x00-\x1f\x7f]")
_KEY_OK = re.compile(r"[\x21-\x7e]+")  # printable ASCII, no whitespace
_FINISH_REASONS = frozenset({"stop", "length", "tool_calls", "content_filter"})


def _new_client() -> httpx.AsyncClient:
    # Redirects are never followed (httpx default): a redirect would carry the bearer key elsewhere.
    return httpx.AsyncClient(timeout=None)


def _validate_base_url(base_url: str) -> str:
    # urlparse and browsers disagree about "\" (http://evil.com\@localhost/), so refuse it outright.
    if not isinstance(base_url, str) or not base_url or _BAD_URL_CHARS.search(base_url):
        raise ValueError("base_url must not be empty or contain whitespace, control characters or backslashes")
    try:
        parsed = urlparse(base_url)
        host = parsed.hostname
        parsed.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        raise ValueError("base_url is not a valid URL") from None
    if parsed.scheme not in ("http", "https"):
        raise ValueError("base_url scheme must be http or https")
    if not host:
        raise ValueError("base_url has no host")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("base_url must not contain credentials")
    if parsed.query or parsed.fragment or parsed.params:
        raise ValueError("base_url must not contain a query, fragment or parameters")
    return base_url.rstrip("/")


def _http_error(status: int) -> BrainError:
    if status in (401, 403):
        return BrainError(f"HTTP {status} authentication failed")
    if status == 404:
        return BrainError("HTTP 404 model not found")
    if status == 429:
        return BrainError("HTTP 429 rate limited")
    if status >= 500:
        return BrainError(f"HTTP {status} backend server error")
    return BrainError(f"HTTP {status} request rejected")


class OpenAICompatBackend:
    def __init__(
        self,
        base_url: str,
        api_key: Optional[str] = None,
        client: Optional[httpx.AsyncClient] = None,
    ):
        self._base_url = _validate_base_url(base_url)
        if api_key is not None and (not isinstance(api_key, str) or not _KEY_OK.fullmatch(api_key or "x")):
            raise ValueError("api_key must be printable ASCII without whitespace")
        self._api_key = api_key or None
        # A bearer key must not travel in clear text to another machine.
        if self._api_key and urlparse(self._base_url).scheme != "https" and not _is_loopback_endpoint(self._base_url):
            raise ValueError("an API key is only sent over https (or to this computer)")
        # An injected client (tests, the provider test endpoint) belongs to the caller and is never closed here.
        # Without one, each complete() call builds its own client and closes it again: an httpx client and its
        # connection pool are bound to one event loop and one thread, and callers reach this backend through
        # many asyncio.run() calls on different threads.
        self._client = client

    def __repr__(self) -> str:  # never show the key
        return f"OpenAICompatBackend(base_url={self._base_url!r})"

    async def complete(self, target: BrainTarget, profile: BrainProfile, req: BrainRequest) -> BrainResult:
        # Every BrainError below is raised OUTSIDE any except block, so __cause__ and __context__ stay
        # None: the httpx exceptions hold the request (and its Authorization header) and must not chain.
        timeout = float(req.timeout_seconds)
        failure: Optional[str] = None
        response: Optional[httpx.Response] = None
        started = time.monotonic()
        client = self._client
        owned = client is None
        if client is None:
            client = _new_client()
        try:
            messages = []
            if req.system:
                messages.append({"role": "system", "content": req.system})
            messages.append({"role": "user", "content": req.prompt})
            payload: dict = {
                "model": target.model,
                "messages": messages,
                "max_tokens": req.max_tokens or profile.max_tokens,
                "temperature": req.temperature,
                "stream": False,
            }
            if req.output_schema is not None:
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "out", "schema": req.output_schema},
                }
            headers = {"Content-Type": "application/json"}
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
            if (urlparse(self._base_url).hostname or "").lower().endswith("openrouter.ai"):
                headers["HTTP-Referer"] = "https://panelflow.local"
                headers["X-Title"] = "PanelFlow Studio"
            response = await asyncio.wait_for(
                client.post(
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=timeout,
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            failure = f"request timed out after {req.timeout_seconds}s (TimeoutError)"
        except httpx.TimeoutException as exc:
            failure = f"request timed out ({type(exc).__name__})"
        except httpx.TransportError as exc:
            failure = f"backend unreachable ({type(exc).__name__})"
        except Exception as exc:  # noqa: BLE001 - any other build/send failure, class name only
            failure = f"request failed ({type(exc).__name__})"
        finally:
            if owned:
                try:
                    await client.aclose()
                except Exception:  # noqa: BLE001 - a failed close must not hide the answer; CancelledError still passes
                    pass
        if failure is not None or response is None:
            raise BrainError(failure or "request failed")
        latency_ms = int((time.monotonic() - started) * 1000)

        if response.status_code != 200:
            raise _http_error(response.status_code)

        parsed: Optional[tuple] = None
        try:
            body = response.json()
            choice = body["choices"][0]
            content = choice["message"].get("content")
            raw_text = content if isinstance(content, str) else ""
            reason = choice.get("finish_reason")
            finish = reason if reason in _FINISH_REASONS else ("other" if reason is not None else None)
            usage = body.get("usage") or {}
            parsed = (raw_text, finish, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            parsed = None
        if parsed is None:
            raise BrainError("malformed response from backend")
        raw_text, finish, tokens_in, tokens_out = parsed

        text = strip_think(raw_text)
        if not text:
            raise BrainError(f"empty completion (finish_reason={finish or 'other'})")
        if finish == "length":
            raise BrainError("completion truncated at max_tokens")

        data: Optional[dict] = None
        if req.output_schema is not None:
            data = extract_json(text)
            if data is None:
                raise BrainSchemaError("model output was not a JSON object")

        return BrainResult(
            text=text,
            data=data,
            backend=target.backend,
            model=target.model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=Decimal("0"),
            latency_ms=latency_ms,
        )


def ollama_backend(client: Optional[httpx.AsyncClient] = None) -> OpenAICompatBackend:
    """Local Ollama through its OpenAI-compatible endpoint (no key)."""
    return OpenAICompatBackend(OLLAMA_BASE_URL, None, client)
