#!/usr/bin/env bash
# Generate a 365-day local LAN SAN leaf certificate signed by mkcert's Root CA.
# HSTS is intentionally NOT configured / disabled for safe local LAN operation.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

# Load .env if present (without overriding already-exported env vars)
if [[ -f ".env" ]]; then
    while IFS= read -r line || [[ -n "${line}" ]]; do
        [[ -z "${line}" || "${line}" =~ ^[[:space:]]*# ]] && continue
        if [[ "${line}" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
            key="${BASH_REMATCH[1]}"
            val="${BASH_REMATCH[2]}"
            val="${val%\"}"
            val="${val#\"}"
            val="${val%\'}"
            val="${val#\'}"
            if [[ -z "${!key+x}" ]]; then
                export "${key}=${val}"
            fi
        fi
    done < ".env"
fi

if ! command -v mkcert >/dev/null 2>&1; then
    echo "Error: 'mkcert' is not installed. Install mkcert and run 'mkcert -install' first." >&2
    exit 1
fi

if ! command -v openssl >/dev/null 2>&1; then
    echo "Error: 'openssl' is not installed." >&2
    exit 1
fi

CAROOT="$(mkcert -CAROOT)"
CA_CERT="${CAROOT}/rootCA.pem"
CA_KEY="${CAROOT}/rootCA-key.pem"

if [[ ! -f "${CA_CERT}" || ! -f "${CA_KEY}" ]]; then
    echo "Error: mkcert Root CA files not found in '${CAROOT}'." >&2
    echo "Run 'mkcert -install' (or restore rootCA.pem and rootCA-key.pem) before signing leaf certs." >&2
    exit 1
fi

CERTS_DIR="${REPO_ROOT}/certs"
mkdir -p "${CERTS_DIR}"
chmod 700 "${CERTS_DIR}"

LEAF_KEY="${TLS_KEY_FILE:-${CERTS_DIR}/server.key}"
LEAF_CERT="${TLS_CERT_FILE:-${CERTS_DIR}/server.crt}"
LEAF_CSR="${CERTS_DIR}/server.csr"
EXT_CFG="${CERTS_DIR}/san_ext.cnf"

mkdir -p "$(dirname "${LEAF_KEY}")" "$(dirname "${LEAF_CERT}")"

# Build Subject Alternative Name (SAN) list covering loopback, .local hostname, and TLS_SAN_IPS
HOST_SHORT="$(hostname -s 2>/dev/null || hostname 2>/dev/null || echo "meow-quest")"
LOCAL_HOSTNAME="${HOST_SHORT%.local}.local"

declare -a SAN_ENTRIES=(
    "DNS:localhost"
    "DNS:${LOCAL_HOSTNAME}"
    "IP:127.0.0.1"
    "IP:::1"
)

RAW_SAN_IPS="${TLS_SAN_IPS:-}"
if [[ -n "${RAW_SAN_IPS}" ]]; then
    IFS=', ' read -r -a EXTRA_IPS <<< "${RAW_SAN_IPS}"
    for entry in "${EXTRA_IPS[@]}"; do
        entry="$(echo "${entry}" | xargs)"
        [[ -z "${entry}" ]] && continue
        if [[ "${entry}" == *:* && "${entry}" != *.* ]]; then
            # IPv6 literal
            SAN_ENTRIES+=("IP:${entry}")
        elif [[ "${entry}" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
            SAN_ENTRIES+=("IP:${entry}")
        else
            SAN_ENTRIES+=("DNS:${entry}")
        fi
    done
fi

# Deduplicate SAN entries while preserving order
declare -A SEEN_SAN=()
DEDUPED_SANS=()
for item in "${SAN_ENTRIES[@]}"; do
    if [[ -z "${SEEN_SAN[${item}]+x}" ]]; then
        SEEN_SAN["${item}"]=1
        DEDUPED_SANS+=("${item}")
    fi
done

SAN_LINE="$(IFS=,; echo "${DEDUPED_SANS[*]}")"

cat > "${EXT_CFG}" <<EOF
[req]
default_bits = 2048
prompt = no
default_md = sha256
distinguished_name = dn
req_extensions = v3_req

[dn]
CN = ${LOCAL_HOSTNAME}

[v3_req]
subjectAltName = ${SAN_LINE}

[v3_leaf]
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = ${SAN_LINE}
EOF

# Generate 2048-bit RSA private key and CSR
openssl genrsa -out "${LEAF_KEY}" 2048 >/dev/null 2>&1
chmod 600 "${LEAF_KEY}"

openssl req -new -key "${LEAF_KEY}" -out "${LEAF_CSR}" -config "${EXT_CFG}"

# Sign 365-day leaf certificate with mkcert Root CA
openssl x509 -req \
    -in "${LEAF_CSR}" \
    -CA "${CA_CERT}" \
    -CAkey "${CA_KEY}" \
    -CAcreateserial \
    -out "${LEAF_CERT}" \
    -days 365 \
    -sha256 \
    -extfile "${EXT_CFG}" \
    -extensions v3_leaf

chmod 600 "${LEAF_KEY}" "${LEAF_CERT}"
rm -f "${LEAF_CSR}" "${EXT_CFG}"

echo ""
echo "=== Local HTTPS Leaf Certificate Created ==="
echo "Leaf cert : ${LEAF_CERT} (chmod 600)"
echo "Leaf key  : ${LEAF_KEY} (chmod 600)"
echo "Validity  : 365 days"
echo "SANs      : ${SAN_LINE}"
echo "HSTS      : DISABLED (required for safe local LAN operation)"
echo ""
echo "NEXT STEPS (SECURITY):"
echo "  1. Move '${CA_KEY}' (rootCA-key.pem) OFF this host to offline storage now!"
echo "     Only '${CA_CERT}' (rootCA.pem) needs to be imported on client tablets."
echo "  2. Set in .env:"
echo "       TLS_CERT_FILE=${LEAF_CERT}"
echo "       TLS_KEY_FILE=${LEAF_KEY}"
