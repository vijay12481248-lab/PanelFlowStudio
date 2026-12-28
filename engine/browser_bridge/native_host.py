#!/usr/bin/env python3
"""Chrome Native Messaging Host for PanelFlow Studio Universal Browser Bridge.

Speaks Chrome Native Messaging protocol (32-bit framed JSON over stdin/stdout)
and proxies events and asset imports to the local PanelFlow Studio FastAPI engine (:8765).
"""

from __future__ import annotations

import json
import logging
import os
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# Configure stderr logging (stdout MUST remain framed binary JSON only)
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("panelflow.bridge.native_host")

DEFAULT_ENGINE_URL = os.environ.get("PANELFLOW_API_URL", "http://127.0.0.1:8765")


def get_engine_token() -> str:
    """Retrieve the PanelFlow engine authentication token from disk or env."""
    token = os.environ.get("PANELFLOW_ENGINE_TOKEN", "").strip()
    if token:
        return token

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        token_path = Path(local_app_data) / "PanelFlow Studio" / "engine.token"
        if token_path.exists():
            try:
                t = token_path.read_text(encoding="utf-8").strip()
                if t:
                    return t
            except Exception:
                pass

    root_token = Path(__file__).resolve().parents[2] / ".engine_token"
    if root_token.exists():
        try:
            t = root_token.read_text(encoding="utf-8").strip()
            if t:
                return t
        except Exception:
            pass

    return ""


def forward_to_engine(endpoint: str, data: dict[str, Any] | None = None, method: str = "POST") -> dict[str, Any]:
    """Forward a JSON payload to the local PanelFlow FastAPI engine."""
    url = f"{DEFAULT_ENGINE_URL.rstrip('/')}/{endpoint.lstrip('/')}"
    token = get_engine_token()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-PanelFlow-Control": "1",
    }
    if token:
        headers["X-PanelFlow-Token"] = token

    payload_bytes = json.dumps(data).encode("utf-8") if data is not None and method == "POST" else None
    req = urllib.request.Request(url, data=payload_bytes, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            resp_bytes = resp.read()
            return json.loads(resp_bytes.decode("utf-8")) if resp_bytes else {"success": True}
    except urllib.error.HTTPError as err:
        logger.warning("Engine returned HTTP error %s for %s: %s", err.code, endpoint, err.read().decode("utf-8", "ignore"))
        return {"success": False, "error": f"HTTP {err.code}: {err.reason}"}
    except Exception as exc:
        logger.warning("Failed to contact PanelFlow engine at %s: %s", url, exc)
        return {"success": False, "error": str(exc)}


class NativeMessagingHost:
    """Host process communicating with Chrome Manifest V3 extension."""

    def __init__(self) -> None:
        self.stdin = sys.stdin.buffer
        self.stdout = sys.stdout.buffer
        self._write_lock = threading.Lock()
        self._running = False
        self.profile_id: str | None = None

    def read_message(self) -> dict[str, Any] | None:
        """Read a 32-bit little-endian length prefixed JSON message."""
        raw_length = self.stdin.read(4)
        if len(raw_length) < 4:
            return None

        message_length = struct.unpack("@I", raw_length)[0]
        if message_length == 0 or message_length > 10 * 1024 * 1024:  # 10 MB sanity limit
            logger.warning("Invalid message length received: %d", message_length)
            return None

        message_bytes = self.stdin.read(message_length)
        if len(message_bytes) < message_length:
            return None

        return json.loads(message_bytes.decode("utf-8"))

    def send_message(self, message: dict[str, Any]) -> None:
        """Write a 32-bit framed JSON message to stdout under lock."""
        content = json.dumps(message).encode("utf-8")
        with self._write_lock:
            self.stdout.write(struct.pack("@I", len(content)))
            self.stdout.write(content)
            self.stdout.flush()

    def handle_message(self, msg: dict[str, Any]) -> None:
        """Process an incoming message from the extension."""
        msg_type = msg.get("type")
        request_id = msg.get("requestId")
        payload = msg.get("payload") or {}

        logger.info("Received message from Chrome extension: %s", msg_type)

        if msg_type == "PING":
            self.send_message({"type": "PONG", "requestId": request_id, "payload": {"status": "ok"}})

        elif msg_type == "STATUS_UPDATE":
            forward_to_engine("/api/browser-bridge/tab-status", payload)
            self.send_message({"type": "STATUS_ACK", "requestId": request_id, "payload": {"status": "received"}})

        elif msg_type == "IMPORT_IMAGE":
            res = forward_to_engine("/api/browser-bridge/import-asset", payload)
            self.send_message({
                "type": "IMAGE_IMPORTED",
                "requestId": request_id,
                "payload": res,
            })

        elif msg_type == "EXECUTION_STEP":
            forward_to_engine("/api/browser-bridge/command-step", payload)

        elif msg_type == "EXECUTION_RESULT":
            if request_id and not payload.get("command_id"):
                payload["command_id"] = request_id
            forward_to_engine("/api/browser-bridge/command-result", payload)
            self.send_message({
                "type": "EXECUTION_ACK",
                "requestId": request_id,
                "payload": {"status": "received"},
            })

        elif msg_type == "PROMPT_STAGED":
            forward_to_engine("/api/browser-bridge/prompt-staged-ack", payload)
            self.send_message({"type": "STAGE_ACK", "requestId": request_id, "payload": {"status": "ok"}})

        elif msg_type == "SET_PROFILE_ID":
            raw = str(payload.get("profileId") or payload.get("profile_id") or "").strip().lower()
            self.profile_id = raw or None
            logger.info("Native host bound to browser profile_id=%s", self.profile_id or "any")
            self.send_message({
                "type": "PROFILE_ID_ACK",
                "requestId": request_id,
                "payload": {"profileId": self.profile_id},
            })

        else:
            logger.debug("Unhandled extension message type: %s", msg_type)
            self.send_message({
                "type": "ERROR",
                "requestId": request_id,
                "error": f"Unknown message type: {msg_type}",
            })

    def _poll_engine_loop(self) -> None:
        """Background thread polling the local engine for queued commands to push to Chrome."""
        logger.info("Started background command polling thread")
        while self._running:
            try:
                endpoint = "/api/browser-bridge/poll-commands?wait_s=4.0"
                if self.profile_id:
                    from urllib.parse import quote
                    endpoint += f"&profile_id={quote(self.profile_id)}"
                res = forward_to_engine(endpoint, method="GET")
                cancel_cmds = res.get("cancel_commands") or []
                for c in cancel_cmds:
                    logger.info("Forwarding cancel command %s to Chrome extension", c.get("command_id"))
                    self.send_message({
                        "type": "CANCEL_EXECUTION",
                        "requestId": c.get("command_id"),
                        "payload": c,
                    })
                commands = res.get("commands") or []
                for cmd in commands:
                    logger.info("Forwarding queued command %s to Chrome extension: %s", cmd.get("id"), cmd.get("type"))
                    self.send_message({
                        "type": cmd.get("type", "EXECUTE_AUTOMATED"),
                        "requestId": cmd.get("id"),
                        "payload": cmd,
                    })
            except Exception as exc:
                logger.debug("Command poll error: %s", exc)
            time.sleep(0.05)

    def run(self) -> None:
        """Main event loop."""
        logger.info("PanelFlow Universal Browser Bridge Native Host started (PID: %d)", os.getpid())
        self._running = True
        poll_thread = threading.Thread(target=self._poll_engine_loop, daemon=True)
        poll_thread.start()

        try:
            while True:
                msg = self.read_message()
                if msg is None:
                    logger.info("Native Host stdin closed; terminating.")
                    break
                self.handle_message(msg)
        except KeyboardInterrupt:
            pass
        except Exception as exc:
            logger.exception("Fatal error in Native Host loop: %s", exc)
        finally:
            self._running = False


def main() -> None:
    host = NativeMessagingHost()
    host.run()


if __name__ == "__main__":
    main()
