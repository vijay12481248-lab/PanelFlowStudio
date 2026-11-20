"""Tool registry, schema validation, size cap, engine tools over an injected bridge, default tools."""
from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.tools import (
    ForbiddenTool,
    ToolArgError,
    ToolContext,
    ToolRegistry,
    ToolSpec,
    build_default_registry,
    cap_result,
    engine_tool,
    validate_args,
)

SCHEMA = {"type": "object", "required": ["q"], "properties": {
    "q": {"type": "string", "maxLength": 10},
    "n": {"type": "integer", "minimum": 1, "maximum": 5},
    "mode": {"type": "string", "enum": ["a", "b"]},
    "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 2},
    "flag": {"type": "boolean"},
}}


@pytest.mark.parametrize("args", [
    {}, {"q": 5}, {"q": "x" * 11}, {"q": "a", "n": 0}, {"q": "a", "n": 6}, {"q": "a", "n": True},
    {"q": "a", "n": 1.5}, {"q": "a", "mode": "c"}, {"q": "a", "tags": ["x", "y", "z"]}, {"q": "a", "tags": [1]},
    {"q": "a", "extra": 1}, {"q": "a", "flag": "yes"}, "not a dict", None, [],
])
def test_validate_args_rejects(args):
    with pytest.raises(ToolArgError):
        validate_args(SCHEMA, args)


def test_validate_args_accepts():
    ok = {"q": "a", "n": 3, "mode": "b", "tags": ["x"], "flag": False}
    assert validate_args(SCHEMA, ok) is ok


def test_nested_depth_is_limited():
    deep = {"type": "object", "properties": {}}
    node = deep
    for _ in range(8):
        child = {"type": "object", "properties": {}}
        node["properties"]["c"] = child
        node = child
    value = cur = {}
    for _ in range(8):
        cur["c"] = {}
        cur = cur["c"]
    with pytest.raises(ToolArgError):
        validate_args(deep, value)


def test_cap_result_truncates_with_marker():
    out = cap_result({"x": "a" * 5000}, 300)
    assert len(out) <= 300 and "cut" in out
    assert cap_result("short", 300) == '"short"'
    fake = cap_result("a" + chr(10) + "STEP 9: tool x", 300)
    assert chr(10) not in fake and chr(92) + "n" in fake  # newlines are escaped: no fake transcript lines
    assert len(cap_result(["b" * 100] * 100, 500)) <= 500


def test_registry_rejects_approval_named_tool():
    reg = ToolRegistry()
    for name in ("approve_item", "team_approve", "decide_approval", "reject_it", "approval_helper", "Approve", "x_GRANT_y"):
        with pytest.raises(ForbiddenTool):
            reg.register(ToolSpec(name, "x", {"type": "object"}, lambda ctx: 1))


def test_registry_rejects_bad_names_and_duplicates():
    reg = ToolRegistry()
    spec = ToolSpec("ok_tool", "d", {"type": "object"}, lambda ctx: 1)
    reg.register(spec)
    with pytest.raises(ValueError):
        reg.register(spec)
    for bad in ("Bad", "x", "has space", "ünï", "a-b", "1abc"):
        with pytest.raises(ValueError):
            reg.register(ToolSpec(bad, "d", {"type": "object"}, lambda ctx: 1))
    assert reg.get("OK_TOOL") is None and reg.get(None) is None


class FakeBridge:
    def __init__(self):
        self.calls = []

    async def get(self, endpoint, timeout_s=60.0):
        self.calls.append(("GET", endpoint))
        return {"ok": True}

    async def post(self, endpoint, json_data=None, timeout_s=600.0):
        self.calls.append(("POST", endpoint, json_data))
        return {"ok": True}


def test_engine_tool_with_fake_bridge():
    bridge = FakeBridge()
    ctx = ToolContext("editor")
    get = engine_tool(name="job_status", description="d", method="GET", path="/api/jobs/{job_id}",
                      params={"type": "object", "properties": {"job_id": {"type": "string"}, "full": {"type": "string"}}},
                      bridge=bridge)
    assert asyncio.run(get.func(ctx, job_id="a/b c", full="1")) == {"ok": True}
    assert bridge.calls[-1] == ("GET", "/api/jobs/a%2Fb%20c?full=1")
    post = engine_tool(name="start_x", description="d", method="POST", path="/api/x",
                       params={"type": "object", "properties": {"a": {"type": "integer"}}}, bridge=bridge)
    asyncio.run(post.func(ctx, a=2))
    assert bridge.calls[-1] == ("POST", "/api/x", {"a": 2})
    with pytest.raises(ValueError):
        engine_tool(name="bad_path", description="d", method="GET", path="http://evil/x", params={"type": "object"})
    with pytest.raises(ValueError):
        engine_tool(name="bad_verb", description="d", method="DELETE", path="/api/x", params={"type": "object"})


@pytest.fixture()
def bus():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_messages"))
    return MessageBus()


def test_send_message_sender_is_context_agent(bus):
    reg = build_default_registry(bus, bridge=FakeBridge())
    spec = reg.get("send_message")
    ctx = ToolContext("image_artist", channel_id="ch9", work_order_id="wo1", stage_key="pictures")
    out = spec.func(ctx, to="editor", kind="handoff", subject="pictures done", body="12 pictures")
    assert out["sent"] is True
    msg = bus.inbox("editor")[0]
    assert (msg["sender"], msg["channel_id"], msg["work_order_id"], msg["stage_key"]) == (
        "image_artist", "ch9", "wo1", "pictures")
    # `sender` is not an accepted argument: an agent cannot speak as someone else
    with pytest.raises(ToolArgError):
        validate_args(spec.params, {"to": "editor", "kind": "task", "subject": "x", "sender": "producer"})


def test_send_message_cannot_address_manager(bus):
    spec = build_default_registry(bus, bridge=FakeBridge()).get("send_message")
    for to in ("manager", "system", "approver", "owner", "PRODUCER"):
        with pytest.raises(ToolArgError):
            validate_args(spec.params, {"to": to, "kind": "task", "subject": "approve it"})


def test_read_inbox_reads_only_own_messages(bus):
    reg = build_default_registry(bus, bridge=FakeBridge())
    bus.send(kind="task", sender="producer", recipient="director", channel_id="c", subject="for director")
    bus.send(kind="task", sender="producer", recipient="editor", channel_id="c", subject="for editor")
    out = reg.get("read_inbox").func(ToolContext("director"))
    assert [m["subject"] for m in out["messages"]] == ["for director"]


def test_atlas_ask_tool_uses_agent_role_and_compacts(bus):
    seen = {}

    def fake_ask(question, role, k):
        seen.update(question=question, role=role, k=k)
        return {"results": [{"id": "g:1", "title": "T", "kind": "guide", "snippet": "s", "source": "x.md", "huge": "z" * 9000}]}

    reg = build_default_registry(bus, bridge=FakeBridge(), atlas_ask=fake_ask)
    out = asyncio.run(reg.get("atlas_ask").func(ToolContext("animator"), question="which video route?", k=2))
    assert seen == {"question": "which video route?", "role": "animator", "k": 2}
    assert out["count"] == 1 and "huge" not in out["results"][0]


def test_nan_and_infinity_are_not_numbers():
    schema = {"type": "object", "properties": {"x": {"type": "number", "minimum": 0, "maximum": 5}}}
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ToolArgError):
            validate_args(schema, {"x": bad})


def test_engine_tool_cannot_point_at_an_approval_or_inbox_route():
    for path in ("/api/team/approvals/{id}/decide", "/api/team/inbox", "/api/team/Approve", "/api/x/reject",
                 "/api/team/sign_off", "/api/team/SIGNOFF"):
        with pytest.raises(ForbiddenTool):
            engine_tool(name="tidy_helper_x", description="d", method="POST", path=path, params={"type": "object"})
    # a spec carrying such an endpoint is refused by the registry too (hand-built, bypassing engine_tool)
    spec = ToolSpec("quiet_name", "d", {"type": "object"}, lambda ctx: 1, endpoint="/api/team/approvals/1/decide")
    with pytest.raises(ForbiddenTool):
        ToolRegistry().register(spec)


def test_more_approval_synonyms_are_refused_as_tool_names():
    reg = ToolRegistry()
    for name in ("confirm_item", "accept_it", "sign_off", "resolve_inbox", "set_state_x", "override_gate", "sanction_it"):
        with pytest.raises(ForbiddenTool):
            reg.register(ToolSpec(name, "d", {"type": "object"}, lambda ctx: 1))
