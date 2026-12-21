#!/usr/bin/env bash
set -euo pipefail
STUDIO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$STUDIO_DIR"
PORT="${ANOMALY_STUDIO_PORT:-8780}"
if ! command -v curl >/dev/null 2>&1; then
  echo "[Anomaly Studio] ERROR: curl not found in PATH (needed for the health check)." >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "[Anomaly Studio] ERROR: python3 not found in PATH." >&2
  exit 1
fi
if curl -fsS --max-time 1 "http://127.0.0.1:${PORT}/" >/dev/null 2>&1; then
  echo "[Anomaly Studio] ERROR: port ${PORT} is already in use; not killing the foreign process." >&2
  echo "Set ANOMALY_STUDIO_PORT to a free port and try again." >&2
  exit 1
fi
echo "[Anomaly Studio] Starting backend server on http://127.0.0.1:${PORT} ..."
mkdir -p "$STUDIO_DIR/.studio_cache"
setsid nohup python3 "$STUDIO_DIR/backend/server.py" --port "$PORT" > "$STUDIO_DIR/.studio_cache/server.log" 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" > "$STUDIO_DIR/.studio_cache/server.pid"
for i in $(seq 1 30); do
    if curl -fsS --max-time 1 "http://127.0.0.1:${PORT}/" >/dev/null 2>&1; then
        echo "[Anomaly Studio] Server ready (PID ${SERVER_PID})."
        if command -v xdg-open >/dev/null 2>&1 && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
            xdg-open "http://127.0.0.1:${PORT}" >/dev/null 2>&1 || true
        fi
        exit 0
    fi
    if ! kill -0 "$SERVER_PID" 2>/dev/null; then
        echo "[Anomaly Studio] ERROR: server exited during startup; see .studio_cache/server.log" >&2
        exit 1
    fi
    sleep 0.3
done
echo "[Anomaly Studio] ERROR: server did not become ready on port ${PORT}; see .studio_cache/server.log" >&2
kill "$SERVER_PID" 2>/dev/null || true
exit 1
