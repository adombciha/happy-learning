"""Build immutable versioned content packs and atomically switch active_pack.json."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tools.build_audio_gemini import DEFAULT_CACHE_DIR, build_audio_assets
from tools.compile_bpmf_font import DEFAULT_FONT_TTF, compile_bpmf_font
from tools.expand_and_validate import expand_and_validate_all

DEFAULT_CONTENT_SRC = Path("content_src")
DEFAULT_WORLD_DIR = Path("world_registry")
DEFAULT_PACKS_DIR = Path("content_packs")
VERSION_RE = re.compile(r"^v\d+\.\d+\.\d+(?:[-+][A-Za-z0-9._-]+)?$")


class PackBuildError(RuntimeError):
    """Raised when content pack building or rollback verification fails."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _validate_version_tag(version: str) -> str:
    if not VERSION_RE.match(version):
        raise PackBuildError(
            f"Invalid pack version {version!r}; expected semantic tag like 'v1.0.0'"
        )
    return version


def _atomic_write_json(dest_path: Path, payload: dict[str, Any]) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_name(f".{dest_path.name}.tmp.{os.getpid()}")
    tmp_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_path, dest_path)


def verify_pack_integrity(pack_dir: Path) -> dict[str, Any]:
    """Verify manifest.json and SHA-256 digests of every referenced file in pack_dir."""
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise PackBuildError(f"Missing manifest.json in {pack_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise PackBuildError(f"Invalid manifest.json object in {pack_dir}")

    font_file = str(manifest["font_file"])
    font_path = pack_dir / font_file
    if not font_path.is_file():
        raise PackBuildError(f"Missing font file {font_file} in {pack_dir}")
    if _sha256_file(font_path) != manifest["font_sha256"]:
        raise PackBuildError(f"Font SHA-256 mismatch for {font_file}")

    files_sha = manifest.get("files_sha256", {})
    if not isinstance(files_sha, dict) or not files_sha:
        raise PackBuildError("manifest.json missing files_sha256 map")

    for rel_path, expected_sha in files_sha.items():
        target = pack_dir / str(rel_path)
        if not target.is_file():
            raise PackBuildError(f"Missing pack file {rel_path} in {pack_dir}")
        actual_sha = _sha256_file(target)
        if actual_sha != expected_sha:
            raise PackBuildError(
                f"SHA-256 mismatch for {rel_path}: expected {expected_sha}, got {actual_sha}"
            )
    return manifest


def rollback_active_pack(version: str, *, packs_dir: Path = DEFAULT_PACKS_DIR) -> dict[str, Any]:
    """Verify an existing versioned pack and atomically switch active_pack.json to it."""
    _validate_version_tag(version)
    pack_dir = packs_dir / version
    if not pack_dir.is_dir():
        raise PackBuildError(f"Cannot rollback: pack directory does not exist: {pack_dir}")

    verify_pack_integrity(pack_dir)
    manifest_sha = _sha256_file(pack_dir / "manifest.json")
    active_pointer = {
        "active_version": version,
        "manifest_sha256": manifest_sha,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    _atomic_write_json(packs_dir / "active_pack.json", active_pointer)
    return active_pointer


def build_content_pack(
    version: str,
    *,
    content_src_dir: Path = DEFAULT_CONTENT_SRC,
    world_dir: Path = DEFAULT_WORLD_DIR,
    packs_dir: Path = DEFAULT_PACKS_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    font_ttf_path: Path = DEFAULT_FONT_TTF,
    mock_silence: bool = False,
    strict: bool = False,
    tts_engine: str | None = None,
    tts_credentials_file: Path | None = None,
    tts_voice_map_file: Path | None = None,
    api_key_file: Path | None = None,
    tts_model: str | None = None,
    tts_voice: str | None = None,
    tts_zh_voice: str | None = None,
    include_zh_audio: bool = False,
    prompt_version: str | None = None,
    tts_api_version: str | None = None,
    tts_delay_sec: float | None = None,
) -> dict[str, Any]:
    """Build an immutable content pack and atomically update active_pack.json."""
    _validate_version_tag(version)
    packs_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = packs_dir / f".staging_{version}_{os.getpid()}_{int(time.time() * 1000)}"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Expand templates and run 4-way consistency + Role-Callsign + Boss convergence checks
        expanded = expand_and_validate_all(content_src_dir, world_dir)

        # 2. Validate BpmfIVS texts and compile/verify WOFF2 font subset or stub
        font_meta = compile_bpmf_font(
            output_dir=staging_dir,
            content_src_dir=content_src_dir,
            world_dir=world_dir,
            font_ttf_path=font_ttf_path,
            strict=strict,
            expanded=expanded,
        )

        # 3. Build/cache AOT English .m4a audio assets and update cue duration_ms
        audio_manifest = build_audio_assets(
            expanded,
            output_dir=staging_dir,
            cache_dir=cache_dir,
            mock_silence=mock_silence,
            strict=strict,
            tts_engine=tts_engine,
            credentials_file=tts_credentials_file,
            voice_map_file=tts_voice_map_file,
            api_key_file=api_key_file,
            model=tts_model,
            voice=tts_voice,
            zh_voice=tts_zh_voice,
            include_zh_audio=include_zh_audio,
            prompt_version=prompt_version,
            api_version=tts_api_version,
            delay_sec=tts_delay_sec,
        )
        _atomic_write_json(staging_dir / "audio_manifest.json", audio_manifest)

        # 4. Write curriculum_graph.json, rule_feedback_catalog.json, slots/, and pools/
        _atomic_write_json(staging_dir / "curriculum_graph.json", expanded["curriculum_graph"])
        if expanded.get("rule_feedback_catalog"):
            _atomic_write_json(
                staging_dir / "rule_feedback_catalog.json",
                expanded["rule_feedback_catalog"],
            )

        slots_dir = staging_dir / "slots"
        slots_dir.mkdir(parents=True, exist_ok=True)
        for slot_id, slot_obj in expanded["slots"].items():
            _atomic_write_json(slots_dir / f"{slot_id}.json", slot_obj)

        pools_dir = staging_dir / "pools"
        pools_dir.mkdir(parents=True, exist_ok=True)
        for pool_id, pool_obj in expanded["pools"].items():
            _atomic_write_json(pools_dir / f"{pool_id}.json", pool_obj)

        # 5. Compute SHA-256 checksums for every file inside staging_dir
        files_sha256: dict[str, str] = {}
        for path in sorted(staging_dir.rglob("*")):
            if path.is_file() and path.name != "manifest.json":
                rel = path.relative_to(staging_dir).as_posix()
                files_sha256[rel] = _sha256_file(path)

        manifest: dict[str, Any] = {
            "content_schema_version": str(expanded["curriculum_graph"]["schema_version"]),
            "pack_version": version,
            "font_file": font_meta["font_file"],
            "font_sha256": font_meta["font_sha256"],
            "font_source": font_meta["font_source"],
            "ivs_verified": bool(font_meta["ivs_verified"]),
            "base_codepoints": font_meta["base_codepoints"],
            "ivs_pairs": font_meta["ivs_pairs"],
            "files_sha256": files_sha256,
            "created_at": datetime.now(UTC).isoformat(),
        }

        try:
            from app.schemas import ContentPackManifest

            ContentPackManifest.model_validate(manifest)
        except ImportError:
            pass

        _atomic_write_json(staging_dir / "manifest.json", manifest)
        verify_pack_integrity(staging_dir)

        # 6. Atomically install pack directory & switch active_pack.json
        target_dir = packs_dir / version
        backup_old_dir: Path | None = None
        if target_dir.exists():
            backup_old_dir = packs_dir / f".old_{version}_{os.getpid()}"
            if backup_old_dir.exists():
                shutil.rmtree(backup_old_dir)
            os.replace(target_dir, backup_old_dir)

        os.replace(staging_dir, target_dir)
        if backup_old_dir is not None and backup_old_dir.exists():
            shutil.rmtree(backup_old_dir)

        manifest_sha = _sha256_file(target_dir / "manifest.json")
        active_pointer = {
            "active_version": version,
            "manifest_sha256": manifest_sha,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        _atomic_write_json(packs_dir / "active_pack.json", active_pointer)

        return {
            "pack_version": version,
            "pack_dir": str(target_dir),
            "manifest_sha256": manifest_sha,
            "font_file": manifest["font_file"],
            "font_source": manifest["font_source"],
            "ivs_verified": manifest["ivs_verified"],
            "files_count": len(files_sha256),
            "audio_count": len(audio_manifest["files"]),
            "zh_audio_count": len(audio_manifest.get("zh_files", {})),
        }
    except Exception:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.build_pack",
        description="Build immutable Meow Quest content packs and switch active_pack.json.",
    )
    parser.add_argument(
        "--version", type=str, default=None, help="Target version tag (e.g. v1.0.0)"
    )
    parser.add_argument(
        "--rollback",
        type=str,
        default=None,
        help="Roll back active_pack.json to an existing verified version tag",
    )
    parser.add_argument(
        "--mock-silence", action="store_true", help="Synthesize offline silent .m4a"
    )
    parser.add_argument("--strict", action="store_true", help="Require real BpmfGenSenRounded TTF")
    parser.add_argument("--content-src", type=Path, default=DEFAULT_CONTENT_SRC)
    parser.add_argument("--world-dir", type=Path, default=DEFAULT_WORLD_DIR)
    parser.add_argument("--packs-dir", type=Path, default=DEFAULT_PACKS_DIR)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--font-ttf", type=Path, default=DEFAULT_FONT_TTF)
    parser.add_argument(
        "--tts-engine",
        type=str,
        choices=["gemini", "gcp-tts"],
        default=None,
    )
    parser.add_argument("--tts-credentials-file", type=Path, default=None)
    parser.add_argument("--tts-voice-map-file", type=Path, default=None)
    parser.add_argument("--api-key-file", type=Path, default=None)
    parser.add_argument("--tts-model", type=str, default=None)
    parser.add_argument("--tts-voice", type=str, default=None)
    parser.add_argument("--tts-zh-voice", type=str, default=None)
    parser.add_argument("--with-zh-audio", action="store_true")
    parser.add_argument("--prompt-version", type=str, default=None)
    parser.add_argument("--tts-api-version", type=str, default=None)
    parser.add_argument("--tts-delay-sec", type=float, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.rollback:
        pointer = rollback_active_pack(args.rollback, packs_dir=args.packs_dir)
        print(json.dumps({"status": "ok", "action": "rollback", **pointer}, indent=2))
        return 0

    if not args.version:
        raise SystemExit("Error: --version vX.Y.Z is required unless --rollback is used.")

    result = build_content_pack(
        args.version,
        content_src_dir=args.content_src,
        world_dir=args.world_dir,
        packs_dir=args.packs_dir,
        cache_dir=args.cache_dir,
        font_ttf_path=args.font_ttf,
        mock_silence=args.mock_silence,
        strict=args.strict,
        tts_engine=args.tts_engine,
        tts_credentials_file=args.tts_credentials_file,
        tts_voice_map_file=args.tts_voice_map_file,
        api_key_file=args.api_key_file,
        tts_model=args.tts_model,
        tts_voice=args.tts_voice,
        tts_zh_voice=args.tts_zh_voice,
        include_zh_audio=args.with_zh_audio,
        prompt_version=args.prompt_version,
        tts_api_version=args.tts_api_version,
        tts_delay_sec=args.tts_delay_sec,
    )
    print(json.dumps({"status": "ok", "action": "build", **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
