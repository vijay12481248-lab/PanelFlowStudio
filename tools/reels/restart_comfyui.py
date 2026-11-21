"""Restart only the ComfyUI processes after a CUDA allocator fault, using PanelFlow's own manager.

Refuses to act if a ComfyUI job is queued or running. Never touches the engine, Ollama or other sessions.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def queue_state():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=5) as resp:
            q = json.load(resp)
        return len(q.get("queue_running", [])), len(q.get("queue_pending", []))
    except Exception:
        return 0, 0


def comfy_pids():
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
             "Where-Object { $_.CommandLine -match 'ComfyUI\\\\main.py' } | "
             "Select-Object -ExpandProperty ProcessId"],
            capture_output=True, text=True, timeout=20,
        ).stdout
        return [int(x) for x in out.split() if x.strip().isdigit()]
    except Exception as exc:
        print(f"Could not list ComfyUI processes: {exc}")
        return []


if __name__ == "__main__":
    running, pending = queue_state()
    if running or pending:
        sys.exit(f"Refusing restart: ComfyUI has {running} running / {pending} pending jobs")
    pids = comfy_pids()
    print(f"ComfyUI PIDs to restart: {pids}")
    for pid in pids:
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-Process -Id {pid} -Force"], check=False)
    time.sleep(3)

    from engine.system.setup import comfyui_manager
    res = comfyui_manager.ensure_running(timeout_s=90)
    print(json.dumps(res, indent=2))
    if not res.get("running"):
        sys.exit("ComfyUI did not come back up")
    running, pending = queue_state()
    print(f"Queue after restart: running={running} pending={pending}")
