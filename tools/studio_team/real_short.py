"""Submit ONE Short brief to a running engine through the manager API and follow its stage board until it stops.

    .venv\\Scripts\\python.exe tools/studio_team/real_short.py "Where do lost socks go?" --brief "funny and relatable" [--base http://127.0.0.1:8766]

It only talks HTTP to /api/team/* (the same door as the Team screen and the MCP manager profile) and never decides a card, never
uploads. Stops when the work order is done, failed or waiting for the manager, and prints the card ids the owner has to read.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def call(base: str, method: str, path: str, body: dict | None = None, token: str = "") -> dict | list:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["X-PanelFlow-Token"] = token
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"{method} {path} -> {exc.code}: {exc.read().decode()[:300]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("topic")
    ap.add_argument("--brief", default="")
    ap.add_argument("--base", default="http://127.0.0.1:8766")
    ap.add_argument("--channel", default="")
    ap.add_argument("--token", default="")
    ap.add_argument("--poll", type=float, default=20.0)
    ap.add_argument("--resume", default="", help="follow an existing brief id instead of submitting")
    a = ap.parse_args()
    brief_id = a.resume
    if not brief_id:
        channel = a.channel or call(a.base, "GET", "/api/team/channels", token=a.token)[0]["id"]
        out = call(a.base, "POST", "/api/team/briefs", {"channel_id": channel, "topic": a.topic, "brief": a.brief, "budget_usd": 0}, a.token)
        brief_id = out["id"]
        print(f"submitted brief {brief_id} (spec {out['spec_slug']}, job {out['job_id']})", flush=True)
    seen: dict = {}
    started = time.time()
    while True:
        b = call(a.base, "GET", f"/api/team/briefs/{brief_id}", token=a.token)
        for s in b["stages"]:
            state = (s["status"], s["attempts"], s["error"])
            if seen.get(s["key"]) != state:
                seen[s["key"]] = state
                print(f"[{time.time() - started:6.0f}s] {s['key']:10s} {s['status']:8s} tries={s['attempts']} {s['error'] or ''}", flush=True)
        if b["status"] in ("done", "failed", "waiting_manager"):
            print(f"status: {b['status']} {b['progress']} {b['error'] or ''}")
            print("cards:", ", ".join(f"#{c['id']} {c['kind']} {c['state']}" for c in b["cards"]) or "none")
            return 0 if b["status"] == "done" else 1
        time.sleep(a.poll)


if __name__ == "__main__":
    sys.exit(main())
