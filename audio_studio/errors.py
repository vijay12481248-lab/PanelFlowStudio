"""Structured, agent-actionable error contract (spec §4). Tools return these, never stack traces."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AudioStudioError(Exception):
    error_code: str  # GPU_OOM | MODEL_NOT_FOUND | LICENSE_BLOCKED | DSP_CLIPPING | QC_FAILED | INVALID_SCHEMA | FILE_NOT_FOUND | INVALID_INPUT
    message: str
    recoverable: bool = True
    suggested_action: str = ""

    def to_dict(self) -> dict:
        return {
            "error_code": self.error_code,
            "message": self.message,
            "recoverable": self.recoverable,
            "suggested_action": self.suggested_action or "Adjust parameters and retry.",
        }


def model_not_found(engine: str, hint: str = "") -> AudioStudioError:
    return AudioStudioError(
        "MODEL_NOT_FOUND",
        f"Engine '{engine}' is not configured/available locally." + (f" {hint}" if hint else ""),
        True,
        "Point config/models.yaml at a local install (or start its daemon), then retry. No weights are downloaded automatically.",
    )


def invalid_input(message: str, action: str = "") -> AudioStudioError:
    return AudioStudioError("INVALID_INPUT", message, True, action)


def file_not_found(path: str) -> AudioStudioError:
    return AudioStudioError("FILE_NOT_FOUND", f"Audio file not found: {path}", True, "Check the path (relative to repo root or absolute) and retry.")
