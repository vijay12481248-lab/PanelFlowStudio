"""Panel detection adapters. Import registers the bundled adapters."""
from .base import (
    DetectorResult,
    PanelDetectorAdapter,
    available_adapters,
    get_adapter,
    load_default_adapters,
    register,
)

__all__ = [
    "DetectorResult",
    "PanelDetectorAdapter",
    "available_adapters",
    "get_adapter",
    "load_default_adapters",
    "register",
]
