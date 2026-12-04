"""Antigravity Python SDK (`google.antigravity`) agent factory & tool runner for the Researcher Agent."""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import tempfile
from typing import Any, AsyncContextManager, Callable, Dict, List, Optional, Sequence, Tuple

from engine.studio_team.backends.sdk import GEMINI_SECRET_REF
from engine.studio_team.json_extract import extract_json, strip_think
from engine.studio_team.secret_store import SecretStore

log = logging.getLogger("panelflow.studio_team.viral.researcher_sdk")

AgentFactory = Callable[[Any], AsyncContextManager[Any]]


def _resolve_gemini_sdk_key(secrets: Optional[SecretStore] = None) -> str:
    env_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if env_key:
        return env_key
    try:
        st = secrets or SecretStore()
        return (st.get(GEMINI_SECRET_REF) or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def build_antigravity_researcher_config(
    *,
    system_instructions: str,
    workspace: str,
    python_tools: Sequence[Callable[..., Any]] = (),
    response_schema: Optional[Dict[str, Any]] = None,
    secrets: Optional[SecretStore] = None,
    ollama_base_url: str = "http://127.0.0.1:11434/v1",
    ollama_model: str = "qwen3.5:9b",
    gemini_model: str = "gemini-2.5-flash",
    compaction_token_threshold: int = 12000,
    max_output_tokens: int = 8192,
) -> Tuple[Any, str]:
    """Construct either `LocalAgentConfig` (Gemini SDK key) or `LocalOpenAIAgentConfig` (Ollama)."""
    import google.antigravity as ag
    from google.antigravity.hooks import policy

    gemini_key = _resolve_gemini_sdk_key(secrets)
    common_kwargs: Dict[str, Any] = {
        "system_instructions": system_instructions,
        "capabilities": ag.CapabilitiesConfig(enabled_tools=[], enable_subagents=False),
        "tools": list(python_tools),
        "policies": policy.workspace_only([workspace]),
        "mcp_servers": [],
        "workspaces": [workspace],
        "response_schema": response_schema,
        "compaction_config": ag.CompactionConfig(token_threshold=compaction_token_threshold),
        "budget_config": ag.types.BudgetConfig(max_output_tokens=max_output_tokens),
    }

    if gemini_key:
        cfg = ag.LocalAgentConfig(
            **common_kwargs,
            model=gemini_model,
            api_key=gemini_key,
            vertex=False,
        )
        return cfg, f"antigravity:sdk:{gemini_model}"

    cfg = ag.LocalOpenAIAgentConfig(
        **common_kwargs,
        model=ollama_model,
        base_url=ollama_base_url,
    )
    return cfg, f"antigravity:local_openai:{ollama_model}"


async def _call_ollama_direct_json(
    *,
    prompt: str,
    system_instructions: str,
    response_schema: Optional[Dict[str, Any]] = None,
    ollama_chat_url: str = "http://127.0.0.1:11434/api/chat",
    ollama_model: str = "qwen3.5:9b",
    timeout_seconds: float = 45.0,
    transport: Optional[Any] = None,
) -> Tuple[Optional[Dict[str, Any]], str, str]:
    """Call local Ollama /api/chat with `think: false` and structured `format`, bypassing slow Go tool wrappers."""
    import httpx

    if transport is None:
        from engine.memory.orchestrator import ensure_ollama_running

        await ensure_ollama_running()

    payload: Dict[str, Any] = {
        "model": ollama_model,
        "messages": [
            {"role": "system", "content": system_instructions},
            {"role": "user", "content": prompt},
        ],
        "think": False,
        "stream": False,
        "format": response_schema if isinstance(response_schema, dict) else "json",
        "options": {"temperature": 0.2},
    }
    try:
        client_kwargs: Dict[str, Any] = {"timeout": timeout_seconds}
        if transport is not None:
            client_kwargs["transport"] = transport
        async with httpx.AsyncClient(**client_kwargs) as client:
            resp = await asyncio.wait_for(client.post(ollama_chat_url, json=payload), timeout=timeout_seconds)
        if resp.status_code != 200:
            log.info("Direct Ollama compression HTTP %s", resp.status_code)
            return None, f"fallback_from:HTTP_{resp.status_code}", ""
        data = resp.json()
        raw = str((data.get("message") or {}).get("content") or "").strip()
        cleaned = strip_think(raw)
        parsed = extract_json(cleaned) if cleaned else None
        return parsed if isinstance(parsed, dict) else None, f"ollama:direct:{ollama_model}", cleaned
    except Exception as exc:  # noqa: BLE001
        log.info("Direct Ollama step fallback (%s): %s", type(exc).__name__, exc)
        return None, f"fallback_from:{type(exc).__name__}", ""


async def run_antigravity_research_step(
    *,
    prompt: str,
    system_instructions: str,
    python_tools: Sequence[Callable[..., Any]] = (),
    response_schema: Optional[Dict[str, Any]] = None,
    agent_factory: Optional[AgentFactory] = None,
    timeout_seconds: float = 95.0,
) -> Tuple[Optional[Dict[str, Any]], str, str]:
    """Execute one bounded local Ollama (`/api/chat`, `think: false`) or Antigravity Gemini SDK turn."""
    # Bypass google.antigravity's FinishToolConverter wrapper for local qwen3.5:9b unless custom agent_factory/Gemini key is used
    if agent_factory is None and not _resolve_gemini_sdk_key():
        return await _call_ollama_direct_json(
            prompt=prompt,
            system_instructions=system_instructions,
            response_schema=response_schema,
            timeout_seconds=min(float(timeout_seconds), 45.0),
        )

    import google.antigravity as ag

    factory: AgentFactory = agent_factory or (lambda cfg: ag.Agent(cfg))
    workspace = tempfile.mkdtemp(prefix="panelflow-researcher-")
    try:
        config, runtime_label = build_antigravity_researcher_config(
            system_instructions=system_instructions,
            workspace=workspace,
            python_tools=python_tools,
            response_schema=response_schema,
        )

        async def _exec() -> str:
            async with factory(config) as agent:
                resp = await agent.chat(prompt)
                return await resp.text()

        raw = await asyncio.wait_for(_exec(), timeout=timeout_seconds)
        cleaned = strip_think(raw if isinstance(raw, str) else "")
        parsed = extract_json(cleaned) if cleaned else None
        return parsed if isinstance(parsed, dict) else None, runtime_label, cleaned
    except Exception as exc:  # noqa: BLE001
        log.info("Antigravity researcher step fallback (%s): %s", type(exc).__name__, exc)
        return None, f"fallback_from:{type(exc).__name__}", ""
    finally:
        shutil.rmtree(workspace, ignore_errors=True)
