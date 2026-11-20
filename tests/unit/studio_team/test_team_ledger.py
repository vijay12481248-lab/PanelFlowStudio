"""Token and cost ledger: one row per attempt, never any prompt text."""
from __future__ import annotations

import hashlib
import threading
import time
from decimal import Decimal

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.db import StudioLedgerRecord, ensure_tables
from engine.studio_team.ledger import Ledger
from engine.studio_team.schemas import (
    Backend,
    BrainRequest,
    BrainResult,
    BrainTarget,
    Tier,
)

TARGET = BrainTarget(backend=Backend.OLLAMA, model="qwen3.5:9b")
CLOUD_TARGET = BrainTarget(backend=Backend.SDK, model="claude-x")


@pytest.fixture()
def ledger():
    ensure_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_ledger"))
    return Ledger()


def _result(tokens_in=10, tokens_out=20, cost="0.5", backend=Backend.OLLAMA, model="qwen3.5:9b"):
    return BrainResult(
        text="x", data=None, backend=backend, model=model,
        tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=Decimal(cost), latency_ms=7,
    )


def _record(ledger, *, prompt="hello", brief_id=None, agent_id="writer", tier=Tier.T1,
            tokens_in=10, tokens_out=20, cost="0.5", target=TARGET, ok=True, error=None, cloud=False):
    req = BrainRequest(agent_id=agent_id, prompt=prompt, brief_id=brief_id)
    res = _result(tokens_in, tokens_out, cost, target.backend, target.model) if ok else None
    ledger.record(req=req, target=target, tier=tier, ok=ok, result=res, error=error, cloud=cloud)


def test_record_stores_hash_not_prompt_text(ledger):
    prompt = "SECRET-PROMPT-TEXT-12345 do the thing"
    _record(ledger, prompt=prompt)
    with db_session.engine.connect() as conn:
        rows = conn.execute(text("SELECT * FROM studio_ledger")).mappings().all()
    assert len(rows) == 1
    row = rows[0]
    assert row["prompt_chars"] == len(prompt)
    assert row["prompt_hash"] == hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    for key, value in row.items():
        assert "SECRET-PROMPT-TEXT" not in str(value), key
    assert "prompt" not in {c.name for c in StudioLedgerRecord.__table__.columns}


def test_failed_attempt_is_recorded_with_zero_cost_and_truncated_error(ledger):
    _record(ledger, ok=False, error="boom " * 300)
    with db_session.engine.connect() as conn:
        row = conn.execute(text("SELECT ok, cost_usd, tokens_in, error FROM studio_ledger")).mappings().one()
    assert not row["ok"]
    assert Decimal(str(row["cost_usd"])) == 0
    assert row["tokens_in"] == 0
    assert len(row["error"]) == 500


def test_spend_filters_by_brief(ledger):
    _record(ledger, brief_id="b1", cost="1.25")
    _record(ledger, brief_id="b1", cost="0.75", agent_id="critic")
    _record(ledger, brief_id="b2", cost="4")
    _record(ledger, brief_id="b1", ok=False, error="x")
    assert ledger.spend(brief_id="b1") == Decimal("2.00")
    assert ledger.spend(brief_id="b2") == Decimal("4")
    assert ledger.spend(agent_id="critic") == Decimal("0.75")
    assert ledger.spend() == Decimal("6.00")
    assert ledger.spend(brief_id="nope") == Decimal("0")


def test_summary_frontier_share(ledger):
    _record(ledger, tier=Tier.T1, tokens_in=400, tokens_out=600)
    _record(ledger, tier=Tier.T3, tokens_in=300, tokens_out=700, target=CLOUD_TARGET, cloud=True)
    s = ledger.summary()
    assert set(s) == {"calls", "tokens_in", "tokens_out", "cost_usd", "by_tier", "by_backend", "frontier_share"}
    assert s["frontier_share"] == 0.5
    assert s["calls"] == 2
    assert s["tokens_in"] == 700 and s["tokens_out"] == 1300
    assert s["by_tier"] == {"T1": 1000, "T3": 1000}
    assert s["by_backend"] == {"ollama": 1000, "sdk": 1000}
    assert isinstance(s["cost_usd"], str) and Decimal(s["cost_usd"]) == Decimal("1.0")
    assert s["cost_usd"] == "1.000000"


def test_frontier_share_ignores_local_t3(ledger):
    _record(ledger, tier=Tier.T3, tokens_in=500, tokens_out=500)  # local Ollama at tier T3
    s = ledger.summary()
    assert s["frontier_share"] == 0.0 and s["by_tier"] == {"T3": 1000}


def test_frontier_share_counts_cloud_t3(ledger):
    _record(ledger, tier=Tier.T3, tokens_in=500, tokens_out=500, target=CLOUD_TARGET, cloud=True)
    assert ledger.summary()["frontier_share"] == 1.0


def test_frontier_share_ignores_cloud_below_t3(ledger):
    _record(ledger, tier=Tier.T1, tokens_in=500, tokens_out=500, target=CLOUD_TARGET, cloud=True)
    _record(ledger, tier=Tier.T2, tokens_in=500, tokens_out=500, target=CLOUD_TARGET, cloud=True)
    assert ledger.summary()["frontier_share"] == 0.0


def test_frontier_share_mixed(ledger):
    _record(ledger, tier=Tier.T3, tokens_in=500, tokens_out=500)  # 1000 local T3
    _record(ledger, tier=Tier.T3, tokens_in=500, tokens_out=500, target=CLOUD_TARGET, cloud=True)  # 1000 cloud T3
    _record(ledger, tier=Tier.T1, tokens_in=1000, tokens_out=1000, target=CLOUD_TARGET, cloud=True)  # 2000 cloud T1
    assert ledger.summary()["frontier_share"] == 0.25


def test_summary_empty_and_since(ledger):
    s = ledger.summary()
    assert s["calls"] == 0 and s["frontier_share"] == 0.0 and s["cost_usd"] == "0.000000"
    _record(ledger)
    assert ledger.summary(since=time.time() + 60)["calls"] == 0
    assert ledger.summary(since=time.time() - 60)["calls"] == 1


def test_concurrent_records_lose_nothing(ledger):
    errors: list[BaseException] = []

    def work(n):
        try:
            for i in range(5):
                _record(ledger, prompt=f"p{n}-{i}", brief_id="conc")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert ledger.summary()["calls"] == 100


def test_escalated_flag_is_stored_on_failed_rows(ledger):
    req = BrainRequest(agent_id="writer", prompt="p")
    ledger.record(req=req, target=TARGET, tier=Tier.T2, ok=False, result=None, error="down", cloud=False,
                  reason="hard", escalated=True)
    with db_session.engine.connect() as conn:
        row = conn.execute(text("SELECT escalated, reason FROM studio_ledger")).mappings().one()
    assert row["escalated"] == 1 and row["reason"] == "hard"


def test_escalated_defaults_to_false_and_still_follows_the_result(ledger):
    req = BrainRequest(agent_id="writer", prompt="p")
    ledger.record(req=req, target=TARGET, tier=Tier.T1, ok=False, result=None, error="x", cloud=False)
    ledger.record(req=req, target=TARGET, tier=Tier.T1, ok=True,
                  result=_result().model_copy(update={"escalated": True}), error=None, cloud=False)
    ledger.record(req=req, target=TARGET, tier=Tier.T1, ok=True, result=_result(), error=None, cloud=False)
    with db_session.engine.connect() as conn:
        flags = [r[0] for r in conn.execute(text("SELECT escalated FROM studio_ledger ORDER BY id"))]
    assert flags == [0, 1, 0]


def test_escalation_reason_is_capped_at_255_and_none_stays_none(ledger):
    req = BrainRequest(agent_id="writer", prompt="p")
    ledger.record(req=req, target=TARGET, tier=Tier.T1, ok=True, result=_result(), error=None, cloud=False,
                  reason="x" * 2000, escalated=True)
    ledger.record(req=req, target=TARGET, tier=Tier.T1, ok=True, result=_result(), error=None, cloud=False)
    with db_session.engine.begin() as conn:
        rows = [r[0] for r in conn.execute(text("SELECT reason FROM studio_ledger ORDER BY id"))]
    assert rows[0] == "x" * 255
    assert rows[1] is None
