"""Multimodal media staging and image/video analysis helpers for Unified Chat."""
from __future__ import annotations

import base64
import logging
import mimetypes
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import httpx
import numpy as np

from engine.config.settings import settings
from engine.security.paths import resolve_contained_path

logger = logging.getLogger("panelflow.memory.media")

_ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
_ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
_MAX_UPLOAD_BYTES = 80 * 1024 * 1024  # 80 MB


def chat_media_dir() -> Path:
    d = Path(settings.app_data_dir) / "chat_media"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_uploaded_media(
    raw_bytes: bytes,
    *,
    filename: str = "upload.bin",
    mime_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Store user-uploaded image or video safely under app_data/chat_media with generated UUID name."""
    if not raw_bytes:
        raise ValueError("Uploaded file is empty")
    if len(raw_bytes) > _MAX_UPLOAD_BYTES:
        raise ValueError("Uploaded file exceeds 80 MB limit")

    ext = Path(filename or "").suffix.lower()
    if not ext and mime_type:
        ext = (mimetypes.guess_extension(mime_type.split(";")[0].strip()) or "").lower()
    if ext == ".jpe":
        ext = ".jpg"

    if ext in _ALLOWED_IMAGE_EXTS:
        kind = "image"
    elif ext in _ALLOWED_VIDEO_EXTS:
        kind = "video"
    elif mime_type and mime_type.startswith("image/"):
        kind, ext = "image", ".png"
    elif mime_type and mime_type.startswith("video/"):
        kind, ext = "video", ".mp4"
    else:
        raise ValueError(f"Unsupported media type ({ext or mime_type or 'unknown'})")

    media_id = f"{uuid.uuid4().hex}{ext}"
    dest = resolve_contained_path(chat_media_dir(), media_id)
    dest.write_bytes(raw_bytes)
    resolved_mime = mime_type or mimetypes.guess_type(str(dest))[0] or (
        "image/png" if kind == "image" else "video/mp4"
    )
    return {
        "media_id": media_id,
        "kind": kind,
        "filename": Path(filename or media_id).name,
        "mime_type": resolved_mime,
        "bytes": len(raw_bytes),
        "url": f"/api/chat/media/{media_id}",
    }


def resolve_media_file(media_id: str) -> Path:
    """Safely resolve a stored chat_media file by its generated media_id."""
    if not media_id or "/" in media_id or "\\" in media_id or ".." in media_id:
        raise ValueError("Invalid media ID")
    return resolve_contained_path(chat_media_dir(), media_id)


def resolve_asset_file(asset_id: str) -> Tuple[Path, str]:
    """Resolve an AssetRecord's disk path and asset_type ('image' or 'video')."""
    from engine.database.models import AssetRecord, ProjectRecord
    from engine.database.session import SessionLocal
    from engine.chronoflow.pipeline import STUDIO_OUTPUT_DIR

    with SessionLocal() as db:
        asset = db.query(AssetRecord).filter(AssetRecord.id == asset_id).first()
        if not asset:
            raise FileNotFoundError(f"Asset {asset_id} not found")
        project = db.query(ProjectRecord).filter(ProjectRecord.id == asset.project_id).first()
        workspace = Path(project.workspace_path) if project else None
        prov = asset.provenance or {}
        candidates: List[Path] = []
        if prov.get("file_path"):
            candidates.append(Path(prov["file_path"]))
        if workspace and asset.relative_path:
            candidates.append(workspace / asset.relative_path)
        if asset.filename:
            candidates.append(STUDIO_OUTPUT_DIR / asset.filename)
            candidates.append(STUDIO_OUTPUT_DIR / "browser_bridge" / asset.filename)
        for cand in candidates:
            if cand.exists() and cand.is_file():
                return cand, (asset.asset_type or "image")
    raise FileNotFoundError(f"Asset file for {asset_id} could not be located on disk")


def build_video_contact_sheet(video_path: Path, *, num_frames: int = 4) -> Tuple[bytes, Dict[str, Any]]:
    """Extract evenly spaced frames from a video and render a labeled 2x2 storyboard JPEG."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video file: {video_path.name}")
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if total <= 0:
            raise ValueError("Video contains 0 readable frames")

        indices = np.linspace(0, max(0, total - 1), num=min(num_frames, max(1, total)), dtype=int)
        tiles: List[np.ndarray] = []
        tile_w, tile_h = 512, 288
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            resized = cv2.resize(frame, (tile_w, tile_h), interpolation=cv2.INTER_AREA)
            ts = idx / max(fps, 1.0)
            cv2.rectangle(resized, (6, 6), (112, 32), (10, 14, 28), -1)
            cv2.putText(resized, f"t={ts:.1f}s", (12, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (230, 240, 255), 1, cv2.LINE_AA)
            tiles.append(resized)

        if not tiles:
            raise ValueError("Failed to decode video keyframes")
        while len(tiles) < 4:
            tiles.append(np.zeros((tile_h, tile_w, 3), dtype=np.uint8))

        top_row = np.hstack(tiles[:2])
        bot_row = np.hstack(tiles[2:4])
        grid = np.vstack([top_row, bot_row])
        ok_enc, buf = cv2.imencode(".jpg", grid, [cv2.IMWRITE_JPEG_QUALITY, 88])
        if not ok_enc:
            raise RuntimeError("Failed to encode contact sheet")
        duration_s = round(total / max(fps, 1.0), 2)
        meta = {"frames": total, "fps": round(fps, 2), "width": width, "height": height, "duration_s": duration_s}
        return bytes(buf), meta
    finally:
        cap.release()


def analyze_video_metrics(video_path: Path) -> Dict[str, Any]:
    """Run deterministic OpenCV clip measurements (camera, flicker, cuts, audio) via ChronoFlow reviewer."""
    try:
        from engine.chronoflow.reviewer import analyze_video_chunk

        return analyze_video_chunk(str(video_path))
    except Exception as exc:
        logger.debug("Video telemetry analysis unavailable: %s", exc)
        return {"measured": False, "verdict": "NOT INSPECTED", "observations": [str(exc)], "metrics": {}}


async def ollama_vision_inspect(
    *,
    image_base64: str,
    mime_type: str,
    prompt: str,
    timeout_seconds: float = 110.0,
) -> Tuple[bool, str, Optional[str]]:
    """Query local Ollama multimodal model (`qwen3.5:9b`) for image or contact-sheet analysis."""
    payload = {
        "model": "qwen3.5:9b",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_base64}"}},
                ],
            }
        ],
        "temperature": 0.2,
    }
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post("http://127.0.0.1:11434/v1/chat/completions", json=payload)
        if resp.status_code >= 400:
            return False, "", f"Ollama vision HTTP {resp.status_code}"
        data = resp.json()
        text = (data.get("choices", [{}])[0].get("message", {}).get("content", "") or "").strip()
        return bool(text), text, None if text else "Ollama vision returned empty response"
    except Exception as exc:
        return False, "", f"Ollama vision error: {type(exc).__name__}"
