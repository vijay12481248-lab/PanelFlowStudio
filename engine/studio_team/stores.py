"""Provider, profile and settings stores for the Studio Team brains.

Each store is one JSON file at a path the caller passes in (this module never picks paths). Writes are
atomic (temp file + ``os.replace``). A damaged file raises :class:`StoreCorrupt` and is left untouched; it
is never silently reset to defaults. API keys are never written to these files: they live in the
``SecretStore`` under ``credential_ref = "provider:<provider_id>"``.
"""
from __future__ import annotations

import ipaddress
import json
import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlparse
from typing import Any, Callable, List, Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from .defaults import ROLE_IDS, crew_role_ids, default_profile
from .schemas import Backend, BrainProfile, BrainTarget, target_label
from .secret_store import SecretStore

# One lock for every store in the process: all writes are read-modify-write on a shared file.
_LOCK = threading.RLock()


class StoreCorrupt(Exception):
    """A store file exists but cannot be read as the expected JSON. The file is left as it is."""

    def __init__(self, path: Path, detail: str = ""):
        self.path = Path(path)
        msg = f"The file {self.path} is damaged or has an unexpected layout; it was left untouched."
        if detail:
            msg += f" ({detail})"
        msg += " Move it aside to start again from defaults."
        super().__init__(msg)


def _read_json(path: Path) -> Any:
    """Parsed JSON, or None when the file does not exist. Raises StoreCorrupt for anything unreadable."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise StoreCorrupt(path, "cannot be read") from exc
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise StoreCorrupt(path, "not valid JSON") from exc


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# -- providers ------------------------------------------------------------------------------------
class ProviderEntry(BaseModel):
    provider_id: str
    kind: Literal["openai_compatible", "anthropic", "gemini", "openrouter"]
    endpoint: str
    models: List[str] = Field(default_factory=list)
    local: bool = False
    credential_ref: Optional[str] = None
    # Explicit owner flag for a trusted LAN host (e.g. http://192.168.1.20:1234). `local` is only honoured
    # for loopback endpoints.
    lan_trusted: bool = False


def _is_loopback_endpoint(endpoint: str) -> bool:
    """True when the endpoint's host is `localhost` or a loopback IP literal. Never resolves DNS."""
    try:
        host = urlparse(endpoint).hostname
    except ValueError:
        return False
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _credential_ref(provider_id: str) -> str:
    return f"provider:{provider_id}"


class ProviderStore:
    """Registered model providers (gateway targets). Keys are held by the SecretStore, not here."""

    def __init__(self, path: Path, secrets: SecretStore):
        self._path = Path(path)
        self._secrets = secrets
        # Set by a ProfileStore built over this store: agent ids whose profile names a provider.
        self._users_of: Optional[Callable[[str], List[str]]] = None

    def __repr__(self) -> str:
        return f"ProviderStore(path={str(self._path)!r})"

    def _load(self) -> List[ProviderEntry]:
        data = _read_json(self._path)
        if data is None:
            return []
        try:
            if not isinstance(data, dict) or not isinstance(data.get("providers"), list):
                raise ValueError("layout")
            return [ProviderEntry.model_validate(item) for item in data["providers"]]
        except (ValueError, ValidationError) as exc:  # ValidationError is a ValueError
            raise StoreCorrupt(self._path, "unexpected layout") from exc

    def _save(self, entries: List[ProviderEntry]) -> None:
        entries = sorted(entries, key=lambda e: e.provider_id)
        _write_json(self._path, {"providers": [e.model_dump(mode="json") for e in entries]})

    def list(self) -> List[ProviderEntry]:
        with _LOCK:
            return sorted(self._load(), key=lambda e: e.provider_id)

    def get(self, provider_id: str) -> Optional[ProviderEntry]:
        with _LOCK:
            for entry in self._load():
                if entry.provider_id == provider_id:
                    return entry
        return None

    def put(self, entry: ProviderEntry, api_key: Optional[str] = None) -> None:
        """Save a provider. ``api_key=None`` keeps any stored key; a blank string is refused."""
        pid = entry.provider_id
        if not isinstance(pid, str) or not pid.strip() or pid != pid.strip():
            raise ValueError("provider_id must be a non-empty string without surrounding spaces")
        if api_key is not None and not (isinstance(api_key, str) and api_key.strip()):
            raise ValueError(f"api_key for provider {pid!r} is blank; omit it to keep the stored key")
        if entry.local and not _is_loopback_endpoint(entry.endpoint):
            raise ValueError(
                f"provider {pid!r} is marked local but its endpoint is not on this computer "
                "(localhost / 127.0.0.1 / [::1]); for a host on your LAN set lan_trusted instead"
            )
        ref = _credential_ref(pid)
        with _LOCK:
            entries = [e for e in self._load() if e.provider_id != pid]  # raises StoreCorrupt first
            if api_key is not None:
                self._secrets.set(ref, api_key)  # SecretStore strips the value
            has_key = self._secrets.has(ref)
            entries.append(entry.model_copy(update={"credential_ref": ref if has_key else None}))
            self._save(entries)

    def remove(self, provider_id: str) -> None:
        """Delete a provider and its stored key.

        Refused (ValueError) while a saved profile still names the provider as a target or escalation
        target: removing it would leave that agent with an unusable brain. The check is active when a
        ProfileStore was built over this store.
        """
        with _LOCK:
            entries = self._load()
            if self._users_of is not None:
                users = self._users_of(provider_id)
                if users:
                    raise ValueError(
                        f"provider {provider_id!r} is still used by the profile of: {', '.join(users)}. "
                        "Change those profiles first."
                    )
            kept = [e for e in entries if e.provider_id != provider_id]
            if len(kept) != len(entries):
                self._save(kept)
            self._secrets.delete(_credential_ref(provider_id))

    def api_key(self, provider_id: str) -> Optional[str]:
        if self.get(provider_id) is None:
            return None
        return self._secrets.get(_credential_ref(provider_id))


# -- cloud rules ----------------------------------------------------------------------------------
def is_cloud(target: BrainTarget, providers: ProviderStore) -> bool:
    """SDK, AGY, or a gateway that is not (loopback and marked local) and not lan_trusted.

    Evaluated from the stored entry on every call, so a hand-edited file cannot bypass the gate. An unknown
    gateway provider counts as cloud.
    """
    if target.backend in (Backend.SDK, Backend.AGY, Backend.OPENCODE):
        return True
    if target.backend == Backend.GATEWAY:
        entry = providers.get(target.provider_id) if target.provider_id else None
        if entry is None:
            return True
        return not ((entry.local and _is_loopback_endpoint(entry.endpoint)) or entry.lan_trusted)
    return False


def validate_profile(profile: BrainProfile, providers: ProviderStore) -> None:
    """Raise ValueError for an unknown gateway provider, or a cloud target while allow_cloud is False."""
    for target in [*profile.targets, *profile.escalation]:
        if target.backend == Backend.GATEWAY and providers.get(target.provider_id or "") is None:
            raise ValueError(
                f"agent {profile.agent_id!r}: target {target_label(target)} names unknown provider "
                f"{target.provider_id!r}"
            )
        if is_cloud(target, providers) and not profile.allow_cloud:
            where = f" (provider {target.provider_id!r})" if target.provider_id else ""
            raise ValueError(
                f"agent {profile.agent_id!r}: target {target_label(target)}{where} is a cloud brain but "
                "allow_cloud is off"
            )


# -- profiles -------------------------------------------------------------------------------------
class _NoProviders:
    """Stand-in registry for a ProfileStore built without a ProviderStore: no gateway provider exists."""

    def get(self, provider_id: str) -> None:
        return None


class ProfileStore:
    """Per-agent brain profiles. Unset agents fall back to ``default_profile``."""

    def __init__(self, path: Path, providers: Optional[ProviderStore] = None):
        self._path = Path(path)
        self._providers: Any = providers if providers is not None else _NoProviders()
        if providers is not None:
            providers._users_of = self.agents_using_provider

    def __repr__(self) -> str:
        return f"ProfileStore(path={str(self._path)!r})"

    def _load(self) -> dict[str, BrainProfile]:
        data = _read_json(self._path)
        if data is None:
            return {}
        try:
            if not isinstance(data, dict) or not isinstance(data.get("profiles"), dict):
                raise ValueError("layout")
            out = {k: BrainProfile.model_validate(v) for k, v in data["profiles"].items()}
            if any(k != v.agent_id for k, v in out.items()):
                raise ValueError("agent id mismatch")
            return out
        except (ValueError, ValidationError) as exc:
            raise StoreCorrupt(self._path, "unexpected layout") from exc

    def get(self, agent_id: str) -> BrainProfile:
        with _LOCK:
            saved = self._load().get(agent_id)
        return saved if saved is not None else default_profile(agent_id)

    def put(self, profile: BrainProfile) -> None:
        validate_profile(profile, self._providers)
        with _LOCK:
            saved = self._load()  # raises StoreCorrupt rather than overwriting a damaged file
            saved[profile.agent_id] = profile
            _write_json(self._path, {"profiles": {k: v.model_dump(mode="json") for k, v in saved.items()}})

    def list(self, crew_id: Optional[str] = None) -> List[BrainProfile]:
        """One profile per known role (saved or default), then any saved profile of another id."""
        with _LOCK:
            saved = self._load()
        if crew_id is not None:
            roles = crew_role_ids(crew_id)
            return [saved.get(role) or default_profile(role) for role in roles]
        out = [saved.get(role) or default_profile(role) for role in ROLE_IDS]
        out.extend(p for k, p in sorted(saved.items()) if k not in ROLE_IDS)
        return out

    def agents_using_provider(self, provider_id: str) -> List[str]:
        """Agent ids whose saved profile names the provider (targets or escalation)."""
        with _LOCK:
            saved = self._load()
        return sorted(
            agent_id
            for agent_id, p in saved.items()
            if any(t.backend == Backend.GATEWAY and t.provider_id == provider_id for t in [*p.targets, *p.escalation])
        )


_DEFAULT_AGY_MODEL = "gemini-4-hydrogen-high"
_DEFAULT_OPENCODE_MODEL = "opencode-go/gemini-4-argon"
_DEFAULT_SDK_MODEL = "gemini-2.5-pro"
_VALID_AGY_EFFORTS = ("low", "medium", "high", "xhigh", "max")
_VALID_BRAIN_MODES = ("lean_company", "antigravity", "opencode", "sdk", "frontier_all", "local_only")


# -- settings -------------------------------------------------------------------------------------
class TeamSettings:
    """Studio Team switches. AGY (a cloud CLI backend) is off until someone turns it on."""

    def __init__(self, path: Path):
        self._path = Path(path)

    def __repr__(self) -> str:
        return f"TeamSettings(path={str(self._path)!r})"

    def _load(self) -> dict:
        data = _read_json(self._path)
        if data is None:
            return {}
        if not isinstance(data, dict) or not isinstance(data.get("agy_enabled", False), bool):
            raise StoreCorrupt(self._path, "unexpected layout")
        return data

    @property
    def agy_enabled(self) -> bool:
        with _LOCK:
            return bool(self._load().get("agy_enabled", False))

    def set_agy_enabled(self, value: bool) -> None:
        if not isinstance(value, bool):
            raise ValueError("agy_enabled must be true or false")
        with _LOCK:
            data = self._load()
            data["agy_enabled"] = value
            _write_json(self._path, data)

    @property
    def agy_model(self) -> str:
        with _LOCK:
            raw = self._load().get("agy_model")
            return str(raw).strip() if isinstance(raw, str) and raw.strip() else _DEFAULT_AGY_MODEL

    def set_agy_model(self, model: str) -> None:
        clean = (model or "").strip()
        if not clean:
            raise ValueError("agy_model must not be empty")
        with _LOCK:
            data = self._load()
            data["agy_model"] = clean[:120]
            _write_json(self._path, data)

    @property
    def agy_effort(self) -> Optional[str]:
        with _LOCK:
            raw = self._load().get("agy_effort")
            return str(raw).strip() if isinstance(raw, str) and raw.strip() else "medium"

    def set_agy_effort(self, effort: Optional[str]) -> None:
        clean = (effort or "").strip().lower()
        if clean and clean not in _VALID_AGY_EFFORTS:
            raise ValueError(f"agy_effort must be one of {', '.join(_VALID_AGY_EFFORTS)}")
        with _LOCK:
            data = self._load()
            data["agy_effort"] = clean or "medium"
            _write_json(self._path, data)

    @property
    def default_brain_mode(self) -> str:
        with _LOCK:
            raw = self._load().get("default_brain_mode")
            return raw if raw in _VALID_BRAIN_MODES else "lean_company"

    def set_default_brain_mode(self, mode: str) -> None:
        clean = (mode or "").strip().lower()
        if clean not in _VALID_BRAIN_MODES:
            raise ValueError(f"default_brain_mode must be one of {', '.join(_VALID_BRAIN_MODES)}")
        with _LOCK:
            data = self._load()
            data["default_brain_mode"] = clean
            _write_json(self._path, data)

    @property
    def opencode_enabled(self) -> bool:
        with _LOCK:
            val = self._load().get("opencode_enabled", False)
            return bool(val) if isinstance(val, bool) else False

    def set_opencode_enabled(self, value: bool) -> None:
        if not isinstance(value, bool):
            raise ValueError("opencode_enabled must be true or false")
        with _LOCK:
            data = self._load()
            data["opencode_enabled"] = value
            _write_json(self._path, data)

    @property
    def opencode_model(self) -> str:
        with _LOCK:
            raw = self._load().get("opencode_model")
            return str(raw).strip() if isinstance(raw, str) and raw.strip() else _DEFAULT_OPENCODE_MODEL

    def set_opencode_model(self, model: str) -> None:
        clean = (model or "").strip()
        if not clean:
            raise ValueError("opencode_model must not be empty")
        with _LOCK:
            data = self._load()
            data["opencode_model"] = clean[:160]
            _write_json(self._path, data)

    @property
    def sdk_model(self) -> str:
        with _LOCK:
            raw = self._load().get("sdk_model")
            return str(raw).strip() if isinstance(raw, str) and raw.strip() else _DEFAULT_SDK_MODEL

    def set_sdk_model(self, model: str) -> None:
        clean = (model or "").strip()
        if not clean:
            raise ValueError("sdk_model must not be empty")
        with _LOCK:
            data = self._load()
            data["sdk_model"] = clean[:120]
            _write_json(self._path, data)

    @property
    def unified_preset(self) -> str:
        with _LOCK:
            raw = self._load().get("unified_preset")
            return str(raw).strip() if isinstance(raw, str) and raw.strip() else "freellmapi_local"

    def set_unified_preset(self, preset: str) -> None:
        clean = (preset or "").strip().lower() or "freellmapi_local"
        with _LOCK:
            data = self._load()
            data["unified_preset"] = clean[:64]
            _write_json(self._path, data)

    @property
    def smart_routing_enabled(self) -> bool:
        with _LOCK:
            val = self._load().get("smart_routing_enabled", True)
            return bool(val) if isinstance(val, bool) else True

    def set_smart_routing_enabled(self, value: bool) -> None:
        if not isinstance(value, bool):
            raise ValueError("smart_routing_enabled must be true or false")
        with _LOCK:
            data = self._load()
            data["smart_routing_enabled"] = value
            _write_json(self._path, data)

    @property
    def agent_routes(self) -> dict[str, dict[str, str]]:
        with _LOCK:
            raw = self._load().get("agent_routes")
            if not isinstance(raw, dict):
                return {}
            out: dict[str, dict[str, str]] = {}
            for role, cfg in raw.items():
                if not isinstance(role, str) or not role.strip() or not isinstance(cfg, dict):
                    continue
                strategy = str(cfg.get("strategy") or "auto").strip().lower()
                if strategy not in ("auto", "fixed"):
                    strategy = "auto"
                out[role.strip()] = {
                    "strategy": strategy,
                    "provider_id": str(cfg.get("provider_id") or "auto").strip() or "auto",
                    "model": str(cfg.get("model") or "").strip(),
                }
            return out

    def set_agent_routes(self, routes: dict[str, dict[str, str]]) -> None:
        if not isinstance(routes, dict):
            raise ValueError("agent_routes must be a mapping")
        cleaned: dict[str, dict[str, str]] = {}
        for role, cfg in routes.items():
            r_id = str(role or "").strip()
            if not r_id or not isinstance(cfg, dict):
                continue
            strategy = str(cfg.get("strategy") or "auto").strip().lower()
            if strategy not in ("auto", "fixed"):
                strategy = "auto"
            pid = str(cfg.get("provider_id") or "auto").strip() or "auto"
            mdl = str(cfg.get("model") or "").strip()
            if strategy == "auto" and pid == "auto" and not mdl:
                continue
            cleaned[r_id[:64]] = {
                "strategy": strategy,
                "provider_id": pid[:80],
                "model": mdl[:160],
            }
        with _LOCK:
            data = self._load()
            data["agent_routes"] = cleaned
            _write_json(self._path, data)

    def has_settings_file(self) -> bool:
        return self._path.exists()
