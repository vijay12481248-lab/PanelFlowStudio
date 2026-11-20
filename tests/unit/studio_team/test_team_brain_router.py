"""BrainRouter: cloud gate at dispatch time, rights gate, budget, escalation, fallback, ledger rows."""
from __future__ import annotations

import asyncio
import json
import logging
from decimal import Decimal

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.db import ensure_tables
from engine.studio_team.ledger import Ledger
from engine.studio_team.router import BrainRouter
from engine.studio_team.schemas import (
    AllBrainsFailed,
    Backend,
    BackendDisabled,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainRequestTooLarge,
    BrainResult,
    BrainSchemaError,
    BrainTarget,
    BudgetExceeded,
    CloudNotAllowed,
    NoBrainConfigured,
    Tier,
    target_label,
)
from engine.studio_team.secret_store import SecretStore
from engine.studio_team.stores import ProfileStore, ProviderEntry, ProviderStore

OLLAMA_A = BrainTarget(backend=Backend.OLLAMA, model="qwen-a")
OLLAMA_B = BrainTarget(backend=Backend.OLLAMA, model="qwen-b")
OLLAMA_C = BrainTarget(backend=Backend.OLLAMA, model="qwen-c")
SDK_T = BrainTarget(backend=Backend.SDK, model="claude-x")
GATEWAY_T = BrainTarget(backend=Backend.GATEWAY, model="gw-model", provider_id="lm")


def _result(backend=Backend.OLLAMA, model="qwen-a", cost="0.5") -> BrainResult:
    return BrainResult(
        text="answer", data=None, backend=backend, model=model,
        tokens_in=10, tokens_out=20, cost_usd=Decimal(cost), latency_ms=5,
    )


class FakeBackend:
    """Returns a canned result, or raises, and counts its calls."""

    def __init__(self, result=None, exc=None, cost="0.5"):
        self.result = result
        self.exc = exc
        self.cost = cost
        self.calls = 0

    async def complete(self, target, profile, req):
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return self.result or _result(target.backend, target.model, self.cost)


class StubProfiles:
    """Stands in for a hand-edited profiles file that never went through validate_profile."""

    def __init__(self, *profiles: BrainProfile):
        self._by_id = {p.agent_id: p for p in profiles}

    def get(self, agent_id):
        return self._by_id[agent_id]


@pytest.fixture()
def ledger():
    ensure_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_ledger"))
    return Ledger()


@pytest.fixture()
def providers(tmp_path):
    return ProviderStore(tmp_path / "providers.json", SecretStore(tmp_path / "secrets.json"))


def _profile(targets, *, escalation=(), allow_cloud=False, budget=None, tier=Tier.T1, agent_id="writer"):
    return BrainProfile(
        agent_id=agent_id, tier=tier, targets=list(targets), escalation=list(escalation),
        allow_cloud=allow_cloud, budget_usd=budget,
    )


def _router(profile, providers, ledger, backends):
    return BrainRouter(StubProfiles(profile), providers, ledger, backends)


def _req(**kw) -> BrainRequest:
    kw.setdefault("agent_id", "writer")
    kw.setdefault("prompt", "PROMPT-TEXT-SHOULD-NOT-LEAK")
    return BrainRequest(**kw)


def _rows():
    with db_session.engine.connect() as conn:
        return list(conn.execute(text("SELECT * FROM studio_ledger ORDER BY id")).mappings())


# -- the brief's named tests -------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_first_target_success_no_fallback(providers, ledger):
    fake = FakeBackend()
    router = _router(_profile([OLLAMA_A, OLLAMA_B]), providers, ledger, {Backend.OLLAMA: fake})
    res = await router.complete(_req())
    assert res.text == "answer"
    assert res.fallback_from is None and res.escalated is False
    assert fake.calls == 1
    rows = _rows()
    assert len(rows) == 1 and rows[0]["ok"] and rows[0]["tier"] == int(Tier.T1)
    assert rows[0]["cloud"] == 0 and rows[0]["reason"] is None


@pytest.mark.asyncio
async def test_failure_falls_back_to_next_listed_target_and_marks_fallback_from(providers, ledger):
    class ByModel:
        async def complete(self, target, profile, req):
            if target.model == "qwen-a":
                raise BrainError("model a is down")
            return _result(model=target.model)

    router = _router(_profile([OLLAMA_A, OLLAMA_B]), providers, ledger, {Backend.OLLAMA: ByModel()})
    res = await router.complete(_req())
    assert res.model == "qwen-b"
    assert res.fallback_from == target_label(OLLAMA_A)
    assert _rows()[-1]["fallback_from"] == target_label(OLLAMA_A)


@pytest.mark.asyncio
async def test_ledger_has_a_row_per_attempt_including_failures(providers, ledger):
    class ByModel:
        async def complete(self, target, profile, req):
            if target.model != "qwen-c":
                raise BrainError(f"{target.model} failed")
            return _result(model=target.model)

    router = _router(_profile([OLLAMA_A, OLLAMA_B, OLLAMA_C]), providers, ledger, {Backend.OLLAMA: ByModel()})
    await router.complete(_req())
    rows = _rows()
    assert [(r["model"], r["ok"]) for r in rows] == [("qwen-a", 0), ("qwen-b", 0), ("qwen-c", 1)]
    assert rows[0]["error"] == "qwen-a failed"


@pytest.mark.asyncio
async def test_cloud_target_skipped_when_not_allowed_raises_cloud_not_allowed(providers, ledger):
    fake = FakeBackend()
    router = _router(_profile([SDK_T], allow_cloud=False), providers, ledger, {Backend.SDK: fake})
    with pytest.raises(CloudNotAllowed):
        await router.complete(_req())
    assert fake.calls == 0
    rows = _rows()
    assert len(rows) == 1 and not rows[0]["ok"] and rows[0]["reason"] == "cloud_not_allowed"
    assert rows[0]["cloud"] == 1


@pytest.mark.asyncio
async def test_rights_gated_request_never_reaches_cloud_even_when_allowed(providers, ledger):
    cloud, local = FakeBackend(), FakeBackend()
    router = _router(
        _profile([SDK_T, OLLAMA_A], allow_cloud=True), providers, ledger,
        {Backend.SDK: cloud, Backend.OLLAMA: local},
    )
    res = await router.complete(_req(contains_rights_gated=True))
    assert cloud.calls == 0 and local.calls == 1
    assert res.model == "qwen-a"
    rows = _rows()
    assert rows[0]["reason"] == "rights_gated" and not rows[0]["ok"]
    only_cloud = _router(_profile([SDK_T], allow_cloud=True), providers, ledger, {Backend.SDK: cloud})
    with pytest.raises(CloudNotAllowed):
        await only_cloud.complete(_req(contains_rights_gated=True))
    assert cloud.calls == 0


@pytest.mark.asyncio
async def test_budget_exceeded_raises_before_any_call(providers, ledger):
    fake = FakeBackend(cost="0.5")
    router = _router(_profile([OLLAMA_A], budget=Decimal("0.5")), providers, ledger, {Backend.OLLAMA: fake})
    await router.complete(_req(brief_id="b1"))  # spends 0.5 of the 0.5
    assert fake.calls == 1
    with pytest.raises(BudgetExceeded):
        await router.complete(_req(brief_id="b1"))
    assert fake.calls == 1  # no backend call on the second request
    assert len(_rows()) == 1  # and no row: nothing was attempted


@pytest.mark.asyncio
async def test_escalation_uses_escalation_targets_and_requires_reason(providers, ledger):
    base, esc = FakeBackend(), FakeBackend()
    profile = _profile([OLLAMA_A], escalation=[SDK_T], allow_cloud=True, tier=Tier.T1)
    router = _router(profile, providers, ledger, {Backend.OLLAMA: base, Backend.SDK: esc})
    with pytest.raises(ValueError):
        await router.complete(_req(), escalate_reason="   ")
    with pytest.raises(ValueError):
        await router.complete(_req(), escalate_reason="")
    assert base.calls == 0 and esc.calls == 0 and _rows() == []
    res = await router.complete(_req(), escalate_reason="needs a stronger brain")
    assert esc.calls == 1 and base.calls == 0
    assert res.escalated is True and res.backend == Backend.SDK


@pytest.mark.asyncio
async def test_no_targets_raises_no_brain_configured(providers, ledger):
    fake = FakeBackend()
    router = _router(_profile([]), providers, ledger, {Backend.OLLAMA: fake})
    with pytest.raises(NoBrainConfigured):
        await router.complete(_req())
    assert fake.calls == 0
    assert _rows() == []


@pytest.mark.asyncio
async def test_all_fail_lists_every_reason(providers, ledger):
    class ByModel:
        async def complete(self, target, profile, req):
            raise BrainError(f"{target.model} broke")

    router = _router(_profile([OLLAMA_A, OLLAMA_B]), providers, ledger, {Backend.OLLAMA: ByModel()})
    with pytest.raises(AllBrainsFailed) as info:
        await router.complete(_req())
    assert info.value.reasons == ["ollama:qwen-a: qwen-a broke", "ollama:qwen-b: qwen-b broke"]


# -- rule 1: cloud decided at dispatch time ------------------------------------------------------------
@pytest.mark.asyncio
async def test_provider_flipped_to_cloud_after_profile_saved_is_blocked(tmp_path, ledger):
    secrets = SecretStore(tmp_path / "secrets.json")
    providers_path = tmp_path / "providers.json"
    providers = ProviderStore(providers_path, secrets)
    providers.put(ProviderEntry(provider_id="lm", kind="openai_compatible", endpoint="http://127.0.0.1:1234/v1",
                                models=["gw-model"], local=True))
    profiles = ProfileStore(tmp_path / "profiles.json", providers)
    profiles.put(_profile([GATEWAY_T], allow_cloud=False))  # valid while the provider is local

    # The provider entry is changed in the file afterwards, to a remote endpoint.
    data = json.loads(providers_path.read_text(encoding="utf-8"))
    data["providers"][0].update(endpoint="https://api.remote.example/v1", local=False)
    providers_path.write_text(json.dumps(data), encoding="utf-8")

    fake = FakeBackend()
    router = BrainRouter(profiles, ProviderStore(providers_path, secrets), ledger, {Backend.GATEWAY: fake})
    with pytest.raises(CloudNotAllowed):
        await router.complete(_req())
    assert fake.calls == 0
    row = _rows()[0]
    assert row["reason"] == "cloud_not_allowed" and row["cloud"] == 1 and not row["ok"]


@pytest.mark.asyncio
async def test_unknown_gateway_provider_counts_as_cloud(providers, ledger):
    fake = FakeBackend()
    router = _router(_profile([GATEWAY_T]), providers, ledger, {Backend.GATEWAY: fake})
    with pytest.raises(CloudNotAllowed):
        await router.complete(_req())
    assert fake.calls == 0


@pytest.mark.asyncio
async def test_local_gateway_is_not_cloud_and_row_says_so(providers, ledger):
    providers.put(ProviderEntry(provider_id="lm", kind="openai_compatible", endpoint="http://localhost:1234/v1",
                                local=True))
    fake = FakeBackend()
    router = _router(_profile([GATEWAY_T]), providers, ledger, {Backend.GATEWAY: fake})
    await router.complete(_req(contains_rights_gated=True))
    assert fake.calls == 1 and _rows()[0]["cloud"] == 0


@pytest.mark.asyncio
async def test_cloud_flag_recorded_for_allowed_cloud_call(providers, ledger):
    router = _router(_profile([SDK_T], allow_cloud=True), providers, ledger, {Backend.SDK: FakeBackend()})
    await router.complete(_req())
    assert _rows()[0]["cloud"] == 1


# -- rule 3: budget -------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_no_brief_id_means_no_budget_check(providers, ledger):
    fake = FakeBackend(cost="5")
    router = _router(_profile([OLLAMA_A], budget=Decimal("1")), providers, ledger, {Backend.OLLAMA: fake})
    for _ in range(3):
        await router.complete(_req())  # lifetime agent spend is far above 1; still allowed
    assert fake.calls == 3


@pytest.mark.asyncio
async def test_budget_is_per_brief(providers, ledger):
    fake = FakeBackend(cost="1")
    router = _router(_profile([OLLAMA_A], budget=Decimal("1")), providers, ledger, {Backend.OLLAMA: fake})
    await router.complete(_req(brief_id="b1"))
    await router.complete(_req(brief_id="b2"))  # another brief has its own budget
    with pytest.raises(BudgetExceeded):
        await router.complete(_req(brief_id="b1"))


@pytest.mark.asyncio
async def test_budget_exceeded_before_first_target_even_with_fallbacks(providers, ledger):
    fake = FakeBackend(cost="2")
    router = _router(_profile([OLLAMA_A, OLLAMA_B], budget=Decimal("1")), providers, ledger, {Backend.OLLAMA: fake})
    await router.complete(_req(brief_id="b1"))
    calls = fake.calls
    with pytest.raises(BudgetExceeded):
        await router.complete(_req(brief_id="b1"))
    assert fake.calls == calls


# -- rule 4: escalation ---------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_escalation_rows_record_tier_plus_one_capped_and_reason(providers, ledger):
    esc = FakeBackend()
    router = _router(_profile([OLLAMA_A], escalation=[OLLAMA_B], tier=Tier.T1), providers, ledger,
                     {Backend.OLLAMA: esc})
    await router.complete(_req(), escalate_reason="hard problem")
    capped = _router(_profile([OLLAMA_A], escalation=[OLLAMA_B], tier=Tier.T3, agent_id="eng"), providers, ledger,
                     {Backend.OLLAMA: esc})
    await capped.complete(_req(agent_id="eng"), escalate_reason="hard problem")
    await router.complete(_req())  # a normal call records the profile tier
    rows = _rows()
    assert [r["tier"] for r in rows] == [int(Tier.T2), int(Tier.T3), int(Tier.T1)]
    assert rows[0]["reason"] == "hard problem" and rows[0]["escalated"] == 1
    assert rows[2]["reason"] is None and rows[2]["escalated"] == 0
    assert ledger.summary()["by_tier"].get("T3", 0) > 0


@pytest.mark.asyncio
async def test_escalation_requested_without_escalation_targets_raises(providers, ledger):
    fake = FakeBackend()
    router = _router(_profile([OLLAMA_A], escalation=[]), providers, ledger, {Backend.OLLAMA: fake})
    with pytest.raises(NoBrainConfigured):
        await router.complete(_req(), escalate_reason="because")
    assert fake.calls == 0


@pytest.mark.asyncio
async def test_escalation_still_obeys_cloud_rules(providers, ledger):
    fake = FakeBackend()
    router = _router(_profile([OLLAMA_A], escalation=[SDK_T], allow_cloud=True), providers, ledger,
                     {Backend.OLLAMA: FakeBackend(), Backend.SDK: fake})
    with pytest.raises(CloudNotAllowed):
        await router.complete(_req(contains_rights_gated=True), escalate_reason="needs frontier")
    assert fake.calls == 0


# -- rule 5: fallback -----------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_fallback_from_is_the_first_failed_target(providers, ledger):
    class ByModel:
        async def complete(self, target, profile, req):
            if target.model in ("qwen-a", "qwen-b"):
                raise BrainError("down")
            return _result(model=target.model)

    router = _router(_profile([OLLAMA_A, OLLAMA_B, OLLAMA_C]), providers, ledger, {Backend.OLLAMA: ByModel()})
    res = await router.complete(_req())
    assert res.model == "qwen-c" and res.fallback_from == "ollama:qwen-a"


@pytest.mark.asyncio
async def test_cloud_rule_skip_counts_as_passed_over_first_choice_for_fallback_from(providers, ledger):
    router = _router(_profile([SDK_T, OLLAMA_A], allow_cloud=False), providers, ledger,
                     {Backend.SDK: FakeBackend(), Backend.OLLAMA: FakeBackend()})
    res = await router.complete(_req())
    assert res.model == "qwen-a" and res.fallback_from == "sdk:claude-x"
    assert _rows()[-1]["fallback_from"] == "sdk:claude-x"
    assert [(r["model"], r["ok"]) for r in _rows()] == [("claude-x", 0), ("qwen-a", 1)]


@pytest.mark.asyncio
async def test_backend_not_named_in_profile_is_never_called(providers, ledger):
    other = FakeBackend()
    router = _router(_profile([OLLAMA_A]), providers, ledger,
                     {Backend.OLLAMA: FakeBackend(exc=BrainError("down")), Backend.SDK: other})
    with pytest.raises(AllBrainsFailed):
        await router.complete(_req())
    assert other.calls == 0


@pytest.mark.asyncio
async def test_mixed_skip_and_failure_raises_all_brains_failed_with_both_reasons(providers, ledger):
    router = _router(_profile([SDK_T, OLLAMA_A], allow_cloud=False), providers, ledger,
                     {Backend.SDK: FakeBackend(), Backend.OLLAMA: FakeBackend(exc=BrainError("down"))})
    with pytest.raises(AllBrainsFailed) as info:
        await router.complete(_req())
    assert info.value.reasons == ["sdk:claude-x: cloud_not_allowed", "ollama:qwen-a: down"]


# -- rule 6: error handling and sanitising --------------------------------------------------------------
@pytest.mark.asyncio
async def test_unexpected_exception_is_sanitised_and_has_no_cause(providers, ledger):
    secret = "sk-SECRET-KEY and PROMPT-TEXT-SHOULD-NOT-LEAK"
    router = _router(_profile([OLLAMA_A]), providers, ledger,
                     {Backend.OLLAMA: FakeBackend(exc=RuntimeError(secret))})
    with pytest.raises(AllBrainsFailed) as info:
        await router.complete(_req())
    exc = info.value
    assert exc.reasons == ["ollama:qwen-a: unexpected backend error (RuntimeError)"]
    assert exc.__cause__ is None and exc.__context__ is None
    assert "SECRET" not in str(exc) and "PROMPT" not in str(exc)
    assert _rows()[0]["error"] == "unexpected backend error (RuntimeError)"
    for row in _rows():
        assert all("SECRET" not in str(v) and "PROMPT-TEXT" not in str(v) for v in row.values())


@pytest.mark.asyncio
async def test_cloud_not_allowed_has_no_cause_or_context(providers, ledger):
    router = _router(_profile([SDK_T]), providers, ledger, {Backend.SDK: FakeBackend()})
    with pytest.raises(CloudNotAllowed) as info:
        await router.complete(_req())
    assert info.value.__cause__ is None and info.value.__context__ is None


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [BackendDisabled("agy is off"), BrainRequestTooLarge("too big"),
                                 BrainSchemaError("not json")])
async def test_these_errors_are_ordinary_failures_and_fallback_continues(providers, ledger, exc):
    class ByModel:
        async def complete(self, target, profile, req):
            if target.model == "qwen-a":
                raise exc
            return _result(model=target.model)

    router = _router(_profile([OLLAMA_A, OLLAMA_B]), providers, ledger, {Backend.OLLAMA: ByModel()})
    res = await router.complete(_req())
    assert res.model == "qwen-b" and res.fallback_from == "ollama:qwen-a"
    assert _rows()[0]["error"] == str(exc)


# -- rule 7: ledger failure policy ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_ledger_failure_never_discards_a_paid_success(providers, ledger, caplog):
    class BrokenLedger:
        def record(self, **kw):
            raise OSError("disk says SECRET-PATH")

        def spend(self, **kw):
            return Decimal("0")

    router = BrainRouter(StubProfiles(_profile([OLLAMA_A])), providers, BrokenLedger(),
                         {Backend.OLLAMA: FakeBackend()})
    with caplog.at_level(logging.ERROR, logger="panelflow.studio_team.router"):
        res = await router.complete(_req())
    assert res.text == "answer"
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert errors and "OSError" in errors[0].getMessage() and "SECRET-PATH" not in errors[0].getMessage()


@pytest.mark.asyncio
async def test_ledger_failure_does_not_change_failure_outcome(providers, caplog):
    class BrokenLedger:
        def record(self, **kw):
            raise OSError("x")

        def spend(self, **kw):
            return Decimal("0")

    router = BrainRouter(StubProfiles(_profile([OLLAMA_A])), providers, BrokenLedger(),
                         {Backend.OLLAMA: FakeBackend(exc=BrainError("down"))})
    with pytest.raises(AllBrainsFailed):
        await router.complete(_req())


# -- rule 8: backends mapping ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_factory_is_called_with_the_target(providers, ledger):
    seen = []
    fake = FakeBackend()

    def factory(target):
        seen.append(target)
        return fake

    router = _router(_profile([OLLAMA_A]), providers, ledger, {Backend.OLLAMA: factory})
    await router.complete(_req())
    assert seen == [OLLAMA_A] and fake.calls == 1


@pytest.mark.asyncio
async def test_factory_that_raises_is_a_failure_of_that_target(providers, ledger):
    def factory(target):
        raise RuntimeError("cannot build SECRET")

    router = _router(_profile([OLLAMA_A, OLLAMA_B]), providers, ledger,
                     {Backend.OLLAMA: factory})
    with pytest.raises(AllBrainsFailed) as info:
        await router.complete(_req())
    assert "SECRET" not in str(info.value)
    rows = _rows()
    assert len(rows) == 2 and all(r["ok"] == 0 for r in rows)
    assert all(r["error"] == "unexpected backend error (RuntimeError)" for r in rows)
    assert all("SECRET" not in str(v) for r in rows for v in r.values())


@pytest.mark.asyncio
async def test_unregistered_backend_is_a_failure_not_a_crash(providers, ledger):
    good = FakeBackend()
    router = _router(_profile([OLLAMA_A, OLLAMA_B]), providers, ledger, {})
    with pytest.raises(AllBrainsFailed) as info:
        await router.complete(_req())
    assert info.value.reasons == ["ollama:qwen-a: no backend registered", "ollama:qwen-b: no backend registered"]
    router2 = _router(_profile([SDK_T, OLLAMA_A], allow_cloud=True), providers, ledger, {Backend.OLLAMA: good})
    res = await router2.complete(_req())
    assert res.fallback_from == "sdk:claude-x" and good.calls == 1


@pytest.mark.asyncio
async def test_non_result_from_backend_is_a_failure(providers, ledger):
    class Bad:
        async def complete(self, target, profile, req):
            return "just a string"

    router = _router(_profile([OLLAMA_A]), providers, ledger, {Backend.OLLAMA: Bad()})
    with pytest.raises(AllBrainsFailed):
        await router.complete(_req())


# -- fix round 1 ----------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_cloud_target_in_escalation_list_blocked_when_not_allowed(providers, ledger):
    base, esc = FakeBackend(), FakeBackend()
    router = _router(_profile([OLLAMA_A], escalation=[SDK_T], allow_cloud=False), providers, ledger,
                     {Backend.OLLAMA: base, Backend.SDK: esc})
    with pytest.raises(CloudNotAllowed):
        await router.complete(_req(), escalate_reason="needs frontier")
    assert esc.calls == 0 and base.calls == 0
    row = _rows()[0]
    assert row["ok"] == 0 and row["cloud"] == 1


@pytest.mark.asyncio
async def test_escalation_rows_keep_escalation_reason_and_flag_on_skip_and_failure(providers, ledger):
    router = _router(
        _profile([OLLAMA_A], escalation=[SDK_T, OLLAMA_B], allow_cloud=False, tier=Tier.T1), providers, ledger,
        {Backend.SDK: FakeBackend(), Backend.OLLAMA: FakeBackend(exc=BrainError("down"))},
    )
    with pytest.raises(AllBrainsFailed):
        await router.complete(_req(), escalate_reason="hard problem")
    skip_row, fail_row = _rows()
    assert skip_row["reason"] == "hard problem" and skip_row["error"] == "cloud_not_allowed"
    assert skip_row["escalated"] == 1 and skip_row["tier"] == int(Tier.T2)
    assert fail_row["reason"] == "hard problem" and fail_row["error"] == "down" and fail_row["escalated"] == 1


@pytest.mark.asyncio
async def test_normal_skip_row_keeps_skip_reason_and_is_not_escalated(providers, ledger):
    router = _router(_profile([SDK_T]), providers, ledger, {Backend.SDK: FakeBackend()})
    with pytest.raises(CloudNotAllowed):
        await router.complete(_req())
    row = _rows()[0]
    assert row["reason"] == "cloud_not_allowed" and row["escalated"] == 0


class _Hanging:
    def __init__(self):
        self.started = asyncio.Event()

    async def complete(self, target, profile, req):
        self.started.set()
        await asyncio.sleep(3600)


@pytest.mark.asyncio
@pytest.mark.parametrize("target,cloud_flag", [(SDK_T, 1), (OLLAMA_A, 0)])
async def test_cancelled_attempt_is_recorded_and_cancellation_propagates(providers, ledger, target, cloud_flag):
    hang = _Hanging()
    router = _router(_profile([target], allow_cloud=True), providers, ledger, {target.backend: hang})
    task = asyncio.ensure_future(router.complete(_req()))
    await asyncio.wait_for(hang.started.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    rows = _rows()
    assert len(rows) == 1
    assert rows[0]["ok"] == 0 and rows[0]["error"] == "cancelled" and rows[0]["cloud"] == cloud_flag
    assert rows[0]["tier"] == int(Tier.T1) and rows[0]["escalated"] == 0


@pytest.mark.asyncio
async def test_timeout_via_wait_for_is_recorded_as_cancelled(providers, ledger):
    router = _router(_profile([SDK_T], allow_cloud=True), providers, ledger, {Backend.SDK: _Hanging()})
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(router.complete(_req()), 0.2)
    rows = _rows()
    assert len(rows) == 1 and rows[0]["error"] == "cancelled" and rows[0]["cloud"] == 1


@pytest.mark.asyncio
async def test_cancelled_escalation_row_carries_reason_and_flag(providers, ledger):
    hang = _Hanging()
    router = _router(_profile([OLLAMA_A], escalation=[SDK_T], allow_cloud=True, tier=Tier.T1), providers, ledger,
                     {Backend.SDK: hang})
    task = asyncio.ensure_future(router.complete(_req(), escalate_reason="hard"))
    await asyncio.wait_for(hang.started.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    row = _rows()[0]
    assert row["reason"] == "hard" and row["escalated"] == 1 and row["tier"] == int(Tier.T2)


@pytest.mark.asyncio
async def test_failing_ledger_does_not_mask_cancellation(providers, caplog):
    class BrokenLedger:
        def record(self, **kw):
            raise OSError("SECRET-PATH")

        def spend(self, **kw):
            return Decimal("0")

    hang = _Hanging()
    router = BrainRouter(StubProfiles(_profile([OLLAMA_A])), providers, BrokenLedger(), {Backend.OLLAMA: hang})
    task = asyncio.ensure_future(router.complete(_req()))
    await asyncio.wait_for(hang.started.wait(), 5)
    with caplog.at_level(logging.ERROR, logger="panelflow.studio_team.router"):
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert any("OSError" in r.getMessage() and "SECRET-PATH" not in r.getMessage() for r in caplog.records)
