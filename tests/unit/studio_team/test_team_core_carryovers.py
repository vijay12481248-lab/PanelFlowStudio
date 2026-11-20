"""Plan D task 1: per-request max_tokens, store failures as BrainError, router IO off the event loop."""
from __future__ import annotations

import asyncio
import json
import threading
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from engine.database import session as db_session
from engine.studio_team.backends.openai_compat import OpenAICompatBackend
from engine.studio_team.db import ensure_tables
from engine.studio_team.ledger import Ledger
from engine.studio_team.router import BrainRouter
from engine.studio_team.schemas import (
    Backend,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainResult,
    BrainStoreError,
    BrainTarget,
    Tier,
)
from engine.studio_team.secret_store import SecretStore
from engine.studio_team.stores import ProviderStore, StoreCorrupt

TARGET = BrainTarget(backend=Backend.OLLAMA, model="qwen-a")


def _profile(max_tokens=2048):
    return BrainProfile(agent_id="writer", tier=Tier.T1, targets=[TARGET], max_tokens=max_tokens)


def _result():
    return BrainResult(
        text="ok", data=None, backend=Backend.OLLAMA, model="qwen-a",
        tokens_in=1, tokens_out=1, cost_usd=Decimal("0"), latency_ms=1,
    )


class OkBackend:
    async def complete(self, target, profile, req):
        return _result()


class Profiles:
    def __init__(self, profile=None, exc=None):
        self.profile, self.exc, self.threads = profile, exc, []

    def get(self, agent_id):
        self.threads.append(threading.get_ident())
        if self.exc:
            raise self.exc
        return self.profile


@pytest.fixture()
def ledger():
    ensure_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_ledger"))
    return Ledger()


@pytest.fixture()
def providers(tmp_path):
    return ProviderStore(tmp_path / "p.json", SecretStore(tmp_path / "s.json"))


def _sent_max_tokens(profile_tokens, request_tokens):
    seen = {}

    def handler(request: httpx.Request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        })

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    backend = OpenAICompatBackend("http://127.0.0.1:11434/v1", None, client)
    req = BrainRequest(agent_id="writer", prompt="p", max_tokens=request_tokens)
    asyncio.run(backend.complete(TARGET, _profile(profile_tokens), req))
    return seen["max_tokens"]


def test_request_max_tokens_overrides_profile():
    assert _sent_max_tokens(2048, 4096) == 4096


def test_request_max_tokens_none_uses_profile():
    assert _sent_max_tokens(2048, None) == 2048


def test_request_max_tokens_must_be_positive():
    with pytest.raises(ValueError):
        BrainRequest(agent_id="writer", prompt="p", max_tokens=0)


def test_store_corrupt_becomes_brain_error(ledger, providers, tmp_path):
    profiles = Profiles(exc=StoreCorrupt(tmp_path / "x.json", "not valid JSON"))
    router = BrainRouter(profiles, providers, ledger, {Backend.OLLAMA: OkBackend()})
    with pytest.raises(BrainStoreError) as info:
        asyncio.run(router.complete(BrainRequest(agent_id="writer", prompt="p")))
    assert isinstance(info.value, BrainError)
    assert "StoreCorrupt" in str(info.value) and "x.json" not in str(info.value)
    assert info.value.__cause__ is None and info.value.__context__ is None


def test_ledger_operational_error_in_spend_becomes_brain_error(ledger, providers):
    class BadLedger:
        def spend(self, **kw):
            raise OperationalError("SELECT", {}, Exception("database is locked secret-path"))

        def record(self, **kw):
            raise OperationalError("INSERT", {}, Exception("disk I/O error"))

    profile = _profile().model_copy(update={"budget_usd": Decimal("5")})
    router = BrainRouter(Profiles(profile), providers, BadLedger(), {Backend.OLLAMA: OkBackend()})
    with pytest.raises(BrainStoreError) as info:
        asyncio.run(router.complete(BrainRequest(agent_id="writer", prompt="p", brief_id="b1")))
    assert "secret-path" not in str(info.value)


def test_failing_ledger_record_still_returns_answer(providers):
    class BadLedger:
        def spend(self, **kw):
            return Decimal("0")

        def record(self, **kw):
            raise OperationalError("INSERT", {}, Exception("disk I/O error"))

    router = BrainRouter(Profiles(_profile()), providers, BadLedger(), {Backend.OLLAMA: OkBackend()})
    result = asyncio.run(router.complete(BrainRequest(agent_id="writer", prompt="p")))
    assert result.text == "ok"


def test_router_calls_store_io_off_event_loop_thread(ledger, providers):
    profiles = Profiles(_profile())
    router = BrainRouter(profiles, providers, ledger, {Backend.OLLAMA: OkBackend()})
    loop_thread = []

    async def go():
        loop_thread.append(threading.get_ident())
        return await router.complete(BrainRequest(agent_id="writer", prompt="p"))

    asyncio.run(go())
    assert profiles.threads and profiles.threads[0] != loop_thread[0]


def test_cancel_still_records_and_reraises(ledger, providers):
    class Hang:
        async def complete(self, target, profile, req):
            await asyncio.sleep(30)

    router = BrainRouter(Profiles(_profile()), providers, ledger, {Backend.OLLAMA: Hang()})

    async def go():
        task = asyncio.create_task(router.complete(BrainRequest(agent_id="writer", prompt="p")))
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    with db_session.engine.connect() as conn:
        rows = list(conn.execute(text("SELECT ok, error FROM studio_ledger")).mappings())
    assert [(r["ok"], r["error"]) for r in rows] == [(0, "cancelled")]
