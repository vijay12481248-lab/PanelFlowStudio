"""Cancellable subprocess tracking keyed by chat thread / work-order scope."""
from __future__ import annotations

import contextvars
import os
import subprocess
import threading
import time
from typing import Dict, List, Optional, Set, Tuple

_ACTIVE_SCOPE: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("pf_cancel_scope", default=None)
_LOCK = threading.Lock()
_PROCS: Dict[str, Set[subprocess.Popen]] = {}
_CANCEL_EVENTS: Dict[str, threading.Event] = {}


class ProcessCancelledError(RuntimeError):
    """Raised when a tracked child subprocess was terminated because the user clicked Stop."""


def enter_cancel_scope(scope_id: str) -> contextvars.Token:
    with _LOCK:
        ev = _CANCEL_EVENTS.get(scope_id)
        if ev is not None:
            ev.clear()
        else:
            _CANCEL_EVENTS[scope_id] = threading.Event()
    return _ACTIVE_SCOPE.set(scope_id)


def exit_cancel_scope(token: contextvars.Token, scope_id: Optional[str] = None) -> None:
    _ACTIVE_SCOPE.reset(token)
    if scope_id:
        with _LOCK:
            _PROCS.pop(scope_id, None)
            _CANCEL_EVENTS.pop(scope_id, None)


def get_active_cancel_scope() -> Optional[str]:
    return _ACTIVE_SCOPE.get()


def is_scope_cancelled(scope_id: Optional[str] = None) -> bool:
    sid = scope_id or _ACTIVE_SCOPE.get()
    if not sid:
        return False
    with _LOCK:
        ev = _CANCEL_EVENTS.get(sid)
        return bool(ev and ev.is_set())


def _kill_proc_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                shell=False,
                timeout=3,
            )
        except Exception:
            pass
    try:
        proc.kill()
    except Exception:
        pass


def cancel_scope_processes(scope_id: str) -> int:
    """Signal cancellation and forcibly terminate any active subprocesses bound to ``scope_id``."""
    with _LOCK:
        ev = _CANCEL_EVENTS.setdefault(scope_id, threading.Event())
        ev.set()
        procs = list(_PROCS.get(scope_id, set()))
    killed = 0
    for proc in procs:
        if proc.poll() is None:
            _kill_proc_tree(proc)
            killed += 1
    return killed


def run_cancellable_subprocess(
    cmd: List[str],
    *,
    timeout: int,
    cwd: str,
    scope_id: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> Tuple[int, str, str]:
    """Execute ``cmd`` via Popen and kill immediately if ``scope_id`` is cancelled."""
    sid = scope_id or _ACTIVE_SCOPE.get()
    if sid and is_scope_cancelled(sid):
        raise ProcessCancelledError("Stopped by user")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        cwd=cwd,
        env=env,
    )
    if sid:
        with _LOCK:
            _PROCS.setdefault(sid, set()).add(proc)

    deadline = time.monotonic() + float(max(1, timeout))
    try:
        while True:
            if sid and is_scope_cancelled(sid):
                _kill_proc_tree(proc)
                try:
                    proc.communicate(timeout=1.0)
                except Exception:
                    pass
                raise ProcessCancelledError("Stopped by user")

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill_proc_tree(proc)
                try:
                    out, err = proc.communicate(timeout=1.0)
                except Exception:
                    out, err = "", ""
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=timeout, output=out, stderr=err)

            slice_wait = min(0.2, remaining)
            try:
                stdout, stderr = proc.communicate(timeout=slice_wait)
                if sid and is_scope_cancelled(sid):
                    raise ProcessCancelledError("Stopped by user")
                return proc.returncode, stdout or "", stderr or ""
            except subprocess.TimeoutExpired:
                continue
    finally:
        if sid:
            with _LOCK:
                if sid in _PROCS:
                    _PROCS[sid].discard(proc)
