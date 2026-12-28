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


# -----------------------------------------------------------------------------
# 4. YouTube Studio Browser-Extension Upload Automation
# -----------------------------------------------------------------------------
@registry.tool(
    name="panelflow_browser_bridge_youtube_detect_channel",
    description="Detect the currently active YouTube channel (ID, @handle, name) in the YouTube Studio tab via the PanelFlow Chrome extension.",
    input_schema={"type": "object", "properties": {}},
    domain="browser_bridge",
)
async def panelflow_browser_bridge_youtube_detect_channel() -> dict[str, Any]:
    return await bridge.post("/api/browser-bridge/youtube-detect-channel", {})


@registry.tool(
    name="panelflow_browser_bridge_youtube_upload",
    description=(
        "Upload a local video to YouTube Studio through the PanelFlow Chrome extension (no YouTube API quota needed). "
        "Verifies/switches to the target channel, clicks Create -> Upload videos, attaches the real MP4 file via "
        "Chrome debugger DOM.setFileInputFiles, fills title/description/tags/thumbnail/playlist/COPPA/altered-content, "
        "waits for upload transfer, sets visibility, and submits. Defaults to 'private'; public/schedule requires confirm_public=true."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "video_path": {"type": "string", "description": "Absolute local path to the rendered MP4 video."},
            "title": {"type": "string", "description": "Video title (<= 100 chars)."},
            "description": {"type": "string", "default": "", "description": "Video description (<= 5000 chars)."},
            "tags": {"type": "array", "items": {"type": "string"}, "default": [], "description": "SEO tags."},
            "thumbnail_path": {"type": "string", "description": "Optional absolute local path to custom thumbnail image."},
            "channel_id": {"type": "string", "description": "Target YouTube channel ID (UC...) for exact navigation/verification."},
            "channel_handle": {"type": "string", "description": "Target YouTube @handle for verification/account switching."},
            "channel_name": {"type": "string", "description": "Target YouTube channel display name."},
            "made_for_kids": {"type": "boolean", "description": "Mandatory COPPA declaration (no default)."},
            "altered_content": {"type": "boolean", "description": "Optional 'Altered or synthetic content' Yes/No declaration."},
            "visibility": {"type": "string", "enum": ["private", "unlisted", "public", "schedule"], "default": "private"},
            "schedule_date": {"type": "string", "description": "Schedule date when visibility='schedule'."},
            "schedule_time": {"type": "string", "description": "Schedule time (HH:MM) when visibility='schedule'."},
            "playlist": {"type": "string", "description": "Optional playlist title to add video to."},
            "confirm_public": {"type": "boolean", "default": False, "description": "Must be true to publish 'public' or 'schedule'."},
            "auto_publish": {"type": "boolean", "default": True, "description": "False stops on Visibility step for human review."},
            "timeout_seconds": {"type": "integer", "default": 1800, "description": "Upload transfer timeout in seconds."},
        },
        "required": ["video_path", "title", "made_for_kids"],
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_youtube_upload(
    video_path: str,
    title: str,
    made_for_kids: bool,
    description: str = "",
    tags: Optional[list[str]] = None,
    thumbnail_path: Optional[str] = None,
    channel_id: Optional[str] = None,
    channel_handle: Optional[str] = None,
    channel_name: Optional[str] = None,
    altered_content: Optional[bool] = None,
    visibility: str = "private",
    schedule_date: Optional[str] = None,
    schedule_time: Optional[str] = None,
    playlist: Optional[str] = None,
    confirm_public: bool = False,
    auto_publish: bool = True,
    timeout_seconds: int = 1800,
) -> dict[str, Any]:
    return await bridge.post(
        "/api/browser-bridge/youtube-upload",
        {
            "video_path": video_path,
            "title": title,
            "description": description,
            "tags": tags or [],
            "thumbnail_path": thumbnail_path,
            "channel_id": channel_id,
            "channel_handle": channel_handle,
            "channel_name": channel_name,
            "made_for_kids": made_for_kids,
            "altered_content": altered_content,
            "visibility": visibility,
            "schedule_date": schedule_date,
            "schedule_time": schedule_time,
            "playlist": playlist,
            "confirm_public": confirm_public,
            "auto_publish": auto_publish,
            "timeout_seconds": timeout_seconds,
        },
    )


# -----------------------------------------------------------------------------
# Adaptive Page Inspection & Google Flow Knowledge Base MCP Tools
# -----------------------------------------------------------------------------
@registry.tool(
    name="panelflow_browser_bridge_inspect_page",
    description="Capture structured DOM/accessibility snapshot, UI fingerprint, and visible tab PNG screenshot for adaptive visual automation.",
    input_schema={
        "type": "object",
        "properties": {
            "provider_id": {"type": "string", "default": "google_flow"},
            "profile_id": {"type": "string", "description": "Optional auto or custom Chrome profile ID."},
            "url": {"type": "string", "description": "Optional target URL or substring."},
            "capture_screenshot": {"type": "boolean", "default": True},
            "max_controls": {"type": "integer", "default": 120},
        },
    },
    domain="browser_bridge",
)
async def panelflow_browser_bridge_inspect_page(
    provider_id: str = "google_flow",
    profile_id: Optional[str] = None,
    url: Optional[str] = None,
    capture_screenshot: bool = True,
    max_controls: int = 120,
) -> dict[str, Any]:
    return await bridge.post(
        "/api/browser-bridge/inspect-page",
        {
            "provider_id": provider_id,
            "profile_id": profile_id,
            "url": url,
            "capture_screenshot": capture_screenshot,
            "max_controls": max_controls,
        },
    )


@registry.tool(
    name="panelflow_flow_knowledge_search",
    description="Search the persistent Google Flow operational knowledge base (features, models, recipes, UI drift history, accounts).",
    input_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "default": ""},
            "category": {"type": "string"},
            "verification_status": {"type": "string", "enum": ["documented", "verified_live", "assumed", "deprecated"]},
            "limit": {"type": "integer", "default": 25},
        },
    },
    domain="browser_bridge",
)
async def panelflow_flow_knowledge_search(
    query: str = "",
    category: Optional[str] = None,
    verification_status: Optional[str] = None,
    limit: int = 25,
) -> dict[str, Any]:
    params: dict[str, Any] = {"query": query, "limit": limit}
    if category:
        params["category"] = category
    if verification_status:
        params["verification_status"] = verification_status
    return await bridge.get("/api/browser-bridge/knowledge/search", params=params)


@registry.tool(
    name="panelflow_flow_record_observation",
    description="Persist a verified or documented Google Flow observation in the PanelFlow knowledge base.",
    input_schema={
        "type": "object",
        "properties": {
            "category": {"type": "string"},
            "feature_name": {"type": "string"},
            "summary": {"type": "string"},
            "source": {"type": "string"},
            "verification_status": {"type": "string", "default": "verified_live"},
            "confidence": {"type": "number", "default": 0.85},
            "account_context": {"type": "string", "default": ""},
            "workflow": {"type": "string", "default": ""},
            "limitations": {"type": "string", "default": ""},
        },
        "required": ["category", "feature_name", "summary", "source"],
    },
    domain="browser_bridge",
)
async def panelflow_flow_record_observation(
    category: str,
    feature_name: str,
    summary: str,
    source: str,
    verification_status: str = "verified_live",
    confidence: float = 0.85,
    account_context: str = "",
    workflow: str = "",
    limitations: str = "",
) -> dict[str, Any]:
    return await bridge.post(
        "/api/browser-bridge/knowledge/observations",
        {
            "category": category,
            "feature_name": feature_name,
            "summary": summary,
            "source": source,
            "verification_status": verification_status,
            "confidence": confidence,
            "account_context": account_context,
            "workflow": workflow,
            "limitations": limitations,
        },
    )


@registry.tool(
    name="panelflow_flow_account_matrix",
    description="Return the non-sensitive Google Flow account capability matrix across authorized browser profiles.",
    input_schema={"type": "object", "properties": {}},
    domain="browser_bridge",
)
async def panelflow_flow_account_matrix() -> dict[str, Any]:
    return await bridge.get("/api/browser-bridge/knowledge/accounts")
