"""Channel profiles. The channel LIST comes from the YouTube channel registry (read-only here, no tokens); the profile record
(look, format targets, voice and music policy, privacy default) lives in its own file under the app config folder."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

_LOCK = threading.Lock()


class ChannelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1, max_length=128)
    look: Literal["stickman", "flat", "side"] = "stickman"
    format_targets: List[str] = Field(default_factory=lambda: ["short_stickman"], max_length=10)
    voice_policy: str = Field(default="cloned narrator voice from voice_references; disclose synthetic media", max_length=300)
    music_policy: str = Field(default="instrumental generated here (ACE-Step); every file recorded with its source", max_length=300)
    # Public or scheduled releases are never a default: they need the owner's explicit confirmation each time.
    default_privacy: Literal["private"] = "private"


class ChannelStore:
    def __init__(self, path: Path, lister: Optional[Callable[[], List[dict]]] = None):
        self._path = Path(path)
        self._lister = lister or _youtube_channels

    def _load(self) -> dict:
        if not self._path.is_file():
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    def list(self) -> List[dict]:
        """Registry channels (id, name, connected, configured) with their profile (defaults when none saved). No tokens, no secrets."""
        saved = self._load()
        out = []
        for ch in self._lister():
            cid = str(ch.get("id"))
            profile = ChannelProfile.model_validate(saved[cid]) if cid in saved else ChannelProfile(channel_id=cid)
            out.append({"id": cid, "name": ch.get("name", cid), "connected": bool(ch.get("connected")),
                        "configured": bool(ch.get("configured")), "profile": profile.model_dump(mode="json")})
        return out

    def known(self, channel_id: str) -> bool:
        return any(str(c.get("id")) == channel_id for c in self._lister())

    def get(self, channel_id: str) -> ChannelProfile:
        saved = self._load()
        return ChannelProfile.model_validate(saved[channel_id]) if channel_id in saved else ChannelProfile(channel_id=channel_id)

    def put(self, profile: ChannelProfile) -> ChannelProfile:
        if not self.known(profile.channel_id):
            raise KeyError(f"unknown channel {profile.channel_id!r}")
        with _LOCK:
            saved = self._load()
            saved[profile.channel_id] = profile.model_dump(mode="json")
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(saved, fh, indent=2)
            os.replace(tmp, self._path)
        return profile


def _youtube_channels() -> List[dict]:
    from engine.youtube.auth import OAuthStore  # noqa: PLC0415 - reads the registry; the listing carries no tokens

    return [{k: c.get(k) for k in ("id", "name", "connected", "configured")} for c in OAuthStore().list_channels()]
