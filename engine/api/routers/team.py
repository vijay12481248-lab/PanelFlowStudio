"""Studio Team settings API: providers, per-agent brain profiles, the AGY switch and the ledger summary.

API keys go in through ``PUT /providers/{id}`` (gateways) or ``PUT /sdk-key`` (the Gemini key of the Antigravity
SDK backend) and are held by the DPAPI ``SecretStore``. They never appear in any response body, error detail or
log line of this module (``has_key`` is the only trace).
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
from engine.studio_team.atlas import service as atlas_service
from engine.studio_team.atlas.models import AtlasBuildError, AtlasNotBuilt
from engine.studio_team.backends.agy import AgyBackend
from engine.studio_team.backends.base import BrainBackend
from engine.studio_team.backends.opencode import OpenCodeBackend
from engine.studio_team.backends.openai_compat import OpenAICompatBackend, ollama_backend
from engine.studio_team.backends.openai_compat import _KEY_OK
from engine.studio_team.backends.sdk import GEMINI_SECRET_REF, SdkBackend
from engine.studio_team.backends.web_bridge import web_bridge_backend
from engine.studio_team.defaults import crew_role_ids, list_crews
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
    _credential_ref,
    _is_loopback_endpoint,
)

log = logging.getLogger("panelflow.studio_team.api")

router = APIRouter(prefix="/api/team", tags=["studio-team"])

PROVIDER_TEST_TIMEOUT_SECONDS = 15
_PROVIDER_TEST_MAX_TOKENS = 64


# -- services -------------------------------------------------------------------------------------
@dataclass
class TeamServices:
    secrets: SecretStore
    providers: ProviderStore
    profiles: ProfileStore
    settings: TeamSettings
    ledger: Ledger
    router: BrainRouter


def build_services(config_dir: Path) -> TeamServices:
    """One of each store over ``config_dir``, and a router wired to those same instances."""
    config_dir = Path(config_dir)
    secrets = SecretStore(config_dir / "studio_team_secrets.json")
    providers = ProviderStore(config_dir / "studio_team_providers.json", secrets)
    profiles = ProfileStore(config_dir / "studio_team_profiles.json", providers)
    team_settings = TeamSettings(config_dir / "studio_team_settings.json")
    ledger = Ledger()

    def gateway_backend(target: BrainTarget) -> BrainBackend:
        # The same ProviderStore the gate judged the entry against: no second store, no second read path.
        entry = providers.get(target.provider_id or "")
        if entry is None:
            raise BrainError("unknown provider")
        return OpenAICompatBackend(entry.endpoint, providers.api_key(entry.provider_id))

    backends = {
        Backend.OLLAMA: lambda target: ollama_backend(),  # fixed loopback host, never configurable
        Backend.GATEWAY: gateway_backend,
        Backend.SDK: SdkBackend(secrets),
        # Off until the owner switches it on (PUT /api/team/settings); the switch is read on every call.
        Backend.AGY: AgyBackend(team_settings),
        Backend.OPENCODE: OpenCodeBackend(team_settings, secrets=secrets),
        Backend.WEB_BRIDGE: lambda target: web_bridge_backend(),
    }
    brain_router = BrainRouter(profiles, providers, ledger, backends)
    return TeamServices(secrets, providers, profiles, team_settings, ledger, brain_router)


_SERVICES: Optional[TeamServices] = None
_SERVICES_LOCK = threading.Lock()


def get_services() -> TeamServices:
    """Lazily built, cached services under ``<app data>/config``. Tests replace this function."""
    global _SERVICES
    with _SERVICES_LOCK:
        if _SERVICES is None:
            _SERVICES = build_services(settings.app_data_dir / "config")
            if not _SERVICES.settings.has_settings_file():
                try:
                    from engine.studio_team.auto_config import auto_configure_environment  # noqa: PLC0415

                    auto_configure_environment(_SERVICES, force_enable=False)
                except Exception as exc:  # noqa: BLE001
                    log.debug("auto_configure skipped (%s)", type(exc).__name__)
        return _SERVICES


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
    known = set(ProviderBody.model_fields) | set(ProviderEntry.model_fields) | set(SdkKeyBody.model_fields)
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
        # Same rule as ProviderStore.put: it attaches whatever secret exists under this id's ref, whatever the
        # entry's credential_ref says (hand-edited null ref, or an orphan secret left by remove()).
        stored_key = services.secrets.has(_credential_ref(provider_id))
        # A stored key may only be used for the origin it was saved with. A provider id with no entry has no
        # such origin (orphan secret), so it counts as changed too.
        origin_changed = existing is None or _origin(existing.endpoint) != _origin(body.endpoint)
        if stored_key and origin_changed and body.api_key is None:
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


# -- SDK key --------------------------------------------------------------------------------------
class SdkKeyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str


def _sdk_key_view(services: TeamServices) -> dict:
    return {"has_key": services.secrets.has(GEMINI_SECRET_REF)}


@router.get("/sdk-key")
def get_sdk_key() -> dict:
    services = get_services()
    with _guard():
        return _sdk_key_view(services)


@router.put("/sdk-key")
async def put_sdk_key(request: Request) -> dict:
    # Parsed by hand, like PUT /providers: FastAPI's own 422 would echo the submitted key.
    try:
        raw = await request.json()
        body = SdkKeyBody.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=_safe_errors(exc)) from None
    except ValueError:
        raise HTTPException(status_code=422, detail="The request body must be a JSON object.") from None
    key = body.api_key.strip()  # SecretStore strips too; what is checked is what is stored
    if not _KEY_OK.fullmatch(key):
        raise HTTPException(status_code=422, detail="api_key must be printable ASCII without spaces")
    services = get_services()
    with _guard():
        services.secrets.set(GEMINI_SECRET_REF, key)
        return _sdk_key_view(services)


@router.delete("/sdk-key")
def delete_sdk_key() -> dict:
    services = get_services()
    with _guard():
        services.secrets.delete(GEMINI_SECRET_REF)
        return _sdk_key_view(services)


# -- crews & profiles -----------------------------------------------------------------------------
@router.get("/crews")
def list_team_crews() -> list:
    return [{"crew_id": cid, "roles": list(crew_role_ids(cid))} for cid in list_crews()]


@router.get("/profiles")
def list_profiles(crew: Optional[str] = Query(default=None)) -> list:
    services = get_services()
    with _guard():
        return [p.model_dump(mode="json") for p in services.profiles.list(crew_id=crew)]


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
        if profile.budget_usd is not None:
            # The router enforces budgets, but no backend reports a price yet (gateway calls cost 0, the SDK price
            # table is empty), so a budget would give a false sense of protection. Stored ones still load.
            raise HTTPException(
                status_code=422,
                detail="budget_usd is not enforced yet: no backend reports prices; set a price table first",
            )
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


# -- atlas (read-only; no keys, no writes) -----------------------------------------------------------
def _atlas_dir() -> Path:
    """Folder of the built Atlas. Tests replace this function."""
    return atlas_service.default_out_dir()


@router.get("/atlas/ask")
def atlas_ask(q: str = Query(..., min_length=1, max_length=500), role: Optional[str] = Query(default=None), k: int = Query(default=4, ge=1, le=10)) -> dict:
    """The few Atlas entries that answer ``q`` (role-owned ones rank higher). Read-only."""
    try:
        return atlas_service.ask(q, role, k=k, out_dir=_atlas_dir())
    except ValueError as exc:  # unknown role
        raise HTTPException(status_code=422, detail=str(exc))
    except AtlasNotBuilt as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except AtlasBuildError as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/atlas/status")
def atlas_status() -> dict:
    """Is the Atlas built, how big is it, and has it drifted from the registry, MCP tools and sources? Read-only."""
    try:
        return atlas_service.status(_atlas_dir())
    except AtlasBuildError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
