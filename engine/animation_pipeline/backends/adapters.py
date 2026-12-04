"""Backend adapters for Blender 3D-to-2D, local RTMPose mocap retargeting, and PanelFlow AI Video + ChromaSprite."""

from __future__ import annotations

import os
import shutil
import urllib.request
from pathlib import Path
from typing import Any

from engine.animation_pipeline.backends.base import AnimationBackend
from engine.animation_pipeline.schemas import AnimationPackage


class Blender3DTo2DBackend(AnimationBackend):
    backend_id = "blender_3d_to_2d"
    requires_gpu_vram_mb = 2048

    def is_available(self) -> tuple[bool, str]:
        blender = shutil.which("blender")
        if not blender:
            return False, "Blender CLI ('blender') not found on PATH."
        return True, f"Blender CLI available at {blender}"

    def generate_package(
        self,
        character_id: str,
        character_name: str,
        role: str,
        animation_specs: list[dict[str, Any]],
        output_dir: Path,
        palette: dict[str, str] | None = None,
    ) -> AnimationPackage:
        ok, reason = self.is_available()
        if not ok:
            raise RuntimeError(reason)
        raise NotImplementedError("Requires a rigged .blend character file path.")


class MocapRetargetBackend(AnimationBackend):
    backend_id = "mocap_retarget_rtmpose"
    requires_gpu_vram_mb = 1200

    def is_available(self) -> tuple[bool, str]:
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            return False, "onnxruntime not installed."
        model_path = Path(__file__).resolve().parents[3] / "models" / "rtmpose-m.onnx"
        if not model_path.exists():
            return False, f"RTMPose ONNX weights not found at {model_path}; download Apache-2.0 weights to enable."
        return True, f"RTMPose ONNX ready at {model_path}"

    def generate_package(
        self,
        character_id: str,
        character_name: str,
        role: str,
        animation_specs: list[dict[str, Any]],
        output_dir: Path,
        palette: dict[str, str] | None = None,
    ) -> AnimationPackage:
        ok, reason = self.is_available()
        if not ok:
            raise RuntimeError(reason)
        raise NotImplementedError("Provide a source video path for RTMPose keypoint retargeting.")


class AIVideoChromaBackend(AnimationBackend):
    """Non-breaking adapter wrapping existing PanelFlow Browser Bridge + ChromaSprite."""

    backend_id = "ai_video_chromasprite"
    requires_gpu_vram_mb = 0

    def is_available(self) -> tuple[bool, str]:
        base_url = os.environ.get("PANELFLOW_API_URL", "http://127.0.0.1:8765").rstrip("/")
        try:
            with urllib.request.urlopen(f"{base_url}/api/browser-bridge/status", timeout=2.0) as resp:
                if resp.status == 200:
                    return True, f"PanelFlow Browser Bridge reachable at {base_url}"
        except Exception as exc:
            return False, f"PanelFlow Browser Bridge unreachable at {base_url}: {exc}"
        return False, "PanelFlow Browser Bridge unavailable."

    def generate_package(
        self,
        character_id: str,
        character_name: str,
        role: str,
        animation_specs: list[dict[str, Any]],
        output_dir: Path,
        palette: dict[str, str] | None = None,
    ) -> AnimationPackage:
        ok, reason = self.is_available()
        if not ok:
            raise RuntimeError(reason)
        raise NotImplementedError("Use panelflow_bridge_cli.py + chromasprite MCP for cloud video clips.")
