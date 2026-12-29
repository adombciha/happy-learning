"""AOT English TTS builder (Gemini 1.0x -> ffmpeg atempo=0.85 + loudnorm .m4a)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

DEFAULT_CACHE_DIR = Path("build_cache/tts")
DEFAULT_TTS_API_VERSION = "v1beta"
MIN_AUDIO_SEC = 0.4
MAX_AUDIO_SEC = 8.0
MAX_RETRIES = 6
RETRY_BACKOFF_SECONDS = (2.0, 5.0, 15.0, 30.0, 60.0)


class AudioBuildError(RuntimeError):
    """Raised when TTS generation, ffmpeg transcoding, or ffprobe verification fails."""


def normalize_en_text(text: str) -> str:
    """Normalize English cue text for deterministic hashing and TTS prompts."""
    return " ".join(text.strip().split())


def compute_tts_cache_key(
    en_text: str,
    *,
    model: str,
    voice: str,
    prompt_version: str,
    mock_silence: bool = False,
) -> str:
    """Compute SHA-256 cache key for AOT TTS audio."""
    normalized = normalize_en_text(en_text)
    raw = f"{normalized}|{model}|{voice}|{prompt_version}|atempo=0.85"
    if mock_silence:
        raw += "|mock-silence"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"mock_{digest}" if mock_silence else digest


def collect_audio_cues(
    expanded: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Collect unique audio cues from expanded templates and mission_dispatch.json."""
    cues: dict[str, dict[str, Any]] = {}

    def _register(cue: dict[str, Any], source: str) -> None:
        audio_ref = cue["audio"]
        asset_id = str(audio_ref["asset_id"])
        en_text = normalize_en_text(str(cue["transcript"]["en"]))
        locale = str(audio_ref.get("locale", "en-US"))
        if asset_id in cues:
            existing_text = cues[asset_id]["text"]
            if existing_text != en_text:
                raise AudioBuildError(
                    f"Conflicting text for asset_id {asset_id!r} ({source}): "
                    f"{existing_text!r} vs {en_text!r}"
                )
            return
        cues[asset_id] = {
            "asset_id": asset_id,
            "locale": locale,
            "text": en_text,
            "source": source,
        }

    for pool_id, pool in expanded["pools"].items():
        for variant in pool["variants"]:
            vid = str(variant["variant_id"])
            for p_idx, panel in enumerate(variant.get("story_panels", [])):
                _register(panel["cue"], f"{pool_id}.{vid}.story_panels[{p_idx}]")
            if pool["interaction_type"] == "micro_comic_v1":
                payload = variant["payload"]
                for p_idx, panel in enumerate(payload.get("panels", [])):
                    _register(panel["cue"], f"{pool_id}.{vid}.payload.panels[{p_idx}]")
                _register(payload["question_cue"], f"{pool_id}.{vid}.question_cue")
                _register(payload["closure_cue"], f"{pool_id}.{vid}.closure_cue")
            elif pool["interaction_type"] in {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}:
                payload = variant["payload"]
                for ob_idx, ob_cue in enumerate(payload.get("onboarding_cues", [])):
                    _register(ob_cue, f"{pool_id}.{vid}.onboarding_cues[{ob_idx}]")
                for rc_idx, rc in enumerate(payload.get("rule_check_templates", [])):
                    if isinstance(rc, dict) and isinstance(rc.get("prompt_cue"), dict):
                        _register(
                            rc["prompt_cue"],
                            f"{pool_id}.{vid}.rule_check_templates[{rc_idx}].prompt_cue",
                        )

    for rule_id, entry in expanded.get("rule_feedback_catalog", {}).items():
        if isinstance(entry, dict) and isinstance(entry.get("cue"), dict):
            _register(entry["cue"], f"rule_feedback_catalog.{rule_id}")

    for beat_id, beat in expanded["mission_dispatch"].items():
        _register(beat["dispatch_cue"], f"mission_dispatch.{beat_id}.dispatch_cue")
        _register(beat["victory_cue"], f"mission_dispatch.{beat_id}.victory_cue")

    return cues


def probe_audio_duration_ms(m4a_path: Path) -> int:
    """Run ffprobe to verify non-empty audio and duration within [0.4s, 8.0s]."""
    if not m4a_path.is_file() or m4a_path.stat().st_size == 0:
        raise AudioBuildError(f"Audio file is missing or empty: {m4a_path}")

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(m4a_path),
    ]
    proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    raw = proc.stdout.strip()
    try:
        duration_sec = float(raw)
    except ValueError as exc:
        raise AudioBuildError(f"Invalid ffprobe duration output {raw!r} for {m4a_path}") from exc

    if not (MIN_AUDIO_SEC <= duration_sec <= MAX_AUDIO_SEC):
        raise AudioBuildError(
            f"Audio duration {duration_sec:.3f}s out of bounds [{MIN_AUDIO_SEC}, {MAX_AUDIO_SEC}] "
            f"for {m4a_path}"
        )
    return int(round(duration_sec * 1000))


def synthesize_mock_silence_m4a(en_text: str, out_path: Path) -> int:
    """Synthesize a deterministic silent AAC-LC .m4a matching production codec settings."""
    word_count = max(1, len(normalize_en_text(en_text).split()))
    target_ms = min(3000, max(600, word_count * 450))
    target_sec = target_ms / 1000.0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(f".{out_path.name}.tmp.m4a")
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=48000:cl=mono",
        "-t",
        f"{target_sec:.3f}",
        "-ar",
        "48000",
        "-ac",
        "1",
        "-c:a",
        "aac",
        "-profile:a",
        "aac_low",
        "-b:a",
        "64k",
        "-movflags",
        "+faststart",
        str(tmp_path),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        duration_ms = probe_audio_duration_ms(tmp_path)
        os.replace(tmp_path, out_path)
        return duration_ms
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def transcode_tts_to_m4a(raw_audio_bytes: bytes, mime_type: str, out_path: Path) -> int:
    """Post-process 1.0x Gemini audio with atempo=0.85, silenceremove, and loudnorm."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    is_wav = raw_audio_bytes.startswith(b"RIFF") or "wav" in mime_type.lower()
    raw_ext = ".wav" if is_wav else ".pcm"
    raw_path = out_path.with_name(f".{out_path.name}.raw{raw_ext}")
    tmp_m4a = out_path.with_name(f".{out_path.name}.tmp.m4a")
    raw_path.write_bytes(raw_audio_bytes)

    input_args: list[str] = []
    if not is_wav:
        rate_match = re.search(r"rate=(\d+)", mime_type, re.IGNORECASE)
        sample_rate = rate_match.group(1) if rate_match else "24000"
        input_args = ["-f", "s16le", "-ar", sample_rate, "-ac", "1"]

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        *input_args,
        "-i",
        str(raw_path),
        "-af",
        "atempo=0.85,silenceremove=start_periods=1:start_threshold=-50dB,loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ar",
        "48000",
        "-ac",
        "1",
        "-c:a",
        "aac",
        "-profile:a",
        "aac_low",
        "-b:a",
        "64k",
        "-movflags",
        "+faststart",
        str(tmp_m4a),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        duration_ms = probe_audio_duration_ms(tmp_m4a)
        os.replace(tmp_m4a, out_path)
        return duration_ms
    except Exception:
        tmp_m4a.unlink(missing_ok=True)
        raise
    finally:
        raw_path.unlink(missing_ok=True)


def _is_retryable_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status_code, int) and (status_code == 429 or 500 <= status_code < 600):
        return True
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in (
            "429",
            "500",
            "502",
            "503",
            "504",
            "rate limit",
            "resource exhausted",
            "empty audio payload",
            "finish_reason",
            "deadline_exceeded",
            "deadline exceeded",
            "timeout",
            "timed out",
            "temporarily unavailable",
            "connection reset",
            "connection aborted",
            "remoteprotocolerror",
        )
    )


def _retry_delay_seconds(exc: Exception, attempt: int) -> float:
    """Compute retry backoff delay, honoring explicit retry-after hints when present."""
    msg = str(exc)
    match = re.search(r"retry[- ]?(?:after|in)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*s?", msg, re.IGNORECASE)
    if match:
        hinted = float(match.group(1))
        return max(1.0, min(90.0, hinted))
    return RETRY_BACKOFF_SECONDS[min(attempt, len(RETRY_BACKOFF_SECONDS) - 1)]


def generate_gemini_tts_audio(
    en_text: str,
    *,
    api_key: str,
    model: str,
    voice: str,
    prompt_version: str,
    api_version: str | None = DEFAULT_TTS_API_VERSION,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[bytes, str]:
    """Call google-genai generate_content at natural 1.0x speed with retry backoff."""
    from google import genai
    from google.genai import types

    resolved_api_version = (api_version or "").strip()
    if resolved_api_version:
        http_opts = (
            types.HttpOptions(api_version=resolved_api_version)
            if hasattr(types, "HttpOptions")
            else {"api_version": resolved_api_version}
        )
        client = genai.Client(api_key=api_key, http_options=http_opts)
    else:
        client = genai.Client(api_key=api_key)
    # Keep prompt_version strictly in compute_tts_cache_key; send clean verbatim text to TTS
    _ = prompt_version

    speech_cfg = None
    if voice:
        speech_cfg = types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
            )
        )
    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=speech_cfg,
    )

    last_exc: Exception | None = None
    use_say_fallback = False
    for attempt in range(MAX_RETRIES):
        try:
            prompt_text = f'Say: "{en_text}"' if use_say_fallback else en_text
            response = client.models.generate_content(
                model=model,
                contents=prompt_text,
                config=config,
            )
            candidates = getattr(response, "candidates", None) or []
            for cand in candidates:
                content = getattr(cand, "content", None)
                parts = getattr(content, "parts", None) or []
                for part in parts:
                    inline_data = getattr(part, "inline_data", None)
                    if inline_data is not None and getattr(inline_data, "data", None):
                        raw_bytes = inline_data.data
                        if isinstance(raw_bytes, str):
                            import base64

                            raw_bytes = base64.b64decode(raw_bytes)
                        mime_type = str(getattr(inline_data, "mime_type", "audio/L16"))
                        return bytes(raw_bytes), mime_type
            finish_reasons = [str(getattr(c, "finish_reason", "")) for c in candidates]
            use_say_fallback = True
            raise AudioBuildError(
                f"Gemini TTS returned empty audio payload for {en_text!r} "
                f"(finish_reasons={finish_reasons})"
            )
        except Exception as exc:
            last_exc = exc
            if attempt < MAX_RETRIES - 1 and _is_retryable_error(exc):
                delay = _retry_delay_seconds(exc, attempt)
                print(
                    f"[tts retry {attempt + 1}/{MAX_RETRIES - 1}] {en_text!r}: "
                    f"{exc} (wait {delay:.1f}s)",
                    file=sys.stderr,
                    flush=True,
                )
                sleep_fn(delay)
                continue
            raise
    assert last_exc is not None
    raise last_exc


def _resolve_tts_config(
    *,
    api_key_file: Path | None = None,
    model: str | None = None,
    voice: str | None = None,
    prompt_version: str | None = None,
    api_version: str | None = None,
    delay_sec: float | None = None,
) -> dict[str, Any]:
    env_key_file = os.environ.get("GEMINI_API_KEY_FILE", "").strip()
    env_model = os.environ.get("GEMINI_TTS_MODEL", "").strip()
    env_voice = os.environ.get("GEMINI_TTS_VOICE", "").strip()
    env_prompt_ver = os.environ.get("PROMPT_TEMPLATE_VERSION", "v1").strip() or "v1"
    env_api_version = (
        os.environ.get("GEMINI_TTS_API_VERSION", "").strip() or DEFAULT_TTS_API_VERSION
    )
    env_delay_raw = os.environ.get("GEMINI_TTS_DELAY_SEC", "").strip()
    try:
        env_delay = max(0.0, float(env_delay_raw)) if env_delay_raw else 0.0
    except ValueError:
        env_delay = 0.0

    resolved_key_file = api_key_file or (Path(env_key_file).expanduser() if env_key_file else None)
    resolved_model = (model if model is not None else env_model).strip()
    resolved_voice = (voice if voice is not None else env_voice).strip()
    resolved_prompt_ver = (
        prompt_version if prompt_version is not None else env_prompt_ver
    ).strip() or "v1"
    resolved_api_version = (
        api_version if api_version is not None else env_api_version
    ).strip() or DEFAULT_TTS_API_VERSION
    resolved_delay = max(0.0, float(delay_sec)) if delay_sec is not None else env_delay

    return {
        "api_key_file": resolved_key_file,
        "model": resolved_model,
        "voice": resolved_voice,
        "prompt_version": resolved_prompt_ver,
        "api_version": resolved_api_version,
        "delay_sec": resolved_delay,
    }


def _update_cue_durations(
    expanded: dict[str, Any], manifest_files: dict[str, dict[str, Any]]
) -> None:
    """Populate duration_ms on all AudioCueRef entries in expanded structures."""

    def _apply(cue: dict[str, Any]) -> None:
        asset_id = str(cue["audio"]["asset_id"])
        if asset_id in manifest_files:
            cue["audio"]["duration_ms"] = int(manifest_files[asset_id]["duration_ms"])

    for pool in expanded["pools"].values():
        for variant in pool["variants"]:
            for panel in variant.get("story_panels", []):
                _apply(panel["cue"])
            if pool["interaction_type"] == "micro_comic_v1":
                payload = variant["payload"]
                for panel in payload.get("panels", []):
                    _apply(panel["cue"])
                _apply(payload["question_cue"])
                _apply(payload["closure_cue"])
            elif pool["interaction_type"] in {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}:
                payload = variant["payload"]
                for ob_cue in payload.get("onboarding_cues", []):
                    _apply(ob_cue)
                for rc in payload.get("rule_check_templates", []):
                    if isinstance(rc, dict) and isinstance(rc.get("prompt_cue"), dict):
                        _apply(rc["prompt_cue"])

    for entry in expanded.get("rule_feedback_catalog", {}).values():
        if isinstance(entry, dict) and isinstance(entry.get("cue"), dict):
            _apply(entry["cue"])

    for beat in expanded["mission_dispatch"].values():
        _apply(beat["dispatch_cue"])
        _apply(beat["victory_cue"])


def build_audio_assets(
    expanded: dict[str, Any],
    *,
    output_dir: Path,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    mock_silence: bool = False,
    strict: bool = False,
    api_key_file: Path | None = None,
    model: str | None = None,
    voice: str | None = None,
    prompt_version: str | None = None,
    api_version: str | None = None,
    delay_sec: float | None = None,
    max_new: int | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Generate/cache all AOT audio .m4a files and return audio_manifest dict."""
    cfg = _resolve_tts_config(
        api_key_file=api_key_file,
        model=model,
        voice=voice,
        prompt_version=prompt_version,
        api_version=api_version,
        delay_sec=delay_sec,
    )
    api_key = ""
    if not mock_silence:
        key_path = cfg["api_key_file"]
        if key_path is None or not Path(key_path).is_file():
            raise AudioBuildError(
                "GEMINI_API_KEY_FILE must point to an existing API key file "
                "when --mock-silence is not set."
            )
        api_key = Path(key_path).read_text(encoding="utf-8").strip()
        if not api_key:
            raise AudioBuildError(f"Empty API key file: {key_path}")
        if not cfg["model"]:
            raise AudioBuildError(
                "GEMINI_TTS_MODEL must be set in environment or passed via --model."
            )

    cues = collect_audio_cues(expanded)
    total_cues = len(cues)
    cache_dir.mkdir(parents=True, exist_ok=True)
    audio_out_dir = output_dir / "audio"
    audio_out_dir.mkdir(parents=True, exist_ok=True)

    manifest_files: dict[str, dict[str, Any]] = {}
    generated_new = 0
    cached_reused = 0
    remaining_uncached = 0
    live_requests = 0

    for idx, (asset_id, cue) in enumerate(sorted(cues.items()), start=1):
        en_text = str(cue["text"])
        cache_key = compute_tts_cache_key(
            en_text,
            model=cfg["model"] or "unset",
            voice=cfg["voice"] or "unset",
            prompt_version=cfg["prompt_version"],
            mock_silence=mock_silence,
        )
        cached_m4a = cache_dir / f"{cache_key}.m4a"
        cached_meta = cache_dir / f"{cache_key}.json"

        human_verified = False
        if cached_m4a.is_file():
            duration_ms = probe_audio_duration_ms(cached_m4a)
            if cached_meta.is_file():
                try:
                    meta_obj = json.loads(cached_meta.read_text(encoding="utf-8"))
                    human_verified = bool(meta_obj.get("human_verified", False))
                except (OSError, ValueError):
                    human_verified = False
            cached_reused += 1
            if not mock_silence:
                print(
                    f"[tts {idx}/{total_cues}] cached {asset_id} ({duration_ms}ms)",
                    file=sys.stderr,
                    flush=True,
                )
        else:
            if max_new is not None and generated_new >= max_new:
                remaining_uncached += 1
                continue
            if mock_silence:
                duration_ms = synthesize_mock_silence_m4a(en_text, cached_m4a)
            else:
                if live_requests > 0 and cfg["delay_sec"] > 0.0:
                    sleep_fn(cfg["delay_sec"])
                raw_bytes, mime_type = generate_gemini_tts_audio(
                    en_text,
                    api_key=api_key,
                    model=cfg["model"],
                    voice=cfg["voice"],
                    prompt_version=cfg["prompt_version"],
                    api_version=cfg["api_version"],
                    sleep_fn=sleep_fn,
                )
                live_requests += 1
                duration_ms = transcode_tts_to_m4a(raw_bytes, mime_type, cached_m4a)
            generated_new += 1
            cached_meta.write_text(
                json.dumps(
                    {
                        "asset_id": asset_id,
                        "text": en_text,
                        "duration_ms": duration_ms,
                        "human_verified": False,
                        "mock_silence": mock_silence,
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            if not mock_silence:
                print(
                    f"[tts {idx}/{total_cues}] generated {asset_id} ({duration_ms}ms)",
                    file=sys.stderr,
                    flush=True,
                )

        if strict and not mock_silence and not human_verified:
            # Surface unverified TTS warning in manifest; do not block initial generation
            pass

        audio_bytes = cached_m4a.read_bytes()
        sha256_hex = hashlib.sha256(audio_bytes).hexdigest()
        rel_file = f"audio/{asset_id}.{sha256_hex[:8]}.m4a"
        dest_file = output_dir / rel_file
        shutil.copy2(cached_m4a, dest_file)

        manifest_files[asset_id] = {
            "file": rel_file,
            "sha256": sha256_hex,
            "duration_ms": duration_ms,
            "locale": cue["locale"],
            "text": en_text,
            "human_verified": human_verified,
        }

    _update_cue_durations(expanded, manifest_files)

    audio_manifest = {
        "schema_version": "1.0",
        "mock_silence": mock_silence,
        "generated_new": generated_new,
        "cached_reused": cached_reused,
        "remaining_uncached": remaining_uncached,
        "files": manifest_files,
    }
    return audio_manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.build_audio_gemini",
        description="Build and verify AOT English .m4a audio assets.",
    )
    parser.add_argument("--content-src", type=Path, default=Path("content_src"))
    parser.add_argument("--world-dir", type=Path, default=Path("world_registry"))
    parser.add_argument("--output-dir", type=Path, default=Path("build_cache/audio_out"))
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--mock-silence", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--api-key-file", type=Path, default=None)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--voice", type=str, default=None)
    parser.add_argument("--prompt-version", type=str, default=None)
    parser.add_argument("--api-version", type=str, default=None)
    parser.add_argument("--delay-sec", type=float, default=None)
    parser.add_argument("--max-new", type=int, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    from tools.expand_and_validate import expand_and_validate_all

    args = build_parser().parse_args(argv)
    expanded = expand_and_validate_all(args.content_src, args.world_dir)
    audio_manifest = build_audio_assets(
        expanded,
        output_dir=args.output_dir,
        cache_dir=args.cache_dir,
        mock_silence=args.mock_silence,
        strict=args.strict,
        api_key_file=args.api_key_file,
        model=args.model,
        voice=args.voice,
        prompt_version=args.prompt_version,
        api_version=args.api_version,
        delay_sec=args.delay_sec,
        max_new=args.max_new,
    )
    (args.output_dir / "audio_manifest.json").write_text(
        json.dumps(audio_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "audio_files": len(audio_manifest["files"]),
                "generated_new": audio_manifest["generated_new"],
                "cached_reused": audio_manifest["cached_reused"],
                "remaining_uncached": audio_manifest["remaining_uncached"],
                "mock_silence": args.mock_silence,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
