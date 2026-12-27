#!/usr/bin/env bash
# Launch an isolated fullscreen kiosk browser profile for shared laptop gameplay.
# Detects chromium / google-chrome / microsoft-edge and passes --user-data-dir + --app + --kiosk.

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

APP_HOST="${APP_HOST:-127.0.0.1}"
APP_PORT="${APP_PORT:-8000}"
TLS_CERT_FILE="${TLS_CERT_FILE:-}"
TLS_KEY_FILE="${TLS_KEY_FILE:-}"

if [[ $# -ge 1 && -n "${1}" ]]; then
    TARGET_URL="${1}"
else
    if [[ -n "${TLS_CERT_FILE}" && -n "${TLS_KEY_FILE}" ]]; then
        SCHEME="https"
    else
        SCHEME="http"
    fi
    if [[ "${APP_HOST}" == "0.0.0.0" ]]; then
        CONNECT_HOST="127.0.0.1"
    else
        CONNECT_HOST="${APP_HOST}"
    fi
    TARGET_URL="${SCHEME}://${CONNECT_HOST}:${APP_PORT}/"
fi

BROWSER_BIN=""
for candidate in chromium chromium-browser google-chrome microsoft-edge; do
    if command -v "${candidate}" >/dev/null 2>&1; then
        BROWSER_BIN="$(command -v "${candidate}")"
        break
    fi
done

if [[ -z "${BROWSER_BIN}" ]]; then
    echo "Error: No supported Chromium-based browser found (tried: chromium, chromium-browser, google-chrome, microsoft-edge)." >&2
    exit 1
fi

PROFILE_DIR="${KIOSK_PROFILE_DIR:-${HOME}/.local/share/meow-quest-kiosk-profile}"
mkdir -p "${PROFILE_DIR}"
chmod 700 "${PROFILE_DIR}"

echo "[launch_kiosk_client] Launching ${BROWSER_BIN}"
echo "[launch_kiosk_client] Profile : ${PROFILE_DIR}"
echo "[launch_kiosk_client] URL     : ${TARGET_URL}"

exec "${BROWSER_BIN}" \
    --user-data-dir="${PROFILE_DIR}" \
    --app="${TARGET_URL}" \
    --kiosk \
    --no-first-run \
    --no-default-browser-check \
    --disable-session-crashed-bubble \
    --overscroll-history-navigation=0
