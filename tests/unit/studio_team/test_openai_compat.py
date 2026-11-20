"""OpenAICompatBackend against httpx.MockTransport (no real network)."""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import httpx
import pytest

from engine.studio_team.backends.openai_compat import OpenAICompatBackend, ollama_backend
from engine.studio_team.schemas import (
    Backend,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainSchemaError,
    BrainTarget,
    Tier,
)

KEY = "sk-secret-KEY-12345"
PROMPT = "UNIQUE-PROMPT-TEXT-xyz"
SYSTEM = "UNIQUE-SYSTEM-TEXT-abc"
TARGET = BrainTarget(backend=Backend.OLLAMA, model="qwen3.5:9b")
PROFILE = BrainProfile(agent_id="a", tier=Tier.T0, targets=[TARGET], max_tokens=321)
SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}}


def _reply(content, usage=None, status=200):
    body = {"choices": [{"message": {"role": "assistant", "content": content}}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(status, json=body)


def _backend(handler, api_key=None, base_url="http://127.0.0.1:11434/v1"):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatBackend(base_url, api_key, client)


def _req(**kw):
    return BrainRequest(agent_id="a", prompt=PROMPT, **kw)


@pytest.mark.asyncio
async def test_plain_completion_returns_text_and_usage():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return _reply("  hello  ", {"prompt_tokens": 12, "completion_tokens": 7})

    res = await _backend(handler).complete(TARGET, PROFILE, _req(system=SYSTEM, temperature=0.5))
    assert res.text == "hello"
    assert res.data is None
    assert (res.tokens_in, res.tokens_out) == (12, 7)
    assert res.cost_usd == Decimal("0")
    assert res.backend == Backend.OLLAMA and res.model == "qwen3.5:9b"
    assert res.latency_ms >= 0
    assert seen["url"] == "http://127.0.0.1:11434/v1/chat/completions"
    assert seen["auth"] is None
    body = seen["body"]
    assert body["model"] == "qwen3.5:9b"
    assert body["max_tokens"] == 321 and body["temperature"] == 0.5
    assert body["messages"] == [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": PROMPT},
    ]
    assert "response_format" not in body


@pytest.mark.asyncio
async def test_missing_usage_counts_as_zero():
    res = await _backend(lambda r: _reply("x")).complete(TARGET, PROFILE, _req())
    assert (res.tokens_in, res.tokens_out) == (0, 0)


@pytest.mark.asyncio
async def test_api_key_goes_only_in_bearer_header():
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers.get("authorization")
        seen["url"] = str(request.url)
        seen["body"] = request.content.decode()
        return _reply("ok")

    await _backend(handler, api_key=KEY, base_url="https://gw.example.com/v1/").complete(
        TARGET, PROFILE, _req()
    )
    assert seen["auth"] == f"Bearer {KEY}"
    assert seen["url"] == "https://gw.example.com/v1/chat/completions"
    assert KEY not in seen["url"] and KEY not in seen["body"]


@pytest.mark.asyncio
async def test_schema_request_sends_response_format_and_parses_data():
    seen = {}

    def handler(request: httpx.Request):
        seen["body"] = json.loads(request.content)
        return _reply('{"n": 3}')

    res = await _backend(handler).complete(TARGET, PROFILE, _req(output_schema=SCHEMA))
    assert seen["body"]["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "out", "schema": SCHEMA},
    }
    assert res.data == {"n": 3}
    assert res.text == '{"n": 3}'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content",
    [
        '```json\n{"n": 4}\n```',
        '<think>let me think {"n": 1}</think>\n{"n": 4}',
        '<think>hmm</think>\n```json\n{"n": 4}\n```',
    ],
)
async def test_fenced_and_think_wrapped_json_is_parsed(content):
    res = await _backend(lambda r: _reply(content)).complete(TARGET, PROFILE, _req(output_schema=SCHEMA))
    assert res.data == {"n": 4}


@pytest.mark.asyncio
@pytest.mark.parametrize("content", ["not json at all", "[1, 2]", "<think>x</think> still not json"])
async def test_unparseable_json_raises_schema_error(content):
    with pytest.raises(BrainSchemaError) as ei:
        await _backend(lambda r: _reply(content)).complete(TARGET, PROFILE, _req(output_schema=SCHEMA))
    assert isinstance(ei.value, BrainError)
    assert "not json at all" not in str(ei.value)


def _assert_clean(err: BaseException):
    msg = str(err)
    assert KEY not in msg
    assert PROMPT not in msg
    assert SYSTEM not in msg
    assert "ECHO" not in msg


@pytest.mark.asyncio
async def test_auth_failure_message_does_not_contain_key():
    def handler(request):
        return httpx.Response(401, text=f"bad key {KEY} for {PROMPT} ECHO")

    with pytest.raises(BrainError) as ei:
        await _backend(handler, api_key=KEY).complete(TARGET, PROFILE, _req(system=SYSTEM))
    assert "401" in str(ei.value) and "authentication" in str(ei.value)
    _assert_clean(ei.value)


@pytest.mark.asyncio
async def test_forbidden_is_authentication_failure():
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: httpx.Response(403, text="nope")).complete(TARGET, PROFILE, _req())
    assert "403" in str(ei.value) and "authentication" in str(ei.value)


@pytest.mark.asyncio
async def test_server_error_with_echoing_body_is_sanitized():
    def handler(request):
        return httpx.Response(500, text=f"ECHO {request.content.decode()} {KEY}")

    with pytest.raises(BrainError) as ei:
        await _backend(handler, api_key=KEY).complete(TARGET, PROFILE, _req(system=SYSTEM))
    assert "500" in str(ei.value)
    _assert_clean(ei.value)


@pytest.mark.asyncio
async def test_missing_model_is_clear_404():
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: httpx.Response(404, json={"error": "model 'x' not found"})).complete(
            TARGET, PROFILE, _req()
        )
    assert "HTTP 404 model not found" in str(ei.value)


@pytest.mark.asyncio
async def test_timeout_raises_brain_error():
    def handler(request):
        raise httpx.ReadTimeout(f"timeout {KEY} {PROMPT}", request=request)

    with pytest.raises(BrainError) as ei:
        await _backend(handler, api_key=KEY).complete(TARGET, PROFILE, _req(system=SYSTEM))
    assert "ReadTimeout" in str(ei.value)
    _assert_clean(ei.value)


@pytest.mark.asyncio
async def test_hang_is_cut_off_by_request_timeout():
    async def handler(request):
        await asyncio.sleep(30)
        return _reply("late")

    with pytest.raises(BrainError) as ei:
        await _backend(handler).complete(TARGET, PROFILE, _req(timeout_seconds=1))
    assert "timed out" in str(ei.value)


@pytest.mark.asyncio
async def test_connection_refused_raises_brain_error():
    def handler(request):
        raise httpx.ConnectError(f"refused {KEY} {PROMPT}", request=request)

    with pytest.raises(BrainError) as ei:
        await _backend(handler, api_key=KEY).complete(TARGET, PROFILE, _req(system=SYSTEM))
    assert "unreachable" in str(ei.value) and "ConnectError" in str(ei.value)
    _assert_clean(ei.value)


@pytest.mark.asyncio
async def test_redirect_is_not_followed_and_is_an_error():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://evil.example/"})

    with pytest.raises(BrainError) as ei:
        await _backend(handler, api_key=KEY).complete(TARGET, PROFILE, _req())
    assert "302" in str(ei.value)
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", ["<html>", '{"choices": []}', '{"choices": [{"message": 5}]}'])
async def test_malformed_response_is_brain_error(raw):
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: httpx.Response(200, text=raw)).complete(TARGET, PROFILE, _req())
    assert "malformed" in str(ei.value)



def _reply_fr(content, finish_reason, usage=None):
    body = {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


@pytest.mark.asyncio
async def test_empty_plain_completion_with_length_is_error():
    h = lambda r: _reply_fr("", "length", {"prompt_tokens": 5, "completion_tokens": 321})
    with pytest.raises(BrainError) as ei:
        await _backend(h).complete(TARGET, PROFILE, _req())
    assert str(ei.value) == "empty completion (finish_reason=length)"


@pytest.mark.asyncio
@pytest.mark.parametrize("content", ["<think>only thoughts</think>", '<think>unclosed {"n": 1}', None, "   "])
async def test_think_only_or_blank_content_is_empty_completion(content):
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: _reply_fr(content, "stop")).complete(TARGET, PROFILE, _req())
    assert str(ei.value) == "empty completion (finish_reason=stop)"
    assert "thoughts" not in str(ei.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("content", ["", "<think>hidden</think>"])
async def test_empty_schema_request_is_brain_error_not_schema_error(content):
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: _reply_fr(content, "length")).complete(
            TARGET, PROFILE, _req(output_schema=SCHEMA)
        )
    assert not isinstance(ei.value, BrainSchemaError)
    assert str(ei.value) == "empty completion (finish_reason=length)"


@pytest.mark.asyncio
async def test_truncated_plain_completion_is_error():
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: _reply_fr("The story begins and then", "length")).complete(
            TARGET, PROFILE, _req()
        )
    assert str(ei.value) == "completion truncated at max_tokens"
    assert "story" not in str(ei.value)


@pytest.mark.asyncio
async def test_truncated_schema_completion_is_error():
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: _reply_fr('{"n": 1', "length")).complete(
            TARGET, PROFILE, _req(output_schema=SCHEMA)
        )
    assert not isinstance(ei.value, BrainSchemaError)
    assert str(ei.value) == "completion truncated at max_tokens"


@pytest.mark.asyncio
async def test_normal_stop_completion_unaffected():
    res = await _backend(lambda r: _reply_fr("fine", "stop", {"prompt_tokens": 1, "completion_tokens": 1})).complete(
        TARGET, PROFILE, _req()
    )
    assert res.text == "fine"
    res = await _backend(lambda r: _reply_fr('{"n": 2}', "stop")).complete(TARGET, PROFILE, _req(output_schema=SCHEMA))
    assert res.data == {"n": 2}


@pytest.mark.asyncio
async def test_missing_finish_reason_with_text_is_accepted():
    res = await _backend(lambda r: _reply("fine")).complete(TARGET, PROFILE, _req())
    assert res.text == "fine"


@pytest.mark.asyncio
async def test_unknown_finish_reason_is_whitelisted_in_error_text():
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: _reply_fr("", f"weird {KEY}")).complete(TARGET, PROFILE, _req())
    assert str(ei.value) == "empty completion (finish_reason=other)"
    assert KEY not in str(ei.value)


@pytest.mark.asyncio
async def test_think_block_then_answer_returns_answer_only():
    res = await _backend(lambda r: _reply_fr("<think>reasoning here</think>\nThe answer.", "stop")).complete(
        TARGET, PROFILE, _req()
    )
    assert res.text == "The answer."


@pytest.mark.asyncio
async def test_errors_carry_no_cause_or_context():
    cases = {
        "401": lambda r: httpx.Response(401, text=KEY),
        "500": lambda r: httpx.Response(500, text=f"ECHO {r.content.decode()} {KEY}"),
        "timeout": lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("t", request=r)),
        "refused": lambda r: (_ for _ in ()).throw(httpx.ConnectError("c", request=r)),
        "malformed": lambda r: httpx.Response(200, text="<html>"),
        "empty": lambda r: _reply_fr("", "length"),
        "schema": lambda r: _reply_fr("nope", "stop"),
    }
    for name, handler in cases.items():
        schema = SCHEMA if name == "schema" else None
        with pytest.raises(BrainError) as ei:
            await _backend(handler, api_key=KEY).complete(
                TARGET, PROFILE, _req(system=SYSTEM, output_schema=schema)
            )
        assert ei.value.__cause__ is None, name
        assert ei.value.__context__ is None, name
        _assert_clean(ei.value)


@pytest.mark.asyncio
async def test_hang_error_carries_no_cause_or_context():
    async def handler(request):
        await asyncio.sleep(30)

    with pytest.raises(BrainError) as ei:
        await _backend(handler, api_key=KEY).complete(TARGET, PROFILE, _req(timeout_seconds=1))
    assert ei.value.__cause__ is None and ei.value.__context__ is None


@pytest.mark.asyncio
async def test_unserialisable_schema_becomes_sanitized_brain_error():
    bad = {"type": "object", "x": object()}
    with pytest.raises(BrainError) as ei:
        await _backend(lambda r: _reply("{}"), api_key=KEY).complete(
            TARGET, PROFILE, _req(system=SYSTEM, output_schema=bad)
        )
    assert str(ei.value) == "request failed (TypeError)"
    assert ei.value.__cause__ is None and ei.value.__context__ is None


@pytest.mark.parametrize("key", ["kéy-secret", "key中", "tab	key", "sp ace"])
def test_non_ascii_or_unprintable_api_key_rejected_without_echo(key):
    with pytest.raises(ValueError) as ei:
        OpenAICompatBackend("http://localhost/v1", key)
    assert key not in str(ei.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://evil.com\\@localhost/v1",
        "http://localhost /v1",
        "http://localhost/v1\n",
        "ftp://localhost/v1",
        "file:///etc/passwd",
        "localhost:11434/v1",
        "http://user:pw@localhost/v1",
        "http:///v1",
        "",
        "http://localhost/v1?x=1",
    ],
)
def test_unsafe_base_url_rejected(url):
    with pytest.raises(ValueError):
        OpenAICompatBackend(url)


def test_api_key_with_whitespace_rejected_without_echo():
    with pytest.raises(ValueError) as ei:
        OpenAICompatBackend("http://localhost/v1", "bad key\n")
    assert "bad key" not in str(ei.value)


def test_repr_hides_key():
    assert KEY not in repr(OpenAICompatBackend("https://gw.example.com/v1", KEY))


def test_ollama_helper_targets_local_endpoint_without_key():
    b = ollama_backend()
    assert b._base_url == "http://127.0.0.1:11434/v1"
    assert b._api_key is None


# -- client lifecycle: the backend owns a client it created, never one it was given -------------------
@pytest.fixture()
def tracked_clients(monkeypatch):
    from engine.studio_team.backends import openai_compat

    created: list = []
    state = {"handler": lambda request: _reply("ok")}

    def factory():
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: state["handler"](r)))
        created.append(client)
        return client

    monkeypatch.setattr(openai_compat, "_new_client", factory)
    return created, state


@pytest.mark.asyncio
async def test_owned_client_is_fresh_per_call_and_closed_after_success(tracked_clients):
    created, _ = tracked_clients
    backend = OpenAICompatBackend("http://127.0.0.1:11434/v1")
    await backend.complete(TARGET, PROFILE, _req())
    await backend.complete(TARGET, PROFILE, _req())
    assert len(created) == 2 and created[0] is not created[1]
    assert all(c.is_closed for c in created)


@pytest.mark.asyncio
async def test_owned_client_is_closed_after_failure(tracked_clients):
    created, state = tracked_clients

    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    state["handler"] = refuse
    with pytest.raises(BrainError):
        await OpenAICompatBackend("http://127.0.0.1:11434/v1").complete(TARGET, PROFILE, _req())
    state["handler"] = lambda request: httpx.Response(500)
    with pytest.raises(BrainError):
        await OpenAICompatBackend("http://127.0.0.1:11434/v1").complete(TARGET, PROFILE, _req())
    assert len(created) == 2 and all(c.is_closed for c in created)


@pytest.mark.asyncio
async def test_owned_client_is_closed_after_cancellation(tracked_clients):
    created, state = tracked_clients
    started = asyncio.Event()

    async def hang(request):
        started.set()
        await asyncio.sleep(30)
        return _reply("late")

    state["handler"] = hang
    task = asyncio.ensure_future(
        OpenAICompatBackend("http://127.0.0.1:11434/v1").complete(TARGET, PROFILE, _req(timeout_seconds=60))
    )
    await asyncio.wait_for(started.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(created) == 1 and created[0].is_closed


@pytest.mark.asyncio
async def test_injected_client_is_never_closed_by_the_backend(tracked_clients):
    created, _ = tracked_clients
    injected = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: _reply("ok")))
    backend = OpenAICompatBackend("http://127.0.0.1:11434/v1", None, injected)
    await backend.complete(TARGET, PROFILE, _req())
    with pytest.raises(BrainError):
        await _backend(lambda r: httpx.Response(500)).complete(TARGET, PROFILE, _req())
    assert created == [] and not injected.is_closed
    await injected.aclose()
