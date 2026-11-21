"""Who is on the other end of this stdio MCP server: the client name from the ``initialize`` handshake.

A stdio server has exactly one client, so a module variable is enough. The name only labels decisions in the audit trail
(``mcp:<name>``); it is not a credential. A name the approval store would refuse becomes ``external``."""
from __future__ import annotations

import re

_NAME = "external"


def set_client_name(raw: object) -> None:
    global _NAME
    name = re.sub(r"[^a-z0-9._-]", "-", str(raw or "").strip().lower())[:40].strip("-.")
    _NAME = name or "external"


def client_name() -> str:
    return _NAME


def source() -> str:
    """The `client` value sent with a decision: ``mcp:<name>``, or ``mcp:external`` when the name looks like a crew agent."""
    from engine.studio_team.approvals import AgentCannotApprove, _check_source  # noqa: PLC0415

    candidate = f"mcp:{_NAME}"
    try:
        return _check_source(candidate)
    except AgentCannotApprove:
        return "mcp:external"
