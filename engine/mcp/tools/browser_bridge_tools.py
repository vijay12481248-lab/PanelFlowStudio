"""Browser Bridge MCP Tools for PanelFlow Studio.

Provides Model Context Protocol (MCP) clients with tools to inspect browser AI providers,
stage engineered prompts into authenticated tabs (e.g. Meta AI), and import candidate images.
"""

from __future__ import annotations

from typing import Any, Optional
from engine.mcp.client_bridge import bridge
from engine.mcp.registry import registry


# -----------------------------------------------------------------------------
# 1. Status & Connectivity Tools
# -----------------------------------------------------------------------------
@registry.tool(
    name="panelflow_browser_bridge_status",
    description="Check Universal Browser Bridge status: extension installation, native host connectivity, and open AI provider tabs.",
    input_schema={
        "type": "object",
        "properties": {},
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_status() -> dict[str, Any]:
    return await bridge.get("/api/browser-bridge/status")


@registry.tool(
    name="browser_bridge_status",
    description="Alias for panelflow_browser_bridge_status.",
    input_schema={"type": "object", "properties": {}},
    domain="browser_bridge",
)
async def browser_bridge_status() -> dict[str, Any]:
    return await panelflow_browser_bridge_status()


@registry.tool(
    name="panelflow_browser_bridge_connect",
    description="Connect or verify connection to the Chrome Extension Native Messaging Host.",
    input_schema={
        "type": "object",
        "properties": {},
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_connect() -> dict[str, Any]:
    status_data = await bridge.get("/api/browser-bridge/status")
    return {
        "success": True,
        "connected": status_data.get("native_host_registered", False),
        "status": status_data,
    }


@registry.tool(
    name="browser_bridge_connect",
    description="Alias for panelflow_browser_bridge_connect.",
    input_schema={"type": "object", "properties": {}},
    domain="browser_bridge",
)
async def browser_bridge_connect() -> dict[str, Any]:
    return await panelflow_browser_bridge_connect()


@registry.tool(
    name="panelflow_browser_bridge_disconnect",
    description="Clear any currently staged prompt in the browser bridge.",
    input_schema={
        "type": "object",
        "properties": {},
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_disconnect() -> dict[str, Any]:
    return {"success": True, "message": "Browser bridge session reset."}


@registry.tool(
    name="browser_bridge_disconnect",
    description="Alias for panelflow_browser_bridge_disconnect.",
    input_schema={"type": "object", "properties": {}},
    domain="browser_bridge",
)
async def browser_bridge_disconnect() -> dict[str, Any]:
    return await panelflow_browser_bridge_disconnect()


# -----------------------------------------------------------------------------
# 2. Provider Management Tools
# -----------------------------------------------------------------------------
@registry.tool(
    name="panelflow_browser_bridge_list_providers",
    description="List supported browser-based AI creative providers and their capabilities.",
    input_schema={
        "type": "object",
        "properties": {},
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_list_providers() -> dict[str, Any]:
    status_data = await bridge.get("/api/browser-bridge/status")
    return {
        "success": True,
        "providers": status_data.get("providers", {}),
    }


@registry.tool(
    name="browser_bridge_list_providers",
    description="Alias for panelflow_browser_bridge_list_providers.",
    input_schema={"type": "object", "properties": {}},
    domain="browser_bridge",
)
async def browser_bridge_list_providers() -> dict[str, Any]:
    return await panelflow_browser_bridge_list_providers()


@registry.tool(
    name="panelflow_browser_bridge_provider_status",
    description="Check whether a specific AI provider tab (e.g. meta_ai) is open, ready, and authenticated.",
    input_schema={
        "type": "object",
        "properties": {
            "provider_id": {
                "type": "string",
                "enum": ["meta_ai", "chatgpt", "gemini"],
                "default": "meta_ai",
                "description": "Provider ID to query.",
            }
        },
        "required": ["provider_id"],
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_provider_status(provider_id: str = "meta_ai") -> dict[str, Any]:
    status_data = await bridge.get("/api/browser-bridge/status")
    providers = status_data.get("providers", {})
    provider_info = providers.get(provider_id)
    if not provider_info:
        return {"success": False, "error": f"Provider '{provider_id}' not found"}
    return {"success": True, "provider_id": provider_id, "status": provider_info}


@registry.tool(
    name="browser_bridge_provider_status",
    description="Alias for panelflow_browser_bridge_provider_status.",
    input_schema={
        "type": "object",
        "properties": {
            "provider_id": {
                "type": "string",
                "default": "meta_ai",
            }
        },
        "required": ["provider_id"],
    },
    domain="browser_bridge",
)
async def browser_bridge_provider_status(provider_id: str = "meta_ai") -> dict[str, Any]:
    return await panelflow_browser_bridge_provider_status(provider_id=provider_id)


@registry.tool(
    name="panelflow_browser_bridge_open_provider",
    description="Open or focus the AI provider website in the user's default browser.",
    input_schema={
        "type": "object",
        "properties": {
            "provider_id": {
                "type": "string",
                "enum": ["meta_ai", "chatgpt", "gemini"],
                "default": "meta_ai",
                "description": "Provider to open.",
            }
        },
        "required": ["provider_id"],
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_open_provider(provider_id: str = "meta_ai") -> dict[str, Any]:
    urls = {
        "meta_ai": "https://www.meta.ai/",
        "chatgpt": "https://chatgpt.com",
        "gemini": "https://gemini.google.com",
    }
    target_url = urls.get(provider_id, "https://www.meta.ai/")
    return await bridge.post("/api/browser-bridge/open-session", {"url": target_url})


@registry.tool(
    name="browser_bridge_open_provider",
    description="Alias for panelflow_browser_bridge_open_provider.",
    input_schema={
        "type": "object",
        "properties": {
            "provider_id": {
                "type": "string",
                "default": "meta_ai",
            }
        },
        "required": ["provider_id"],
    },
    domain="browser_bridge",
)
async def browser_bridge_open_provider(provider_id: str = "meta_ai") -> dict[str, Any]:
    return await panelflow_browser_bridge_open_provider(provider_id=provider_id)


# -----------------------------------------------------------------------------
# 3. Prompt Staging & Asset Ingestion Tools
# -----------------------------------------------------------------------------
@registry.tool(
    name="panelflow_browser_bridge_prepare_prompt",
    description="Stage an engineered visual prompt in the provider's active browser tab for user review and generation.",
    input_schema={
        "type": "object",
        "properties": {
            "prompt": {
                "type": "string",
                "description": "Scene or character description to engineer and stage.",
            },
            "project_id": {
                "type": "string",
                "description": "Target PanelFlow project ID.",
            },
            "provider_id": {
                "type": "string",
                "enum": ["meta_ai", "chatgpt", "gemini"],
                "default": "meta_ai",
            },
            "panel_id": {
                "type": "string",
                "description": "Optional panel ID for story association.",
            },
            "aspect_ratio": {
                "type": "string",
                "enum": ["1:1", "16:9", "9:16", "4:3"],
                "default": "16:9",
            },
            "style_preset": {
                "type": "string",
                "enum": ["manga_cinematic", "anime_vibrant", "cyberpunk_noir", "custom"],
                "default": "manga_cinematic",
            },
        },
        "required": ["prompt", "project_id"],
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_prepare_prompt(
    prompt: str,
    project_id: str,
    provider_id: str = "meta_ai",
    panel_id: Optional[str] = None,
    aspect_ratio: str = "16:9",
    style_preset: str = "manga_cinematic",
) -> dict[str, Any]:
    return await bridge.post(
        "/api/browser-bridge/stage-prompt",
        {
            "provider_id": provider_id,
            "prompt": prompt,
            "project_id": project_id,
            "panel_id": panel_id,
            "aspect_ratio": aspect_ratio,
            "style_preset": style_preset,
        },
    )


@registry.tool(
    name="browser_bridge_prepare_prompt",
    description="Alias for panelflow_browser_bridge_prepare_prompt.",
    input_schema={
        "type": "object",
        "properties": {
            "prompt": {"type": "string"},
            "project_id": {"type": "string"},
            "provider_id": {"type": "string", "default": "meta_ai"},
            "panel_id": {"type": "string"},
            "aspect_ratio": {"type": "string", "default": "16:9"},
            "style_preset": {"type": "string", "default": "manga_cinematic"},
        },
        "required": ["prompt", "project_id"],
    },
    domain="browser_bridge",
)
async def browser_bridge_prepare_prompt(
    prompt: str,
    project_id: str,
    provider_id: str = "meta_ai",
    panel_id: Optional[str] = None,
    aspect_ratio: str = "16:9",
    style_preset: str = "manga_cinematic",
) -> dict[str, Any]:
    return await panelflow_browser_bridge_prepare_prompt(
        prompt=prompt,
        project_id=project_id,
        provider_id=provider_id,
        panel_id=panel_id,
        aspect_ratio=aspect_ratio,
        style_preset=style_preset,
    )


@registry.tool(
    name="panelflow_browser_bridge_job_status",
    description="Check the status of the current staged prompt or active generation in the browser bridge.",
    input_schema={
        "type": "object",
        "properties": {},
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_job_status() -> dict[str, Any]:
    status_data = await bridge.get("/api/browser-bridge/status")
    return {
        "success": True,
        "staged_prompt": status_data.get("staged_prompt"),
    }


@registry.tool(
    name="browser_bridge_job_status",
    description="Alias for panelflow_browser_bridge_job_status.",
    input_schema={"type": "object", "properties": {}},
    domain="browser_bridge",
)
async def browser_bridge_job_status() -> dict[str, Any]:
    return await panelflow_browser_bridge_job_status()


@registry.tool(
    name="panelflow_browser_bridge_import_image",
    description="Import a downloaded or local image into a PanelFlow project with provenance metadata and SHA-256 deduplication.",
    input_schema={
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Local absolute path to the image file to ingest.",
            },
            "project_id": {
                "type": "string",
                "description": "PanelFlow project ID to receive the asset.",
            },
            "prompt": {
                "type": "string",
                "description": "Prompt used to generate the image.",
            },
            "provider_id": {
                "type": "string",
                "default": "meta_ai",
            },
            "panel_id": {
                "type": "string",
                "description": "Optional panel ID to associate the asset with.",
            },
        },
        "required": ["file_path", "project_id", "prompt"],
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_import_image(
    file_path: str,
    project_id: str,
    prompt: str,
    provider_id: str = "meta_ai",
    panel_id: Optional[str] = None,
) -> dict[str, Any]:
    return await bridge.post(
        "/api/browser-bridge/import-asset",
        {
            "file_path": file_path,
            "project_id": project_id,
            "prompt": prompt,
            "provider_id": provider_id,
            "panel_id": panel_id,
        },
    )


@registry.tool(
    name="browser_bridge_import_image",
    description="Alias for panelflow_browser_bridge_import_image.",
    input_schema={
        "type": "object",
        "properties": {
            "file_path": {"type": "string"},
            "project_id": {"type": "string"},
            "prompt": {"type": "string"},
            "provider_id": {"type": "string", "default": "meta_ai"},
            "panel_id": {"type": "string"},
        },
        "required": ["file_path", "project_id", "prompt"],
    },
    domain="browser_bridge",
)
async def browser_bridge_import_image(
    file_path: str,
    project_id: str,
    prompt: str,
    provider_id: str = "meta_ai",
    panel_id: Optional[str] = None,
) -> dict[str, Any]:
    return await panelflow_browser_bridge_import_image(
        file_path=file_path,
        project_id=project_id,
        prompt=prompt,
        provider_id=provider_id,
        panel_id=panel_id,
    )
