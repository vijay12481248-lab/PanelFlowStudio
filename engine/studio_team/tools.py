"""Agent tools: plain Python callables with typed schemas, a registry, and the size cap on what goes back to a model.

Tools that reach the engine do so over its HTTP API through an injected bridge (``engine.mcp.client_bridge``
in production, a fake in tests). No tool here can approve, reject or decide an approval item: the registry
refuses to hold one (see ``approvals.py`` for the other layers of that rule).
"""
from __future__ import annotations

import asyncio
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional
from urllib.parse import quote, urlencode

from .bus import MessageBus
from .defaults import ROLE_IDS, all_role_ids, crew_role_ids

NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,40}")
FORBIDDEN_NAME_PARTS = (
    "approve", "decide", "reject", "approval", "grant", "authorize", "authorise", "confirm", "accept",
    "signoff", "sign_off", "resolve", "set_state", "sanction", "override", "upload", "publish", "redo", "submit_brief",
)
AGENT_HEADER = "X-PanelFlow-Agent"

# An engine tool may never point at an approval / inbox route, whatever the tool is called.
FORBIDDEN_PATH_RE = re.compile(r"approv|decid|reject|inbox|sign_?off|sanction|upload|publish|redo|overrid|/api/team/(?:briefs|channels)", re.IGNORECASE)
MAX_STRING_CHARS = 4000
MAX_EXPLICIT_STRING_CHARS = 100_000
MAX_DEPTH = 4


class ToolArgError(ValueError):
    """The arguments do not match the tool's schema (the message is safe to show to the model)."""


class ToolError(Exception):
    """A tool failed in a way worth telling the model about (message must carry no secrets)."""


class ForbiddenTool(Exception):
    pass


@dataclass(frozen=True)
class ToolContext:
    agent_id: str
    channel_id: str = "unassigned"
    work_order_id: Optional[str] = None
    stage_key: Optional[str] = None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    params: dict  # JSON-schema subset: object with properties/required, scalar types, enum, bounds, arrays
    func: Callable[..., Any]  # func(ctx: ToolContext, **args); sync or async
    rights_gated_output: bool = False  # output may hold rights-gated material: later model calls are rights-gated
    max_result_chars: int = 3000
    endpoint: Optional[str] = None  # set by engine_tool: the one engine path this tool calls


# ----- argument validation (small on purpose: no extra dependency) -----

def _check(value: Any, schema: dict, path: str, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise ToolArgError(f"{path}: nested too deeply")
    kind = schema.get("type")
    if kind == "string":
        if not isinstance(value, str):
            raise ToolArgError(f"{path}: must be a string")
        max_len = min(int(schema["maxLength"]), MAX_EXPLICIT_STRING_CHARS) if "maxLength" in schema else MAX_STRING_CHARS
        if len(value) > max_len:
            raise ToolArgError(f"{path}: too long")
        if len(value) < schema.get("minLength", 0):
            raise ToolArgError(f"{path}: too short")
    elif kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            raise ToolArgError(f"{path}: must be an integer")
    elif kind == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            raise ToolArgError(f"{path}: must be a finite number")
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise ToolArgError(f"{path}: must be true or false")
    elif kind == "array":
        if not isinstance(value, list):
            raise ToolArgError(f"{path}: must be a list")
        if len(value) > schema.get("maxItems", 50):
            raise ToolArgError(f"{path}: too many items")
        for i, item in enumerate(value):
            _check(item, schema.get("items", {}), f"{path}[{i}]", depth + 1)
    elif kind == "object":
        _check_object(value, schema, path, depth)
    else:
        raise ToolArgError(f"{path}: schema type {kind!r} not supported")
    if kind in ("integer", "number"):
        if "minimum" in schema and value < schema["minimum"]:
            raise ToolArgError(f"{path}: must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ToolArgError(f"{path}: must be at most {schema['maximum']}")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolArgError(f"{path}: must be one of {', '.join(map(str, schema['enum']))}")


def _check_object(value: Any, schema: dict, path: str, depth: int) -> None:
    if not isinstance(value, dict):
        raise ToolArgError(f"{path}: must be an object")
    props = schema.get("properties", {})
    allow_extra = schema.get("additionalProperties") is True
    extra = [k for k in value if k not in props]
    if extra and not allow_extra:
        raise ToolArgError(f"{path}: unknown argument(s): {', '.join(sorted(map(str, extra))[:5])}")
    missing = [k for k in schema.get("required", []) if k not in value]
    if missing:
        raise ToolArgError(f"{path}: missing argument(s): {', '.join(missing)}")
    for key, sub in props.items():
        if key in value:
            _check(value[key], sub, f"{path}.{key}" if path else key, depth + 1)
    if allow_extra:
        if len(value) > 40:
            raise ToolArgError(f"{path}: too many keys")
        for key in extra:
            val = value[key]
            if isinstance(val, str) and len(val) > MAX_EXPLICIT_STRING_CHARS:
                raise ToolArgError(f"{path}.{key}: too long")
            elif isinstance(val, (dict, list)) and depth + 1 > MAX_DEPTH:
                raise ToolArgError(f"{path}.{key}: nested too deeply")


def validate_args(schema: dict, args: Any) -> dict:
    """Return ``args`` unchanged if it fits ``schema`` (an object schema), else raise ``ToolArgError``."""
    _check_object(args, schema, "", 0)
    return args


def cap_result(value: Any, max_chars: int) -> str:
    """JSON text of a tool result, cut to ``max_chars`` with a marker so the model knows it was cut."""
    # Always JSON text (strings are quoted and newlines escaped), so a tool result cannot fake lines of the transcript.
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = json.dumps(str(value), ensure_ascii=False)
    if len(text) <= max_chars:
        return text
    marker = f"...[cut, {len(text) - max_chars} more characters]"
    return text[: max(0, max_chars - len(marker))] + marker


# ----- registry -----

class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> ToolSpec:
        lowered = str(spec.name).lower()
        if any(part in lowered for part in FORBIDDEN_NAME_PARTS):
            raise ForbiddenTool(f"tool {spec.name!r}: approval-like tools may not be given to agents")
        if not NAME_RE.fullmatch(spec.name):
            raise ValueError(f"tool name {spec.name!r} must be lowercase ASCII letters, digits and underscores")
        if spec.name in self._tools:
            raise ValueError(f"tool {spec.name!r} is already registered")
        if spec.endpoint is not None and FORBIDDEN_PATH_RE.search(spec.endpoint):
            raise ForbiddenTool(f"tool {spec.name!r}: approval or inbox endpoints may not be given to agents")
        if spec.params.get("type") != "object":
            raise ValueError("tool params must be an object schema")
        self._tools[spec.name] = spec
        return spec

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._tools.get(name) if isinstance(name, str) else None

    def names(self) -> List[str]:
        return sorted(self._tools)

    def catalog(self, names: Iterable[str]) -> str:
        """Compact tool list for the model: name, purpose, argument names with types."""
        lines = []
        for name in names:
            spec = self._tools[name]
            props = spec.params.get("properties", {})
            required = set(spec.params.get("required", []))
            args = ", ".join(
                f"{k}{'' if k in required else '?'}:{v.get('type', 'any')}" for k, v in props.items()
            )
            lines.append(f"- {name}({args}): {spec.description}")
        return "\n".join(lines)

    def compact_catalog(self, names: Iterable[str]) -> str:
        """Ultra-compact single-line tool signatures to minimize per-step prompt tokens."""
        lines = []
        for name in names:
            spec = self._tools[name]
            props = spec.params.get("properties", {})
            required = set(spec.params.get("required", []))
            args = ",".join(f"{k}{'' if k in required else '?'}" for k in props)
            short_desc = (spec.description or "").split(".")[0][:72]
            lines.append(f"- {name}({args}): {short_desc}")
        return "\n".join(lines)


# ----- engine tools over HTTP -----

def engine_tool(
    *,
    name: str,
    description: str,
    params: dict,
    method: str,
    path: str,
    bridge: Any = None,
    rights_gated_output: bool = False,
    max_result_chars: int = 3000,
) -> ToolSpec:
    """A tool that calls ONE fixed engine endpoint through ``bridge`` (has async ``get`` / ``post``).

    ``{name}`` placeholders in ``path`` are filled from the arguments (URL-quoted); the remaining arguments go
    to the query string (GET) or the JSON body (POST). The bridge is resolved on first use when not injected.
    """
    method = method.upper()
    if method not in ("GET", "POST"):
        raise ValueError("engine tools support GET and POST only")
    if not path.startswith("/api/"):
        raise ValueError("engine tool paths must start with /api/")
    if ".." in path.split("/") or "//" in path:
        raise ValueError("engine tool paths may not contain .. or empty segments")
    if method != "GET" and path.startswith("/api/team/"):
        raise ForbiddenTool(f"tool {name!r}: agents may only read /api/team/ (no writes to the Team's own state)")
    if FORBIDDEN_PATH_RE.search(path):
        raise ForbiddenTool(f"tool {name!r}: approval or inbox endpoints may not be given to agents")
    holes = re.findall(r"\{(\w+)\}", path)

    async def call(ctx: ToolContext, **args: Any) -> Any:
        client = bridge
        if client is None:
            from engine.mcp.client_bridge import EngineBridge  # noqa: PLC0415

            # The marker header lets the manager API refuse any decision or write that comes from an agent's tool call.
            client = EngineBridge(extra_headers={AGENT_HEADER: str(ctx.agent_id)})
        endpoint = path
        for hole in holes:
            endpoint = endpoint.replace("{" + hole + "}", quote(str(args[hole]), safe=""))
        rest = {k: v for k, v in args.items() if k not in holes}
        if method == "GET":
            if rest:
                endpoint += "?" + urlencode(rest)
            return await client.get(endpoint)
        return await client.post(endpoint, rest)

    return ToolSpec(name, description, params, call, rights_gated_output, max_result_chars, endpoint=path)


# ----- default tools -----

SEND_KINDS = ("task", "result", "question", "handoff", "escalation", "alert")


def build_default_registry(
    bus: MessageBus,
    *,
    bridge: Any = None,
    atlas_ask: Optional[Callable] = None,
    crew_id: Optional[str] = "video_crew",
) -> ToolRegistry:
    """``atlas_ask``, ``send_message``, ``read_inbox`` and ``atlas_status``. ``atlas_ask`` may be injected for tests."""
    registry = ToolRegistry()
    allowed_roles = list(crew_role_ids(crew_id)) if crew_id else list(all_role_ids())

    async def atlas_ask_tool(ctx: ToolContext, question: str, k: int = 3) -> dict:
        fn = atlas_ask
        if fn is None:
            from .atlas.service import ask as fn  # noqa: PLC0415
        data = await asyncio.to_thread(fn, question, ctx.agent_id, k)
        # Keep only what the model needs; the size cap still applies on top.
        items = [
            {key: r.get(key) for key in ("id", "title", "kind", "snippet", "source") if key in r}
            for r in data.get("results", [])
        ]
        return {"question": question, "count": len(items), "results": items}

    registry.register(ToolSpec(
        "atlas_ask",
        "Look up how PanelFlow does something (models, workflows, fix recipes, decision guides) before choosing.",
        {"type": "object", "required": ["question"], "properties": {
            "question": {"type": "string", "minLength": 3, "maxLength": 500},
            "k": {"type": "integer", "minimum": 1, "maximum": 6},
        }},
        atlas_ask_tool,
        max_result_chars=3500,
    ))

    def send_message(ctx: ToolContext, to: str, kind: str, subject: str, body: str = "", in_reply_to: Optional[int] = None) -> dict:
        # The sender is the running agent from the context, never an argument; the manager is not an address.
        message_id = bus.send(
            kind=kind, sender=ctx.agent_id, recipient=to, channel_id=ctx.channel_id,
            work_order_id=ctx.work_order_id, stage_key=ctx.stage_key, subject=subject, body=body or None,
            in_reply_to=in_reply_to,
        )
        return {"sent": True, "message_id": message_id, "note": "delivered; do not send it again"}

    registry.register(ToolSpec(
        "send_message",
        "Send a typed message to another crew role (task, result, question, handoff, escalation, alert).",
        {"type": "object", "required": ["to", "kind", "subject"], "properties": {
            "to": {"type": "string", "enum": allowed_roles},
            "kind": {"type": "string", "enum": list(SEND_KINDS)},
            "subject": {"type": "string", "minLength": 1, "maxLength": 200},
            "body": {"type": "string", "maxLength": 3000},
            "in_reply_to": {"type": "integer", "minimum": 1},
        }},
        send_message,
    ))

    def read_inbox(ctx: ToolContext, after_id: int = 0) -> dict:
        rows = bus.inbox(ctx.agent_id, after_id=after_id, limit=10)
        return {"messages": [
            {k: r[k] for k in ("id", "kind", "sender", "work_order_id", "stage_key", "subject", "body")} for r in rows
        ]}

    registry.register(ToolSpec(
        "read_inbox", "Read messages addressed to you (oldest first, 10 at most).",
        {"type": "object", "properties": {"after_id": {"type": "integer", "minimum": 0}}},
        read_inbox,
    ))

    registry.register(engine_tool(
        name="atlas_status", description="Is the Atlas built, and does it drift from the code?",
        params={"type": "object", "properties": {}}, method="GET", path="/api/team/atlas/status", bridge=bridge,
    ))
    from .shorts.tools import register_shorts_tools  # noqa: PLC0415 - the shorts package imports this module
    from .memory_tools import register_memory_tools  # noqa: PLC0415
    register_shorts_tools(registry)
    register_memory_tools(registry)
    return registry
