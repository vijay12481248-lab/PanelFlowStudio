"""FastAPI Router for PanelFlow Universal Browser Bridge.

Connects PanelFlow Studio with browser-based AI creative tools (starting with Meta AI)
via a zero-credential Chrome Manifest V3 Extension and Native Messaging Host.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field

from engine.chronoflow.pipeline import STUDIO_OUTPUT_DIR
from engine.database.models import AssetRecord, ProjectRecord
from engine.database.session import SessionLocal
from engine.imaging.meta_ai_workflow import (
    MetaAIPromptEngineer,
    MetaAIWorkflowResult,
    PanelRequirement,
    meta_ai_workflow,
)
from engine.imaging.panel_quality_reviewer import PanelQualityReviewer
from engine.browser_bridge.selector_store import (
    delete_selectors,
    get_selectors,
    load_all_selectors,
    merge_selectors,
    save_selectors,
)
from engine.security.paths import resolve_contained_path

logger = logging.getLogger("panelflow.browser_bridge.router")

router = APIRouter(prefix="/api/browser-bridge", tags=["browser-bridge"])


# -----------------------------------------------------------------------------
# In-Memory State Manager for Bridge & Providers
# -----------------------------------------------------------------------------
class BridgeStateManager:
    """Tracks runtime connection state, provider tabs, and staged prompts."""

    def __init__(self) -> None:
        self.staged_prompt: Optional[Dict[str, Any]] = None
        self.command_queue: List[Dict[str, Any]] = []
        self.command_history: Dict[str, Dict[str, Any]] = {}
        self.pending_cancels: List[Dict[str, str]] = []
        self.extension_active_timestamp: float = 0.0
        self.connected_profiles: Dict[str, float] = {}
        self.profile_registry: Dict[str, Dict[str, Any]] = {}
        self.channel_to_profile: Dict[str, str] = {}
        self._flow_rr_index: int = 0
        self._waiter_lock = threading.Lock()
        self._queue_waiters: List[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []
        self._cmd_waiters: Dict[str, List[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = {}
        self.providers: Dict[str, Dict[str, Any]] = {
            "meta_ai": {
                "name": "Meta AI / Imagine",
                "default_url": "https://www.meta.ai/",
                "isOpen": False,
                "url": "https://www.meta.ai/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": True,
                    "imageToImage": False,
                    "aspectRatios": ["1:1", "16:9", "9:16"],
                    "negativePromptSupport": False,
                    "maxPromptLength": 1000,
                    "supportsImageImport": True,
                },
            },
            "chatgpt": {
                "name": "ChatGPT / DALL-E",
                "default_url": "https://chatgpt.com",
                "isOpen": False,
                "url": "https://chatgpt.com",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": True,
                    "imageToImage": False,
                    "aspectRatios": ["1:1", "16:9"],
                    "negativePromptSupport": True,
                    "maxPromptLength": 4000,
                    "supportsImageImport": True,
                },
            },
            "gemini": {
                "name": "Google Gemini / Imagen",
                "default_url": "https://gemini.google.com",
                "isOpen": False,
                "url": "https://gemini.google.com",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": True,
                    "imageToImage": False,
                    "aspectRatios": ["1:1", "16:9"],
                    "negativePromptSupport": True,
                    "maxPromptLength": 4000,
                    "supportsImageImport": True,
                },
            },
            "google_flow": {
                "name": "Google Flow / VideoFX",
                "default_url": "https://flow.google.com/",
                "isOpen": False,
                "url": "https://flow.google.com/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": True,
                    "imageToImage": False,
                    "textGeneration": False,
                    "multimodalVision": False,
                    "videoGeneration": True,
                    "aspectRatios": ["16:9", "9:16", "1:1"],
                    "negativePromptSupport": False,
                    "maxPromptLength": 2000,
                    "supportsImageImport": True,
                    "supportsVideoImport": True,
                },
            },
            "claude": {
                "name": "Anthropic Claude",
                "default_url": "https://claude.ai/",
                "isOpen": False,
                "url": "https://claude.ai/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": False,
                    "imageToImage": False,
                    "textGeneration": True,
                    "multimodalVision": True,
                    "videoGeneration": False,
                    "aspectRatios": [],
                    "negativePromptSupport": True,
                    "maxPromptLength": 8000,
                    "supportsImageImport": False,
                },
            },
            "perplexity": {
                "name": "Perplexity AI",
                "default_url": "https://www.perplexity.ai/",
                "isOpen": False,
                "url": "https://www.perplexity.ai/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": False,
                    "imageToImage": False,
                    "textGeneration": True,
                    "multimodalVision": True,
                    "videoGeneration": False,
                    "aspectRatios": [],
                    "negativePromptSupport": False,
                    "maxPromptLength": 6000,
                    "supportsImageImport": False,
                },
            },
            "deepseek": {
                "name": "DeepSeek Chat",
                "default_url": "https://chat.deepseek.com/",
                "isOpen": False,
                "url": "https://chat.deepseek.com/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": False,
                    "imageToImage": False,
                    "textGeneration": True,
                    "multimodalVision": True,
                    "videoGeneration": False,
                    "aspectRatios": [],
                    "negativePromptSupport": False,
                    "maxPromptLength": 8000,
                    "supportsImageImport": False,
                },
            },
            "grok": {
                "name": "xAI Grok",
                "default_url": "https://grok.com/",
                "isOpen": False,
                "url": "https://grok.com/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": True,
                    "imageToImage": False,
                    "textGeneration": True,
                    "multimodalVision": True,
                    "videoGeneration": False,
                    "aspectRatios": ["1:1", "16:9"],
                    "negativePromptSupport": False,
                    "maxPromptLength": 6000,
                    "supportsImageImport": True,
                },
            },
            "qwen": {
                "name": "Qwen Chat",
                "default_url": "https://chat.qwen.ai/",
                "isOpen": False,
                "url": "https://chat.qwen.ai/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": True,
                    "imageToImage": False,
                    "textGeneration": True,
                    "multimodalVision": True,
                    "videoGeneration": False,
                    "aspectRatios": ["1:1", "16:9", "9:16"],
                    "negativePromptSupport": False,
                    "maxPromptLength": 8000,
                    "supportsImageImport": True,
                },
            },
            "youtube_studio": {
                "name": "YouTube Studio (Upload Automation)",
                "default_url": "https://studio.youtube.com/",
                "isOpen": False,
                "url": "https://studio.youtube.com/",
                "authState": "unknown",
                "isGenerating": False,
                "capabilities": {
                    "textToImage": False,
                    "imageToImage": False,
                    "textGeneration": False,
                    "multimodalVision": False,
                    "videoGeneration": False,
                    "videoUpload": True,
                    "aspectRatios": [],
                    "negativePromptSupport": False,
                    "maxPromptLength": 5000,
                    "supportsImageImport": False,
                },
            },
        }
        for pdata in self.providers.values():
            pdata.setdefault("cooldownUntil", None)
            pdata.setdefault("rateLimitReason", None)

    def check_native_host_installed(self) -> bool:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            return False
        manifest_path = (
            Path(local_app_data)
            / "PanelFlow Studio"
            / "native_messaging"
            / "com.panelflow.studio.bridge.json"
        )
        return manifest_path.exists()

    def _signal_waiters(self, waiters: List[tuple[asyncio.AbstractEventLoop, asyncio.Event]]) -> None:
        for loop, ev in list(waiters):
            try:
                if loop.is_closed():
                    continue
                try:
                    running = asyncio.get_running_loop()
                except RuntimeError:
                    running = None
                if running is loop:
                    ev.set()
                else:
                    loop.call_soon_threadsafe(ev.set)
            except Exception:
                pass

    def notify_queue(self) -> None:
        with self._waiter_lock:
            self._signal_waiters(self._queue_waiters)

    def notify_command(self, cmd_id: Optional[str]) -> None:
        if not cmd_id:
            return
        with self._waiter_lock:
            self._signal_waiters(self._cmd_waiters.get(cmd_id, []))

    def enqueue_command(self, cmd: Dict[str, Any]) -> None:
        self.command_queue.append(cmd)
        self.notify_queue()

    def cancel_command(self, cmd_id: str) -> bool:
        """Cancel a queued or running browser command and notify both extension & waiters."""
        self.command_queue = [c for c in self.command_queue if c.get("id") != cmd_id]
        cmd = self.command_history.get(cmd_id)
        if not cmd:
            return False
        if cmd.get("status") in ("COMPLETED", "FAILED", "CANCELLED"):
            return False
        cmd["status"] = "CANCELLED"
        cmd["cancelled"] = True
        cmd["error"] = "Stopped by user"
        cmd.setdefault("steps", []).append("⏹️ Generation stopped by user.")
        self.pending_cancels.append(
            {"command_id": cmd_id, "provider_id": str(cmd.get("providerId") or "auto")}
        )
        self.notify_command(cmd_id)
        self.notify_queue()
        return True

    async def wait_for_command(self, cmd_id: str, timeout_seconds: float = 110.0) -> Optional[Dict[str, Any]]:
        """Event-driven wait until a queued browser command reaches terminal status or times out."""
        loop = asyncio.get_running_loop()
        ev = asyncio.Event()
        with self._waiter_lock:
            self._cmd_waiters.setdefault(cmd_id, []).append((loop, ev))
        deadline = loop.time() + max(0.05, float(timeout_seconds))
        try:
            while True:
                cmd = self.command_history.get(cmd_id)
                if cmd and cmd.get("status") in ("COMPLETED", "FAILED", "CANCELLED"):
                    return cmd
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return cmd
                ev.clear()
                try:
                    await asyncio.wait_for(ev.wait(), timeout=min(remaining, 2.0))
                except asyncio.TimeoutError:
                    pass
        finally:
            with self._waiter_lock:
                lst = self._cmd_waiters.get(cmd_id, [])
                self._cmd_waiters[cmd_id] = [item for item in lst if item[1] is not ev]
                if not self._cmd_waiters.get(cmd_id):
                    self._cmd_waiters.pop(cmd_id, None)


state_manager = BridgeStateManager()


# -----------------------------------------------------------------------------
# Request & Response Schemas
# -----------------------------------------------------------------------------
class StagePromptRequest(BaseModel):
    provider_id: str = Field(default="meta_ai", description="Target provider ID (e.g. meta_ai)")
    prompt: str = Field(..., min_length=2, description="Prompt text")
    project_id: str = Field(..., description="Project ID to bind results to")
    panel_id: Optional[str] = Field(default=None, description="Optional Panel ID")
    aspect_ratio: str = Field(default="16:9", description="Desired aspect ratio")
    style_preset: str = Field(default="manga_cinematic", description="Visual style preset")


class ExecuteAutomatedRequest(BaseModel):
    provider_id: str = Field(default="auto", description="Provider ID (auto, meta_ai, chatgpt, gemini, claude, google_flow, custom)")
    prompt: str = Field(..., min_length=2, description="Prompt text")
    modality: str = Field(default="image", description="Task modality: image, text, video, vision")
    project_id: str = Field(default="default", description="Project ID to bind results to")
    panel_id: Optional[str] = Field(default=None, description="Optional Panel ID")
    aspect_ratio: str = Field(default="16:9", description="Desired aspect ratio")
    style_preset: str = Field(default="manga_cinematic", description="Visual style preset")
    reset_session: bool = Field(default=False, description="Reset browser chat session before sending")
    flow_project_id: Optional[str] = Field(default=None, description="Google Flow project UUID or URL")
    flow_mode: Optional[str] = Field(default=None, description="Google Flow generation mode")
    camera_motion: Optional[str] = Field(default=None, description="Camera motion preset")
    outputs_count: int = Field(default=1, ge=1, le=4, description="Number of variants to generate")
    profile_id: Optional[str] = Field(
        default=None,
        description="Optional Chrome profile ID so only that logged-in browser profile claims the command.",
    )
    custom_selectors: Optional[Dict[str, str]] = Field(default=None, description="Custom element selectors override")


class ExecuteTextRequest(BaseModel):
    provider_id: str = Field(default="auto", description="Provider ID: auto, chatgpt, gemini, claude, meta_ai")
    prompt: str = Field(..., min_length=2, description="Script, dialogue, or story prompt")
    system_persona: Optional[str] = Field(default=None, description="Optional persona modifier (screenwriter, critic, director)")
    project_id: str = Field(default="default", description="Project ID")
    reset_session: bool = Field(default=False, description="Start a fresh chat thread before prompting")
    custom_selectors: Optional[Dict[str, str]] = None


class CommandStepPayload(BaseModel):
    command_id: str
    step: str
    status: str = "RUNNING"


class CommandResultPayload(BaseModel):
    command_id: str
    success: bool
    provider_id: Optional[str] = None
    images: List[Dict[str, Any]] = []
    videos: List[Dict[str, Any]] = []
    text: Optional[str] = None
    markdown: Optional[str] = None
    dialogue_segments: List[Dict[str, Any]] = []
    verdict: Optional[str] = None
    defects: List[str] = []
    asset_id: Optional[str] = None
    rate_limited: bool = False
    http_status: Optional[int] = None
    retry_after_seconds: Optional[int] = None
    tab_url: Optional[str] = None
    youtube_result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class YouTubeUploadBridgeRequest(BaseModel):
    video_path: str = Field(..., min_length=1, description="Absolute local path to the MP4 video file")
    title: str = Field(..., min_length=1, max_length=100, description="Video title (<= 100 chars)")
    description: str = Field(default="", max_length=5000, description="Video description (<= 5000 chars)")
    tags: List[str] = Field(default_factory=list, description="SEO tags (auto-fitted to <= 500 chars)")
    thumbnail_path: Optional[str] = Field(default=None, description="Optional absolute local path to thumbnail image")
    channel_id: Optional[str] = Field(default=None, description="Target YouTube channel ID (UC...) for verification")
    channel_handle: Optional[str] = Field(default=None, description="Target YouTube @handle for verification/switching")
    channel_name: Optional[str] = Field(default=None, description="Target YouTube channel display name")
    profile_id: Optional[str] = Field(
        default=None,
        description="Optional Chrome profile ID (e.g. 'account_a') so only that browser profile claims this upload",
    )
    made_for_kids: bool = Field(..., description="Mandatory COPPA declaration (no default)")
    altered_content: Optional[bool] = Field(default=None, description="Optional 'Altered or synthetic content' declaration")
    visibility: str = Field(default="private", description="private | unlisted | public | schedule")
    schedule_date: Optional[str] = Field(default=None, description="Optional schedule date (e.g. 'Dec 30, 2026')")
    schedule_time: Optional[str] = Field(default=None, description="Optional schedule time (e.g. '18:00')")
    playlist: Optional[str] = Field(default=None, description="Optional playlist name to check")
    confirm_public: bool = Field(default=False, description="Must be true when visibility is 'public' or 'schedule'")
    auto_publish: bool = Field(default=True, description="True to click Save/Publish/Schedule; False to stop at Visibility")
    timeout_seconds: int = Field(default=1800, ge=60, le=7200, description="Max seconds to wait for upload transfer")
    custom_selectors: Optional[Dict[str, str]] = None


class ExecuteVideoRequest(BaseModel):
    provider_id: str = Field(default="auto", description="Provider ID: auto, google_flow, custom")
    prompt: str = Field(..., min_length=2, description="Video visual and motion description")
    aspect_ratio: str = Field(default="16:9", description="Aspect ratio: 16:9, 9:16")
    motion_intensity: Optional[str] = Field(default="normal", description="subtle, normal, dynamic")
    camera_motion: Optional[str] = Field(default=None, description="dolly, pan, tilt, zoom, orbit")
    flow_project_id: Optional[str] = Field(default=None, description="Google Flow project UUID or URL")
    flow_mode: Optional[str] = Field(default=None, description="text_to_video, frames_to_video, ingredients_to_video")
    outputs_count: int = Field(default=1, ge=1, le=4)
    reference_image_base64: Optional[str] = None
    reference_image_mime_type: Optional[str] = "image/png"
    project_id: str = Field(default="default")
    profile_id: Optional[str] = Field(
        default=None,
        description="Optional Chrome profile ID (e.g. 'account_a') so only that Google Flow Pro profile claims this job",
    )
    custom_selectors: Optional[Dict[str, str]] = None


class ImportVideoRequest(BaseModel):
    provider_id: str = Field(default="google_flow", description="Provider ID")
    source_url: str = Field(default="", description="Source video URL or blob URL")
    prompt: str = Field(..., description="Prompt that generated this video")
    project_id: str = Field(default="default", description="Project ID to store the asset under")
    panel_id: Optional[str] = Field(default=None, description="Optional Panel ID")
    width: Optional[int] = None
    height: Optional[int] = None
    duration_seconds: Optional[float] = None
    data_base64: Optional[str] = Field(default=None, description="Base64 encoded mp4 video bytes")
    mime_type: Optional[str] = Field(default="video/mp4", description="Video MIME type")
    file_path: Optional[str] = Field(default=None, description="Optional local file path")


class InspectImageRequest(BaseModel):
    provider_id: str = Field(default="auto", description="Target provider ID: auto, chatgpt, gemini")
    asset_id: Optional[str] = Field(default=None, description="Asset ID to inspect")
    image_base64: Optional[str] = Field(default=None, description="Base64 encoded image data if asset_id is not given")
    image_mime_type: Optional[str] = Field(default="image/png")
    prompt: Optional[str] = Field(
        default="Inspect this comic panel closely. Check for: 1. Anatomy defects (extra/missing arms, hands, distorted fingers/face). 2. Doubled objects or artifacts. 3. Stray text or watermarks. 4. Lighting & composition. Conclude with a clear verdict: PASS or DEFECTS, followed by an itemized list of any issues.",
        description="Vision critique prompt",
    )
    project_id: str = Field(default="default")
    profile_id: Optional[str] = Field(
        default=None,
        description="Optional Chrome profile ID (e.g. 'account_a') so only that Google Flow Pro profile claims this job",
    )
    custom_selectors: Optional[Dict[str, str]] = None


class TestSelectorsRequest(BaseModel):
    provider_id: str = Field(default="auto")
    custom_selectors: Optional[Dict[str, str]] = None


class TabStatusPayload(BaseModel):
    provider_id: str
    isOpen: Optional[bool] = None
    url: Optional[str] = None
    authState: Optional[str] = None
    isGenerating: Optional[bool] = None


class SaveSelectorsRequest(BaseModel):
    provider_id: str = Field(..., description="Provider ID or custom site key")
    selectors: Dict[str, str] = Field(default_factory=dict, description="Map of selector keys (input, submit, image, video, responseContainer)")


class SyncTabsPayload(BaseModel):
    providers: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    profile_id: Optional[str] = Field(default=None, description="Auto-assigned or custom Chrome profile ID")
    youtube_channel_ids: List[str] = Field(
        default_factory=list,
        description="YouTube Studio UC... channel IDs currently open in this Chrome profile",
    )
    google_flow_open: Optional[bool] = Field(
        default=None,
        description="Whether Google Flow is open in this Chrome profile",
    )


class ImportAssetRequest(BaseModel):
    provider_id: str = Field(default="meta_ai", description="Provider ID")
    source_url: str = Field(default="", description="Source image URL on provider site")
    prompt: str = Field(..., description="Prompt that generated this image")
    project_id: str = Field(..., description="Project ID to store the asset under")
    panel_id: Optional[str] = Field(default=None, description="Optional Panel ID")
    width: Optional[int] = None
    height: Optional[int] = None
    data_base64: Optional[str] = Field(default=None, description="Optional Base64 encoded image bytes")
    mime_type: Optional[str] = Field(default="image/png", description="Image MIME type")
    file_path: Optional[str] = Field(default=None, description="Optional local path if already downloaded")


class OpenTabRequest(BaseModel):
    provider_id: str = Field(default="meta_ai", description="Target provider ID (e.g. meta_ai, chatgpt, gemini, google_flow)")
    url: Optional[str] = Field(default=None, description="Optional direct project/chat URL override")
    profile_id: Optional[str] = Field(default=None, description="Optional target Chrome profile ID")


class InspectPageRequest(BaseModel):
    provider_id: str = Field(default="google_flow", description="Target provider ID (e.g. google_flow, youtube_studio)")
    profile_id: Optional[str] = Field(default=None, description="Optional target Chrome profile ID")
    url: Optional[str] = Field(default=None, description="Optional URL substring or target URL to inspect")
    capture_screenshot: bool = Field(default=True, description="Capture visible tab PNG screenshot")
    max_controls: int = Field(default=120, ge=10, le=300)


class KnowledgeObservationRequest(BaseModel):
    category: str
    feature_name: str
    summary: str
    source: str
    verification_status: str = "verified_live"
    confidence: float = 0.85
    account_context: str = ""
    workflow: str = ""
    ui_evidence: Dict[str, Any] = Field(default_factory=dict)
    limitations: str = ""


class KnowledgeRecipeRequest(BaseModel):
    recipe_id: str
    steps: List[str]
    preconditions: List[str] = Field(default_factory=list)
    postconditions: List[str] = Field(default_factory=list)
    fallback: str = ""
    verification_status: str = "verified_live"


class AccountCapabilityUpdateRequest(BaseModel):
    profile_id: str
    capabilities: Dict[str, Any] = Field(default_factory=dict)


class OpenSessionRequest(BaseModel):
    url: str = Field(default="https://www.meta.ai/", description="Website URL to open")


class ExecutePromptRequest(BaseModel):
    url: str = Field(..., description="Target website URL")
    prompt: str = Field(..., min_length=2, max_length=20000)
    extract_type: str = Field(default="all")
    project_id: Optional[str] = None
    headless: bool = True
    timeout_sec: float = 120.0


# -----------------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------------
def _normalize_profile_id(value: Optional[str]) -> Optional[str]:
    cleaned = (value or "").strip().lower()
    return cleaned or None


def _command_matches_profile(cmd: Dict[str, Any], profile_id: Optional[str]) -> bool:
    """Return True if a queued command may be claimed by the polling extension profile."""
    target = _normalize_profile_id(cmd.get("targetProfileId") or cmd.get("profileId"))
    if not target:
        return True
    return target == _normalize_profile_id(profile_id)


def _touch_profile(
    profile_id: str,
    *,
    youtube_channel_ids: Optional[List[str]] = None,
    google_flow_open: Optional[bool] = None,
) -> Dict[str, Any]:
    import time

    now = time.time()
    state_manager.connected_profiles[profile_id] = now
    entry = state_manager.profile_registry.setdefault(
        profile_id,
        {
            "profile_id": profile_id,
            "last_seen": now,
            "youtube_channel_ids": [],
            "google_flow_open": False,
            "google_flow_cooldown_until": None,
            "google_flow_rate_limit_reason": None,
        },
    )
    entry["last_seen"] = now
    if google_flow_open is not None:
        entry["google_flow_open"] = bool(google_flow_open)
    if youtube_channel_ids:
        existing = list(entry.get("youtube_channel_ids") or [])
        for raw_cid in youtube_channel_ids:
            cid = str(raw_cid or "").strip()
            if not cid:
                continue
            if cid not in existing:
                existing.append(cid)
            state_manager.channel_to_profile[cid] = profile_id
        entry["youtube_channel_ids"] = sorted(existing)
    return entry


def _pick_healthy_flow_profile() -> Optional[str]:
    """Round-robin pick among recently seen, open, non-rate-limited Google Flow profiles."""
    import time

    now = time.time()
    candidates: List[str] = []
    for pid in sorted(state_manager.profile_registry.keys()):
        entry = state_manager.profile_registry[pid]
        if (now - float(entry.get("last_seen") or 0.0)) >= 30.0:
            continue
        if not entry.get("google_flow_open"):
            continue
        cd = entry.get("google_flow_cooldown_until")
        if isinstance(cd, (int, float)) and cd > now:
            continue
        candidates.append(pid)
    if not candidates:
        return None
    picked = candidates[state_manager._flow_rr_index % len(candidates)]
    state_manager._flow_rr_index += 1
    return picked


@router.get("/status")
def get_browser_bridge_status() -> Dict[str, Any]:
    """Returns extension and native host installation status, detected provider tabs, and staged prompt."""
    import time
    now = time.time()
    is_installed = state_manager.check_native_host_installed()
    ext_active = (now - state_manager.extension_active_timestamp) < 20.0
    active_profiles = sorted(
        pid for pid, ts in state_manager.connected_profiles.items() if (now - ts) < 30.0
    )
    profiles_summary: Dict[str, Dict[str, Any]] = {}
    for pid, entry in sorted(state_manager.profile_registry.items()):
        age_s = round(now - float(entry.get("last_seen") or 0.0), 1)
        cd = entry.get("google_flow_cooldown_until")
        in_cooldown = bool(isinstance(cd, (int, float)) and cd > now)
        profiles_summary[pid] = {
            **entry,
            "active": age_s < 30.0,
            "last_seen_age_s": age_s,
            "google_flow_in_cooldown": in_cooldown,
        }
    
    # Auto-detect active provider
    active_prov = "meta_ai"
    for pid, pdata in state_manager.providers.items():
        if pdata.get("isOpen"):
            active_prov = pid
            break

    return {
        "success": True,
        "native_host_registered": is_installed,
        "extension_active": ext_active,
        "extension_supported": True,
        "active_provider": active_prov,
        "active_profiles": active_profiles,
        "profiles": profiles_summary,
        "channel_to_profile": dict(sorted(state_manager.channel_to_profile.items())),
        "providers": state_manager.providers,
        "staged_prompt": state_manager.staged_prompt,
        "commands_queued": len(state_manager.command_queue),
        "extension_last_poll_age_s": round(now - state_manager.extension_active_timestamp, 1)
        if state_manager.extension_active_timestamp
        else None,
        "presets": [
            {"id": pid, "name": pdata["name"], "url": pdata["default_url"]}
            for pid, pdata in state_manager.providers.items()
        ],
    }


@router.post("/open-tab")
def open_browser_tab(req: OpenTabRequest) -> Dict[str, Any]:
    """Queues an OPEN_TAB command for Chrome Extension to focus or launch the provider portal."""
    target_profile = _normalize_profile_id(req.profile_id)
    cmd_id = str(uuid.uuid4())
    provider_info = state_manager.providers.get(req.provider_id, {})
    default_url = req.url or provider_info.get("default_url", "https://www.meta.ai/")

    cmd = {
        "id": cmd_id,
        "type": "OPEN_TAB",
        "providerId": req.provider_id,
        "targetProfileId": target_profile,
        "url": default_url,
        "status": "QUEUED",
        "steps": [f"🚀 Opening or focusing browser tab for: {req.provider_id} ({default_url})"],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
    }
    state_manager.enqueue_command(cmd)
    logger.info("Queued OPEN_TAB command %s for provider %s (%s)", cmd_id, req.provider_id, default_url)
    return {
        "success": True,
        "command_id": cmd_id,
        "provider_id": req.provider_id,
        "url": default_url,
        "message": f"Tab open command queued for {req.provider_id}",
    }


@router.post("/execute-automated")
def execute_automated_browser_generation(req: ExecuteAutomatedRequest) -> Dict[str, Any]:
    """Queues a prompt for 100% automated browser execution in the active or selected provider tab."""
    cmd_id = str(uuid.uuid4())
    effective_provider = (req.provider_id or "auto").strip()
    if effective_provider == "auto":
        if req.modality == "image":
            effective_provider = "gemini"
        elif req.modality == "video":
            effective_provider = "google_flow"

    engineered_text = req.prompt
    if req.modality == "video":
        cmd_type = "EXECUTE_VIDEO_AUTOMATED"
    elif req.modality == "vision":
        cmd_type = "EXECUTE_VISION_INSPECT"
    elif req.modality == "text":
        cmd_type = "EXECUTE_TEXT_AUTOMATED"
    else:
        cmd_type = "EXECUTE_AUTOMATED"
    
    # Prompt engineering for image generation
    if req.modality == "image" and effective_provider == "meta_ai":
        try:
            engineer = MetaAIPromptEngineer()
            requirement = PanelRequirement(
                description=req.prompt,
                style_preset=req.style_preset if req.style_preset in engineer.STYLE_MODIFIERS else "manga_cinematic",
                aspect_ratio=req.aspect_ratio if req.aspect_ratio in ["1:1", "16:9", "9:16", "4:3", "3:4"] else "16:9",
                project_id=req.project_id,
                panel_id=req.panel_id,
            )
            engineered_text = engineer.engineer_prompt(requirement)
        except Exception as exc:
            logger.warning("Prompt engineer fallback: %s", exc)

    cmd = {
        "id": cmd_id,
        "type": cmd_type,
        "modality": req.modality,
        "providerId": effective_provider,
        "rawPrompt": req.prompt,
        "engineeredPrompt": engineered_text,
        "aspectRatio": req.aspect_ratio,
        "stylePreset": req.style_preset,
        "projectId": req.project_id,
        "panelId": req.panel_id,
        "resetSession": req.reset_session,
        "flowProjectId": req.flow_project_id,
        "flowMode": req.flow_mode,
        "cameraMotion": req.camera_motion,
        "outputsCount": req.outputs_count,
        "targetProfileId": _normalize_profile_id(req.profile_id),
        "customSelectors": merge_selectors(effective_provider, req.custom_selectors),
        "status": "QUEUED",
        "steps": [
            f"🚀 [1/6] Automated {req.modality} generation command queued for provider: {effective_provider}",
            "⏳ Waiting for Chrome Extension / Native Host to claim command...",
        ],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "videos": [],
        "text": None,
        "markdown": None,
        "dialogue_segments": [],
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd

    logger.info("Queued automated browser command %s (%s, provider=%s)", cmd_id, cmd_type, effective_provider)
    return {
        "success": True,
        "command_id": cmd_id,
        "status": "QUEUED",
        "message": f"Command queued for {effective_provider}",
    }


@router.post("/execute-video")
def execute_automated_video_generation(req: ExecuteVideoRequest) -> Dict[str, Any]:
    """Queues a video generation command for Google Flow / VideoFX or web video AI portals."""
    cmd_id = str(uuid.uuid4())
    engineered_text = req.prompt
    if req.camera_motion:
        engineered_text = f"{req.prompt}, {req.camera_motion} camera motion"

    target_profile = _normalize_profile_id(req.profile_id)
    auto_routed_profile = False
    if not target_profile and req.provider_id == "google_flow":
        picked = _pick_healthy_flow_profile()
        if picked:
            target_profile = picked
            auto_routed_profile = True
    cmd = {
        "id": cmd_id,
        "type": "EXECUTE_VIDEO_AUTOMATED",
        "modality": "video",
        "providerId": req.provider_id,
        "targetProfileId": target_profile,
        "autoRoutedProfile": auto_routed_profile,
        "rawPrompt": req.prompt,
        "engineeredPrompt": engineered_text,
        "aspectRatio": req.aspect_ratio,
        "motionIntensity": req.motion_intensity,
        "cameraMotion": req.camera_motion,
        "flowProjectId": req.flow_project_id,
        "flowMode": req.flow_mode,
        "outputsCount": req.outputs_count,
        "referenceImageBase64": req.reference_image_base64,
        "referenceImageMimeType": req.reference_image_mime_type,
        "projectId": req.project_id,
        "customSelectors": merge_selectors(req.provider_id, req.custom_selectors),
        "status": "QUEUED",
        "steps": [
            f"🚀 [1/6] Automated video generation command queued for provider: {req.provider_id}",
            (
                f"⏳ Waiting for Chrome profile '{target_profile}' to claim command..."
                if target_profile
                else "⏳ Waiting for Chrome Extension / Native Host to claim command..."
            ),
        ],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "videos": [],
        "text": None,
        "markdown": None,
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd

    logger.info("Queued video command %s (provider=%s, profile=%s): %s", cmd_id, req.provider_id, target_profile or "any", req.prompt[:60])
    return {
        "success": True,
        "command_id": cmd_id,
        "profile_id": target_profile,
        "status": "QUEUED",
        "message": f"Video generation queued for {req.provider_id}",
    }


@router.post("/execute-text")
def execute_automated_text_generation(req: ExecuteTextRequest) -> Dict[str, Any]:
    """Queues a text, screenplay, or narration generation command for ChatGPT, Gemini, or Meta AI."""
    cmd_id = str(uuid.uuid4())
    engineered_text = req.prompt
    if req.system_persona:
        engineered_text = f"[{req.system_persona.upper()}]\n{req.prompt}"

    cmd = {
        "id": cmd_id,
        "type": "EXECUTE_TEXT_AUTOMATED",
        "modality": "text",
        "providerId": req.provider_id,
        "rawPrompt": req.prompt,
        "engineeredPrompt": engineered_text,
        "projectId": req.project_id,
        "resetSession": req.reset_session,
        "customSelectors": merge_selectors(req.provider_id, req.custom_selectors),
        "status": "QUEUED",
        "steps": [
            f"🚀 [1/6] Automated text generation queued for provider: {req.provider_id}",
            "⏳ Waiting for Chrome Extension / Native Host to claim command...",
        ],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "text": None,
        "markdown": None,
        "dialogue_segments": [],
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd

    logger.info("Queued automated text command %s (provider=%s)", cmd_id, req.provider_id)
    return {
        "success": True,
        "command_id": cmd_id,
        "status": "QUEUED",
        "message": f"Text command queued for {req.provider_id}",
    }


@router.post("/inspect-image")
def queue_vision_inspection(req: InspectImageRequest) -> Dict[str, Any]:
    """Queues a multimodal vision inspection of a panel with ChatGPT or Google Gemini."""
    cmd_id = str(uuid.uuid4())
    b64_str = req.image_base64
    mime = req.image_mime_type or "image/png"

    if not b64_str and not req.asset_id:
        with SessionLocal() as db:
            latest = (
                db.query(AssetRecord)
                .filter(AssetRecord.asset_type == "image")
                .order_by(AssetRecord.created_at.desc())
                .first()
            )
            if latest:
                req.asset_id = latest.id

    if not b64_str and req.asset_id:
        with SessionLocal() as db:
            asset = db.query(AssetRecord).filter(AssetRecord.id == req.asset_id).first()
            if asset:
                project = db.query(ProjectRecord).filter(ProjectRecord.id == asset.project_id).first()
                workspace = Path(project.workspace_path) if project else None
                file_path = None
                if workspace:
                    p = resolve_contained_path(workspace, Path(asset.relative_path))
                    if p.exists():
                        file_path = p
                if not file_path:
                    out_p = STUDIO_OUTPUT_DIR / asset.filename
                    if out_p.exists():
                        file_path = out_p
                if file_path and file_path.exists():
                    raw_bytes = file_path.read_bytes()
                    b64_str = base64.b64encode(raw_bytes).decode("ascii")
                    mime = asset.content_type or "image/png"

    if not b64_str:
        raise HTTPException(status_code=400, detail="Either a valid asset_id or image_base64 must be provided")

    cmd = {
        "id": cmd_id,
        "type": "EXECUTE_VISION_INSPECT",
        "modality": "vision",
        "providerId": req.provider_id,
        "rawPrompt": req.prompt,
        "engineeredPrompt": req.prompt,
        "assetId": req.asset_id,
        "referenceImageBase64": b64_str,
        "referenceImageMimeType": mime,
        "projectId": req.project_id,
        "customSelectors": merge_selectors(req.provider_id, req.custom_selectors),
        "status": "QUEUED",
        "steps": [
            f"🚀 [1/6] Multimodal vision review command queued for provider: {req.provider_id}",
            "⏳ Waiting for Chrome Extension / Native Host to claim command...",
        ],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "text": None,
        "markdown": None,
        "verdict": None,
        "defects": [],
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd

    logger.info("Queued vision inspection command %s (provider=%s, asset=%s)", cmd_id, req.provider_id, req.asset_id)
    return {
        "success": True,
        "command_id": cmd_id,
        "status": "QUEUED",
        "message": f"Vision inspection queued for {req.provider_id}",
    }


@router.get("/poll-commands")
async def poll_commands_for_extension(
    wait_s: float = 0.0,
    profile_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Polled by Native Messaging Host and/or Chrome Extension; supports profile-filtered long-poll wakeup."""
    import time
    norm_profile = _normalize_profile_id(profile_id)
    now = time.time()
    state_manager.extension_active_timestamp = now
    if norm_profile:
        _touch_profile(norm_profile)

    def _has_matching_command() -> bool:
        return any(_command_matches_profile(c, norm_profile) for c in state_manager.command_queue)

    clamped_wait = min(max(float(wait_s or 0.0), 0.0), 25.0)
    if clamped_wait > 0 and not _has_matching_command() and not state_manager.pending_cancels:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + clamped_wait
        waiter = (loop, asyncio.Event())
        with state_manager._waiter_lock:
            state_manager._queue_waiters.append(waiter)
        try:
            while not _has_matching_command() and not state_manager.pending_cancels:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                waiter[1].clear()
                if _has_matching_command() or state_manager.pending_cancels:
                    break
                try:
                    await asyncio.wait_for(waiter[1].wait(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
        finally:
            with state_manager._waiter_lock:
                if waiter in state_manager._queue_waiters:
                    state_manager._queue_waiters.remove(waiter)
            ts = time.time()
            state_manager.extension_active_timestamp = ts
            if norm_profile:
                state_manager.connected_profiles[norm_profile] = ts

    pending: List[Dict[str, Any]] = []
    remaining_queue: List[Dict[str, Any]] = []
    for cmd in state_manager.command_queue:
        if _command_matches_profile(cmd, norm_profile):
            cmd["status"] = "DISPATCHED"
            cmd["updatedAt"] = datetime.now(timezone.utc).isoformat()
            if norm_profile:
                cmd["claimedByProfileId"] = norm_profile
                cmd["steps"].append(
                    f"⚡ [2/6] Dispatched to Chrome profile '{norm_profile}'! Locating browser tab..."
                )
            else:
                cmd["steps"].append("⚡ [2/6] Dispatched to Chrome Extension! Locating browser tab...")
            pending.append(cmd)
            state_manager.notify_command(cmd.get("id"))
        else:
            remaining_queue.append(cmd)
    state_manager.command_queue = remaining_queue

    cancels = list(state_manager.pending_cancels)
    if cancels and not norm_profile:
        state_manager.pending_cancels.clear()
    elif cancels:
        # Filter cancels to those relevant to this profile (or untargeted)
        matched_cancels: List[Dict[str, str]] = []
        kept_cancels: List[Dict[str, str]] = []
        for c in cancels:
            target = _normalize_profile_id(c.get("profile_id"))
            if not target or target == norm_profile:
                matched_cancels.append(c)
            else:
                kept_cancels.append(c)
        cancels = matched_cancels
        state_manager.pending_cancels = kept_cancels
    return {"success": True, "commands": pending, "cancel_commands": cancels, "profile_id": norm_profile}


@router.post("/cancel-command/{command_id}")
def cancel_browser_command(command_id: str) -> Dict[str, Any]:
    """Immediately cancels a queued or in-flight browser bridge command."""
    ok = state_manager.cancel_command(command_id)
    return {"success": ok, "command_id": command_id, "cancelled": ok}


@router.post("/command-step")
def record_command_step(payload: CommandStepPayload) -> Dict[str, Any]:
    """Records live progress step from the browser extension."""
    cmd = state_manager.command_history.get(payload.command_id)
    if cmd:
        # Ignore late progress steps after terminal state to preserve clean timeline ordering
        if cmd.get("status") not in ("COMPLETED", "FAILED", "CANCELLED"):
            if payload.step not in cmd["steps"][-2:]:
                cmd["steps"].append(payload.step)
            cmd["status"] = payload.status
            cmd["updatedAt"] = datetime.now(timezone.utc).isoformat()
            state_manager.notify_command(payload.command_id)
        logger.info("Command %s step: %s", payload.command_id, payload.step)
    return {"success": True}


@router.post("/command-result")
def record_command_result(payload: CommandResultPayload) -> Dict[str, Any]:
    """Records final result from the browser extension and imports images or text."""
    import time

    cmd = state_manager.command_history.get(payload.command_id)
    pid = payload.provider_id or (cmd.get("providerId") if cmd else None)
    err_low = (payload.error or "").lower()
    is_rate_limited = bool(
        payload.rate_limited
        or payload.http_status == 429
        or any(tok in err_low for tok in ("rate limit", "usage limit", "too many requests", "429"))
    )

    claimed_profile = _normalize_profile_id((cmd or {}).get("claimedByProfileId") or (cmd or {}).get("targetProfileId"))
    if claimed_profile and pid == "google_flow":
        prof_entry = _touch_profile(claimed_profile)
        if is_rate_limited:
            backoff_s = max(30, int(payload.retry_after_seconds or 300))
            prof_entry["google_flow_cooldown_until"] = time.time() + backoff_s
            prof_entry["google_flow_rate_limit_reason"] = payload.error or f"HTTP {payload.http_status or 429}"
        elif payload.success:
            prof_entry["google_flow_cooldown_until"] = None
            prof_entry["google_flow_rate_limit_reason"] = None

    if pid and pid in state_manager.providers:
        prov_state = state_manager.providers[pid]
        if is_rate_limited and not (claimed_profile and pid == "google_flow"):
            backoff_s = max(30, int(payload.retry_after_seconds or 300))
            prov_state["cooldownUntil"] = time.time() + backoff_s
            prov_state["rateLimitReason"] = payload.error or f"HTTP {payload.http_status or 429}"
        elif payload.success:
            prov_state["cooldownUntil"] = None
            prov_state["rateLimitReason"] = None
        if payload.tab_url:
            prov_state["url"] = payload.tab_url

    yt_res = payload.youtube_result or {}
    yt_cid = str(yt_res.get("channelId") or "").strip() if isinstance(yt_res, dict) else ""
    if claimed_profile and yt_cid:
        _touch_profile(claimed_profile, youtube_channel_ids=[yt_cid])

    # Persist adaptive INSPECT_PAGE_STATE snapshot & detect UI drift automatically
    if cmd and cmd.get("type") == "INSPECT_PAGE_STATE" and payload.success and payload.text:
        try:
            from engine.browser_bridge.flow_knowledge import record_ui_snapshot, snapshots_dir

            parsed = json.loads(payload.text)
            snap = parsed.get("snapshot") or {}
            shot_b64 = parsed.get("screenshotBase64")
            shot_path: Optional[str] = None
            if isinstance(shot_b64, str) and shot_b64:
                fname = f"{payload.command_id}_{snap.get('pageState', 'page')}.png"
                out_file = snapshots_dir() / fname
                out_file.write_bytes(base64.b64decode(shot_b64))
                shot_path = str(out_file)
            snap_res = record_ui_snapshot(
                provider_id=str(pid or "google_flow"),
                page_state=str(snap.get("pageState") or "unknown"),
                url=str(snap.get("url") or payload.tab_url or ""),
                fingerprint=str(snap.get("fingerprint") or ""),
                profile_id=str(parsed.get("profileId") or claimed_profile or "") or None,
                screenshot_path=shot_path,
                element_count=len(snap.get("controls") or []),
                auth_state=str(snap.get("authState") or "unknown"),
                alerts=list(snap.get("alerts") or []),
                controls_summary=list(snap.get("controls") or [])[:60],
            )
            cmd["snapshot"] = snap_res["snapshot"]
            cmd["drift_detected"] = snap_res["drift_detected"]
            cmd["drift_event"] = snap_res["drift_event"]
            cmd["screenshot_path"] = shot_path
            payload.text = json.dumps({
                "snapshot_id": snap_res["snapshot"]["id"],
                "pageState": snap.get("pageState"),
                "fingerprint": snap.get("fingerprint"),
                "drift_detected": snap_res["drift_detected"],
                "screenshot_path": shot_path,
                "authState": snap.get("authState"),
                "rateLimitDetected": snap.get("rateLimitDetected"),
                "captchaDetected": snap.get("captchaDetected"),
                "controls_count": len(snap.get("controls") or []),
                "agentTextSample": (snap.get("agentTextSample") or [])[:12],
            })
        except Exception as exc:
            logger.warning("Failed persisting INSPECT_PAGE_STATE snapshot: %s", exc)

    if cmd and (cmd.get("status") == "CANCELLED" or cmd.get("cancelled")):
        state_manager.notify_command(payload.command_id)
        return {"success": False, "cancelled": True, "imported_assets": [], "imported_videos": []}

    # If this was an inspection on an existing asset, save critique to provenance first
    if payload.asset_id and payload.verdict:
        try:
            with SessionLocal() as db:
                rec = db.query(AssetRecord).filter(AssetRecord.id == payload.asset_id).first()
                if rec:
                    prov = dict(rec.provenance or {})
                    prov["vision_review"] = {
                        "provider": payload.provider_id or "web_ai",
                        "verdict": payload.verdict,
                        "defects": payload.defects,
                        "critique": payload.text or payload.markdown,
                        "reviewed_at": datetime.now(timezone.utc).isoformat(),
                    }
                    rec.provenance = prov
                    db.commit()
                    logger.info("Persisted vision review to asset %s: %s", payload.asset_id, payload.verdict)
        except Exception as exc:
            logger.warning("Failed to persist vision review to asset: %s", exc)

    # Import any returned images/videos BEFORE marking cmd terminal so wait_for_command()
    # never wakes up with empty imported_assets/imported_videos.
    imported_assets: List[Dict[str, Any]] = []
    for img_data in payload.images:
        try:
            import_req = ImportAssetRequest(
                provider_id=payload.provider_id or (cmd.get("providerId") if cmd else "web_ai"),
                source_url=img_data.get("sourceUrl", ""),
                prompt=img_data.get("prompt") or (cmd.get("rawPrompt") if cmd else "Web AI Prompt"),
                project_id=img_data.get("projectId") or (cmd.get("projectId") if cmd else "default"),
                panel_id=img_data.get("panelId") or (cmd.get("panelId") if cmd else None),
                width=img_data.get("width"),
                height=img_data.get("height"),
                data_base64=img_data.get("dataBase64"),
                mime_type=img_data.get("mimeType", "image/png"),
                file_path=img_data.get("filePath"),
            )
            res = import_browser_asset(import_req)
            imported_assets.append(res)
        except Exception as exc:
            logger.warning("Failed to auto-import browser image candidate: %s", exc)

    imported_videos: List[Dict[str, Any]] = []
    for vid_data in (payload.videos or []):
        try:
            import_vid_req = ImportVideoRequest(
                provider_id=payload.provider_id or (cmd.get("providerId") if cmd else "google_flow"),
                source_url=vid_data.get("sourceUrl", ""),
                prompt=vid_data.get("prompt") or (cmd.get("rawPrompt") if cmd else "Web AI Video Prompt"),
                project_id=vid_data.get("projectId") or (cmd.get("projectId") if cmd else "default"),
                panel_id=vid_data.get("panelId") or (cmd.get("panelId") if cmd else None),
                width=vid_data.get("width"),
                height=vid_data.get("height"),
                duration_seconds=vid_data.get("durationSeconds"),
                data_base64=vid_data.get("dataBase64"),
                mime_type=vid_data.get("mimeType", "video/mp4"),
                file_path=vid_data.get("filePath"),
            )
            vid_res = import_browser_video(import_vid_req)
            imported_videos.append(vid_res)
        except Exception as exc:
            logger.warning("Failed to auto-import browser video candidate: %s", exc)

    if cmd:
        if cmd.get("status") == "CANCELLED" or cmd.get("cancelled"):
            state_manager.notify_command(payload.command_id)
            return {"success": False, "cancelled": True, "imported_assets": imported_assets, "imported_videos": imported_videos}
        cmd["error"] = payload.error
        cmd["rate_limited"] = is_rate_limited
        cmd["http_status"] = payload.http_status
        cmd["retry_after_seconds"] = payload.retry_after_seconds
        cmd["images"] = payload.images
        cmd["text"] = payload.text
        cmd["markdown"] = payload.markdown
        cmd["dialogue_segments"] = payload.dialogue_segments
        cmd["verdict"] = payload.verdict
        cmd["defects"] = payload.defects
        cmd["asset_id"] = payload.asset_id
        cmd["imported_assets"] = imported_assets
        cmd["imported_videos"] = imported_videos
        if payload.youtube_result:
            cmd["youtube_result"] = payload.youtube_result
            cmd["video_url"] = payload.youtube_result.get("videoUrl")
            cmd["video_id"] = payload.youtube_result.get("videoId")
            cmd["channel_id"] = payload.youtube_result.get("channelId")
            cmd["channel_name"] = payload.youtube_result.get("channelName")
        if payload.error:
            prefix = "⚠️ Rate limit hit" if is_rate_limited else "❌ Error during generation"
            cmd["steps"].append(f"{prefix}: {payload.error}")
        else:
            if cmd.get("type") == "TEST_SELECTORS":
                cmd["steps"].append(f"✓ Selector test finished: {payload.text or 'OK'}")
            elif cmd.get("type") == "EXECUTE_YOUTUBE_UPLOAD":
                url = (payload.youtube_result or {}).get("videoUrl") or payload.text or ""
                cmd["steps"].append(f"✓ [7/7] YouTube upload complete! {url}".strip())
            elif cmd.get("type") == "YOUTUBE_DETECT_CHANNEL":
                cmd["steps"].append(f"✓ Detected YouTube channel: {payload.text or 'OK'}")
            elif payload.verdict:
                cmd["steps"].append(f"✓ [6/6] Vision inspection complete! Verdict: {payload.verdict} ({len(payload.defects)} defect(s))")
            elif payload.text:
                cmd["steps"].append(f"✓ [6/6] Screenplay / Narration generated! Scraped {len(payload.text)} characters")
            elif payload.videos:
                cmd["steps"].append(f"✓ [6/6] Automated video generation complete! Scraped {len(payload.videos)} video(s)")
            else:
                cmd["steps"].append(f"✓ [6/6] Automated generation complete! Scraped {len(payload.images)} image(s)")
        cmd["status"] = "COMPLETED" if payload.success else "FAILED"
        state_manager.notify_command(payload.command_id)

    return {"success": True, "imported_assets": imported_assets, "imported_videos": imported_videos}


@router.get("/command-stream/{command_id}")
async def stream_command_status(command_id: str):
    """SSE stream pushing immediate updates for a browser command (<5ms latency)."""
    if command_id not in state_manager.command_history:
        raise HTTPException(status_code=404, detail="Command not found")

    async def event_gen():
        loop = asyncio.get_running_loop()
        last_fingerprint = ""
        while True:
            cmd = state_manager.command_history.get(command_id)
            if not cmd:
                break
            payload_json = json.dumps({"success": True, "command": cmd}, default=str)
            if payload_json != last_fingerprint:
                last_fingerprint = payload_json
                yield f"data: {payload_json}\n\n"
            if cmd.get("status") in ("COMPLETED", "FAILED", "CANCELLED"):
                break
            ev = asyncio.Event()
            waiter = (loop, ev)
            with state_manager._waiter_lock:
                state_manager._cmd_waiters.setdefault(command_id, []).append(waiter)
            try:
                await asyncio.wait_for(ev.wait(), timeout=15.0)
            except asyncio.TimeoutError:
                yield ": keepalive\n\n"
            finally:
                with state_manager._waiter_lock:
                    lst = state_manager._cmd_waiters.get(command_id, [])
                    if waiter in lst:
                        lst.remove(waiter)
                    if not lst:
                        state_manager._cmd_waiters.pop(command_id, None)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/command-status/{command_id}")
def get_command_status(command_id: str) -> Dict[str, Any]:
    """Returns live steps, status, and imported images for a command, expiring stale hung runs."""
    cmd = state_manager.command_history.get(command_id)
    if not cmd:
        raise HTTPException(status_code=404, detail="Command not found")

    if cmd.get("status") in ("DISPATCHED", "RUNNING"):
        ts_raw = cmd.get("updatedAt") or cmd.get("createdAt")
        if ts_raw:
            try:
                ts = datetime.fromisoformat(ts_raw)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                age_sec = (datetime.now(timezone.utc) - ts).total_seconds()
                # Fail fast when the extension claimed the command but never reported a
                # single progress step (tab missing, logged out, or content script not loaded).
                # A healthy run posts "[3/6] Locating prompt input..." within seconds.
                max_stale_s = (
                    max(360.0, float(cmd.get("timeoutSeconds") or 1800) + 120.0)
                    if cmd.get("type") == "EXECUTE_YOUTUBE_UPLOAD"
                    else 300.0
                )
                if cmd.get("status") == "DISPATCHED" and age_sec > 60.0:
                    cmd["status"] = "FAILED"
                    cmd["error"] = (
                        "EXTENSION_NO_PROGRESS: the browser extension claimed this command but "
                        "reported no progress for 60s. Check that the provider tab is open and "
                        "logged in inside the Chrome profile that has the PanelFlow extension, "
                        "reload the tab, and retry."
                    )
                    cmd["steps"].append(f"❌ {cmd['error']}")
                    cmd["updatedAt"] = datetime.now(timezone.utc).isoformat()
                    state_manager.notify_command(command_id)
                elif age_sec > max_stale_s:
                    cmd["status"] = "FAILED"
                    cmd["error"] = f"COMMAND_STALE_TIMEOUT: browser did not report completion within {int(max_stale_s)}s"
                    cmd["steps"].append(f"❌ {cmd['error']}")
            except Exception:
                pass

    return {"success": True, "command": cmd}


@router.post("/youtube-upload")
def queue_youtube_upload_via_extension(req: YouTubeUploadBridgeRequest) -> Dict[str, Any]:
    """Queues an automated YouTube Studio upload through the PanelFlow Chrome extension."""
    vis = req.visibility.strip().lower()
    if vis not in ("private", "unlisted", "public", "schedule"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="visibility must be one of: private, unlisted, public, schedule",
        )
    if vis in ("public", "schedule") and not req.confirm_public:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"CONFIRM_PUBLIC_REQUIRED: visibility='{vis}' requires confirm_public=true. "
                "Default to 'private' or 'unlisted', or confirm explicitly before going live."
            ),
        )

    video_file = Path(req.video_path).expanduser().resolve()
    if not video_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Video file not found on disk: {video_file}",
        )

    thumb_str: Optional[str] = None
    if req.thumbnail_path:
        thumb_file = Path(req.thumbnail_path).expanduser().resolve()
        if not thumb_file.is_file():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Thumbnail file not found on disk: {thumb_file}",
            )
        thumb_str = str(thumb_file)

    # Fit tags cleanly within YouTube's 500-character limit
    fitted_tags: List[str] = []
    used = 0
    for raw in req.tags:
        t = raw.strip().replace(",", "")
        if not t:
            continue
        if used + len(t) + 1 > 495:
            break
        fitted_tags.append(t)
        used += len(t) + 1

    target_profile = _normalize_profile_id(req.profile_id)
    auto_routed_profile = False
    if not target_profile and req.channel_id:
        learned = state_manager.channel_to_profile.get(req.channel_id.strip())
        if learned:
            target_profile = learned
            auto_routed_profile = True
    cmd_id = str(uuid.uuid4())
    cmd = {
        "id": cmd_id,
        "type": "EXECUTE_YOUTUBE_UPLOAD",
        "providerId": "youtube_studio",
        "videoPath": str(video_file),
        "thumbnailPath": thumb_str,
        "channelId": req.channel_id,
        "channelHandle": req.channel_handle,
        "channelName": req.channel_name,
        "targetProfileId": target_profile,
        "autoRoutedProfile": auto_routed_profile,
        "title": req.title.strip()[:100],
        "description": req.description[:5000],
        "tags": fitted_tags,
        "madeForKids": req.made_for_kids,
        "alteredContent": req.altered_content,
        "visibility": vis,
        "scheduleDate": req.schedule_date,
        "scheduleTime": req.schedule_time,
        "playlist": req.playlist,
        "confirmPublic": req.confirm_public,
        "autoPublish": req.auto_publish,
        "timeoutSeconds": req.timeout_seconds,
        "customSelectors": merge_selectors("youtube_studio", req.custom_selectors),
        "status": "QUEUED",
        "steps": [
            f"🚀 YouTube Studio upload queued ({vis.upper()}): {video_file.name}",
            (
                f"⏳ Waiting for Chrome profile '{target_profile}' to claim command..."
                if target_profile
                else "⏳ Waiting for PanelFlow Chrome Extension to claim command..."
            ),
        ],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "videos": [],
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd
    logger.info(
        "Queued YouTube Studio upload %s (%s, vis=%s, profile=%s)",
        cmd_id,
        video_file.name,
        vis,
        target_profile or "any",
    )
    return {
        "success": True,
        "command_id": cmd_id,
        "status": "QUEUED",
        "visibility": vis,
        "profile_id": target_profile,
        "auto_routed_profile": auto_routed_profile,
        "video_path": str(video_file),
        "message": "YouTube Studio upload queued for PanelFlow Browser Extension",
    }


@router.post("/youtube-detect-channel")
def queue_youtube_channel_detect(profile_id: Optional[str] = None) -> Dict[str, Any]:
    """Queues a probe to identify the currently active channel in the open YouTube Studio tab."""
    target_profile = _normalize_profile_id(profile_id)
    cmd_id = str(uuid.uuid4())
    cmd = {
        "id": cmd_id,
        "type": "YOUTUBE_DETECT_CHANNEL",
        "providerId": "youtube_studio",
        "targetProfileId": target_profile,
        "status": "QUEUED",
        "steps": [
            f"🔍 Detecting active YouTube Studio channel on profile '{target_profile}'..."
            if target_profile
            else "🔍 Detecting active YouTube Studio channel..."
        ],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "videos": [],
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd
    return {"success": True, "command_id": cmd_id, "profile_id": target_profile, "status": "QUEUED"}


@router.post("/test-selectors")
def queue_test_selectors(req: TestSelectorsRequest) -> Dict[str, Any]:
    """Queues a selector test command for the active tab to inspect page elements."""
    cmd_id = str(uuid.uuid4())
    cmd = {
        "id": cmd_id,
        "type": "TEST_SELECTORS",
        "providerId": req.provider_id,
        "customSelectors": merge_selectors(req.provider_id, req.custom_selectors),
        "status": "QUEUED",
        "steps": ["Testing element selectors on active tab..."],
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd
    return {"success": True, "command_id": cmd_id}


@router.get("/selectors")
def list_saved_selectors(provider_id: Optional[str] = None) -> Dict[str, Any]:
    """Returns persisted custom CSS selectors for one or all providers."""
    if provider_id:
        return {"success": True, "provider_id": provider_id, "selectors": get_selectors(provider_id)}
    return {"success": True, "selectors_by_provider": load_all_selectors()}


@router.post("/selectors")
def upsert_saved_selectors(req: SaveSelectorsRequest) -> Dict[str, Any]:
    """Persists custom CSS selectors for a provider ID."""
    saved = save_selectors(req.provider_id, req.selectors)
    return {"success": True, "provider_id": req.provider_id, "selectors": saved}


@router.delete("/selectors/{provider_id}")
def remove_saved_selectors(provider_id: str) -> Dict[str, Any]:
    """Clears persisted custom CSS selectors for a provider ID."""
    deleted = delete_selectors(provider_id)
    return {"success": True, "provider_id": provider_id, "deleted": deleted}


@router.get("/recent-assets")
def get_recent_browser_assets(limit: int = 30) -> Dict[str, Any]:
    """Fetches recent assets (images and videos) generated and imported via browser bridge."""
    with SessionLocal() as db:
        records = (
            db.query(AssetRecord)
            .filter(
                AssetRecord.asset_type.in_(["image", "video"]),
                (AssetRecord.filename.like("browser_%")) | (AssetRecord.relative_path.like("%browser_bridge%"))
            )
            .order_by(AssetRecord.created_at.desc())
            .limit(limit)
            .all()
        )
        if not records:
            all_assets = (
                db.query(AssetRecord)
                .filter(AssetRecord.asset_type.in_(["image", "video"]))
                .order_by(AssetRecord.created_at.desc())
                .limit(100)
                .all()
            )
            records = [r for r in all_assets if (r.provenance or {}).get("source") == "browser_bridge"][:limit]

        browser_assets = []
        for r in records:
            prov = r.provenance or {}
            is_vid = r.asset_type == "video"
            browser_assets.append({
                "id": r.id,
                "asset_type": r.asset_type or "image",
                "filename": r.filename,
                "relative_path": r.relative_path,
                "url": f"/api/browser-bridge/assets/{r.id}/video" if is_vid else f"/api/browser-bridge/assets/{r.id}/file",
                "video_url": f"/api/browser-bridge/assets/{r.id}/video" if is_vid else None,
                "thumb_url": f"/api/browser-bridge/assets/{r.id}/thumb" if not is_vid else None,
                "output_url": f"/outputs/{r.filename}",
                "width": r.width,
                "height": r.height,
                "duration": prov.get("duration_seconds", 5.0) if is_vid else None,
                "provider": prov.get("provider", "web_ai"),
                "prompt": prov.get("prompt", ""),
                "imported_at": prov.get("imported_at") or (r.created_at.isoformat() if r.created_at else None),
                "vision_review": prov.get("vision_review"),
            })
        return {"success": True, "assets": browser_assets}


@router.get("/assets/{asset_id}/file")
def get_browser_asset_file(asset_id: str):
    """Serves the full-resolution image file for a given asset ID."""
    with SessionLocal() as db:
        asset = db.query(AssetRecord).filter(AssetRecord.id == asset_id).first()
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")
        project = db.query(ProjectRecord).filter(ProjectRecord.id == asset.project_id).first()
        workspace = Path(project.workspace_path) if project else None

    # Check project workspace
    if workspace:
        file_path = resolve_contained_path(workspace, Path(asset.relative_path))
        if file_path.exists():
            return FileResponse(file_path, media_type=asset.content_type or "image/png", filename=asset.filename)

    # Check STUDIO_OUTPUT_DIR fallback
    out_path = STUDIO_OUTPUT_DIR / asset.filename
    if out_path.exists():
        return FileResponse(out_path, media_type=asset.content_type or "image/png", filename=asset.filename)

    raise HTTPException(status_code=404, detail=f"Image file '{asset.filename}' not found on disk")


@router.get("/assets/{asset_id}/video")
def get_browser_asset_video(asset_id: str):
    """Serves the full video file for a given asset ID with streaming playback support."""
    with SessionLocal() as db:
        asset = db.query(AssetRecord).filter(AssetRecord.id == asset_id).first()
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")
        project = db.query(ProjectRecord).filter(ProjectRecord.id == asset.project_id).first()
        workspace = Path(project.workspace_path) if project else None

    # Check project workspace
    if workspace:
        file_path = resolve_contained_path(workspace, Path(asset.relative_path))
        if file_path.exists():
            return FileResponse(file_path, media_type="video/mp4", filename=asset.filename)

    # Check STUDIO_OUTPUT_DIR fallback
    out_path = STUDIO_OUTPUT_DIR / asset.filename
    if out_path.exists():
        return FileResponse(out_path, media_type="video/mp4", filename=asset.filename)

    raise HTTPException(status_code=404, detail=f"Video file '{asset.filename}' not found on disk")


@router.get("/assets/{asset_id}/thumb")
def get_browser_asset_thumb(asset_id: str):
    """Serves the thumbnail for a given asset ID."""
    with SessionLocal() as db:
        asset = db.query(AssetRecord).filter(AssetRecord.id == asset_id).first()
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")
        project = db.query(ProjectRecord).filter(ProjectRecord.id == asset.project_id).first()
        workspace = Path(project.workspace_path) if project else None

    if workspace:
        thumb_name = f"thumb_{asset_id[:8]}.webp"
        thumb_rel = Path("assets") / "images" / "browser_bridge" / thumb_name
        thumb_path = resolve_contained_path(workspace, thumb_rel)
        if thumb_path.exists():
            return FileResponse(thumb_path, media_type="image/webp")

    return get_browser_asset_file(asset_id)


@router.post("/stage-prompt")
def stage_prompt_for_browser(req: StagePromptRequest) -> Dict[str, Any]:
    """Prepares and stages an engineered prompt for user review in the browser extension."""
    provider = state_manager.providers.get(req.provider_id)
    if not provider:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown provider '{req.provider_id}'",
        )

    # Use MetaAIPromptEngineer if Meta AI is selected
    if req.provider_id == "meta_ai":
        engineer = MetaAIPromptEngineer()
        requirement = PanelRequirement(
            description=req.prompt,
            style_preset=req.style_preset if req.style_preset in engineer.STYLE_MODIFIERS else "manga_cinematic",
            aspect_ratio=req.aspect_ratio if req.aspect_ratio in ["1:1", "16:9", "9:16", "4:3", "3:4"] else "16:9",
            project_id=req.project_id,
            panel_id=req.panel_id,
        )
        engineered_text = engineer.engineer_prompt(requirement)
    else:
        engineered_text = req.prompt

    staged_data = {
        "providerId": req.provider_id,
        "rawPrompt": req.prompt,
        "engineeredPrompt": engineered_text,
        "aspectRatio": req.aspect_ratio,
        "stylePreset": req.style_preset,
        "projectId": req.project_id,
        "panelId": req.panel_id,
        "stagedAt": datetime.now(timezone.utc).isoformat(),
    }
    state_manager.staged_prompt = staged_data

    logger.info("Staged prompt for provider %s: %s", req.provider_id, req.prompt[:60])
    return {
        "success": True,
        "message": f"Prompt staged for {provider['name']}",
        "staged_prompt": staged_data,
    }


@router.post("/tab-status")
def update_tab_status(payload: TabStatusPayload) -> Dict[str, Any]:
    """Called by Native Messaging Host or Extension to sync active tab state."""
    provider = state_manager.providers.get(payload.provider_id)
    if provider:
        if payload.isOpen is not None:
            provider["isOpen"] = payload.isOpen
        if payload.url is not None:
            provider["url"] = payload.url
        if payload.authState is not None:
            provider["authState"] = payload.authState
        if payload.isGenerating is not None:
            provider["isGenerating"] = payload.isGenerating

    return {"success": True, "provider_id": payload.provider_id}


@router.post("/sync-tabs")
def sync_all_tab_statuses(payload: SyncTabsPayload) -> Dict[str, Any]:
    """Called periodically by the Chrome extension to sync all open/closed portal tab states."""
    import time
    from engine.memory.store import ensure_memory_tables, mark_provider_url_changed

    now = time.time()
    state_manager.extension_active_timestamp = now
    norm_profile = _normalize_profile_id(payload.profile_id)
    if norm_profile:
        _touch_profile(
            norm_profile,
            youtube_channel_ids=payload.youtube_channel_ids,
            google_flow_open=payload.google_flow_open,
        )
    changed_urls: List[tuple[str, str]] = []
    for pid, pinfo in payload.providers.items():
        target = state_manager.providers.get(pid)
        if not target:
            continue
        prev_url = str(target.get("url") or "")
        if "isOpen" in pinfo:
            target["isOpen"] = bool(pinfo["isOpen"])
        if pinfo.get("url"):
            new_url = str(pinfo["url"])
            target["url"] = new_url
            if prev_url and new_url.split("?")[0].rstrip("/") != prev_url.split("?")[0].rstrip("/"):
                changed_urls.append((pid, new_url))
        elif not pinfo.get("isOpen"):
            target["url"] = target["default_url"]
        if pinfo.get("authState"):
            target["authState"] = pinfo["authState"]
        cooldown_until = target.get("cooldownUntil")
        if isinstance(cooldown_until, (int, float)) and cooldown_until <= now:
            target["cooldownUntil"] = None
            target["rateLimitReason"] = None

    if changed_urls:
        try:
            with SessionLocal() as db:
                ensure_memory_tables(db.get_bind())
                for pid, new_url in changed_urls:
                    mark_provider_url_changed(db, pid, new_url)
        except Exception as exc:
            logger.debug("Cursor URL-change sync skipped: %s", exc)
    return {"success": True, "providers": state_manager.providers}


@router.post("/prompt-staged-ack")
def acknowledge_prompt_staged(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Acknowledges receipt of prompt staging by the extension."""
    logger.info("Extension acknowledged prompt staging: %s", payload)
    return {"success": True}


@router.post("/import-asset")
def import_browser_asset(req: ImportAssetRequest) -> Dict[str, Any]:
    """Ingests, validates, deduplicates, and registers an image generated in the browser."""
    # 1. Verify and resolve project (with fallback if 'default' or missing)
    with SessionLocal() as db:
        project = None
        if req.project_id and req.project_id != "default":
            project = db.query(ProjectRecord).filter(ProjectRecord.id == req.project_id).first()
        
        if not project:
            # Fallback to the latest active project, or auto-create default project
            project = db.query(ProjectRecord).order_by(ProjectRecord.updated_at.desc()).first()
            if not project:
                local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home())
                default_ws = Path(local_app_data) / "PanelFlow Studio" / "projects" / "default"
                default_ws.mkdir(parents=True, exist_ok=True)
                project = ProjectRecord(
                    id="default",
                    title="Default Web AI Workspace",
                    source_type="web_bridge",
                    workspace_path=str(default_ws),
                )
                db.add(project)
                db.commit()
                db.refresh(project)

        req.project_id = project.id
        project_workspace = Path(project.workspace_path)

    # 2. Extract image bytes with multiple resilient fallbacks
    image_bytes: Optional[bytes] = None
    if req.data_base64:
        try:
            b64_str = req.data_base64.strip()
            if "," in b64_str:
                b64_str = b64_str.split(",", 1)[1]
            image_bytes = base64.b64decode(b64_str)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid base64 image data: {exc}",
            ) from exc
    elif req.source_url and req.source_url.startswith("data:"):
        try:
            b64_str = req.source_url.split(",", 1)[1] if "," in req.source_url else req.source_url
            image_bytes = base64.b64decode(b64_str)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid data URI image data: {exc}",
            ) from exc
    elif req.file_path and Path(req.file_path).is_file():
        try:
            image_bytes = Path(req.file_path).read_bytes()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unable to read image file '{req.file_path}': {exc}",
            ) from exc
    elif req.source_url and req.source_url.startswith(("http://", "https://")):
        # Direct server-side download bypasses browser CORS restrictions
        try:
            import httpx

            referer_map = {
                "meta_ai": "https://www.meta.ai/",
                "chatgpt": "https://chatgpt.com/",
                "gemini": "https://gemini.google.com/",
                "grok": "https://grok.com/",
                "qwen": "https://chat.qwen.ai/",
            }
            req_headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Sec-Fetch-Dest": "image",
                "Sec-Fetch-Mode": "no-cors",
            }
            if req.provider_id in referer_map:
                req_headers["Referer"] = referer_map[req.provider_id]
            with httpx.Client(follow_redirects=True, timeout=25.0) as client:
                resp = client.get(req.source_url, headers=req_headers)
                resp.raise_for_status()
                image_bytes = resp.content
            logger.info("Successfully downloaded image (%d bytes) from source_url", len(image_bytes))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to fetch image from source URL '{req.source_url}': {exc}",
            ) from exc
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either data_base64, source_url (http/data), or a valid file_path must be provided",
        )

    # 3. Validate image using PIL
    try:
        pil_img = Image.open(io.BytesIO(image_bytes))
        pil_img.verify()
        # Re-open for dimension extraction after verify()
        pil_img = Image.open(io.BytesIO(image_bytes))
        width, height = pil_img.size
        img_format = (pil_img.format or "PNG").upper()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Corrupt or invalid image payload: {exc}",
        ) from exc

    # 4. Deduplication via SHA-256
    sha256_hash = hashlib.sha256(image_bytes).hexdigest()
    dhash_val = hex(PanelQualityReviewer.compute_dhash(pil_img))[2:]

    with SessionLocal() as db:
        existing = (
            db.query(AssetRecord)
            .filter(AssetRecord.project_id == req.project_id, AssetRecord.sha256 == sha256_hash)
            .first()
        )
        if existing:
            logger.info("Deduplication match: Asset %s already exists with SHA-256 %s", existing.id, sha256_hash)
            return {
                "success": True,
                "deduplicated": True,
                "asset_id": existing.id,
                "filename": existing.filename,
                "relative_path": existing.relative_path,
                "url": f"/api/browser-bridge/assets/{existing.id}/file",
                "thumb_url": f"/api/browser-bridge/assets/{existing.id}/thumb",
                "output_url": f"/outputs/{existing.filename}",
                "sha256": existing.sha256,
                "status": existing.status,
            }

        # 5. Persist file within contained project directory
        asset_id = str(uuid.uuid4())
        ext = {"PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}.get(img_format, ".jpg")
        filename = f"browser_{req.provider_id}_{asset_id[:8]}{ext}"
        relative_dir = Path("assets") / "images" / "browser_bridge"
        relative_file = relative_dir / filename

        # Ensure directory exists within workspace
        dest_path = resolve_contained_path(project_workspace, relative_file)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(image_bytes)

        # Mirror to STUDIO_OUTPUT_DIR so it is instantly available in ChronoFlow gallery and /outputs
        try:
            STUDIO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            output_dest = STUDIO_OUTPUT_DIR / filename
            output_dest.write_bytes(image_bytes)
        except Exception as exc:
            logger.warning("Could not mirror asset to STUDIO_OUTPUT_DIR: %s", exc)

        # 6. Generate Thumbnail (256x256 WebP)
        thumb_filename = f"thumb_{asset_id[:8]}.webp"
        thumb_rel_file = relative_dir / thumb_filename
        thumb_dest_path = resolve_contained_path(project_workspace, thumb_rel_file)
        try:
            thumb_img = pil_img.copy()
            thumb_img.thumbnail((256, 256))
            thumb_img.save(thumb_dest_path, "WEBP", quality=85)
        except Exception as exc:
            logger.warning("Failed to generate thumbnail for asset %s: %s", asset_id, exc)

        # 7. Record provenance metadata
        provenance_data = {
            "source": "browser_bridge",
            "provider": req.provider_id,
            "source_url": req.source_url,
            "prompt": req.prompt,
            "panel_id": req.panel_id,
            "dhash": dhash_val,
            "user_consent_granted": True,
            "imported_at": datetime.now(timezone.utc).isoformat(),
        }

        # 8. Create AssetRecord in database
        asset_record = AssetRecord(
            id=asset_id,
            project_id=req.project_id,
            asset_type="image",
            filename=filename,
            relative_path=str(relative_file).replace("\\", "/"),
            content_type=f"image/{img_format.lower()}",
            width=width,
            height=height,
            byte_size=len(image_bytes),
            sha256=sha256_hash,
            provenance=provenance_data,
            status="READY",
        )
        db.add(asset_record)
        db.commit()

        logger.info(
            "Successfully ingested browser image into project %s: asset_id=%s, size=%dx%d",
            req.project_id,
            asset_id,
            width,
            height,
        )

        return {
            "success": True,
            "deduplicated": False,
            "asset_id": asset_id,
            "filename": filename,
            "relative_path": str(relative_file).replace("\\", "/"),
            "url": f"/api/browser-bridge/assets/{asset_id}/file",
            "thumb_url": f"/api/browser-bridge/assets/{asset_id}/thumb",
            "output_url": f"/outputs/{filename}",
            "width": width,
            "height": height,
            "byte_size": len(image_bytes),
            "sha256": sha256_hash,
            "provenance": provenance_data,
            "status": "READY",
        }


@router.post("/import-video")
def import_browser_video(req: ImportVideoRequest) -> Dict[str, Any]:
    """Ingests, validates, deduplicates, and registers an MP4 video generated in the browser."""
    # 1. Resolve project
    with SessionLocal() as db:
        project = None
        if req.project_id and req.project_id != "default":
            project = db.query(ProjectRecord).filter(ProjectRecord.id == req.project_id).first()
        if not project:
            project = db.query(ProjectRecord).order_by(ProjectRecord.updated_at.desc()).first()
            if not project:
                local_app_data = os.environ.get("LOCALAPPDATA") or str(Path.home())
                default_ws = Path(local_app_data) / "PanelFlow Studio" / "projects" / "default"
                default_ws.mkdir(parents=True, exist_ok=True)
                project = ProjectRecord(
                    id="default",
                    title="Default Web AI Workspace",
                    source_type="web_bridge",
                    workspace_path=str(default_ws),
                )
                db.add(project)
                db.commit()
                db.refresh(project)

        req.project_id = project.id
        project_workspace = Path(project.workspace_path)

    # 2. Extract video bytes
    video_bytes: Optional[bytes] = None
    if req.data_base64:
        try:
            b64_str = req.data_base64.strip()
            if "," in b64_str:
                b64_str = b64_str.split(",", 1)[1]
            video_bytes = base64.b64decode(b64_str)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid base64 video data: {exc}",
            ) from exc
    elif req.file_path and Path(req.file_path).is_file():
        try:
            video_bytes = Path(req.file_path).read_bytes()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unable to read video file '{req.file_path}': {exc}",
            ) from exc
    elif req.source_url and req.source_url.startswith(("http://", "https://")):
        try:
            import httpx

            req_headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept": "video/mp4,video/*,*/*;q=0.8",
                "Referer": "https://flow.google.com/",
            }
            with httpx.Client(follow_redirects=True, timeout=60.0) as client:
                resp = client.get(req.source_url, headers=req_headers)
                resp.raise_for_status()
                video_bytes = resp.content
            logger.info("Successfully downloaded video (%d bytes) from source_url", len(video_bytes))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to fetch video from source URL '{req.source_url}': {exc}",
            ) from exc
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either data_base64, source_url (http), or a valid file_path must be provided",
        )

    # 3. Deduplication via SHA-256
    sha256_hash = hashlib.sha256(video_bytes).hexdigest()

    with SessionLocal() as db:
        existing = (
            db.query(AssetRecord)
            .filter(AssetRecord.project_id == req.project_id, AssetRecord.sha256 == sha256_hash)
            .first()
        )
        if existing:
            logger.info("Deduplication match: Video asset %s already exists with SHA-256 %s", existing.id, sha256_hash)
            return {
                "success": True,
                "deduplicated": True,
                "asset_id": existing.id,
                "filename": existing.filename,
                "relative_path": existing.relative_path,
                "url": f"/api/browser-bridge/assets/{existing.id}/video",
                "output_url": f"/outputs/{existing.filename}",
                "sha256": existing.sha256,
                "status": existing.status,
            }

        # 4. Persist video file within project workspace
        asset_id = str(uuid.uuid4())
        filename = f"browser_{req.provider_id}_{asset_id[:8]}.mp4"
        relative_dir = Path("assets") / "videos" / "browser_bridge"
        relative_file = relative_dir / filename

        dest_path = resolve_contained_path(project_workspace, relative_file)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(video_bytes)

        # Mirror to STUDIO_OUTPUT_DIR so it is instantly available in ChronoFlow gallery and /outputs
        try:
            STUDIO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            output_dest = STUDIO_OUTPUT_DIR / filename
            output_dest.write_bytes(video_bytes)
        except Exception as exc:
            logger.warning("Could not mirror video to STUDIO_OUTPUT_DIR: %s", exc)

        # 5. Provenance & metadata
        provenance_data = {
            "source": "browser_bridge",
            "provider": req.provider_id,
            "source_url": req.source_url,
            "prompt": req.prompt,
            "panel_id": req.panel_id,
            "duration_seconds": req.duration_seconds or 5.0,
            "user_consent_granted": True,
            "imported_at": datetime.now(timezone.utc).isoformat(),
        }

        asset_record = AssetRecord(
            id=asset_id,
            project_id=req.project_id,
            asset_type="video",
            filename=filename,
            relative_path=str(relative_file).replace("\\", "/"),
            content_type="video/mp4",
            width=req.width or 1280,
            height=req.height or 720,
            byte_size=len(video_bytes),
            sha256=sha256_hash,
            provenance=provenance_data,
            status="READY",
        )
        db.add(asset_record)
        db.commit()

        logger.info("Successfully imported browser video asset %s (%s, %d bytes)", asset_id, filename, len(video_bytes))
        return {
            "success": True,
            "deduplicated": False,
            "asset_id": asset_id,
            "filename": filename,
            "relative_path": str(relative_file).replace("\\", "/"),
            "url": f"/api/browser-bridge/assets/{asset_id}/video",
            "output_url": f"/outputs/{filename}",
            "width": req.width or 1280,
            "height": req.height or 720,
            "duration": req.duration_seconds or 5.0,
            "sha256": sha256_hash,
            "status": "READY",
        }


# -----------------------------------------------------------------------------
# Legacy Compatibility Endpoints
# -----------------------------------------------------------------------------
@router.post("/open-session")
def open_interactive_session(req: OpenSessionRequest) -> Dict[str, Any]:
    """Directs user to open the provider website in their default browser."""
    import webbrowser

    target_url = req.url or "https://www.meta.ai/"
    try:
        webbrowser.open(target_url)
        return {
            "success": True,
            "message": f"Opened {target_url} in your default browser.",
            "url": target_url,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to open browser: {exc}",
        ) from exc


@router.post("/execute")
async def execute_browser_prompt(req: ExecutePromptRequest) -> Dict[str, Any]:
    """Compatibility shim for execute: stages prompt for user review."""
    return stage_prompt_for_browser(
        StagePromptRequest(
            provider_id="meta_ai" if "meta" in req.url else "chatgpt",
            prompt=req.prompt,
            project_id=req.project_id or "default",
        )
    )


@router.post("/generate-with-review")
async def generate_with_prompt_engineer_and_review(
    req: PanelRequirement,
    headless: bool = True,
    timeout_sec: float = 120.0,
) -> MetaAIWorkflowResult:
    """Delegates to prompt engineering and stages prompt in browser bridge."""
    engineer = MetaAIPromptEngineer()
    engineered = engineer.engineer_prompt(req)

    stage_prompt_for_browser(
        StagePromptRequest(
            provider_id="meta_ai",
            prompt=req.description,
            project_id=req.project_id or "default",
            panel_id=req.panel_id,
            aspect_ratio=req.aspect_ratio,
            style_preset=req.style_preset,
        )
    )

    return MetaAIWorkflowResult(
        success=True,
        engineered_prompt=engineered,
        platform="meta_ai",
        generated_images=[],
        review=None,
        execution_time_sec=0.0,
        error=None,
    )


# -----------------------------------------------------------------------------
# Adaptive Visual Inspection & Persistent Google Flow Knowledge Base Routes
# -----------------------------------------------------------------------------
@router.post("/reload-extension")
def queue_extension_reload(profile_id: Optional[str] = None) -> Dict[str, Any]:
    """Queue a remote chrome.runtime.reload() so future rebuilds never need manual Chrome reloads."""
    target_profile = _normalize_profile_id(profile_id)
    cmd_id = str(uuid.uuid4())
    cmd = {
        "id": cmd_id,
        "type": "RELOAD_EXTENSION",
        "providerId": "auto",
        "targetProfileId": target_profile,
        "status": "QUEUED",
        "steps": [f"🔄 Reload extension queued (profile={target_profile or 'any'})"],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "videos": [],
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd
    return {"success": True, "command_id": cmd_id, "profile_id": target_profile, "status": "QUEUED"}


@router.post("/inspect-page")
def queue_inspect_page(req: InspectPageRequest) -> Dict[str, Any]:
    """Queue an adaptive DOM/a11y + screenshot inspection on a browser profile."""
    target_profile = _normalize_profile_id(req.profile_id)
    cmd_id = str(uuid.uuid4())
    cmd = {
        "id": cmd_id,
        "type": "INSPECT_PAGE_STATE",
        "providerId": req.provider_id,
        "targetProfileId": target_profile,
        "url": req.url,
        "captureScreenshot": req.capture_screenshot,
        "maxControls": req.max_controls,
        "status": "QUEUED",
        "steps": [
            f"👁️ Page state inspection queued ({req.provider_id}, profile={target_profile or 'any'})"
        ],
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "error": None,
        "images": [],
        "videos": [],
    }
    state_manager.enqueue_command(cmd)
    state_manager.command_history[cmd_id] = cmd
    return {
        "success": True,
        "command_id": cmd_id,
        "profile_id": target_profile,
        "status": "QUEUED",
    }


@router.get("/knowledge/search")
def search_flow_knowledge(
    query: str = "",
    category: Optional[str] = None,
    verification_status: Optional[str] = None,
    limit: int = 25,
) -> Dict[str, Any]:
    from engine.browser_bridge.flow_knowledge import search_knowledge

    return {
        "success": True,
        **search_knowledge(
            query=query,
            category=category,
            verification_status=verification_status,
            limit=limit,
        ),
    }


@router.post("/knowledge/observations")
def add_flow_observation(req: KnowledgeObservationRequest) -> Dict[str, Any]:
    from engine.browser_bridge.flow_knowledge import record_observation

    try:
        obs = record_observation(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"success": True, "observation": obs}


@router.post("/knowledge/recipes")
def upsert_flow_recipe(req: KnowledgeRecipeRequest) -> Dict[str, Any]:
    from engine.browser_bridge.flow_knowledge import upsert_recipe

    try:
        recipe = upsert_recipe(**req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"success": True, "recipe": recipe}


@router.get("/knowledge/accounts")
def list_flow_account_capabilities() -> Dict[str, Any]:
    from engine.browser_bridge.flow_knowledge import get_account_matrix

    return {"success": True, **get_account_matrix()}


@router.post("/knowledge/accounts")
def save_flow_account_capabilities(req: AccountCapabilityUpdateRequest) -> Dict[str, Any]:
    from engine.browser_bridge.flow_knowledge import update_account_capability

    try:
        entry = update_account_capability(req.profile_id, req.capabilities)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {"success": True, "account": entry}
