"""Real-call check of the Studio Team AgentRuntime (tool loop) against local Ollama.

Runs a few real tasks through ``AgentRuntime`` -> ``BrainRouter`` -> Ollama ``qwen3.5:9b`` with the REAL ``atlas_ask``
tool (the Atlas is built into the isolated app-data dir) and prints, per task: every step (the model's JSON action,
the tool, tokens, latency), the final answer, and whether the JSON action protocol held.

Like ``brain_smoke.py`` everything runs in an ISOLATED temporary app-data directory and database (nothing touches the
owner's real DB, keys or ledger); the environment is pointed there BEFORE ``engine`` is imported, and the script
refuses to run if the engine still resolved a path outside it.

Usage:
    .venv\\Scripts\\python.exe tools/studio_team/runtime_smoke.py [--max-tokens 4096] [--max-steps 6]
Exit codes: 0 = every task ended with a final answer; 1 = at least one did not; 2 = configuration error.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

TASKS = [
    ("image_artist",
     "A stickman Short needs a picture for each shot. Look in the Atlas which image workflow is the default and which "
     "alternative exists, then answer in two sentences naming both."),
    ("editor",
     "Ask the image_artist, with send_message (kind question, subject 'redraw picture 3'), to redraw picture 3 of the "
     "current work order because the hand looks wrong. Then finish with a one-sentence report."),
]


def _isolate(tmp_root: Path) -> None:
    os.environ["PANELFLOW_APP_DATA"] = str(tmp_root)
    os.environ["PANELFLOW_WORKSPACE_ROOT"] = str(tmp_root / "projects")
    os.environ["PANELFLOW_DATABASE_URL"] = f"sqlite:///{(tmp_root / 'smoke.db').as_posix()}"


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(path).resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


class Tracing:
    """Wraps the router for printing only: shows each model reply. The runtime still calls the router, nothing else."""

    def __init__(self, router):
        self._router = router
        self.n = 0

    async def complete(self, req, *, escalate_reason=None):
        self.n += 1
        started = time.monotonic()
        result = await self._router.complete(req, escalate_reason=escalate_reason) if escalate_reason \
            else await self._router.complete(req)
        ms = int((time.monotonic() - started) * 1000)
        print(f"    call {self.n}: {ms} ms, tokens {result.tokens_in}/{result.tokens_out}, reply = "
              f"{json.dumps(result.data, ensure_ascii=False)[:300]}")
        return result


async def _main_async(max_tokens, max_steps) -> int:
    from engine.api.routers.team import build_services
    from engine.config.settings import settings
    from engine.studio_team.atlas import service as atlas_service
    from engine.studio_team.bus import MessageBus
    from engine.studio_team.runtime import AgentRuntime
    from engine.studio_team.tools import build_default_registry

    print("building the Atlas into the isolated folder ...")
    built = atlas_service.build()
    print(f"  Atlas built: {built.get('entries', built)}")
    services = build_services(settings.app_data_dir / "config")
    bus = MessageBus()
    runtime = AgentRuntime(Tracing(services.router), build_default_registry(bus), bus=bus)
    finals = 0
    for role, task in TASKS:
        print(f"\n=== {role}: {task[:90]}...")
        started = time.monotonic()
        out = await runtime.run(role, task, channel_id="smoke", work_order_id="smoke-wo", stage_key="smoke",
                                max_steps=max_steps, max_tokens=max_tokens)
        wall = int((time.monotonic() - started) * 1000)
        for s in out.steps:
            print(f"  step {s.n}: action={s.action} tool={s.tool} ok={s.ok} note={s.note!r} tokens {s.tokens_in}/{s.tokens_out} {s.latency_ms} ms")
        print(f"  STATUS {out.status}  steps {len(out.steps)}  tokens in/out {out.tokens_in}/{out.tokens_out}  wall {wall} ms")
        print(f"  RESULT {out.result!r}" if out.status == "final" else f"  ERROR {out.error}")
        finals += out.status == "final"
    print("\nmessages that reached the bus:")
    for m in bus.read_all("system"):
        print(f"  #{m['id']} {m['kind']} {m['sender']} -> {m['recipient']}  {m['subject']!r}")
    summary = services.ledger.summary()
    print("\nledger summary:", {k: summary[k] for k in ("calls", "tokens_in", "tokens_out", "by_tier", "frontier_share")})
    print(f"\nRESULT: {finals} of {len(TASKS)} tasks ended with a final answer")
    return 0 if finals == len(TASKS) else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Studio Team AgentRuntime smoke test (real Ollama, isolated).")
    p.add_argument("--max-tokens", type=int, default=None, help="per-step max_tokens (default: the profile's 2048)")
    p.add_argument("--max-steps", type=int, default=6)
    args = p.parse_args(argv)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    tmp_root = Path(tempfile.mkdtemp(prefix="panelflow-runtime-smoke-")).resolve()
    _isolate(tmp_root)
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from engine.config.settings import settings
        from engine.database import session as db_session

        db_path = str(db_session.engine.url.database or "")
        if not _inside(settings.app_data_dir, tmp_root) or not _inside(Path(db_path), tmp_root):
            print("refusing to run: the engine did not pick up the isolated paths")
            return 2
        print(f"isolated run in {tmp_root} (deleted at the end)")
        return asyncio.run(_main_async(args.max_tokens, args.max_steps))
    except Exception as exc:  # noqa: BLE001 - class name only
        print(f"smoke aborted: unexpected {type(exc).__name__}")
        return 2
    finally:
        try:
            from engine.database import session as _s
            _s.engine.dispose()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
