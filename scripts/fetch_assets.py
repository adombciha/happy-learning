"""Download and SHA-256 verify external fonts, dictionaries, and optional vision models.

All asset filenames, URLs, and checksums are read dynamically from
``content_src/assets_manifest.json`` so zero model filenames are hardcoded in Python source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

DEFAULT_MANIFEST_PATH = Path("content_src/assets_manifest.json")


def compute_sha256(file_path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_file_sha256(file_path: Path, expected_sha256: str | None) -> bool:
    """Verify SHA-256 if expected_sha256 is provided; return True when valid or unpinned."""
    if not file_path.is_file():
        return False
    if expected_sha256 is None or not str(expected_sha256).strip():
        return True
    actual = compute_sha256(file_path)
    return actual.lower() == str(expected_sha256).strip().lower()


def _validate_zip_member(zip_member: str) -> str:
    """Validate that zip_member is a safe relative POSIX path with no traversal."""
    parsed = PurePosixPath(zip_member)
    if (
        not zip_member
        or parsed.is_absolute()
        or ".." in parsed.parts
        or "\\" in zip_member
    ):
        raise ValueError(f"Unsafe zip_member path: {zip_member!r}")
    return zip_member


def download_with_verify(
    url: str,
    dest_path: Path,
    expected_sha256: str | None = None,
    *,
    force: bool = False,
    zip_member: str | None = None,
) -> dict[str, Any]:
    """Download a remote asset (or extract one zip_member) atomically and verify SHA-256."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.is_file() and not force:
        if verify_file_sha256(dest_path, expected_sha256):
            return {
                "path": str(dest_path),
                "status": "cached",
                "sha256": compute_sha256(dest_path),
            }
        raise ValueError(f"Existing file failed SHA-256 verification: {dest_path}")

    tmp_path = dest_path.with_name(f".{dest_path.name}.tmp")
    zip_tmp_path: Path | None = None
    if zip_member is not None:
        zip_member = _validate_zip_member(zip_member)
        zip_tmp_path = dest_path.with_name(f".{dest_path.name}.zip.tmp")

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MeowQuest-AssetFetcher/1.0"},
    )
    try:
        download_target = zip_tmp_path if zip_tmp_path is not None else tmp_path
        with (
            urllib.request.urlopen(request, timeout=120) as resp,
            download_target.open("wb") as out,
        ):
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)

        if zip_member is not None and zip_tmp_path is not None:
            with zipfile.ZipFile(zip_tmp_path, "r") as zf:
                if zip_member not in zf.namelist():
                    raise ValueError(
                        f"Member {zip_member!r} not found in archive downloaded from {url}"
                    )
                with zf.open(zip_member, "r") as src, tmp_path.open("wb") as out:
                    shutil.copyfileobj(src, out, length=65536)

        actual_sha = compute_sha256(tmp_path)
        if expected_sha256 and actual_sha.lower() != str(expected_sha256).strip().lower():
            raise ValueError(
                f"SHA-256 mismatch for {dest_path}: expected {expected_sha256}, got {actual_sha}"
            )
        os.replace(tmp_path, dest_path)
        return {
            "path": str(dest_path),
            "status": "downloaded",
            "sha256": actual_sha,
        }
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    finally:
        if zip_tmp_path is not None and zip_tmp_path.exists():
            zip_tmp_path.unlink(missing_ok=True)


def fetch_from_manifest(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    *,
    root_dir: Path | None = None,
    with_vision: bool = False,
    force: bool = False,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Fetch core assets (and optionally vision models) declared in assets_manifest.json."""
    base_dir = root_dir if root_dir is not None else Path.cwd()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []

    core_assets = manifest.get("core_assets", {})
    if isinstance(core_assets, dict):
        for key, entry in core_assets.items():
            if not isinstance(entry, dict):
                continue
            target_rel = entry.get("target_path")
            url = entry.get("url")
            expected_sha = entry.get("sha256")
            zip_member = entry.get("zip_member")
            if not target_rel:
                continue
            dest = base_dir / str(target_rel)
            if not url:
                results.append(
                    {
                        "asset": key,
                        "path": str(dest),
                        "status": "local_present" if dest.is_file() else "skipped_no_url",
                        "sha256": compute_sha256(dest) if dest.is_file() else None,
                    }
                )
                continue
            if dry_run:
                dry_entry: dict[str, Any] = {
                    "asset": key,
                    "path": str(dest),
                    "status": "dry_run",
                    "url": url,
                }
                if zip_member:
                    dry_entry["zip_member"] = str(zip_member)
                results.append(dry_entry)
                continue
            res = download_with_verify(
                str(url),
                dest,
                expected_sha,
                force=force,
                zip_member=str(zip_member) if zip_member else None,
            )
            res["asset"] = key
            results.append(res)

    if with_vision:
        vision_models = manifest.get("vision_models", {})
        if isinstance(vision_models, dict):
            for role, entry in vision_models.items():
                if not isinstance(entry, dict):
                    continue
                filename = str(entry.get("filename", "")).strip()
                target_dir = str(entry.get("target_dir", "models")).strip()
                url = entry.get("url")
                expected_sha = entry.get("sha256")
                zip_member = entry.get("zip_member")
                if not filename or not url:
                    continue
                dest = base_dir / target_dir / filename
                if dry_run:
                    dry_vision: dict[str, Any] = {
                        "asset": f"vision:{role}",
                        "path": str(dest),
                        "status": "dry_run",
                        "url": url,
                    }
                    if zip_member:
                        dry_vision["zip_member"] = str(zip_member)
                    results.append(dry_vision)
                    continue
                res = download_with_verify(
                    str(url),
                    dest,
                    expected_sha,
                    force=force,
                    zip_member=str(zip_member) if zip_member else None,
                )
                res["asset"] = f"vision:{role}"
                results.append(res)

    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.fetch_assets",
        description="Fetch external fonts, dictionaries, and optional vision models.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
        help="Path to assets_manifest.json",
    )
    parser.add_argument(
        "--with-vision",
        action="store_true",
        help="Also download M2 vision models declared in assets_manifest.json",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download files even if already present locally",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned downloads without performing network requests",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        results = fetch_from_manifest(
            manifest_path=args.manifest,
            with_vision=args.with_vision,
            force=args.force,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(
            json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr
        )
        return 1
    print(json.dumps({"status": "ok", "assets": results}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
