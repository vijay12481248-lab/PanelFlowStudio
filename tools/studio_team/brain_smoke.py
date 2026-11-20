"""Real-call smoke test for the Studio Team brain layer.

For each role it takes that role's profile, sends ONE tiny structured request through the real BrainRouter
(real stores, real ledger, real Ollama) and prints the target, ok/failed, a sanitised error, tokens and latency,
then the ledger summary.

By default everything runs in an ISOLATED temporary app-data directory (own database, own key store, own
profile files): nothing is written to the owner's real app-data, real database or real keys. The environment is
pointed at that directory BEFORE anything from ``engine`` is imported, and the script refuses to go on if the
engine still resolved a path outside it. ``--use-real-config`` is the only way to use the real stores.

Backends that are disabled, unbuilt or without a key are NOT called: they print ``not verified: <reason>``.

Exit codes: 0 = every callable role answered OK; 1 = at least one call failed, or no role was callable;
2 = usage or configuration error (bad arguments, damaged config, database error; only the exception class
name is printed).

Usage:
    .venv\\Scripts\\python.exe tools/studio_team/brain_smoke.py
    .venv\\Scripts\\python.exe tools/studio_team/brain_smoke.py --roles producer,editor --max-tokens 4096
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
PROMPT = 'Reply with the JSON {"ok": true}'


def _parse_args(argv):
    p = argparse.ArgumentParser(description="Studio Team brain smoke test (real Ollama, isolated by default).")
    p.add_argument("--roles", default="", help="comma separated role ids (default: all nine)")
    p.add_argument(
        "--max-tokens", type=int, default=None,
        help="max_tokens for the smoke request only (a profile copy in the isolated config; not allowed with "
             "--use-real-config)",
    )
    p.add_argument("--timeout", type=int, default=120, help="per-request timeout in seconds (default 120)")
    p.add_argument(
        "--use-real-config", action="store_true",
        help="use the owner's real stores; ledger rows WILL be written to the real database",
    )
    return p.parse_args(argv)


def _isolate_environment(tmp_root: Path) -> None:
    """Point the engine at a temp app-data dir and database. Must run before ``import engine``."""
    os.environ["PANELFLOW_APP_DATA"] = str(tmp_root)
    os.environ["PANELFLOW_WORKSPACE_ROOT"] = str(tmp_root / "projects")
    os.environ["PANELFLOW_DATABASE_URL"] = f"sqlite:///{(tmp_root / 'smoke.db').as_posix()}"


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _not_verified_reason(target, services) -> str | None:
    """None when the target may be called; otherwise why it is not (nothing is sent to it)."""
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF
    from engine.studio_team.schemas import Backend

    if target.backend == Backend.AGY:
        return "agy backend is not built yet (needs the owner's go-ahead)"
    if target.backend == Backend.SDK:
        try:
            if not services.secrets.has(GEMINI_SECRET_REF):
                return "sdk has no stored Gemini key"
        except Exception as exc:  # noqa: BLE001
            return f"key store unreadable ({type(exc).__name__})"
        return None
    if target.backend == Backend.GATEWAY:
        entry = services.providers.get(target.provider_id or "")
        if entry is None:
            return f"gateway provider {target.provider_id!r} is not registered"
        return None
    return None


async def _run_role(services, role: str, timeout: int):
    from engine.studio_team.schemas import BrainError, BrainRequest, target_label

    profile = services.profiles.get(role)
    blocked = [(t, _not_verified_reason(t, services)) for t in profile.targets]
    if not profile.targets:
        print(f"{role:22s} not verified: profile lists no targets")
        return None
    if all(reason for _, reason in blocked):
        for t, reason in blocked:
            print(f"{role:22s} {target_label(t):24s} not verified: {reason}")
        return None
    for t, reason in blocked:
        if reason:
            print(f"{role:22s} {target_label(t):24s} not verified: {reason} (not called)")

    req = BrainRequest(
        agent_id=role, prompt=PROMPT, output_schema=SCHEMA, temperature=0.0, timeout_seconds=timeout
    )
    first = target_label(profile.targets[0])
    started = time.monotonic()
    try:
        result = await services.router.complete(req)
    except BrainError as exc:
        wall_ms = int((time.monotonic() - started) * 1000)
        print(f"{role:22s} {first:24s} FAILED  {str(exc) or type(exc).__name__}  ({wall_ms} ms)")
        return False
    except Exception as exc:  # noqa: BLE001 - class name only
        wall_ms = int((time.monotonic() - started) * 1000)
        print(f"{role:22s} {first:24s} FAILED  unexpected {type(exc).__name__}  ({wall_ms} ms)")
        return False
    wall_ms = int((time.monotonic() - started) * 1000)
    label = f"{result.backend.value}:{result.model}"
    shown = "ok" if (result.data or {}).get("ok") is True else f"answered data={result.data}"
    fb = f"  fallback_from={result.fallback_from}" if result.fallback_from else ""
    print(
        f"{role:22s} {label:24s} OK      {shown}  tokens in/out {result.tokens_in}/{result.tokens_out}  "
        f"{wall_ms} ms{fb}"
    )
    return True


async def _main_async(services, roles, timeout: int) -> int:
    ok_count = 0
    called = 0
    for role in roles:
        outcome = await _run_role(services, role, timeout)
        if outcome is not None:
            called += 1
            ok_count += 1 if outcome else 0
    print()
    print("backends not exercised by any call above:")
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF

    try:
        sdk_key = services.secrets.has(GEMINI_SECRET_REF)
    except Exception:  # noqa: BLE001
        sdk_key = False
    print("  agy      not verified: agy backend is not built yet")
    print("  sdk      not verified: " + ("not part of any role's default profile (cloud off)" if sdk_key
                                       else "no Gemini key stored, so it is not called"))
    providers = services.providers.list()
    print("  gateway  not verified: " + (f"{len(providers)} provider(s) registered, none in a default profile"
                                        if providers else "no provider registered"))
    print()
    summary = services.ledger.summary()
    print("ledger summary:")
    for key in ("calls", "tokens_in", "tokens_out", "cost_usd", "by_tier", "by_backend", "frontier_share"):
        print(f"  {key}: {summary[key]}")
    print()
    print(f"RESULT: {ok_count} of {called} called role(s) OK on the real backend")
    return 0 if called and ok_count == called else 1


def main(argv=None) -> int:
    try:
        return _main(argv)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - never print a message: it could carry a path or text
        print(f"smoke aborted: unexpected {type(exc).__name__}")
        return 2


def _main(argv=None) -> int:
    args = _parse_args(argv)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    tmp_root: Path | None = None
    if args.use_real_config:
        if args.max_tokens is not None:
            print("--max-tokens is only allowed in the isolated config (it rewrites the profiles); refusing.")
            return 2
        print("WARNING: --use-real-config: ledger rows WILL be written to the real database.")
    else:
        tmp_root = Path(tempfile.mkdtemp(prefix="panelflow-brain-smoke-")).resolve()
        _isolate_environment(tmp_root)

    sys.path.insert(0, str(REPO_ROOT))
    try:
        from engine.config.settings import settings
        from engine.database import session as db_session

        if tmp_root is not None:
            db_path = str(db_session.engine.url.database or "")
            if not _inside(settings.app_data_dir, tmp_root) or not _inside(Path(db_path), tmp_root):
                print("refusing to run: the engine did not pick up the isolated paths "
                      f"(app data {settings.app_data_dir}, database {db_path})")
                return 2
            print(f"isolated run in {tmp_root} (deleted at the end)")
        else:
            print(f"real app data: {settings.app_data_dir}")

        from engine.api.routers.team import build_services
        from engine.studio_team.defaults import ROLE_IDS

        roles = [r.strip() for r in args.roles.split(",") if r.strip()] or list(ROLE_IDS)
        unknown = [r for r in roles if r not in ROLE_IDS]
        if unknown:
            print(f"unknown role(s): {', '.join(unknown)}; expected: {', '.join(ROLE_IDS)}")
            return 2

        services = build_services(settings.app_data_dir / "config")
        if args.max_tokens is not None:
            for role in roles:
                prof = services.profiles.get(role)
                services.profiles.put(prof.model_copy(update={"max_tokens": args.max_tokens}))
            print(f"max_tokens for this run: {args.max_tokens} (profile copy in the isolated config)")
        else:
            print("max_tokens: each role's own profile value")
        print()
        return asyncio.run(_main_async(services, roles, args.timeout))
    finally:
        if tmp_root is not None:
            try:
                from engine.database import session as _s
                _s.engine.dispose()
            except Exception:  # noqa: BLE001
                pass
            shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
