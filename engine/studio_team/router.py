"""BrainRouter: decides which model call is allowed, where private material may go, and what is recorded.

Policy, in order, for each target of the chosen list (``profile.targets``, or ``profile.escalation`` when an
escalation reason is given):

1. no targets -> ``NoBrainConfigured``;
2. a cloud target is skipped when the profile does not allow cloud (reason ``cloud_not_allowed``) and, even
   when it does, when the request contains rights-gated material (reason ``rights_gated``);
3. budget check (see ``BrainRouter.complete``), before any backend call;
4. call the backend. Success is returned; failure is recorded and the next listed target is tried.

Whether a target is cloud is decided at dispatch time on every call from the stored provider entry, never from
the fact that a profile once passed validation. The router never invents a target, never calls a backend the
profile does not name and never returns a mock answer. Every attempt (success, failure or skip) writes exactly
one ledger row. Only sanitised error text is stored or raised: no prompt, system text, key or response text.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Dict, List, Optional, Union

from sqlalchemy.exc import OperationalError

from .backends.base import BrainBackend
from .ledger import Ledger
from .schemas import (
    AllBrainsFailed,
    Backend,
    BrainError,
    BrainRequest,
    BrainResult,
    BrainStoreError,
    BrainTarget,
    BudgetExceeded,
    CloudNotAllowed,
    NoBrainConfigured,
    Tier,
    target_label,
)
from .stores import ProfileStore, ProviderStore, StoreCorrupt, is_cloud

log = logging.getLogger("panelflow.studio_team.router")

SKIP_CLOUD_NOT_ALLOWED = "cloud_not_allowed"
SKIP_RIGHTS_GATED = "rights_gated"

BackendOrFactory = Union[BrainBackend, Callable[[BrainTarget], BrainBackend]]


class BrainRouter:
    def __init__(
        self,
        profiles: ProfileStore,
        providers: ProviderStore,
        ledger: Ledger,
        backends: Dict[Backend, BackendOrFactory],
    ) -> None:
        self._profiles = profiles
        self._providers = providers
        self._ledger = ledger
        self._backends = backends

    def _backend_for(self, target: BrainTarget) -> BrainBackend:
        entry = self._backends.get(target.backend)
        if entry is None:
            raise BrainError("no backend registered")
        if hasattr(entry, "complete"):
            return entry  # type: ignore[return-value]
        if callable(entry):
            return entry(target)
        raise BrainError("no backend registered")

    def _record(self, **kwargs) -> None:
        """Write one ledger row. A failing ledger must never turn an answer into a failure."""
        try:
            self._ledger.record(**kwargs)
        except Exception as exc:  # noqa: BLE001 - class name only, never the message
            log.error("ledger record failed (%s)", type(exc).__name__)

    async def _arecord(self, **kwargs) -> None:
        """``_record`` off the event loop (SQLite and file IO are blocking)."""
        await asyncio.to_thread(self._record, **kwargs)

    async def complete(self, req: BrainRequest, *, escalate_reason: Optional[str] = None) -> BrainResult:
        """Same as ``_complete`` (see its docstring), except that a damaged profile/provider file or a database
        error from the ledger surfaces as ``BrainStoreError`` (a ``BrainError``) with only the class name, never
        as a raw ``StoreCorrupt`` / ``OperationalError`` that callers catching ``BrainError`` would miss."""
        failure: Optional[str] = None
        try:
            return await self._complete(req, escalate_reason=escalate_reason)
        except (StoreCorrupt, OperationalError) as exc:
            failure = type(exc).__name__
        # Raised outside the except block: no chained exception can carry a file path or SQL text.
        raise BrainStoreError(f"brain configuration or ledger unavailable ({failure})")

    async def _complete(self, req: BrainRequest, *, escalate_reason: Optional[str] = None) -> BrainResult:
        """Run one completion for ``req.agent_id`` under that agent's profile.

        Budget: enforced only when ``req.brief_id`` is present, as the spend of that brief (all agents)
        against ``profile.budget_usd``, before any backend call. Without a brief id no budget check is made:
        a lifetime per-agent cap would block an agent forever. Exceeding the budget raises
        ``BudgetExceeded`` and writes no row (nothing was attempted).

        Escalation: pass a non-empty ``escalate_reason`` to use ``profile.escalation`` instead of
        ``profile.targets``. A blank reason raises ``ValueError``. Escalation rows are recorded one tier
        higher (capped at T3) so the ledger's frontier share counts them.

        ``fallback_from`` on the result is the label of the first target that was passed over, whether it
        failed or was skipped by a cloud rule, so the owner can see the first choice was not used.

        A cancelled call (job cancel, timeout) is recorded as a failed attempt with error ``cancelled`` and the
        ``CancelledError`` is re-raised: private material may already have left the PC. Raises ``NoBrainConfigured``, ``BudgetExceeded``,
        ``CloudNotAllowed`` (every target skipped by cloud rules) or ``AllBrainsFailed``.
        """
        escalating = escalate_reason is not None
        if escalating and not escalate_reason.strip():  # type: ignore[union-attr]
            raise ValueError("escalate_reason must not be blank when escalation is requested")

        profile = await asyncio.to_thread(self._profiles.get, req.agent_id)
        targets: List[BrainTarget] = list(profile.escalation if escalating else profile.targets)
        if not targets:
            kind = "escalation targets" if escalating else "targets"
            raise NoBrainConfigured(f"agent {req.agent_id!r} has no {kind} configured")

        tier = Tier(min(int(profile.tier) + 1, int(Tier.T3))) if escalating else profile.tier
        row_reason = escalate_reason if escalating else None

        reasons: List[str] = []
        cloud_skips = 0
        first_passed_over: Optional[str] = None

        for target in targets:
            label = target_label(target)
            cloud = await asyncio.to_thread(is_cloud, target, self._providers)  # at dispatch time, every call

            skip: Optional[str] = None
            if cloud and not profile.allow_cloud:
                skip = SKIP_CLOUD_NOT_ALLOWED
            elif cloud and req.contains_rights_gated:
                skip = SKIP_RIGHTS_GATED
            if skip is not None:
                cloud_skips += 1
                if first_passed_over is None:
                    first_passed_over = label
                reasons.append(f"{label}: {skip}")
                # The skip reason is a fixed vocabulary string. On an escalation call it goes in `error`
                # so the row keeps the escalation reason.
                await self._arecord(
                    req=req, target=target, tier=tier, ok=False, result=None,
                    error=skip if escalating else f"skipped: {skip}", cloud=cloud,
                    reason=row_reason if escalating else skip, escalated=escalating,
                )
                continue

            if (
                req.brief_id is not None
                and profile.budget_usd is not None
                and await asyncio.to_thread(self._ledger.spend, brief_id=req.brief_id) >= profile.budget_usd
            ):
                raise BudgetExceeded(
                    f"budget of {profile.budget_usd} USD for brief {req.brief_id!r} is used up "
                    f"(agent {req.agent_id!r})"
                )

            error_text: Optional[str] = None
            result: Optional[BrainResult] = None
            try:
                backend = self._backend_for(target)
                result = await backend.complete(target, profile, req)
                if not isinstance(result, BrainResult):
                    result = None
                    error_text = "backend returned an invalid result"
            except asyncio.CancelledError:
                # Never swallowed: record that the attempt started (it may have sent data / cost money).
                self._record(
                    req=req, target=target, tier=tier, ok=False, result=None,
                    error="cancelled", cloud=cloud, reason=row_reason, escalated=escalating,
                )
                raise
            except BrainError as exc:
                error_text = str(exc) or type(exc).__name__
            except Exception as exc:  # noqa: BLE001 - never store or raise the raw message
                error_text = f"unexpected backend error ({type(exc).__name__})"

            if result is not None:
                result = result.model_copy(
                    update={"fallback_from": first_passed_over, "escalated": escalating}
                )
                await self._arecord(
                    req=req, target=target, tier=tier, ok=True, result=result,
                    error=None, cloud=cloud, reason=row_reason, escalated=escalating,
                )
                return result

            if first_passed_over is None:
                first_passed_over = label
            reasons.append(f"{label}: {error_text}")
            await self._arecord(
                req=req, target=target, tier=tier, ok=False, result=None,
                error=error_text, cloud=cloud, reason=row_reason, escalated=escalating,
            )

        # Raised here, outside every except block, so no cause/context can carry backend text.
        if cloud_skips == len(targets):
            raise CloudNotAllowed(
                f"agent {req.agent_id!r}: every target is a cloud brain that may not be used ("
                + "; ".join(reasons) + ")"
            )
        raise AllBrainsFailed(reasons)
