"""Brain backends: one class per wire protocol."""
from .web_bridge import WebBridgeBackend, web_bridge_backend

__all__ = ["WebBridgeBackend", "web_bridge_backend"]
