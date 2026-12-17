#!/usr/bin/env python3
"""Generate one image through the PanelFlow Browser Bridge (web AI portal in Chrome).

For agents: this is the supported one-command path. It preflights the bridge,
opens the provider tab if needed, queues the generation, polls until the
extension reports completion, and prints the imported asset as JSON.

Examples:
  .venv/bin/python tools/bridge_generate_image.py "a red paper kite over a rainy coastal town at dusk"
  .venv/bin/python tools/bridge_generate_image.py --provider chatgpt --aspect 1:1 --out ~/Pictures/kite.png "a red paper kite ..."

Prerequisites: PanelFlow engine on :8765, browser-extension loaded in Chrome,
and a logged-in tab for the chosen provider (meta_ai / chatgpt / gemini).
Stdlib only. See docs/BRIDGE_AGENT_GUIDE.md for the raw REST API.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROVIDERS = ("meta_ai", "chatgpt", "gemini", "claude", "google_flow")


def call(engine: str, method: str, path: str, payload: dict | None = None, timeout: float = 15.0) -> dict:
    url = engine.rstrip("/") + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise SystemExit(f"Engine HTTP {exc.code} on {method} {path}: {body[:500]}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(
            f"Cannot reach PanelFlow engine at {engine} ({exc}). "
            "Start it first: .venv/bin/python run_engine.py (Windows: .venv\\Scripts\\python.exe run_engine.py)"
        ) from exc


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("prompt", nargs="?", help="Image prompt (or use --prompt)")
    p.add_argument("--prompt", dest="prompt_opt", default=None)
    p.add_argument("--provider", default="meta_ai", choices=list(PROVIDERS) + ["auto"],
                   help="Web AI portal (default meta_ai; 'auto' maps image->gemini in the engine)")
    p.add_argument("--aspect", default="16:9", choices=["16:9", "9:16", "1:1"])
    p.add_argument("--outputs", type=int, default=1, choices=[1, 2, 3, 4])
    p.add_argument("--style-preset", default="manga_cinematic")
    p.add_argument("--timeout", type=float, default=300.0, help="Seconds to wait for generation (engine marks commands stale at 300s)")
    p.add_argument("--engine", default="http://127.0.0.1:8765")
    p.add_argument("--out", default=None, help="Also download the first resulting image to this path")
    p.add_argument("--no-wait", action="store_true", help="Queue and exit immediately with the command_id")
    args = p.parse_args(argv)

    prompt = args.prompt_opt or args.prompt
    if not prompt or len(prompt.strip()) < 2:
        p.error("a prompt is required (positional or --prompt)")

    # 1) Preflight: extension must be polling the engine.
    status = call(args.engine, "GET", "/api/browser-bridge/status")
    if not status.get("extension_active"):
        print("ERROR: browser extension is not active. Load it in Chrome "
              "(chrome://extensions -> Load unpacked -> apps/browser-extension) and keep a portal tab open.", file=sys.stderr)
        return 3
    provider = args.provider
    if provider != "auto":
        info = (status.get("providers") or {}).get(provider) or {}
        if not info.get("isOpen"):
            print(f"Provider tab for '{provider}' is not open; asking the extension to open it...")
            call(args.engine, "POST", "/api/browser-bridge/open-tab", {"provider_id": provider})
            time.sleep(4)

    # 2) Queue generation.
    queued = call(args.engine, "POST", "/api/browser-bridge/execute-automated", {
        "provider_id": provider,
        "prompt": prompt,
        "modality": "image",
        "aspect_ratio": args.aspect,
        "style_preset": args.style_preset,
        "outputs_count": args.outputs,
    })
    command_id = queued.get("command_id")
    print(f"Queued command {command_id} for provider '{provider}' (status={queued.get('status')})")
    if args.no_wait or not command_id:
        print(json.dumps(queued, indent=2))
        return 0

    # 3) Poll command-status until terminal (COMPLETED / FAILED / engine stale-timeout).
    deadline = time.time() + args.timeout
    last_status = None
    while time.time() < deadline:
        data = call(args.engine, "GET", f"/api/browser-bridge/command-status/{command_id}")
        cmd = data.get("command") or {}
        last_status = cmd.get("status")
        if last_status in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(3)
    else:
        print(f"ERROR: timed out after {args.timeout}s (last status={last_status}). "
              f"Check progress: GET /api/browser-bridge/command-status/{command_id}", file=sys.stderr)
        return 4

    assets = cmd.get("imported_assets") or []
    result = {
        "command_id": command_id,
        "status": last_status,
        "provider": cmd.get("providerId") or provider,
        "raw_prompt": cmd.get("rawPrompt") or prompt,
        "engineered_prompt": cmd.get("engineeredPrompt"),
        "error": cmd.get("error"),
        "steps_tail": (cmd.get("steps") or [])[-3:],
        "assets": assets,
    }
    if last_status != "COMPLETED" or not assets:
        print(json.dumps(result, indent=2, default=str))
        print("ERROR: generation did not produce an imported asset. See docs/BRIDGE_AGENT_GUIDE.md troubleshooting.", file=sys.stderr)
        return 5

    # 4) Optional download of the first asset through the engine file endpoint.
    if args.out:
        asset_id = assets[0].get("id") or assets[0].get("asset_id")
        if asset_id:
            out_path = Path(args.out).expanduser()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            url = f"{args.engine.rstrip('/')}/api/browser-bridge/assets/{asset_id}/file"
            with urllib.request.urlopen(urllib.request.Request(url), timeout=60) as resp:
                out_path.write_bytes(resp.read())
            result["downloaded_to"] = str(out_path)
            print(f"Downloaded first asset to {out_path} ({out_path.stat().st_size} bytes)")
            asset_name = str(assets[0].get("filename") or "")
            if asset_name and out_path.suffix and Path(asset_name).suffix.lower() != out_path.suffix.lower():
                print(f"Note: asset bytes are '{asset_name}' - rename --out to {out_path.with_suffix(Path(asset_name).suffix)} if the extension matters.")

    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
