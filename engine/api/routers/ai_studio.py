"""FastAPI router for PanelFlow AI Studio Profiles (switch, create, edit, isolate conversations & crews)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from engine.game_studio.profiles import (
    activate_studio_profile,
    create_studio_profile,
    delete_studio_profile,
    get_active_studio_profile,
    get_current_active_agent,
    get_studio_profile,
    list_studio_profiles,
    update_studio_profile,
)

router = APIRouter(prefix="/api/ai-studio", tags=["ai-studio"])


class CreateProfileBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    crew_id: str = Field(default="none", pattern="^(game_studio|video_crew|none)$")
    default_template: str = ""
    default_provider: str = "chatgpt"
    system_instructions: str = ""
    workspace_dir: str = ""
    activate: bool = True


class UpdateProfileBody(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    description: Optional[str] = None
    crew_id: Optional[str] = Field(default=None, pattern="^(game_studio|video_crew|none)$")
    default_template: Optional[str] = None
    default_provider: Optional[str] = None
    system_instructions: Optional[str] = None
    workspace_dir: Optional[str] = None


class McpServerBody(BaseModel):
    command: str = Field(..., min_length=1, max_length=300)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    description: str = ""
    enabled: bool = True


class AiStudioSettingsBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    agy_enabled: Optional[bool] = None
    agy_model: Optional[str] = Field(default=None, min_length=1, max_length=120)
    agy_effort: Optional[str] = None
    opencode_enabled: Optional[bool] = None
    opencode_model: Optional[str] = Field(default=None, min_length=1, max_length=160)
    opencode_key: Optional[str] = None
    clear_opencode_key: bool = False
    sdk_model: Optional[str] = Field(default=None, min_length=1, max_length=120)
    default_brain_mode: Optional[str] = None
    sdk_key: Optional[str] = None
    clear_sdk_key: bool = False
    smart_routing_enabled: Optional[bool] = None
    agent_routes: Optional[dict[str, dict[str, str]]] = None
    unified_preset: Optional[str] = None
    unified_key: Optional[str] = None
    unified_endpoint: Optional[str] = None
    unified_model: Optional[str] = None
    clear_unified_key: bool = False
    sync_to_cloud_llm: bool = True


@router.get("/profiles")
def api_list_profiles() -> dict:
    profiles = list_studio_profiles()
    active = get_active_studio_profile()
    return {
        "active_profile_id": active["id"],
        "profiles": profiles,
        "active_agent": get_current_active_agent(active["id"]),
    }


@router.get("/active-agent")
def api_get_active_agent(profile_id: Optional[str] = None) -> dict:
    return {"active_agent": get_current_active_agent(profile_id)}


@router.post("/profiles")
def api_create_profile(body: CreateProfileBody) -> dict:
    try:
        prof = create_studio_profile(
            name=body.name,
            description=body.description,
            crew_id=body.crew_id,
            default_template=body.default_template,
            default_provider=body.default_provider,
            system_instructions=body.system_instructions,
            workspace_dir=body.workspace_dir,
            activate=body.activate,
        )
        return {"profile": prof, "active_profile_id": get_active_studio_profile()["id"]}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/profiles/{profile_id}")
def api_get_profile(profile_id: str) -> dict:
    prof = get_studio_profile(profile_id)
    if prof is None:
        raise HTTPException(status_code=404, detail="studio profile not found")
    return prof


@router.put("/profiles/{profile_id}")
def api_update_profile(profile_id: str, body: UpdateProfileBody) -> dict:
    try:
        return update_studio_profile(
            profile_id,
            name=body.name,
            description=body.description,
            crew_id=body.crew_id,
            default_template=body.default_template,
            default_provider=body.default_provider,
            system_instructions=body.system_instructions,
            workspace_dir=body.workspace_dir,
        )
    except ValueError as exc:
        code = 404 if "not found" in str(exc) else 422
        raise HTTPException(status_code=code, detail=str(exc)) from None


@router.get("/settings")
def api_get_ai_studio_settings(include_usage: bool = False) -> dict:
    from engine.api.routers.team import _provider_view, get_services  # noqa: PLC0415
    from engine.studio_team.auto_config import PROVIDER_PRESETS, UNIFIED_SECRET_REF, safe_cloud_config_view  # noqa: PLC0415
    from engine.studio_team.backends.agy import inspect_agy_cli  # noqa: PLC0415
    from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF, inspect_opencode_cli  # noqa: PLC0415
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF  # noqa: PLC0415
    from engine.studio_team.mcp_client import BUILTIN_MCP_PRESETS, McpServerStore  # noqa: PLC0415
    from engine.studio_team.smart_router import CREW_AGENT_CATALOG  # noqa: PLC0415

    svc = get_services()
    cli_info = inspect_agy_cli(include_models=False, include_usage=include_usage)
    oc_info = inspect_opencode_cli(include_models=include_usage)
    if svc.settings.opencode_model.startswith("freellmapi/") and oc_info.get("models"):
        first_oc = next((m.get("id") for m in oc_info["models"] if isinstance(m, dict) and m.get("id")), None)
        if first_oc:
            try:
                svc.settings.set_opencode_model(str(first_oc))
            except Exception:
                pass
    mcp_store = McpServerStore()
    configured = mcp_store.list()
    presets = [{"id": k, **v} for k, v in BUILTIN_MCP_PRESETS.items() if k not in {c["id"] for c in configured}]
    providers_list = [_provider_view(svc, e) for e in svc.providers.list()]
    return {
        "agy_enabled": svc.settings.agy_enabled,
        "agy_model": svc.settings.agy_model,
        "agy_effort": svc.settings.agy_effort,
        "opencode_enabled": svc.settings.opencode_enabled,
        "opencode_model": svc.settings.opencode_model,
        "opencode_has_key": svc.secrets.has(OPENCODE_SECRET_REF),
        "sdk_model": svc.settings.sdk_model,
        "default_brain_mode": svc.settings.default_brain_mode,
        "smart_routing_enabled": svc.settings.smart_routing_enabled,
        "agent_routes": svc.settings.agent_routes,
        "crew_agents": CREW_AGENT_CATALOG,
        "sdk_has_key": svc.secrets.has(GEMINI_SECRET_REF),
        "unified_preset": svc.settings.unified_preset,
        "unified_has_key": svc.secrets.has(UNIFIED_SECRET_REF),
        "antigravity_cli": cli_info,
        "opencode_cli": oc_info,
        "providers": providers_list,
        "provider_presets": [{"id": k, **v} for k, v in PROVIDER_PRESETS.items()],
        "cloud_llm": safe_cloud_config_view(),
        "mcp_servers": configured,
        "mcp_presets": presets,
    }


@router.put("/settings")
async def api_put_ai_studio_settings(request: Request) -> dict:
    from engine.api.routers.team import _put_provider, ProviderBody, get_services  # noqa: PLC0415
    from engine.studio_team.auto_config import PROVIDER_PRESETS, UNIFIED_SECRET_REF, save_cloud_llm_config_sync  # noqa: PLC0415
    from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF  # noqa: PLC0415
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF  # noqa: PLC0415

    try:
        raw = await request.json()
        body = AiStudioSettingsBody.model_validate(raw)
    except (ValidationError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid AI Studio settings payload.") from None

    svc = get_services()
    try:
        if body.agy_enabled is not None:
            svc.settings.set_agy_enabled(bool(body.agy_enabled))
        if body.agy_model is not None:
            svc.settings.set_agy_model(body.agy_model)
        if body.agy_effort is not None:
            svc.settings.set_agy_effort(body.agy_effort)
        if body.opencode_enabled is not None:
            svc.settings.set_opencode_enabled(bool(body.opencode_enabled))
        if body.opencode_model is not None:
            svc.settings.set_opencode_model(body.opencode_model)
        if body.sdk_model is not None:
            svc.settings.set_sdk_model(body.sdk_model)
        if body.default_brain_mode is not None:
            svc.settings.set_default_brain_mode(body.default_brain_mode)
        if body.smart_routing_enabled is not None:
            svc.settings.set_smart_routing_enabled(bool(body.smart_routing_enabled))
        if body.agent_routes is not None:
            svc.settings.set_agent_routes(body.agent_routes)
        if body.unified_preset is not None:
            svc.settings.set_unified_preset(body.unified_preset)

        if body.clear_sdk_key:
            svc.secrets.delete(GEMINI_SECRET_REF)
        elif body.sdk_key is not None and body.sdk_key.strip():
            key_val = body.sdk_key.strip()
            if any(ord(c) <= 32 or ord(c) >= 127 for c in key_val):
                raise ValueError("sdk_key must be printable ASCII without spaces")
            svc.secrets.set(GEMINI_SECRET_REF, key_val)

        if body.clear_opencode_key:
            svc.secrets.delete(OPENCODE_SECRET_REF)
        elif body.opencode_key is not None and body.opencode_key.strip():
            oc_key_val = body.opencode_key.strip()
            if any(ord(c) <= 32 or ord(c) >= 127 for c in oc_key_val):
                raise ValueError("opencode_key must be printable ASCII without spaces")
            svc.secrets.set(OPENCODE_SECRET_REF, oc_key_val)

        if body.clear_unified_key:
            svc.secrets.delete(UNIFIED_SECRET_REF)
        elif body.unified_key is not None and body.unified_key.strip():
            u_key = body.unified_key.strip()
            if any(ord(c) <= 32 or ord(c) >= 127 for c in u_key):
                raise ValueError("unified_key must be printable ASCII without spaces")
            svc.secrets.set(UNIFIED_SECRET_REF, u_key)
            preset_id = (body.unified_preset or svc.settings.unified_preset or "freellmapi_local").strip().lower()
            preset = PROVIDER_PRESETS.get(preset_id, PROVIDER_PRESETS["custom_openai"])
            pid = preset["provider_id"]
            ep = (body.unified_endpoint or "").strip() or preset["endpoint"]
            mdl = (body.unified_model or "").strip() or preset["default_model"]
            models = list(preset.get("models") or [])
            if mdl and mdl not in models:
                models.insert(0, mdl)
            from engine.studio_team.stores import _is_loopback_endpoint  # noqa: PLC0415

            _put_provider(
                pid,
                ProviderBody(
                    kind=preset["kind"],
                    endpoint=ep,
                    models=models,
                    local=_is_loopback_endpoint(ep),
                    api_key=u_key,
                ),
            )
            if pid == "openrouter":
                from engine.studio_team.auto_config import fetch_gateway_models  # noqa: PLC0415

                fetched = await fetch_gateway_models(ep, u_key, filter_mode="all", limit=150)
                if fetched.get("ok") and fetched.get("models"):
                    models = list(fetched["models"])
                    if mdl and mdl not in models:
                        models.insert(0, mdl)
                    _put_provider(
                        pid,
                        ProviderBody(
                            kind=preset["kind"],
                            endpoint=ep,
                            models=models,
                            local=_is_loopback_endpoint(ep),
                            api_key=u_key,
                        ),
                    )
            if body.sync_to_cloud_llm:
                save_cloud_llm_config_sync(
                    provider_type=pid,
                    endpoint_url=ep,
                    model_name=mdl,
                    api_key=u_key,
                    custom_models=models,
                )

        if body.opencode_key is not None and body.opencode_key.strip():
            # Keep OpenCode Go gateway ready whenever an OpenCode API key is stored
            oc_go_preset = PROVIDER_PRESETS.get("opencode_go")
            if oc_go_preset:
                existing_go = svc.providers.get("opencode_go")
                _put_provider(
                    "opencode_go",
                    ProviderBody(
                        kind=oc_go_preset["kind"],
                        endpoint=existing_go.endpoint if existing_go else oc_go_preset["endpoint"],
                        models=(existing_go.models if existing_go and existing_go.models else list(oc_go_preset["models"])),
                        local=False,
                        api_key=body.opencode_key.strip(),
                    ),
                )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return api_get_ai_studio_settings(include_usage=False)


@router.post("/auto-configure")
def api_auto_configure() -> dict:
    from engine.api.routers.team import get_services  # noqa: PLC0415
    from engine.studio_team.auto_config import auto_configure_environment  # noqa: PLC0415

    svc = get_services()
    summary = auto_configure_environment(svc, force_enable=True)
    return {"summary": summary, "settings": api_get_ai_studio_settings(include_usage=True)}


@router.get("/opencode/status")
def api_opencode_status(include_models: bool = True) -> dict:
    from engine.api.routers.team import get_services  # noqa: PLC0415
    from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF, inspect_opencode_cli  # noqa: PLC0415

    svc = get_services()
    oc_info = inspect_opencode_cli(include_models=include_models)
    return {
        "opencode_enabled": svc.settings.opencode_enabled,
        "opencode_model": svc.settings.opencode_model,
        "opencode_has_key": svc.secrets.has(OPENCODE_SECRET_REF),
        **oc_info,
    }


@router.get("/providers")
def api_list_custom_providers() -> dict:
    from engine.api.routers.team import _provider_view, get_services  # noqa: PLC0415
    from engine.studio_team.auto_config import PROVIDER_PRESETS, safe_cloud_config_view  # noqa: PLC0415

    svc = get_services()
    return {
        "providers": [_provider_view(svc, e) for e in svc.providers.list()],
        "presets": [{"id": k, **v} for k, v in PROVIDER_PRESETS.items()],
        "cloud_llm": safe_cloud_config_view(),
    }


@router.put("/providers/{provider_id}")
async def api_put_custom_provider(provider_id: str, request: Request) -> dict:
    from engine.api.routers.team import ProviderBody, _put_provider, get_services  # noqa: PLC0415
    from engine.studio_team.auto_config import save_cloud_llm_config_sync  # noqa: PLC0415
    from engine.studio_team.stores import _is_loopback_endpoint  # noqa: PLC0415

    try:
        raw = await request.json()
        sync_cloud = bool(raw.pop("set_as_global_cloud", False)) if isinstance(raw, dict) else False
        body = ProviderBody.model_validate(raw)
    except (ValidationError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid provider payload.") from None

    if _is_loopback_endpoint(body.endpoint) and not body.local:
        body.local = True
    view = _put_provider(provider_id, body)
    if sync_cloud:
        svc = get_services()
        stored = svc.providers.api_key(provider_id)
        save_cloud_llm_config_sync(
            provider_type=provider_id,
            endpoint_url=body.endpoint,
            model_name=(body.models[0] if body.models else "auto"),
            api_key=stored,
            custom_models=list(body.models),
        )
    return view


@router.delete("/providers/{provider_id}")
def api_delete_custom_provider(provider_id: str) -> dict:
    from engine.api.routers.team import delete_provider  # noqa: PLC0415

    return delete_provider(provider_id)


@router.post("/providers/{provider_id}/test")
async def api_test_custom_provider(provider_id: str) -> dict:
    from engine.api.routers.team import test_provider  # noqa: PLC0415

    return await test_provider(provider_id)


@router.post("/providers/{provider_id}/refresh-models")
async def api_refresh_provider_models(provider_id: str, request: Request) -> dict:
    """Fetch live ``/models`` inventory (e.g. OpenRouter 475+ models, OpenCode Go, FreeLLMAPI) and sync."""
    from engine.api.routers.team import ProviderBody, _put_provider, get_services  # noqa: PLC0415
    from engine.studio_team.auto_config import PROVIDER_PRESETS, fetch_gateway_models  # noqa: PLC0415
    from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF  # noqa: PLC0415
    from engine.studio_team.stores import _is_loopback_endpoint  # noqa: PLC0415

    raw: dict = {}
    try:
        parsed_body = await request.json()
        if isinstance(parsed_body, dict):
            raw = parsed_body
    except Exception:
        raw = {}

    svc = get_services()
    entry = svc.providers.get(provider_id)
    preset = next((p for p in PROVIDER_PRESETS.values() if p.get("provider_id") == provider_id), None)

    ep = str(raw.get("endpoint") or (entry.endpoint if entry else "") or (preset.get("endpoint") if preset else "") or "").strip()
    if not ep:
        raise HTTPException(status_code=404, detail=f"No endpoint configured for provider '{provider_id}'.")

    supplied_key = str(raw.get("api_key") or "").strip() or None
    stored_key = None
    if entry is not None:
        try:
            stored_key = svc.providers.api_key(provider_id)
        except Exception:
            stored_key = None
    if not stored_key and provider_id in ("opencode_go", "opencode_zen"):
        try:
            stored_key = svc.secrets.get(OPENCODE_SECRET_REF)
        except Exception:
            stored_key = None
    api_key = supplied_key or stored_key

    filter_mode = str(raw.get("filter") or "all").strip().lower()
    limit = int(raw.get("limit") or 250)
    save = bool(raw.get("save", True))

    fetched = await fetch_gateway_models(ep, api_key, filter_mode=filter_mode, limit=limit)
    if not fetched.get("ok"):
        return {
            "ok": False,
            "provider_id": provider_id,
            "models": list(entry.models if entry else (preset.get("models") if preset else [])),
            "total": 0,
            "error": fetched.get("error") or "Failed to fetch models",
        }

    models = list(fetched.get("models") or [])
    view = None
    if save and models:
        kind = str(raw.get("kind") or (entry.kind if entry else "") or (preset.get("kind") if preset else "") or ("openrouter" if "openrouter.ai" in ep.lower() else "openai_compatible"))
        try:
            view = _put_provider(
                provider_id,
                ProviderBody(
                    kind=kind,
                    endpoint=ep,
                    models=models[:150],
                    local=_is_loopback_endpoint(ep),
                    api_key=supplied_key,
                ),
            )
        except HTTPException:
            view = None

    return {
        "ok": True,
        "provider_id": provider_id,
        "models": models,
        "total": int(fetched.get("total") or len(models)),
        "provider": view,
        "error": None,
    }


@router.get("/antigravity/status")
def api_antigravity_status(include_models: bool = True, include_usage: bool = True) -> dict:
    from engine.api.routers.team import get_services  # noqa: PLC0415
    from engine.studio_team.backends.agy import inspect_agy_cli  # noqa: PLC0415
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF  # noqa: PLC0415

    svc = get_services()
    cli_info = inspect_agy_cli(include_models=include_models, include_usage=include_usage)
    return {
        "agy_enabled": svc.settings.agy_enabled,
        "agy_model": svc.settings.agy_model,
        "agy_effort": svc.settings.agy_effort,
        "default_brain_mode": svc.settings.default_brain_mode,
        "sdk_has_key": svc.secrets.has(GEMINI_SECRET_REF),
        **cli_info,
    }


@router.get("/mcp-servers")
def api_list_mcp_servers() -> dict:
    from engine.studio_team.mcp_client import BUILTIN_MCP_PRESETS, McpServerStore  # noqa: PLC0415

    store = McpServerStore()
    configured = store.list()
    presets = [{"id": k, **v} for k, v in BUILTIN_MCP_PRESETS.items() if k not in {c["id"] for c in configured}]
    return {"servers": configured, "presets": presets}


@router.put("/mcp-servers/{server_id}")
def api_upsert_mcp_server(server_id: str, body: McpServerBody) -> dict:
    from engine.studio_team.mcp_client import McpServerStore  # noqa: PLC0415

    try:
        srv = McpServerStore().upsert(
            server_id,
            command=body.command,
            args=body.args,
            env=body.env,
            description=body.description,
            enabled=body.enabled,
        )
        return {"server": srv}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.delete("/mcp-servers/{server_id}")
def api_delete_mcp_server(server_id: str) -> dict:
    from engine.studio_team.mcp_client import McpServerStore  # noqa: PLC0415

    return {"deleted": McpServerStore().delete(server_id)}


@router.post("/profiles/{profile_id}/activate")
def api_activate_profile(profile_id: str) -> dict:
    try:
        prof = activate_studio_profile(profile_id)
        return {"profile": prof, "active_profile_id": prof["id"]}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@router.delete("/profiles/{profile_id}")
def api_delete_profile(profile_id: str) -> dict:
    try:
        deleted = delete_studio_profile(profile_id)
        return {"deleted": deleted, "active_profile_id": get_active_studio_profile()["id"]}
    except ValueError as exc:
        code = 404 if "not found" in str(exc) else 422
        raise HTTPException(status_code=code, detail=str(exc)) from None
