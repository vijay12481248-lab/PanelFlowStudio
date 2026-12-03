#!/usr/bin/env bash
# PanelFlow Studio Launcher (macOS / Linux)
# Starts the backend engine and launches the desktop app.

set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

# Ensure ~/.local/bin is in PATH for node, npm, uv
export PATH="$HOME/.local/bin:$PATH"

ENGINE_ONLY=false
DEV_MODE=false

for arg in "$@"; do
  case $arg in
    --engine-only)
      ENGINE_ONLY=true
      shift
      ;;
    --dev)
      DEV_MODE=true
      shift
      ;;
  esac
done

# Resolve Python environment
PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
if [ ! -f "$PYTHON_BIN" ]; then
  if command -v python3 &>/dev/null; then
    PYTHON_BIN="python3"
  else
    echo "Error: Python 3 not found. Please run 'uv sync' or set up .venv first."
    exit 1
  fi
fi

# Set up authentication token
TOKEN_FILE="$HOME/.panelflow/engine.token"
ROOT_TOKEN_FILE="$ROOT_DIR/.engine_token"

mkdir -p "$HOME/.panelflow"

if [ -z "$PANELFLOW_ENGINE_TOKEN" ]; then
  if [ -f "$TOKEN_FILE" ]; then
    PANELFLOW_ENGINE_TOKEN="$(cat "$TOKEN_FILE" | tr -d '[:space:]')"
  fi
  if [ -z "$PANELFLOW_ENGINE_TOKEN" ] && [ -f "$ROOT_TOKEN_FILE" ]; then
    PANELFLOW_ENGINE_TOKEN="$(cat "$ROOT_TOKEN_FILE" | tr -d '[:space:]')"
  fi
  if [ -z "$PANELFLOW_ENGINE_TOKEN" ]; then
    PANELFLOW_ENGINE_TOKEN="$($PYTHON_BIN -c 'import secrets; print(secrets.token_hex(32))')"
  fi
fi

echo "$PANELFLOW_ENGINE_TOKEN" > "$TOKEN_FILE"
echo "$PANELFLOW_ENGINE_TOKEN" > "$ROOT_TOKEN_FILE"
export PANELFLOW_ENGINE_TOKEN

ENGINE_PID=""
VITE_PID=""

cleanup() {
  echo ""
  echo "Shutting down PanelFlow Studio..."
  if [ -n "$VITE_PID" ] && kill -0 "$VITE_PID" 2>/dev/null; then
    kill "$VITE_PID" 2>/dev/null || true
  fi
  if [ -n "$ENGINE_PID" ] && kill -0 "$ENGINE_PID" 2>/dev/null; then
    kill "$ENGINE_PID" 2>/dev/null || true
  fi
  exit 0
}

trap cleanup SIGINT SIGTERM EXIT

# 1. Check or start Engine
echo "[1/2] Checking backend engine on port 8765..."
ENGINE_HEALTHY=false
if curl -s -m 1 "http://127.0.0.1:8765/api/system/health" | grep -q "PanelFlow Studio"; then
  ENGINE_HEALTHY=true
  echo "  -> Backend engine is already running."
else
  echo "  -> Starting backend engine via $PYTHON_BIN run_engine.py..."
  "$PYTHON_BIN" run_engine.py &
  ENGINE_PID=$!

  # Poll health check
  for i in $(seq 1 30); do
    sleep 0.5
    if curl -s -m 1 "http://127.0.0.1:8765/api/system/health" | grep -q "PanelFlow Studio"; then
      ENGINE_HEALTHY=true
      break
    fi
    printf "."
  done
  echo ""
fi

if [ "$ENGINE_HEALTHY" != "true" ]; then
  echo "Error: Backend engine failed to start. Check ~/.panelflow/logs/engine.log for details."
  exit 1
fi

echo "  -> Backend engine is HEALTHY (http://127.0.0.1:8765)!"

if [ "$ENGINE_ONLY" = true ]; then
  echo "Engine started. Press Ctrl+C to stop."
  wait "$ENGINE_PID"
  exit 0
fi

# 2. Launch Desktop Web App
echo "[2/2] Launching PanelFlow Studio Desktop..."
npm --workspace=@panelflow/desktop run dev &
VITE_PID=$!

# Wait for Vite dev server on port 5173
VITE_READY=false
for i in $(seq 1 20); do
  sleep 0.5
  if curl -s -m 1 "http://localhost:5173" > /dev/null 2>&1; then
    VITE_READY=true
    break
  fi
done

APP_URL="http://localhost:5173?token=${PANELFLOW_ENGINE_TOKEN}"

# Open in Chrome app mode if Chrome exists, otherwise default browser
CHROME_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
if [ -f "$CHROME_PATH" ]; then
  echo "  -> Opening standalone window via Google Chrome..."
  PROFILE_DIR="$HOME/.panelflow/desktop_profile"
  mkdir -p "$PROFILE_DIR"
  "$CHROME_PATH" --app="$APP_URL" --user-data-dir="$PROFILE_DIR" --window-size=1360,900 &
else
  echo "  -> Opening PanelFlow Studio in default browser..."
  open "$APP_URL"
fi

echo ""
echo "PanelFlow Studio is running at $APP_URL"
echo "Keep this terminal open while using the application. Press Ctrl+C to quit."
echo ""

wait
