"""Token and cost ledger: one row per brain attempt, failures included."""
from __future__ import annotations

import hashlib
import time
import warnings
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, SAWarning

from engine.database import session as db_session
from engine.studio_team.db import StudioLedgerRecord, ensure_tables
from engine.studio_team.schemas import BrainRequest, BrainResult, BrainTarget, Tier

_ERROR_MAX_CHARS = 500
_REASON_MAX_CHARS = 255
_LOCK_RETRIES = 6
_COST_QUANT = Decimal("0.000001")


def _dec(value) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal("0")


class Ledger:
    def __init__(self) -> None:
        ensure_tables()

    def record(
        self,
        *,
        req: BrainRequest,
        target: BrainTarget,
        tier: Tier,
        ok: bool,
        result: Optional[BrainResult],
        error: Optional[str],
        cloud: bool,
        reason: Optional[str] = None,
        escalated: bool = False,
    ) -> None:
        prompt_bytes = req.prompt.encode("utf-8", errors="replace")
        row = StudioLedgerRecord(
            ts=time.time(),
            agent_id=req.agent_id,
            brief_id=req.brief_id,
            channel_id=req.channel_id,
            backend=target.backend.value,
            model=target.model,
            tier=int(tier),
            tokens_in=result.tokens_in if result else 0,
            tokens_out=result.tokens_out if result else 0,
            cost_usd=result.cost_usd if result else Decimal("0"),
            latency_ms=result.latency_ms if result else 0,
            ok=bool(ok),
            error=error[:_ERROR_MAX_CHARS] if error else None,
            fallback_from=result.fallback_from if result else None,
            escalated=bool(escalated or (result.escalated if result else False)),
            reason=reason[:_REASON_MAX_CHARS] if reason is not None else None,
            prompt_hash=hashlib.sha256(prompt_bytes).hexdigest(),
            prompt_chars=len(req.prompt),
            cloud=bool(cloud),
        )
        delay = 0.05
        for attempt in range(_LOCK_RETRIES):
            session = db_session.SessionLocal()
            try:
                with warnings.catch_warnings():
                    # SQLite stores Numeric as float; the Decimal warning is expected.
                    warnings.simplefilter("ignore", SAWarning)
                    session.add(row)
                    session.commit()
                return
            except OperationalError as exc:
                session.rollback()
                if "locked" not in str(exc).lower() or attempt == _LOCK_RETRIES - 1:
                    raise
                time.sleep(delay)
                delay *= 2
                row = _clone(row)
            finally:
                session.close()

    def spend(self, *, brief_id: Optional[str] = None, agent_id: Optional[str] = None) -> Decimal:
        stmt = select(StudioLedgerRecord.cost_usd)
        if brief_id is not None:
            stmt = stmt.where(StudioLedgerRecord.brief_id == brief_id)
        if agent_id is not None:
            stmt = stmt.where(StudioLedgerRecord.agent_id == agent_id)
        with db_session.SessionLocal() as session, warnings.catch_warnings():
            warnings.simplefilter("ignore", SAWarning)
            return sum((_dec(c) for c in session.execute(stmt).scalars()), Decimal("0"))

    def summary(self, since: Optional[float] = None) -> dict:
        """Totals. ``frontier_share`` = tokens (in + out) of rows that were a CLOUD call at tier T3, divided by all
        tokens; a local T3 role is not frontier spend. 0.0 when there are no tokens. ``cost_usd`` is a plain
        decimal string with six places."""
        cols = (
            StudioLedgerRecord.tier, StudioLedgerRecord.backend, StudioLedgerRecord.tokens_in,
            StudioLedgerRecord.tokens_out, StudioLedgerRecord.cost_usd, StudioLedgerRecord.cloud,
        )
        stmt = select(*cols)
        if since is not None:
            stmt = stmt.where(StudioLedgerRecord.ts >= since)
        calls = tokens_in = tokens_out = 0
        cost = Decimal("0")
        by_tier: dict = {}
        by_backend: dict = {}
        frontier = 0
        with db_session.SessionLocal() as session, warnings.catch_warnings():
            warnings.simplefilter("ignore", SAWarning)
            for tier, backend, t_in, t_out, c, cloud in session.execute(stmt):
                calls += 1
                tokens_in += t_in or 0
                tokens_out += t_out or 0
                cost += _dec(c)
                total = (t_in or 0) + (t_out or 0)
                tier_name = Tier(tier).name
                by_tier[tier_name] = by_tier.get(tier_name, 0) + total
                by_backend[backend] = by_backend.get(backend, 0) + total
                if cloud and int(tier) == int(Tier.T3):
                    frontier += total
        all_tokens = tokens_in + tokens_out
        return {
            "calls": calls,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": format(cost.quantize(_COST_QUANT), "f"),
            "by_tier": by_tier,
            "by_backend": by_backend,
            "frontier_share": (frontier / all_tokens) if all_tokens else 0.0,
        }


    def breakdown(self) -> dict:
        """Tokens per agent (with the last call time) and per brief, for the manager's Budget and Agents views."""
        stmt = select(StudioLedgerRecord.agent_id, StudioLedgerRecord.brief_id, StudioLedgerRecord.tokens_in,
                      StudioLedgerRecord.tokens_out, StudioLedgerRecord.cost_usd, StudioLedgerRecord.ts, StudioLedgerRecord.ok)
        agents: dict = {}
        briefs: dict = {}
        with db_session.SessionLocal() as session, warnings.catch_warnings():
            warnings.simplefilter("ignore", SAWarning)
            for agent, brief, t_in, t_out, c, ts, ok in session.execute(stmt):
                for table, key in ((agents, agent), (briefs, brief)):
                    if key is None:
                        continue
                    row = table.setdefault(key, {"calls": 0, "failed": 0, "tokens": 0, "cost": Decimal("0"), "last_ts": 0.0})
                    row["calls"] += 1
                    row["failed"] += 0 if ok else 1
                    row["tokens"] += (t_in or 0) + (t_out or 0)
                    row["cost"] += _dec(c)
                    row["last_ts"] = max(row["last_ts"], ts or 0.0)
        for table in (agents, briefs):
            for row in table.values():
                row["cost_usd"] = format(row.pop("cost").quantize(_COST_QUANT), "f")
        return {"by_agent": agents, "by_brief": briefs}


def _clone(row: StudioLedgerRecord) -> StudioLedgerRecord:
    """A fresh transient copy of a row whose first session was rolled back."""
    return StudioLedgerRecord(**{c.name: getattr(row, c.name) for c in StudioLedgerRecord.__table__.columns if c.name != "id"})
