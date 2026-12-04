"""Frontier-First + Local-GPU-Fallback brain wiring for the Autonomous Viral Crew."""
from __future__ import annotations

from typing import Any, Callable, Optional, Tuple

from ..defaults import FrontierFirstProfileStore
from ..router import BrainRouter
from ..schemas import BrainRequest, BrainResult, target_label


def build_viral_router(
    *,
    prefer_frontier: bool = True,
    preferred_web_provider: str = "auto",
    services: Any = None,
) -> BrainRouter:
    """Create a BrainRouter using the active providers/ledger/backends with Frontier-First profiles."""
    if services is None:
        from engine.api.routers.team import get_services  # noqa: PLC0415

        services = get_services()

    from engine.studio_team.backends.agy import AgyBackend  # noqa: PLC0415
    from engine.studio_team.backends.openai_compat import OpenAICompatBackend, ollama_backend  # noqa: PLC0415
    from engine.studio_team.backends.sdk import SdkBackend  # noqa: PLC0415
    from engine.studio_team.backends.web_bridge import web_bridge_backend  # noqa: PLC0415
    from engine.studio_team.schemas import Backend, BrainError, BrainTarget  # noqa: PLC0415

    # Reuse the router's registered backends if available, else build from services.
    backends = getattr(services.router, "_backends", None)
    if not backends:
        def gateway_backend(target: BrainTarget):
            entry = services.providers.get(target.provider_id or "")
            if entry is None:
                raise BrainError("unknown provider")
            return OpenAICompatBackend(entry.endpoint, services.providers.api_key(entry.provider_id))

        backends = {
            Backend.OLLAMA: lambda _t: ollama_backend(),
            Backend.GATEWAY: gateway_backend,
            Backend.SDK: SdkBackend(services.secrets),
            Backend.AGY: AgyBackend(services.settings),
            Backend.WEB_BRIDGE: lambda _t: web_bridge_backend(),
        }

    profiles = FrontierFirstProfileStore(
        services.profiles,
        prefer_frontier=prefer_frontier,
        preferred_web_provider=preferred_web_provider,
    )
    return BrainRouter(profiles, services.providers, services.ledger, backends)


ROUTER_FACTORY: Callable[..., Any] = build_viral_router


def brain_label(res: BrainResult) -> str:
    return f"{res.backend.value}:{res.model}"


async def ask_structured(
    router: Any,
    *,
    agent_id: str,
    prompt: str,
    system: str,
    output_schema: dict,
    brief_id: Optional[str] = None,
    channel_id: Optional[str] = None,
    temperature: float = 0.5,
    max_tokens: int = 6000,
    timeout_seconds: int = 180,
) -> Tuple[dict, BrainResult]:
    """Run one structured BrainRouter request, returning ``(data_dict, BrainResult)``."""
    req = BrainRequest(
        agent_id=agent_id,
        prompt=prompt,
        system=system,
        output_schema=output_schema,
        brief_id=brief_id,
        channel_id=channel_id,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_seconds=timeout_seconds,
    )
    res = await router.complete(req)
    data = res.data if isinstance(res.data, dict) else {}
    return data, res
