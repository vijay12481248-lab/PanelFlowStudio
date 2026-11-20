"""Studio Team settings API: providers, per-agent brain profiles, the AGY switch and the ledger summary.

API keys go in through ``PUT /providers/{id}`` and are held by the DPAPI ``SecretStore``. They never appear in
any response body, error detail or log line of this module (``has_key`` is the only trace).
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from engine.config.settings import settings
from engine.studio_team.backends.base import BrainBackend
from engine.studio_team.backends.openai_compat import OpenAICompatBackend, ollama_backend
from engine.studio_team.backends.sdk import SdkBackend
from engine.studio_team.ledger import Ledger
from engine.studio_team.router import BrainRouter
from engine.studio_team.schemas import (
    Backend,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainTarget,
    Tier,
)
from engine.studio_team.secret_store import SecretStore, SecretStoreError
from engine.studio_team.stores import (
    ProfileStore,
    ProviderEntry,
    ProviderStore,
    StoreCorrupt,
    TeamSettings,
    _is_loopback_endpoint,
)

log = logging.getLogger("panelflow.studio_team.api")

router = APIRouter(prefix="/api/team", tags=["studio-team"])

PROVIDER_TEST_TIMEOUT_SECONDS = 15
_PROVIDER_TEST_MAX_TOKENS = 64


# -- services -------------------------------------------------------------------------------------
class _SharedClient:
    """One lazily created httpx client for every gateway/Ollama call of a services instance.

    Sharing is safe for keys: ``OpenAICompatBackend`` sets the Authorization header and the base URL on each
    request, nothing is baked into the client. Keep-alive pooling is off so no pooled connection outlives the
    event loop that opened it (jobs and requests run on different loops).
    """

    def __init__(self) -> None:
        self._client: Optional[httpx.AsyncClient] = None
        self._lock = threading.Lock()

    def get(self) -> httpx.AsyncClient:
        with self._lock:
            if self._client is None:
                self._client = httpx.AsyncClient(
                    timeout=None, limits=httpx.Limits(max_keepalive_connections=0)
                )
            return self._client

    async def aclose(self) -> None:
        with self._lock:
            client, self._client = self._client, None
        if client is not None:
            await client.aclose()


@dataclass
class TeamServices:
    secrets: SecretStore
    providers: ProviderStore
    profiles: ProfileStore
    settings: TeamSettings
    ledger: Ledger
    router: BrainRouter
    http: _SharedClient


def build_services(config_dir: Path) -> TeamServices:
    """One of each store over ``config_dir``, and a router wired to those same instances."""
    config_dir = Path(config_dir)
    secrets = SecretStore(config_dir / "studio_team_secrets.json")
    providers = ProviderStore(config_dir / "studio_team_providers.json", secrets)
    profiles = ProfileStore(config_dir / "studio_team_profiles.json", providers)
    team_settings = TeamSettings(config_dir / "studio_team_settings.json")
    ledger = Ledger()
    http = _SharedClient()

    def gateway_backend(target: BrainTarget) -> BrainBackend:
        # The same ProviderStore the gate judged the entry against: no second store, no second read path.
        entry = providers.get(target.provider_id or "")
        if entry is None:
            raise BrainError("unknown provider")
        return OpenAICompatBackend(entry.endpoint, providers.api_key(entry.provider_id), http.get())

    backends = {
        Backend.OLLAMA: lambda target: ollama_backend(http.get()),  # fixed loopback host, never configurable
        Backend.GATEWAY: gateway_backend,
        Backend.SDK: SdkBackend(secrets),
        # Backend.AGY is wired by a later task; until then an agy target fails as "no backend registered".
    }
    brain_router = BrainRouter(profiles, providers, ledger, backends)
    return TeamServices(secrets, providers, profiles, team_settings, ledger, brain_router, http)


_SERVICES: Optional[TeamServices] = None
_SERVICES_LOCK = threading.Lock()


def get_services() -> TeamServices:
    """Lazily built, cached services under ``<app data>/config``. Tests replace this function."""
    global _SERVICES
    with _SERVICES_LOCK:
        if _SERVICES is None:
            _SERVICES = build_services(settings.app_data_dir / "config")
        return _SERVICES


async def close_services() -> None:
    """Close the shared HTTP client and forget the cached services (the next get_services() rebuilds)."""
    global _SERVICES
    with _SERVICES_LOCK:
        services, _SERVICES = _SERVICES, None
    if services is not None:
        await services.http.aclose()


def _new_http_client() -> httpx.AsyncClient:
    """Client for the provider test call. Tests replace this to inject a fake transport."""
    return httpx.AsyncClient(timeout=PROVIDER_TEST_TIMEOUT_SECONDS)


# -- error mapping --------------------------------------------------------------------------------
@contextmanager
def _guard():
    """Store errors -> HTTP errors. Messages are the stores' own validation text or generic ones."""
    try:
        yield
    except HTTPException:
        raise
    except StoreCorrupt as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                f"The Studio Team file {exc.path.name} is damaged or unreadable; it was left untouched. "
                "Move it aside to start again from defaults."
            ),
        ) from None
    except SecretStoreError:
        raise HTTPException(status_code=500, detail="The Studio Team key store could not be read or written.") from None
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=_safe_errors(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _safe_errors(exc: ValidationError) -> list:
    # include_input=False: for a missing field pydantic would otherwise echo the whole body, key included.
    # An unknown field NAME is caller text too (it could be the key): only known field names are echoed.
    known = set(ProviderBody.model_fields) | set(ProviderEntry.model_fields)
    errors = exc.errors(include_url=False, include_context=False, include_input=False)
    for err in errors:
        err["loc"] = tuple(part if isinstance(part, int) or part in known else "<field>" for part in err["loc"])
    return errors


# -- providers ------------------------------------------------------------------------------------
class ProviderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    endpoint: str
    models: List[str] = Field(default_factory=list)
    local: bool = False
    api_key: Optional[str] = None


def _provider_view(services: TeamServices, entry: ProviderEntry) -> dict:
    has_key = bool(entry.credential_ref) and services.secrets.has(entry.credential_ref)
    return {
        "provider_id": entry.provider_id,
        "kind": entry.kind,
        "endpoint": entry.endpoint,
        "models": list(entry.models),
        "local": entry.local,
        "has_key": has_key,
    }


@router.get("/providers")
def list_providers() -> list:
    services = get_services()
    with _guard():
        return [_provider_view(services, e) for e in services.providers.list()]


@router.put("/providers/{provider_id}")
async def put_provider(provider_id: str, request: Request) -> dict:
    # The body is parsed by hand: FastAPI's own 422 for a bad body echoes the submitted values (the key).
    try:
        raw = await request.json()
        body = ProviderBody.model_validate(raw)
        # kind is validated by ProviderEntry (a Literal) below.
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=_safe_errors(exc)) from None
    except ValueError:
        raise HTTPException(status_code=422, detail="The request body must be a JSON object.") from None
    return _put_provider(provider_id, body)


_DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin(endpoint: str) -> Optional[tuple]:
    """(scheme, lowercase host, port with the scheme default filled in), or None when it cannot be parsed."""
    try:
        parsed = urlparse(endpoint)
        host, port = parsed.hostname, parsed.port
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    if not host or scheme not in _DEFAULT_PORTS:
        return None
    return (scheme, host.lower(), port if port is not None else _DEFAULT_PORTS[scheme])


def _put_provider(provider_id: str, body: ProviderBody) -> dict:
    services = get_services()
    with _guard():
        try:
            scheme = urlparse(body.endpoint).scheme.lower()
        except ValueError:
            raise HTTPException(status_code=422, detail="endpoint is not a valid URL") from None
        if scheme not in _DEFAULT_PORTS:
            raise HTTPException(status_code=422, detail="endpoint must start with http:// or https://")

        existing = services.providers.get(provider_id)
        stored_key = bool(
            existing is not None and existing.credential_ref and services.secrets.has(existing.credential_ref)
        )
        origin_changed = existing is not None and _origin(existing.endpoint) != _origin(body.endpoint)
        if origin_changed and stored_key and body.api_key is None:
            # The stored key must never follow a new host: the owner has to hand it over again.
            raise HTTPException(
                status_code=422, detail="re-enter the API key when changing the endpoint host"
            )
        if (stored_key or body.api_key is not None) and scheme != "https" and not _is_loopback_endpoint(body.endpoint):
            raise HTTPException(
                status_code=422, detail="an API key is only sent over https (or to this computer)"
            )

        entry = ProviderEntry(
            provider_id=provider_id,
            kind=body.kind,  # type: ignore[arg-type] - ProviderEntry rejects an unknown kind
            endpoint=body.endpoint,
            models=body.models,
            local=body.local,
            # Not settable through this API. The owner's trust decision belongs to that origin only.
            lan_trusted=bool(existing is not None and existing.lan_trusted and not origin_changed),
        )
        services.providers.put(entry, api_key=body.api_key)
        saved = services.providers.get(provider_id)
        assert saved is not None
        return _provider_view(services, saved)


@router.delete("/providers/{provider_id}")
def delete_provider(provider_id: str) -> dict:
    services = get_services()
    with _guard():
        if services.providers.get(provider_id) is None:
            raise HTTPException(status_code=404, detail=f"unknown provider {provider_id!r}")
        services.providers.remove(provider_id)
    return {"deleted": provider_id}


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str) -> dict:
    """Send the one word "ping" to the provider's first listed model. Reports ok, latency and a sanitised error."""
    services = get_services()
    with _guard():
        entry = services.providers.get(provider_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"unknown provider {provider_id!r}")
        if not entry.models:
            raise HTTPException(status_code=400, detail=f"provider {provider_id!r} lists no models to test")
        try:
            api_key = services.providers.api_key(provider_id)
        except SecretStoreError:
            return {"ok": False, "latency_ms": 0, "error": "the stored key cannot be read; enter it again"}

    model = entry.models[0]
    target = BrainTarget(backend=Backend.GATEWAY, model=model, provider_id=provider_id)
    profile = BrainProfile(
        agent_id="provider_test", tier=Tier.T0, targets=[target], max_tokens=_PROVIDER_TEST_MAX_TOKENS
    )
    req = BrainRequest(
        agent_id="provider_test", prompt="ping", temperature=0.0, timeout_seconds=PROVIDER_TEST_TIMEOUT_SECONDS
    )

    client = _new_http_client()
    started = time.monotonic()
    error: Optional[str] = None
    try:
        backend = OpenAICompatBackend(entry.endpoint, api_key, client)
        await backend.complete(target, profile, req)
    except BrainError as exc:
        error = str(exc) or type(exc).__name__  # sanitised by construction (class names / HTTP status only)
    except ValueError:
        error = "the endpoint or the stored key is not usable"
    except Exception as exc:  # noqa: BLE001 - class name only, never the message
        error = f"test failed ({type(exc).__name__})"
    finally:
        await client.aclose()
    latency_ms = int((time.monotonic() - started) * 1000)
    return {"ok": error is None, "latency_ms": latency_ms, "error": error}


# -- profiles -------------------------------------------------------------------------------------
@router.get("/profiles")
def list_profiles() -> list:
    services = get_services()
    with _guard():
        return [p.model_dump(mode="json") for p in services.profiles.list()]


@router.get("/profiles/{agent_id}")
def get_profile(agent_id: str) -> dict:
    services = get_services()
    with _guard():
        try:
            return services.profiles.get(agent_id).model_dump(mode="json")
        except ValueError as exc:
            if "unknown agent role" in str(exc):
                raise HTTPException(status_code=404, detail=str(exc)) from None
            raise


@router.put("/profiles/{agent_id}")
def put_profile(agent_id: str, profile: BrainProfile) -> dict:
    services = get_services()
    with _guard():
        if profile.agent_id != agent_id:
            raise HTTPException(status_code=422, detail="agent_id in the body does not match the URL")
        services.profiles.put(profile)
        return services.profiles.get(agent_id).model_dump(mode="json")


# -- settings -------------------------------------------------------------------------------------
class SettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agy_enabled: StrictBool


@router.get("/settings")
def get_team_settings() -> dict:
    services = get_services()
    with _guard():
        return {"agy_enabled": services.settings.agy_enabled}


@router.put("/settings")
def put_team_settings(body: SettingsBody) -> dict:
    services = get_services()
    with _guard():
        services.settings.set_agy_enabled(body.agy_enabled)
        return {"agy_enabled": services.settings.agy_enabled}


# -- ledger ---------------------------------------------------------------------------------------
@router.get("/ledger/summary")
def ledger_summary(since: Optional[float] = Query(default=None)) -> dict:
    services = get_services()
    with _guard():
        return services.ledger.summary(since=since)
