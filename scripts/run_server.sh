#!/usr/bin/env bash
# Launch the Meow Quest FastAPI server with preflight checks, optional systemd-inhibit,
# and conditional TLS arguments (HSTS remains disabled).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

if [[ -f ".env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source ".env"
    set +a
fi

# Prefer project .venv Python if present
if [[ -x "${REPO_ROOT}/.venv/bin/python" ]]; then
    PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
else
    PYTHON_BIN="$(command -v python3 || command -v python)"
fi

if [[ -z "${PYTHON_BIN}" ]]; then
    echo "Error: Python interpreter not found." >&2
    exit 1
fi

APP_HOST="${APP_HOST:-127.0.0.1}"
APP_PORT="${APP_PORT:-8000}"
TLS_CERT_FILE="${TLS_CERT_FILE:-}"
TLS_KEY_FILE="${TLS_KEY_FILE:-}"

echo "[run_server] Running preflight checks..."
"${PYTHON_BIN}" -m app.cli preflight

declare -a UVICORN_ARGS=(
    "-m" "uvicorn" "app.main:app"
    "--host" "${APP_HOST}"
    "--port" "${APP_PORT}"
)

if [[ -n "${TLS_CERT_FILE}" && -n "${TLS_KEY_FILE}" ]]; then
    echo "[run_server] TLS enabled (cert=${TLS_CERT_FILE}, HSTS disabled)"
    UVICORN_ARGS+=("--ssl-certfile" "${TLS_CERT_FILE}" "--ssl-keyfile" "${TLS_KEY_FILE}")
else
    echo "[run_server] TLS disabled; serving plain HTTP on ${APP_HOST}:${APP_PORT}"
fi

if command -v systemd-inhibit >/dev/null 2>&1; then
    if systemd-inhibit --what=idle:sleep --who="Meow Quest" --why="Active local learning session" true >/dev/null 2>&1; then
        exec systemd-inhibit \
            --what=idle:sleep \
            --who="Meow Quest" \
            --why="Active local learning session" \
            "${PYTHON_BIN}" "${UVICORN_ARGS[@]}"
    else
        echo "[run_server] WARNING: systemd-inhibit detected but could not acquire inhibit lock; continuing without sleep inhibition." >&2
    fi
else
    echo "[run_server] WARNING: systemd-inhibit is not available; continuing without sleep inhibition." >&2
fi

exec "${PYTHON_BIN}" "${UVICORN_ARGS[@]}"
