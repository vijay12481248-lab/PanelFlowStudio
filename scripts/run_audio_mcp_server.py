#!/usr/bin/env python3
"""Runner for the PanelFlow Audio Studio MCP server (panotour-audio-mcp).

Stdio (default):  .venv/bin/python scripts/run_audio_mcp_server.py
HTTP:             .venv/bin/python scripts/run_audio_mcp_server.py --transport streamable-http --port 8766
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from audio_studio.mcp_server.server import main

if __name__ == "__main__":
    main()
