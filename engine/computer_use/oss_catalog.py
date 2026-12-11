"""Commercial-License Audit & Integration Catalog of Open-Source Computer-Use Projects."""
from __future__ import annotations

from typing import Any, Dict, List


OSS_COMPUTER_USE_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "panelflow_native_uia",
        "name": "PanelFlow Native Windows UIA + WinRT OCR + SoM",
        "repo": "built-in (engine/computer_use)",
        "license": "Commercial / Built-in (uses pywin32 PSF + Windows UIA + WinRT OCR)",
        "commercial_safe": True,
        "status": "integrated_active",
        "token_reduction": "~85-95% vs raw screenshots (UIA tree @ref IDs + local OCR + 1024px SoM)",
        "notes": "Requires zero extra weight downloads; native to Windows 10/11 + PanelFlow Python 3.14 venv.",
    },
    {
        "id": "windows_mcp",
        "name": "CursorTouch/Windows-MCP",
        "repo": "https://github.com/CursorTouch/Windows-MCP",
        "license": "MIT",
        "commercial_safe": True,
        "status": "mcp_preset_integrated",
        "mcp_command": "uvx windows-mcp",
        "token_reduction": "High (DOM/UIA accessibility snapshot before pixel clicks)",
        "notes": "Lightweight MIT-licensed MCP server bridging LLMs directly into Windows UI Automation & shell.",
    },
    {
        "id": "playwright_mcp",
        "name": "Microsoft Playwright MCP (@playwright/mcp)",
        "repo": "https://github.com/microsoft/playwright-mcp",
        "license": "Apache-2.0",
        "commercial_safe": True,
        "status": "mcp_preset_integrated",
        "mcp_command": "npx -y @playwright/mcp@latest",
        "token_reduction": "~90% for browser/Tauri web UIs (uses structured accessibility snapshot, zero vision)",
        "notes": "Controls PanelFlow Web UI / browser apps cleanly through accessibility tree refs.",
    },
    {
        "id": "microsoft_ufo",
        "name": "Microsoft UFO / UFO2",
        "repo": "https://github.com/microsoft/UFO",
        "license": "MIT",
        "commercial_safe": True,
        "status": "architecture_adopted",
        "token_reduction": "High (Windows UIA control inspection + AppAgent pattern)",
        "notes": "PanelFlow adopts UFO's UIA-first control tree pattern cleanly in engine/computer_use/desktop.py.",
    },
    {
        "id": "vercel_agent_desktop",
        "name": "Vercel Labs agent-desktop",
        "repo": "https://github.com/vercel-labs/agent-desktop",
        "license": "Apache-2.0",
        "commercial_safe": True,
        "status": "architecture_adopted",
        "token_reduction": "High (@ref element IDs replace bounding-box pixel guessing)",
        "notes": "PanelFlow adopts @e1/@e2 semantic ref IDs so frontier models click by ref with minimal tokens.",
    },
    {
        "id": "trycua_cua",
        "name": "Cua (Computer-Use Agents SDK)",
        "repo": "https://github.com/trycua/cua",
        "license": "MIT (core SDK; check sub-containers separately)",
        "commercial_safe": True,
        "status": "optional_external",
        "token_reduction": "Medium-High (sandboxed VM/container driver + computer interface)",
        "notes": "Useful when isolated Windows/Linux VM sandboxes are desired for untrusted desktop tasks.",
    },
    {
        "id": "ui_tars_desktop",
        "name": "ByteDance UI-TARS-desktop",
        "repo": "https://github.com/bytedance/UI-TARS-desktop",
        "license": "Apache-2.0",
        "commercial_safe": True,
        "status": "optional_external_vlm",
        "token_reduction": "Lowers frontier API spend when paired with self-hosted UI-TARS 2B/7B VLM",
        "notes": "Requires separate multi-GB model weight download approval before local deployment.",
    },
    {
        "id": "microsoft_omniparser_v3",
        "name": "Microsoft OmniParser (v2/v3)",
        "repo": "https://github.com/microsoft/OmniParser",
        "license": "MIT (code & Florence-2 & icon_detect_v3 YOLOv9-E weights; avoid legacy v1 YOLOv8 AGPL-3.0)",
        "commercial_safe": True,
        "status": "optional_external_vlm",
        "token_reduction": "High for non-UIA canvases (structured icon caption + SoM parser)",
        "notes": "Only use MIT icon_detect_v3 + Florence-2 weights (never AGPL v1); requires owner download approval.",
    },
]


def list_oss_computer_use_projects() -> List[Dict[str, Any]]:
    return [dict(item) for item in OSS_COMPUTER_USE_CATALOG]
