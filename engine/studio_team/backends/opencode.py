"""OpenCode CLI subscription & provider router backend (`opencode run --format json`).

Runs headless inside an isolated temporary directory using the owner's installed `opencode` binary
and their configured subscriptions / OpenCode Zen / Antigravity Auth / FreeLLMAPI providers without
reading or echoing any stored credentials.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from engine.studio_team.json_extract import extract_json, strip_think
from engine.studio_team.process_cancel import (
    ProcessCancelledError,
    get_active_cancel_scope,
    run_cancellable_subprocess,
)
from engine.studio_team.schemas import (
    Backend,
    BackendDisabled,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainRequestTooLarge,
    BrainResult,
    BrainSchemaError,
    BrainTarget,
)
from engine.studio_team.secret_store import SecretStore
from engine.studio_team.stores import TeamSettings

OPENCODE_SECRET_REF = "opencode:api_key"
MAX_PROMPT_CHARS = 24_000
_SYSTEM_HEADER = "System instructions:\n"
_USER_HEADER = "\n\nTask:\n"
_SUBPROCESS_MARGIN_SECONDS = 15

Runner = Callable[..., tuple]  # (args, timeout_seconds, cwd[, env]) -> (returncode, stdout, stderr)

DEFAULT_OPENCODE_MODELS = [
    {"id": "opencode-go/gemini-4-argon", "label": "OpenCode Go · Gemini 4 Argon"},
    {"id": "opencode-go/deepseek-v4-pro", "label": "OpenCode Go · DeepSeek v4 Pro"},
    {"id": "opencode-go/deepseek-v4.1-flash", "label": "OpenCode Go · DeepSeek v4.1 Flash"},
    {"id": "opencode-go/qwen4-max", "label": "OpenCode Go · Qwen 4 Max"},
    {"id": "opencode-go/qwen3.8-max", "label": "OpenCode Go · Qwen 3.8 Max"},
    {"id": "opencode-go/glm-5.4", "label": "OpenCode Go · GLM 5.4"},
    {"id": "opencode-go/kimi-k3.1-pro", "label": "OpenCode Go · Kimi K3.1 Pro"},
    {"id": "opencode-go/grok-4.7", "label": "OpenCode Go · Grok 4.7"},
    {"id": "opencode-go/claude-haiku-5-5", "label": "OpenCode Go · Claude Haiku 5.5"},
    {"id": "opencode/big-pickle", "label": "OpenCode Zen · Big Pickle (Free)"},
    {"id": "opencode/deepseek-v4.1-flash-free", "label": "OpenCode Zen · DeepSeek v4.1 Flash (Free)"},
    {"id": "opencode/hy4-flash-free", "label": "OpenCode Zen · HY4 Flash (Free)"},
    {"id": "claude-agent/sonnet", "label": "Claude Agent · Sonnet"},
    {"id": "claude-agent/opus", "label": "Claude Agent · Opus"},
]


def _resolve_opencode_binary(binary: str = "opencode") -> Optional[str]:
    found = shutil.which(binary)
    if found:
        return found
    if os.name == "nt":
        for candidate in (
            Path.home() / ".local" / "bin" / "opencode.exe",
            Path.home() / ".local" / "bin" / "opencode.cmd",
            Path.home() / ".local" / "bin" / "opencode.ps1",
        ):
            if candidate.exists():
                return str(candidate)
    return None


def _default_runner(args: list, timeout: int, cwd: str, env: Optional[Dict[str, str]] = None) -> tuple:
    resolved = _resolve_opencode_binary(args[0]) or args[0]
    if os.name == "nt" and resolved.lower().endswith(".ps1"):
        pwsh = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
        cmd = [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", resolved, *args[1:]]
    else:
        cmd = [resolved, *args[1:]]
    merged_env = {**os.environ, **env} if env else None
    scope = get_active_cancel_scope()
    if scope:
        return run_cancellable_subprocess(cmd, timeout=timeout, cwd=cwd, scope_id=scope, env=merged_env)
    done = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        timeout=timeout,
        cwd=cwd,
        env=merged_env,
    )
    return done.returncode, done.stdout, done.stderr


def inspect_opencode_cli(*, include_models: bool = False, binary: str = "opencode") -> dict:
    """Return read-only OpenCode CLI installation, plugin, provider, and model readiness."""
    exe = _resolve_opencode_binary(binary)
    data_dir = Path.home() / ".local" / "share" / "opencode"
    cfg_path = Path.home() / ".config" / "opencode" / "opencode.json"

    plugins: List[str] = []
    configured_providers: List[dict] = []
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict):
                raw_plugins = cfg.get("plugins") or []
                if isinstance(raw_plugins, list):
                    plugins = [str(p) for p in raw_plugins if p]
                raw_prov = cfg.get("provider") or {}
                if isinstance(raw_prov, dict):
                    for pid, pcfg in raw_prov.items():
                        if not isinstance(pcfg, dict):
                            continue
                        opts = pcfg.get("options") if isinstance(pcfg.get("options"), dict) else {}
                        raw_models = pcfg.get("models")
                        model_ids: List[str] = []
                        if isinstance(raw_models, dict):
                            model_ids = [str(k) for k in raw_models.keys()]
                        elif isinstance(raw_models, list):
                            model_ids = [str(m) for m in raw_models]
                        configured_providers.append(
                            {
                                "id": str(pid),
                                "name": str(pcfg.get("name") or pid),
                                "base_url": str(opts.get("baseURL") or opts.get("baseUrl") or ""),
                                "has_key": bool(opts.get("apiKey")),
                                "models": model_ids[:30],
                            }
                        )
        except Exception:
            pass

    models = list(DEFAULT_OPENCODE_MODELS)
    if exe and include_models:
        try:
            rc, out, _ = _default_runner([exe, "models"], 12, str(Path.home()))
            if rc == 0 and out:
                parsed = []
                for ln in out.splitlines():
                    tok = ln.strip()
                    if tok and "/" in tok and " " not in tok:
                        parsed.append({"id": tok, "label": tok})
                if parsed:
                    # Exclude freellmapi/* from OpenCode Subscription dropdown (Free LLM API has its own provider slot)
                    oc_native = [m for m in parsed if m["id"].startswith(("opencode-go/", "opencode/", "claude-agent/"))]
                    other_non_free = [m for m in parsed if not m["id"].startswith(("opencode-go/", "opencode/", "claude-agent/", "freellmapi/"))]
                    if oc_native or other_non_free:
                        prioritized = [m for m in oc_native if m["id"].startswith("opencode-go/")]
                        zen = [m for m in oc_native if m["id"].startswith("opencode/")]
                        claude = [m for m in oc_native if m["id"].startswith("claude-agent/")]
                        models = (prioritized + zen + claude + other_non_free)[:150]
        except Exception:
            pass

    auth_providers: List[str] = []
    if exe and include_models:
        try:
            rc, out, _ = _default_runner([exe, "auth", "list"], 10, str(Path.home()))
            if rc == 0 and out:
                for ln in out.splitlines():
                    clean = re.sub(r"\s+", " ", ln).strip()
                    if clean and not clean.startswith("─"):
                        auth_providers.append(clean[:80])
        except Exception:
            pass

    auth_file = data_dir / "auth.json"
    auth_configured = data_dir.is_dir() and (auth_file.exists() or bool(plugins) or bool(configured_providers) or bool(auth_providers))
    return {
        "installed": bool(exe),
        "binary_path": exe or "",
        "auth_configured": bool(auth_configured),
        "auth_providers": auth_providers[:12],
        "plugins": plugins[:12],
        "configured_providers": configured_providers,
        "models": models,
    }


def _combined_prompt(req: BrainRequest) -> str:
    body = req.prompt
    if req.output_schema is not None and "json" not in body.lower():
        body += "\n\nReturn ONLY one valid JSON object matching the required schema."
    if req.system:
        return f"{_SYSTEM_HEADER}{req.system}{_USER_HEADER}{body}"
    return body


def _extract_ndjson_text(stdout: str) -> tuple[str, int, int]:
    """Parse `opencode run --format json` NDJSON stream or plain JSON response."""
    stripped = (stdout or "").strip()
    if not stripped:
        return "", 0, 0

    chunks: List[str] = []
    tokens_in = 0
    tokens_out = 0
    parsed_any_event = False

    for line in stripped.splitlines():
        ln = line.strip()
        if not ln or not ln.startswith("{"):
            continue
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        parsed_any_event = True
        ev_type = str(ev.get("type") or "").lower()
        part = ev.get("part") if isinstance(ev.get("part"), dict) else {}
        if ev_type == "text":
            txt = part.get("text") or ev.get("text") or ""
            if isinstance(txt, str) and txt:
                chunks.append(txt)
        elif ev_type == "error":
            err = ev.get("error")
            if isinstance(err, dict):
                raise BrainError(f"opencode error: {err.get('name') or 'RunError'}")
            raise BrainError("opencode error event")
        elif ev_type in ("step_finish", "finish", "result"):
            tokens = part.get("tokens") if isinstance(part.get("tokens"), dict) else ev.get("usage")
            if isinstance(tokens, dict):
                tokens_in += int(tokens.get("input") or tokens.get("input_tokens") or 0)
                tokens_out += int(tokens.get("output") or tokens.get("output_tokens") or 0)
            txt = ev.get("response") or ev.get("result") or ev.get("content")
            if isinstance(txt, str) and txt and not chunks:
                chunks.append(txt)
        else:
            txt = ev.get("response") or ev.get("text") or ev.get("content")
            if isinstance(txt, str) and txt and ev_type in ("", "message"):
                chunks.append(txt)

    if chunks:
        return "".join(chunks), tokens_in, tokens_out
    if not parsed_any_event:
        return stripped, 0, 0
    return "", tokens_in, tokens_out


class OpenCodeBackend:
    """Runs headless OpenCode prompts (`opencode run --format json`) inside a clean empty tempdir."""

    def __init__(
        self,
        settings: TeamSettings,
        binary: str = "opencode",
        runner: Optional[Runner] = None,
        secrets: Optional[SecretStore] = None,
    ):
        self._settings = settings
        self._binary = binary
        self._runner = runner or _default_runner
        self._secrets = secrets

    def __repr__(self) -> str:
        return f"OpenCodeBackend(binary={self._binary!r})"

    def build_args(self, target: BrainTarget, req: BrainRequest) -> list:
        args = [self._binary, "run", "--format", "json"]
        if target.model and target.model != "auto":
            args += ["--model", target.model]
        args.append(_combined_prompt(req))
        return args

    def _build_env(self) -> Optional[Dict[str, str]]:
        if self._secrets is None:
            return None
        try:
            oc_key = self._secrets.get(OPENCODE_SECRET_REF)
        except Exception as exc:  # noqa: BLE001 - SecretStoreError text can name a file path; class only
            raise BrainError(f"secret store unreadable ({type(exc).__name__})") from None
        if oc_key:
            return {"OPENCODE_API_KEY": oc_key}
        return None

    async def complete(self, target: BrainTarget, profile: BrainProfile, req: BrainRequest) -> BrainResult:
        if not self._settings.opencode_enabled:
            raise BackendDisabled("OpenCode backend is switched off — enable it in AI Studio Settings")
        prompt = _combined_prompt(req)
        if len(prompt) > MAX_PROMPT_CHARS:
            raise BrainRequestTooLarge(f"prompt is over {MAX_PROMPT_CHARS} characters for opencode")

        extra_env = self._build_env()
        failure: Optional[str] = None
        stdout = ""
        returncode = 0
        started = time.monotonic()
        workspace: Optional[str] = None
        try:
            workspace = tempfile.mkdtemp(prefix="panelflow-opencode-")
            args = self.build_args(target, req)
            runner_kwargs: Dict[str, Any] = {}
            if extra_env is not None:
                try:
                    sig = inspect.signature(self._runner)
                    if "env" in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    ):
                        runner_kwargs["env"] = extra_env
                except (TypeError, ValueError):
                    pass
            returncode, stdout, _stderr = await asyncio.to_thread(
                self._runner, args, req.timeout_seconds + _SUBPROCESS_MARGIN_SECONDS, workspace, **runner_kwargs
            )
        except ProcessCancelledError:
            failure = "Stopped by user (cancelled)"
        except subprocess.TimeoutExpired:
            failure = f"opencode timed out after {req.timeout_seconds}s"
        except BrainError as exc:
            failure = str(exc)
        except Exception as exc:
            failure = f"opencode could not run ({type(exc).__name__})"
        finally:
            if workspace is not None:
                shutil.rmtree(workspace, ignore_errors=True)
        if failure is not None:
            raise BrainError(failure)
        if returncode != 0:
            raise BrainError(f"opencode exited with code {returncode}")

        raw_text, t_in, t_out = _extract_ndjson_text(stdout)
        text = strip_think(raw_text).strip()
        if not text:
            raise BrainError("empty completion from opencode")

        data: Optional[dict] = None
        if req.output_schema is not None:
            data = extract_json(text)
            if data is None:
                raise BrainSchemaError("model output was not a JSON object")

        return BrainResult(
            text=text,
            data=data,
            backend=Backend.OPENCODE,
            model=target.model or "opencode",
            tokens_in=t_in or max(1, len(prompt) // 4),
            tokens_out=t_out or max(1, len(text) // 4),
            cost_usd=Decimal("0"),
            latency_ms=int((time.monotonic() - started) * 1000),
        )
