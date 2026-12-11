"""Backend that runs the owner's installed `agy` CLI (Antigravity, subscription login) as one turn per call.

Why this is safe to run at all: `agy` is a coding agent. Every call therefore runs
  - from a fresh EMPTY temporary directory (never the repo or the owner's folders), removed afterwards,
  - with `--mode plan` and `--sandbox`, and never `--dangerously-skip-permissions`, `--add-dir`,
    `--continue` or `--conversation` (each call is a new, isolated conversation),
  - with the prompt as ONE argv element, no shell.
Terms of use: this runs the unmodified `agy` binary under the owner's own login, one process per call. It never
reads or copies login tokens. Google's terms for wrapping `agy` in other programs are disputed on consumer
plans, so the backend ships OFF (`TeamSettings.agy_enabled`) and the switch is read on every call.
Known costs, measured on agy 1.5.10: about 16,000 input tokens of subscription quota for even a tiny prompt
(agy adds its own long instructions), 13-26 s per tiny call, and agy keeps its own conversation history under
the owner's profile (`~/.gemini/antigravity`), which includes the prompt text.

Error messages are sanitised like the other backends: a fixed phrase, an exception class name, or a
whitelisted status word; never the prompt, system text, agy's output or stderr. BrainErrors are raised outside
`except` blocks so `__cause__` and `__context__` stay None.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from decimal import Decimal
from pathlib import Path
from typing import Callable, Optional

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
from engine.studio_team.stores import TeamSettings

MAX_PROMPT_CHARS = 20_000  # one argv element; Windows allows about 32,000 characters for a whole command line
_SYSTEM_HEADER = "System instructions:\n"
_USER_HEADER = "\n\nTask:\n"
_STATUS_OK = re.compile(r"[A-Z][A-Z_]{1,30}")
_MODEL_EFFORT_SUFFIX = re.compile(r"-(low|medium|high|xhigh|max)$", re.IGNORECASE)
_SUBPROCESS_MARGIN_SECONDS = 15

Runner = Callable[[list, int, str], tuple]  # (args, timeout_seconds, cwd) -> (returncode, stdout, stderr)


def _resolve_agy_binary(binary: str = "agy") -> Optional[str]:
    found = shutil.which(binary)
    if found:
        return found
    if os.name == "nt":
        for candidate in (
            Path.home() / ".local" / "bin" / "agy.EXE",
            Path.home() / ".local" / "bin" / "agy.exe",
        ):
            if candidate.exists():
                return str(candidate)
    return None


def _default_runner(args: list, timeout: int, cwd: str) -> tuple:
    resolved_bin = _resolve_agy_binary(args[0]) or args[0]
    cmd = [resolved_bin, *args[1:]]
    scope = get_active_cancel_scope()
    if scope:
        return run_cancellable_subprocess(cmd, timeout=timeout, cwd=cwd, scope_id=scope)
    done = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        timeout=timeout,
        cwd=cwd,
    )
    return done.returncode, done.stdout, done.stderr


DEFAULT_AGY_MODELS = [
    {"id": "gemini-4-hydrogen-high", "label": "Gemini 4 Hydrogen (High)"},
    {"id": "gemini-4-hydrogen-xhigh", "label": "Gemini 4 Hydrogen (XHigh)"},
    {"id": "gemini-4-hydrogen-medium", "label": "Gemini 4 Hydrogen (Medium)"},
    {"id": "gemini-4-hydrogen-low", "label": "Gemini 4 Hydrogen (Low)"},
]


def inspect_agy_cli(*, include_models: bool = False, include_usage: bool = False, binary: str = "agy") -> dict:
    """Return local Antigravity CLI installation & subscription login readiness (read-only)."""
    exe = _resolve_agy_binary(binary)
    profile_dir = Path.home() / ".gemini" / "antigravity"
    cli_dir = Path.home() / ".gemini" / "antigravity-cli"
    models = list(DEFAULT_AGY_MODELS)
    usage_text = ""

    if exe and include_models:
        try:
            done = subprocess.run(
                [exe, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", shell=False, timeout=10
            )
            parsed = []
            for ln in (done.stdout or "").splitlines():
                parts = ln.strip().split("\t", 1)
                if len(parts) == 2 and parts[0] and not parts[0].startswith("Fetching"):
                    parsed.append({"id": parts[0].strip(), "label": parts[1].strip()})
            if parsed:
                models = parsed
        except Exception:
            pass

    if exe and include_usage:
        try:
            done = subprocess.run(
                [exe, "usage"], capture_output=True, text=True, encoding="utf-8", errors="replace", shell=False, timeout=12
            )
            usage_text = (done.stdout or done.stderr or "").strip()[:1200]
        except Exception as exc:
            usage_text = f"Unable to check usage ({type(exc).__name__})"

    return {
        "installed": bool(exe),
        "binary_path": exe or "",
        "signed_in_profile": profile_dir.is_dir() or cli_dir.is_dir(),
        "models": models,
        "usage_text": usage_text,
    }


def _combined_prompt(req: BrainRequest) -> str:
    body = req.prompt
    if req.output_schema is not None:
        body = (
            f"{body}\n\n"
            "IMPORTANT: Reply ONLY with one valid JSON object matching the JSON schema. "
            "Do NOT invoke Antigravity/CLI bash, shell, file, or IDE tools directly."
        )
    if req.system:
        return f"{_SYSTEM_HEADER}{req.system}{_USER_HEADER}{body}"
    return body


class AgyBackend:
    def __init__(self, settings: TeamSettings, binary: str = "agy", runner: Optional[Runner] = None):
        self._settings = settings
        self._binary = binary
        self._runner = runner or _default_runner

    def __repr__(self) -> str:
        return f"AgyBackend(binary={self._binary!r})"

    def build_args(self, target: BrainTarget, req: BrainRequest, schema_path: Optional[Path]) -> list:
        args = [
            self._binary,
            "-p", _combined_prompt(req),
            "--output-format", "json",
            "--model", target.model,
            "--mode", "plan",
            "--sandbox",
            "--print-timeout", f"{req.timeout_seconds}s",
        ]
        if target.effort and not _MODEL_EFFORT_SUFFIX.search(target.model or ""):
            args += ["--effort", target.effort]
        if schema_path is not None:
            args += ["--json-schema", str(schema_path)]
        return args

    async def complete(self, target: BrainTarget, profile: BrainProfile, req: BrainRequest) -> BrainResult:
        if not self._settings.agy_enabled:
            raise BackendDisabled("agy backend is switched off")
        prompt = _combined_prompt(req)
        if len(prompt) > MAX_PROMPT_CHARS:
            raise BrainRequestTooLarge(f"prompt is over {MAX_PROMPT_CHARS} characters for agy")

        failure: Optional[str] = None
        stdout = ""
        returncode = 0
        started = time.monotonic()
        workspace: Optional[str] = None
        try:
            workspace = tempfile.mkdtemp(prefix="panelflow-agy-")
            schema_path: Optional[Path] = None
            if req.output_schema is not None:
                schema_path = Path(workspace) / "schema.json"
                schema_path.write_text(json.dumps(req.output_schema), encoding="utf-8")
            args = self.build_args(target, req, schema_path)
            returncode, stdout, _stderr = await asyncio.to_thread(
                self._runner, args, req.timeout_seconds + _SUBPROCESS_MARGIN_SECONDS, workspace
            )
        except ProcessCancelledError:
            failure = "Stopped by user (cancelled)"
        except subprocess.TimeoutExpired:
            failure = f"agy timed out after {req.timeout_seconds}s"
        except Exception as exc:  # includes OSError when the binary is missing
            failure = f"agy could not run ({type(exc).__name__})"
        finally:
            if workspace is not None:
                shutil.rmtree(workspace, ignore_errors=True)
        if failure is not None:
            raise BrainError(failure)
        if returncode != 0:
            diag = (f"{stdout}\n{_stderr or ''}").lower()
            if "invalid model" in diag or "conflicts with --effort" in diag:
                raise BrainError(f"agy exited with code {returncode} (invalid model or effort flag)")
            if "not logged in" in diag or "sign in" in diag or "unauthenticated" in diag:
                raise BrainError(f"agy exited with code {returncode} (Antigravity CLI login required)")
            if "quota" in diag or "rate limit" in diag or "resource_exhausted" in diag:
                raise BrainError(f"agy exited with code {returncode} (Antigravity quota/rate limited)")
            raise BrainError(f"agy exited with code {returncode}")

        try:
            return self._parse(stdout, target, req, int((time.monotonic() - started) * 1000))
        except BrainError as exc:
            # If agy attempted a denied headless CLI/Bash tool call and returned empty response,
            # retry once cleanly with explicit non-tool system instructions and slash commands disabled.
            if str(exc) != "empty completion":
                raise
            try:
                raw_payload = json.loads(stdout)
            except ValueError:
                raw_payload = None
            if not isinstance(raw_payload, dict) or not raw_payload.get("denied_actions"):
                raise
            guard_note = (
                "IMPORTANT: Reply directly in plain text or Markdown (or JSON only if requested). "
                "Do NOT invoke any CLI, shell, Bash, file, or IDE tools; everything needed is already in the prompt."
            )
            guarded_sys = f"{req.system}\n\n{guard_note}" if req.system else guard_note
            retry_req = req.model_copy(update={"system": guarded_sys}) if hasattr(req, "model_copy") else req
            retry_ws: Optional[str] = None
            try:
                retry_ws = tempfile.mkdtemp(prefix="panelflow-agy-retry-")
                r_schema: Optional[Path] = None
                if retry_req.output_schema is not None:
                    r_schema = Path(retry_ws) / "schema.json"
                    r_schema.write_text(json.dumps(retry_req.output_schema), encoding="utf-8")
                retry_args = self.build_args(target, retry_req, r_schema)
                if "--disable-slash-commands" not in retry_args:
                    retry_args.append("--disable-slash-commands")
                rc2, out2, _err2 = await asyncio.to_thread(
                    self._runner, retry_args, retry_req.timeout_seconds + _SUBPROCESS_MARGIN_SECONDS, retry_ws
                )
            except Exception:
                rc2, out2 = 1, ""
            finally:
                if retry_ws is not None:
                    shutil.rmtree(retry_ws, ignore_errors=True)
            if rc2 != 0 or not out2:
                raise exc
            return self._parse(out2, target, retry_req, int((time.monotonic() - started) * 1000))

    @staticmethod
    def _parse(stdout: str, target: BrainTarget, req: BrainRequest, latency_ms: int) -> BrainResult:
        try:
            payload = json.loads(stdout)
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            raise BrainError("agy output was not a JSON object")
        status = payload.get("status")
        if status != "SUCCESS":
            word = status if isinstance(status, str) and _STATUS_OK.fullmatch(status) else "UNKNOWN"
            raise BrainError(f"agy status {word}")

        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        tokens_in = _count(usage.get("input_tokens"))
        tokens_out = _count(usage.get("output_tokens")) + _count(usage.get("thinking_tokens"))

        response = payload.get("response")
        text = strip_think(response).strip() if isinstance(response, str) else ""
        data: Optional[dict] = None
        if req.output_schema is not None:
            structured = payload.get("structured_output")
            data = structured if isinstance(structured, dict) else extract_json(text)
            if data is None:
                if not text:
                    raise BrainError("empty completion")
                raise BrainSchemaError("model output was not a JSON object")
        elif not text:
            raise BrainError("empty completion")
        return BrainResult(
            text=text,
            data=data,
            backend=Backend.AGY,
            model=target.model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=Decimal("0"),  # subscription: no per-call price
            latency_ms=latency_ms,
        )


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0
