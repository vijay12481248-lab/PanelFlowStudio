"""Auto-detection & unified key configuration for CLI subscriptions, Free LLM APIs, and custom gateways."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from engine.studio_team.backends.agy import inspect_agy_cli
from engine.studio_team.backends.opencode import inspect_opencode_cli
from engine.studio_team.stores import ProviderEntry, _credential_ref, _is_loopback_endpoint

UNIFIED_SECRET_REF = "unified:api_key"

PROVIDER_PRESETS: Dict[str, Dict[str, Any]] = {
    "freellmapi_local": {
        "provider_id": "freellmapi",
        "label": "Free LLM API (Local Proxy :3001)",
        "kind": "openai_compatible",
        "endpoint": "http://localhost:3001/v1",
        "default_model": "auto",
        "models": [
            "auto",
            "fusion",
            "claude-sonnet-4-5",
            "claude-opus-4-5",
            "gemini-2.5-flash",
            "gemini-3-flash-preview",
            "deepseek-r1-distill-qwen-32b",
        ],
    },
    "openrouter_free": {
        "provider_id": "openrouter",
        "label": "OpenRouter (475+ Models · Free & Paid)",
        "kind": "openrouter",
        "endpoint": "https://openrouter.ai/api/v1",
        "default_model": "openrouter/auto",
        "models": [
            "openrouter/auto",
            "openrouter/free",
            "google/gemini-4-hydrogen",
            "google/gemma-4-31b-it:free",
            "nvidia/nemotron-3.5-super-vl:free",
            "nvidia/nemotron-3.5-lightning:free",
        ],
    },
    "opencode_go": {
        "provider_id": "opencode_go",
        "label": "OpenCode Go Subscription (opencode.ai/zen/go/v1)",
        "kind": "openai_compatible",
        "endpoint": "https://opencode.ai/zen/go/v1",
        "default_model": "gemini-4-argon",
        "models": [
            "gemini-4-argon",
            "deepseek-v4-pro",
            "deepseek-v4.1-flash",
            "qwen4-max",
            "qwen3.8-max",
            "glm-5.4",
            "kimi-k3.1-pro",
            "grok-4.7",
            "claude-haiku-5-5",
        ],
    },
    "groq_free": {
        "provider_id": "groq",
        "label": "Groq (Fast Free Tier)",
        "kind": "openai_compatible",
        "endpoint": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "models": ["llama-3.3-70b-versatile", "qwen-qwq-32b", "deepseek-r1-distill-llama-70b"],
    },
    "opencode_zen": {
        "provider_id": "opencode_zen",
        "label": "OpenCode Zen Gateway",
        "kind": "openai_compatible",
        "endpoint": "https://opencode.ai/zen/v1",
        "default_model": "big-pickle",
        "models": ["big-pickle", "glm-4.7-free", "kimi-k2.5-free"],
    },
    "custom_openai": {
        "provider_id": "custom_gateway",
        "label": "Custom OpenAI-Compatible Endpoint",
        "kind": "openai_compatible",
        "endpoint": "http://127.0.0.1:4000/v1",
        "default_model": "default",
        "models": ["default"],
    },
}


def _safe_read_cloud_config() -> dict:
    from engine.config.settings import settings  # noqa: PLC0415

    cfg_path = Path(settings.app_data_dir) / "config" / "cloud_llm_config.json"
    if not cfg_path.is_file():
        return {}
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def safe_cloud_config_view() -> dict:
    """Return non-secret view of global Cloud / Free LLM config."""
    raw = _safe_read_cloud_config()
    return {
        "provider_type": str(raw.get("provider_type") or "openrouter"),
        "endpoint_url": str(raw.get("endpoint_url") or "https://openrouter.ai/api/v1"),
        "model_name": str(raw.get("model_name") or ""),
        "has_api_key": bool(str(raw.get("api_key") or "").strip()),
        "is_active": bool(raw.get("is_active", False)),
        "custom_models": list(raw.get("custom_models") or [])[:20],
    }


def save_cloud_llm_config_sync(
    *,
    provider_type: str,
    endpoint_url: str,
    model_name: str,
    api_key: Optional[str] = None,
    custom_models: Optional[List[str]] = None,
) -> None:
    """Persist unified provider config into ``cloud_llm_config.json`` atomically."""
    from engine.config.settings import settings  # noqa: PLC0415

    cfg_path = Path(settings.app_data_dir) / "config" / "cloud_llm_config.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    existing = _safe_read_cloud_config()
    payload = {
        "provider_type": provider_type,
        "endpoint_url": endpoint_url,
        "api_key": api_key if api_key is not None else str(existing.get("api_key") or ""),
        "model_name": model_name or str(existing.get("model_name") or "auto"),
        "custom_models": custom_models if custom_models is not None else list(existing.get("custom_models") or []),
        "is_active": True,
    }
    fd, tmp = tempfile.mkstemp(prefix="cloud_llm.", suffix=".tmp", dir=str(cfg_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, cfg_path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def auto_configure_environment(services: Any, *, force_enable: bool = False) -> Dict[str, Any]:
    """Detect signed-in CLI subscriptions (`agy`, `opencode`) and FreeLLMAPI / OpenCode gateways cleanly."""
    changes: List[str] = []

    agy_info = inspect_agy_cli(include_models=force_enable, include_usage=False)
    if agy_info.get("installed") and agy_info.get("signed_in_profile"):
        if force_enable or not services.settings.has_settings_file():
            if not services.settings.agy_enabled:
                services.settings.set_agy_enabled(True)
                changes.append("Enabled Antigravity CLI subscription")
            models = agy_info.get("models") or []
            if models and isinstance(models[0], dict) and models[0].get("id"):
                cur_m = services.settings.agy_model
                known_ids = {m.get("id") for m in models if isinstance(m, dict)}
                if cur_m not in known_ids:
                    services.settings.set_agy_model(str(models[0]["id"]))

    oc_info = inspect_opencode_cli(include_models=force_enable)
    if oc_info.get("installed") and (oc_info.get("auth_configured") or oc_info.get("configured_providers")):
        if force_enable or not services.settings.has_settings_file():
            if not services.settings.opencode_enabled:
                services.settings.set_opencode_enabled(True)
                changes.append("Enabled OpenCode CLI subscription")
        oc_models = [m.get("id") for m in (oc_info.get("models") or []) if isinstance(m, dict) and m.get("id")]
        if oc_models:
            cur_oc = services.settings.opencode_model
            if (force_enable or cur_oc.startswith("freellmapi/")) and cur_oc not in oc_models:
                services.settings.set_opencode_model(str(oc_models[0]))

    # Sync configured OpenCode custom providers (e.g. freellmapi) into ProviderStore
    for pcfg in oc_info.get("configured_providers") or []:
        pid = str(pcfg.get("id") or "").strip()
        ep = str(pcfg.get("base_url") or "").strip()
        if not pid or not ep:
            continue
        parsed = urlparse(ep)
        if parsed.scheme not in ("http", "https"):
            continue
        is_loc = _is_loopback_endpoint(ep)
        existing = services.providers.get(pid)
        preset_models = list(PROVIDER_PRESETS.get("freellmapi_local", {}).get("models", [])) if pid == "freellmapi" else []
        models = list(pcfg.get("models") or (existing.models if existing else []) or preset_models)
        if existing is None or (not existing.models and models) or (is_loc and not existing.local):
            services.providers.put(
                ProviderEntry(
                    provider_id=pid,
                    kind="openai_compatible",
                    endpoint=ep,
                    models=models[:30],
                    local=is_loc,
                    lan_trusted=bool(existing.lan_trusted) if existing else False,
                )
            )
            changes.append(f"Synced provider '{pid}' ({len(models)} models)")

    # Sync existing cloud_llm_config.json into ProviderStore if present
    cloud_cfg = _safe_read_cloud_config()
    c_ep = str(cloud_cfg.get("endpoint_url") or "").strip()
    c_type = str(cloud_cfg.get("provider_type") or "").strip()
    if c_ep and c_type:
        c_pid = "freellmapi" if "free" in c_type else c_type
        c_loc = _is_loopback_endpoint(c_ep)
        c_scheme = urlparse(c_ep).scheme.lower()
        c_key = str(cloud_cfg.get("api_key") or "").strip() or None
        existing = services.providers.get(c_pid)
        c_models = [str(m) for m in (cloud_cfg.get("custom_models") or []) if m]
        c_default_m = str(cloud_cfg.get("model_name") or "").strip()
        if c_default_m and c_default_m not in c_models:
            c_models.insert(0, c_default_m)
        if existing is not None and not existing.models and c_models:
            merged_models = c_models
        elif existing is not None:
            merged_models = list(existing.models)
        else:
            merged_models = c_models or list(PROVIDER_PRESETS.get("freellmapi_local", {}).get("models", []))
        need_key = c_key if (c_key and not services.secrets.has(_credential_ref(c_pid)) and (c_scheme == "https" or c_loc)) else None
        if existing is None or need_key or (existing and not existing.models and merged_models) or (c_loc and existing and not existing.local):
            services.providers.put(
                ProviderEntry(
                    provider_id=c_pid,
                    kind="openrouter" if c_pid == "openrouter" else "openai_compatible",
                    endpoint=c_ep,
                    models=merged_models[:30],
                    local=c_loc,
                    lan_trusted=bool(existing.lan_trusted) if existing else False,
                ),
                api_key=need_key,
            )
            changes.append(f"Synced Cloud LLM config '{c_pid}'")

    return {
        "changes": changes,
        "agy_ready": bool(agy_info.get("installed") and agy_info.get("signed_in_profile") and services.settings.agy_enabled),
        "opencode_ready": bool(oc_info.get("installed") and services.settings.opencode_enabled),
        "providers_count": len(services.providers.list()),
    }


async def fetch_gateway_models(
    endpoint: str,
    api_key: Optional[str] = None,
    *,
    filter_mode: str = "all",
    limit: int = 200,
) -> Dict[str, Any]:
    """Fetch live ``GET /models`` catalog from OpenRouter, OpenCode Go, FreeLLMAPI, or any OpenAI gateway."""
    import httpx

    ep = (endpoint or "").strip().rstrip("/")
    parsed = urlparse(ep)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return {"ok": False, "models": [], "total": 0, "error": "Endpoint must be a valid http(s) URL."}
    if api_key and parsed.scheme != "https" and not _is_loopback_endpoint(ep):
        return {"ok": False, "models": [], "total": 0, "error": "API keys are only sent over https or loopback."}

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    if (parsed.hostname or "").lower().endswith("openrouter.ai"):
        headers["HTTP-Referer"] = "https://panelflow.local"
        headers["X-Title"] = "PanelFlow Studio"

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(f"{ep}/models", headers=headers)
        if res.status_code != 200:
            return {"ok": False, "models": [], "total": 0, "error": f"HTTP {res.status_code} from {ep}/models"}
        payload = res.json()
    except Exception as exc:  # noqa: BLE001 - sanitized exception class name only
        return {"ok": False, "models": [], "total": 0, "error": f"Unable to fetch models ({type(exc).__name__})"}

    raw_items = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        return {"ok": False, "models": [], "total": 0, "error": "Unexpected /models payload format."}

    all_ids: List[str] = []
    seen: set[str] = set()
    for item in raw_items:
        mid = str(item.get("id") or "").strip() if isinstance(item, dict) else str(item or "").strip()
        if mid and mid not in seen:
            seen.add(mid)
            all_ids.append(mid)

    mode = (filter_mode or "all").strip().lower()
    if mode == "free":
        filtered = [m for m in all_ids if ":free" in m.lower() or m.lower() in ("openrouter/auto", "openrouter/free")]
    elif mode == "gemini":
        filtered = [m for m in all_ids if "gemini" in m.lower() or "gemma" in m.lower()]
    else:
        # Prioritize auto/free/gemini/claude/deepseek/qwen/glm/gpt/grok models first cleanly
        def _rank(mid: str) -> tuple[int, str]:
            low = mid.lower()
            if low in ("auto", "openrouter/auto", "openrouter/free"):
                return (0, low)
            if low.endswith(":free"):
                return (1, low)
            if "gemini" in low or "gemma" in low:
                return (2, low)
            if any(k in low for k in ("claude", "deepseek", "qwen", "glm", "gpt-", "kimi", "grok")):
                return (3, low)
            return (4, low)

        filtered = sorted(all_ids, key=_rank)

    return {
        "ok": True,
        "models": filtered[: max(1, min(limit, 500))],
        "total": len(all_ids),
        "error": None,
    }
