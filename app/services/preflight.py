"""Runtime preflight checks for core readiness, TLS cert days/SAN, and optional vision deps."""

from __future__ import annotations

import importlib.util
import ipaddress
import json
import sys
from datetime import UTC, datetime
from typing import Any

from cryptography import x509
from cryptography.x509.oid import ExtensionOID

from app.config import Settings, get_settings


def is_loopback_host(host: str) -> bool:
    """Return True if host refers to localhost or a loopback IP address."""
    normalized = host.strip().lower()
    if normalized in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def inspect_tls_certificate(settings: Settings) -> dict[str, Any]:
    """Inspect TLS leaf certificate expiry days and SAN entries using cryptography."""
    result: dict[str, Any] = {
        "tls_enabled": settings.is_tls_enabled(),
        "tls_cert_days_remaining": None,
        "san_ips": [],
        "san_dns": [],
        "warnings": [],
        "errors": [],
    }
    if not settings.is_tls_enabled():
        return result

    cert_path = settings.tls_cert_file
    key_path = settings.tls_key_file
    if cert_path is None or key_path is None or not cert_path.is_file() or not key_path.is_file():
        result["errors"].append("Configured TLS_CERT_FILE or TLS_KEY_FILE does not exist.")
        return result

    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        now_utc = datetime.now(UTC)
        not_after = cert.not_valid_after_utc
        days_remaining = int((not_after - now_utc).total_seconds() // 86400)
        result["tls_cert_days_remaining"] = days_remaining
        if days_remaining < 0:
            result["errors"].append("TLS leaf certificate has expired.")
        elif days_remaining < 30:
            result["warnings"].append(
                f"TLS leaf certificate expires in {days_remaining} days (< 30 days)."
            )

        try:
            san_ext = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME)
            san = san_ext.value
            if isinstance(san, x509.SubjectAlternativeName):
                result["san_ips"] = [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
                result["san_dns"] = list(san.get_values_for_type(x509.DNSName))
        except x509.ExtensionNotFound:
            result["warnings"].append(
                "TLS leaf certificate has no SubjectAlternativeName extension."
            )

        # Verify requested TLS_SAN_IPS are covered if configured
        requested_ips = [ip.strip() for ip in settings.tls_san_ips.split(",") if ip.strip()]
        if requested_ips:
            missing_san = [ip for ip in requested_ips if ip not in result["san_ips"]]
            if missing_san:
                result["warnings"].append(
                    f"TLS cert SAN missing configured TLS_SAN_IPS: {', '.join(missing_san)}"
                )
    except Exception as exc:
        result["errors"].append(f"Failed to parse TLS certificate: {exc}")

    return result


def check_vision_availability(settings: Settings) -> dict[str, Any]:
    """Check [vision] packages and model files without importing cv2/mediapipe/numpy."""
    missing_packages = [
        pkg for pkg in ("cv2", "mediapipe", "numpy") if importlib.util.find_spec(pkg) is None
    ]
    missing_models: list[str] = []
    resolved_models: dict[str, str] = {}
    for role in ("yunet", "sface", "landmarker"):
        model_path = settings.resolve_vision_model_path(role)
        if model_path is None or not model_path.is_file():
            missing_models.append(role)
        else:
            resolved_models[role] = str(model_path)

    vision_ready = len(missing_packages) == 0 and len(missing_models) == 0
    return {
        "vision_ready": vision_ready,
        "missing_packages": missing_packages,
        "missing_models": missing_models,
        "resolved_models": resolved_models,
    }


def evaluate_preflight(settings: Settings) -> dict[str, Any]:
    """Compute core_ready, vision_ready, TLS diagnostics, and warnings/errors."""
    core_ready = True
    warnings: list[str] = []
    errors: list[str] = []

    loopback = is_loopback_host(settings.app_host)
    tls_info = inspect_tls_certificate(settings)
    warnings.extend(tls_info["warnings"])
    errors.extend(tls_info["errors"])

    if not loopback and not settings.is_tls_enabled():
        core_ready = False
        errors.append(
            f"Non-loopback APP_HOST={settings.app_host} requires TLS_CERT_FILE and TLS_KEY_FILE."
        )
    if tls_info["errors"]:
        core_ready = False

    if not settings.active_pack_path.is_file():
        warnings.append(f"Active content pack pointer missing at {settings.active_pack_path}.")

    vision_info = check_vision_availability(settings)
    vision_ready = bool(vision_info["vision_ready"]) if settings.vision_enabled else False
    if settings.vision_enabled and not vision_info["vision_ready"]:
        if vision_info["missing_packages"]:
            errors.append(
                f"Missing [vision] packages: {', '.join(vision_info['missing_packages'])}"
            )
        if vision_info["missing_models"]:
            errors.append(f"Missing vision model files: {', '.join(vision_info['missing_models'])}")

    tls_days: int | None = (
        tls_info["tls_cert_days_remaining"] if settings.is_tls_enabled() else None
    )

    return {
        "core_ready": core_ready,
        "vision_ready": vision_ready,
        "vision_enabled": settings.vision_enabled,
        "loopback": loopback,
        "tls_cert_days_remaining": tls_days,
        "san_ips": tls_info["san_ips"],
        "san_dns": tls_info["san_dns"],
        "vision_details": vision_info,
        "warnings": warnings,
        "errors": errors,
    }


def main() -> int:
    settings = get_settings()
    report = evaluate_preflight(settings)
    print(json.dumps(report, indent=2))
    if not report["core_ready"]:
        return 1
    if settings.vision_enabled and not report["vision_ready"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
