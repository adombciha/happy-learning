"""AOT English TTS builder (Gemini 1.0x -> ffmpeg atempo=0.85 + loudnorm .m4a)."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

DEFAULT_CACHE_DIR = Path("build_cache/tts")
DEFAULT_TTS_API_VERSION = "v1beta"
DEFAULT_TTS_ENGINE = "gemini"
SUPPORTED_TTS_ENGINES = ("gemini", "gcp-tts")
GCP_TTS_ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"
GCP_TTS_SCOPES = ("https://www.googleapis.com/auth/cloud-platform",)
MIN_AUDIO_SEC = 0.4
MAX_AUDIO_SEC = 8.0
MAX_ZH_AUDIO_SEC = 20.0
EN_ATEMPO = 0.85
ZH_ATEMPO = 0.92
MAX_RETRIES = 6
RETRY_BACKOFF_SECONDS = (2.0, 5.0, 15.0, 30.0, 60.0)
_IVS_SELECTOR_RE = re.compile(r"[\U000E0100-\U000E01EF\uFE00-\uFE0F]")


def strip_ivs_selectors(text: str) -> str:
    """Strip Unicode variation selectors (BpmfIVS) before sending text to TTS."""
    return _IVS_SELECTOR_RE.sub("", str(text or "")).strip()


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
    locale: str = "en-US",
    atempo: float = EN_ATEMPO,
) -> str:
    """Compute SHA-256 cache key for AOT TTS audio.

    Preserves the exact historical hash input for default en-US / atempo=0.85 so
    all existing English cache files remain valid hits.
    """
    normalized = normalize_en_text(en_text)
    if locale == "en-US" and abs(atempo - EN_ATEMPO) < 1e-6:
        raw = f"{normalized}|{model}|{voice}|{prompt_version}|atempo=0.85"
    else:
        raw = f"{normalized}|{model}|{voice}|{prompt_version}|locale={locale}|atempo={atempo:.2f}"
    if mock_silence:
        raw += "|mock-silence"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"mock_{digest}" if mock_silence else digest


def collect_audio_cues(
    expanded: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Collect unique audio cues and speaker attribution from expanded templates and dispatch."""
    cues: dict[str, dict[str, Any]] = {}

    def _register(cue: dict[str, Any], source: str, speaker_id: str = "narrator") -> None:
        audio_ref = cue["audio"]
        asset_id = str(audio_ref["asset_id"])
        en_text = normalize_en_text(str(cue["transcript"]["en"]))
        locale = str(audio_ref.get("locale", "en-US"))
        clean_speaker = (speaker_id or "narrator").strip() or "narrator"
        if asset_id in cues:
            existing_text = cues[asset_id]["text"]
            if existing_text != en_text:
                raise AudioBuildError(
                    f"Conflicting text for asset_id {asset_id!r} ({source}): "
                    f"{existing_text!r} vs {en_text!r}"
                )
            cues[asset_id]["_speakers"].add(clean_speaker)
            return
        cues[asset_id] = {
            "asset_id": asset_id,
            "locale": locale,
            "text": en_text,
            "source": source,
            "_speakers": {clean_speaker},
        }

    # Map pool_id -> stage dispatch partner_id so english_quest_v1 cues use consistent speakers
    pool_partner_map: dict[str, str] = {}
    dispatch_map = expanded.get("mission_dispatch", {})
    for stage in expanded.get("curriculum_graph", {}).get("stages", []):
        beat = dispatch_map.get(stage.get("dispatch_beat_id"), {})
        partner_id = str(beat.get("partner_id") or "narrator")
        for slot in stage.get("slots", []):
            if slot.get("pool_ref"):
                pool_partner_map[str(slot["pool_ref"])] = partner_id

    for pool_id, pool in expanded["pools"].items():
        for variant in pool["variants"]:
            vid = str(variant["variant_id"])
            for p_idx, panel in enumerate(variant.get("story_panels", [])):
                _register(
                    panel["cue"],
                    f"{pool_id}.{vid}.story_panels[{p_idx}]",
                    speaker_id=str(panel.get("partner_id") or "narrator"),
                )
            if pool["interaction_type"] == "micro_comic_v1":
                payload = variant["payload"]
                for p_idx, panel in enumerate(payload.get("panels", [])):
                    _register(
                        panel["cue"],
                        f"{pool_id}.{vid}.payload.panels[{p_idx}]",
                        speaker_id=str(panel.get("partner_id") or "narrator"),
                    )
                _register(payload["question_cue"], f"{pool_id}.{vid}.question_cue", "narrator")
                _register(payload["closure_cue"], f"{pool_id}.{vid}.closure_cue", "narrator")
            elif pool["interaction_type"] in {"english_quest_v1", "chinese_quest_v1"}:
                payload = variant["payload"]
                eng_speaker = pool_partner_map.get(pool_id, "narrator")
                _register(payload["prompt_cue"], f"{pool_id}.{vid}.prompt_cue", eng_speaker)
                _register(payload["closure_cue"], f"{pool_id}.{vid}.closure_cue", "narrator")
            elif pool["interaction_type"] in {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}:
                payload = variant["payload"]
                for ob_idx, ob_cue in enumerate(payload.get("onboarding_cues", [])):
                    _register(
                        ob_cue,
                        f"{pool_id}.{vid}.onboarding_cues[{ob_idx}]",
                        speaker_id="captain_milo",
                    )
                for rc_idx, rc in enumerate(payload.get("rule_check_templates", [])):
                    if isinstance(rc, dict) and isinstance(rc.get("prompt_cue"), dict):
                        _register(
                            rc["prompt_cue"],
                            f"{pool_id}.{vid}.rule_check_templates[{rc_idx}].prompt_cue",
                            speaker_id="captain_milo",
                        )

    for rule_id, entry in expanded.get("rule_feedback_catalog", {}).items():
        if isinstance(entry, dict) and isinstance(entry.get("cue"), dict):
            _register(entry["cue"], f"rule_feedback_catalog.{rule_id}", speaker_id="narrator")

    for beat_id, beat in expanded["mission_dispatch"].items():
        _register(
            beat["dispatch_cue"],
            f"mission_dispatch.{beat_id}.dispatch_cue",
            speaker_id="captain_milo",
        )
        _register(
            beat["victory_cue"],
            f"mission_dispatch.{beat_id}.victory_cue",
            speaker_id=str(beat.get("partner_id") or "captain_milo"),
        )

    for cue_obj in cues.values():
        speakers = sorted(cue_obj.pop("_speakers"))
        cue_obj["speakers"] = speakers
        cue_obj["speaker_id"] = speakers[0] if len(speakers) == 1 else "shared"

    return cues


def collect_zh_audio_cues(
    expanded: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Collect unique cmn-TW Mandarin audio cues paired to English cues and Chinese stories."""
    cues: dict[str, dict[str, Any]] = {}

    def _register_text(
        zh_key: str,
        raw_text: str,
        source: str,
        speaker_id: str = "narrator",
    ) -> None:
        clean_text = normalize_en_text(strip_ivs_selectors(raw_text))
        if not clean_text:
            return
        clean_speaker = (speaker_id or "narrator").strip() or "narrator"
        if zh_key in cues:
            cues[zh_key]["_speakers"].add(clean_speaker)
            return
        cues[zh_key] = {
            "asset_id": zh_key,
            "locale": "cmn-TW",
            "text": clean_text,
            "source": source,
            "_speakers": {clean_speaker},
        }

    def _register_cue(cue: dict[str, Any], source: str, speaker_id: str = "narrator") -> None:
        audio_ref = cue.get("audio") or {}
        zh_obj = (cue.get("transcript") or {}).get("zh_tw") or {}
        plain = str(zh_obj.get("plain") or "").strip()
        if not plain:
            return
        en_asset_id = str(audio_ref.get("asset_id") or "").strip()
        if not en_asset_id:
            return
        _register_text(en_asset_id, plain, source, speaker_id=speaker_id)

    pool_partner_map: dict[str, str] = {}
    dispatch_map = expanded.get("mission_dispatch", {})
    for stage in expanded.get("curriculum_graph", {}).get("stages", []):
        beat = dispatch_map.get(stage.get("dispatch_beat_id"), {})
        partner_id = str(beat.get("partner_id") or "narrator")
        for slot in stage.get("slots", []):
            if slot.get("pool_ref"):
                pool_partner_map[str(slot["pool_ref"])] = partner_id

    for pool_id, pool in expanded["pools"].items():
        for variant in pool["variants"]:
            vid = str(variant["variant_id"])
            for p_idx, panel in enumerate(variant.get("story_panels", [])):
                _register_cue(
                    panel["cue"],
                    f"{pool_id}.{vid}.story_panels[{p_idx}]",
                    speaker_id=str(panel.get("partner_id") or "narrator"),
                )
            itype = pool["interaction_type"]
            payload = variant["payload"]
            if itype == "micro_comic_v1":
                for p_idx, panel in enumerate(payload.get("panels", [])):
                    _register_cue(
                        panel["cue"],
                        f"{pool_id}.{vid}.payload.panels[{p_idx}]",
                        speaker_id=str(panel.get("partner_id") or "narrator"),
                    )
                _register_cue(payload["question_cue"], f"{pool_id}.{vid}.question_cue", "narrator")
                _register_cue(payload["closure_cue"], f"{pool_id}.{vid}.closure_cue", "narrator")
            elif itype == "english_quest_v1":
                eng_speaker = pool_partner_map.get(pool_id, "narrator")
                _register_cue(payload["prompt_cue"], f"{pool_id}.{vid}.prompt_cue", eng_speaker)
                _register_cue(payload["closure_cue"], f"{pool_id}.{vid}.closure_cue", "narrator")
            elif itype == "chinese_quest_v1":
                zh_speaker = pool_partner_map.get(pool_id, "narrator")
                _register_cue(payload["prompt_cue"], f"{pool_id}.{vid}.prompt_cue", zh_speaker)
                _register_cue(payload["closure_cue"], f"{pool_id}.{vid}.closure_cue", "narrator")
                story_lines = [
                    strip_ivs_selectors(str(line))
                    for line in (payload.get("story_lines_zh") or [])
                    if str(line).strip()
                ]
                q_zh = strip_ivs_selectors(str(payload.get("question_zh") or ""))
                full_story = "，".join(story_lines)
                combined = f"{full_story}。{q_zh}" if full_story and q_zh else (full_story or q_zh)
                _register_text(
                    f"zh_story_{vid}",
                    combined,
                    f"{pool_id}.{vid}.story_question",
                    speaker_id=zh_speaker,
                )
                ev_zh = str(payload.get("evidence_zh") or "")
                _register_text(
                    f"zh_evidence_{vid}",
                    ev_zh,
                    f"{pool_id}.{vid}.evidence_zh",
                    speaker_id="narrator",
                )
            elif itype in {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}:
                for ob_idx, ob_cue in enumerate(payload.get("onboarding_cues", [])):
                    _register_cue(
                        ob_cue,
                        f"{pool_id}.{vid}.onboarding_cues[{ob_idx}]",
                        speaker_id="captain_milo",
                    )
                for rc_idx, rc in enumerate(payload.get("rule_check_templates", [])):
                    if isinstance(rc, dict) and isinstance(rc.get("prompt_cue"), dict):
                        _register_cue(
                            rc["prompt_cue"],
                            f"{pool_id}.{vid}.rule_check_templates[{rc_idx}].prompt_cue",
                            speaker_id="captain_milo",
                        )

    for rule_id, entry in expanded.get("rule_feedback_catalog", {}).items():
        if isinstance(entry, dict) and isinstance(entry.get("cue"), dict):
            _register_cue(entry["cue"], f"rule_feedback_catalog.{rule_id}", speaker_id="narrator")

    for beat_id, beat in expanded["mission_dispatch"].items():
        _register_cue(
            beat["dispatch_cue"],
            f"mission_dispatch.{beat_id}.dispatch_cue",
            speaker_id="captain_milo",
        )
        _register_cue(
            beat["victory_cue"],
            f"mission_dispatch.{beat_id}.victory_cue",
            speaker_id=str(beat.get("partner_id") or "captain_milo"),
        )

    for cue_obj in cues.values():
        speakers = sorted(cue_obj.pop("_speakers"))
        cue_obj["speakers"] = speakers
        cue_obj["speaker_id"] = speakers[0] if len(speakers) == 1 else "shared"

    return cues


def _load_zh_voice_map(voice_map_file: Path | None) -> tuple[str | None, dict[str, str]]:
    """Load optional zh_tw voice overrides from voice_map_file (never hard-coded)."""
    if voice_map_file is None:
        return None, {}
    path = Path(voice_map_file).expanduser()
    if not path.is_file():
        return None, {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return None, {}
    zh_section = raw.get("zh_tw")
    if zh_section is None:
        return None, {}
    if not isinstance(zh_section, dict):
        raise AudioBuildError(f"voice_map.zh_tw must be an object: {path}")
    default_voice_raw = zh_section.get("default_voice")
    if default_voice_raw is not None and not isinstance(default_voice_raw, str):
        raise AudioBuildError(f"voice_map.zh_tw.default_voice must be a string: {path}")
    default_voice = default_voice_raw.strip() if isinstance(default_voice_raw, str) else None
    if default_voice == "":
        default_voice = None
    speakers_raw = zh_section.get("speakers", {})
    if not isinstance(speakers_raw, dict):
        raise AudioBuildError(f"voice_map.zh_tw.speakers must be an object: {path}")
    speaker_voices: dict[str, str] = {}
    for spk, voice_val in speakers_raw.items():
        if not isinstance(spk, str) or not isinstance(voice_val, str):
            raise AudioBuildError(
                f"voice_map.zh_tw.speakers entries must map string -> string: {path}"
            )
        clean_spk = spk.strip()
        clean_voice = voice_val.strip()
        if clean_spk and clean_voice:
            speaker_voices[clean_spk] = clean_voice
    return default_voice, speaker_voices


def _load_voice_map(voice_map_file: Path | None) -> tuple[str | None, dict[str, str]]:
    """Load optional JSON mapping speaker_id -> TTS voice name."""
    if voice_map_file is None:
        return None, {}
    path = Path(voice_map_file).expanduser()
    if not path.is_file():
        raise AudioBuildError(f"Voice map file does not exist: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AudioBuildError(f"Failed to parse voice map JSON {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise AudioBuildError(f"Voice map JSON must be an object: {path}")
    default_voice_raw = raw.get("default_voice")
    if default_voice_raw is not None and not isinstance(default_voice_raw, str):
        raise AudioBuildError(f"voice_map.default_voice must be a string: {path}")
    default_voice = default_voice_raw.strip() if isinstance(default_voice_raw, str) else None
    if default_voice == "":
        default_voice = None
    speakers_raw = raw.get("speakers", {})
    if not isinstance(speakers_raw, dict):
        raise AudioBuildError(f"voice_map.speakers must be an object: {path}")
    speaker_voices: dict[str, str] = {}
    for spk, voice_val in speakers_raw.items():
        if not isinstance(spk, str) or not isinstance(voice_val, str):
            raise AudioBuildError(f"voice_map.speakers entries must map string -> string: {path}")
        clean_spk = spk.strip()
        clean_voice = voice_val.strip()
        if clean_spk and clean_voice:
            speaker_voices[clean_spk] = clean_voice
    return default_voice, speaker_voices


def _resolve_cue_voice(
    cue: dict[str, Any],
    *,
    fallback_voice: str,
    default_voice: str | None,
    speaker_voices: dict[str, str],
) -> tuple[str, str]:
    """Resolve (voice_name, resolved_speaker_id) for a cue, keeping shared cues neutral."""
    speakers = list(cue.get("speakers") or [cue.get("speaker_id") or "narrator"])
    base_default = (default_voice or fallback_voice or "").strip()
    distinct_voices = {speaker_voices.get(spk) or base_default for spk in speakers}
    if len(distinct_voices) == 1:
        sole_voice = next(iter(distinct_voices))
        sole_speaker = speakers[0] if len(speakers) == 1 else "shared"
        return sole_voice, sole_speaker
    narrator_voice = (speaker_voices.get("narrator") or base_default).strip()
    return narrator_voice, "narrator"


def probe_audio_duration_ms(m4a_path: Path, *, max_sec: float = MAX_AUDIO_SEC) -> int:
    """Run ffprobe to verify non-empty audio and duration within [MIN_AUDIO_SEC, max_sec]."""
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

    if not (MIN_AUDIO_SEC <= duration_sec <= max_sec):
        raise AudioBuildError(
            f"Audio duration {duration_sec:.3f}s out of bounds [{MIN_AUDIO_SEC}, {max_sec}] "
            f"for {m4a_path}"
        )
    return int(round(duration_sec * 1000))


def synthesize_mock_silence_m4a(
    en_text: str,
    out_path: Path,
    *,
    is_zh: bool = False,
    max_sec: float = MAX_AUDIO_SEC,
) -> int:
    """Synthesize a deterministic silent AAC-LC .m4a matching production codec settings."""
    normalized = normalize_en_text(en_text)
    if is_zh:
        char_count = max(1, len(re.sub(r"\s+", "", normalized)))
        target_ms = min(3500, max(600, char_count * 180))
    else:
        word_count = max(1, len(normalized.split()))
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
        duration_ms = probe_audio_duration_ms(tmp_path, max_sec=max_sec)
        os.replace(tmp_path, out_path)
        return duration_ms
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def transcode_tts_to_m4a(
    raw_audio_bytes: bytes,
    mime_type: str,
    out_path: Path,
    *,
    atempo: float = EN_ATEMPO,
    max_sec: float = MAX_AUDIO_SEC,
) -> int:
    """Post-process 1.0x TTS audio with configurable atempo, silenceremove, and loudnorm."""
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
        f"atempo={atempo:.2f},silenceremove=start_periods=1:start_threshold=-50dB,loudnorm=I=-16:TP=-1.5:LRA=11",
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
        duration_ms = probe_audio_duration_ms(tmp_m4a, max_sec=max_sec)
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


def _load_gcp_credentials(credentials_file: Path | None) -> Any:
    """Load OAuth2 credentials from a service account JSON file or ADC."""
    import google.auth
    from google.oauth2 import service_account

    if credentials_file is not None:
        key_path = Path(credentials_file).expanduser()
        if not key_path.is_file():
            raise AudioBuildError(
                f"GCP TTS credentials file does not exist: {key_path}"
            )
        try:
            return service_account.Credentials.from_service_account_file(
                str(key_path),
                scopes=list(GCP_TTS_SCOPES),
            )
        except Exception as exc:
            raise AudioBuildError(
                f"Failed to load GCP service account JSON {key_path}: {exc}"
            ) from exc

    try:
        credentials, _project_id = google.auth.default(scopes=list(GCP_TTS_SCOPES))
        return credentials
    except Exception as exc:
        raise AudioBuildError(
            "Unable to load GCP credentials for --tts-engine gcp-tts. Provide "
            "--credentials-file or set GCP_TTS_CREDENTIALS_FILE / GOOGLE_APPLICATION_CREDENTIALS."
        ) from exc


def _get_gcp_access_token(credentials: Any) -> tuple[str, str | None]:
    """Refresh OAuth2 credentials if needed and return (bearer_token, quota_project_id)."""
    if not getattr(credentials, "valid", False) or not getattr(credentials, "token", None):
        from google.auth.transport.requests import Request

        credentials.refresh(Request())
    token = getattr(credentials, "token", None)
    if not token:
        raise AudioBuildError("GCP OAuth2 credentials returned an empty access token.")
    quota_project = getattr(credentials, "quota_project_id", None)
    return str(token), str(quota_project) if quota_project else None


def _derive_gcp_language_code(voice: str, fallback_locale: str) -> str:
    """Derive BCP-47 language code from a Cloud TTS voice name or fallback locale."""
    match = re.match(r"^([a-z]{2,3}-[A-Z]{2})-", voice.strip())
    if match:
        return match.group(1)
    return (fallback_locale or "en-US").strip() or "en-US"


def generate_gcp_tts_audio(
    en_text: str,
    *,
    voice: str,
    locale: str = "en-US",
    credentials: Any | None = None,
    credentials_file: Path | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    urlopen_fn: Callable[..., Any] | None = None,
) -> tuple[bytes, str]:
    """Call Google Cloud Text-to-Speech v1 REST API returning (wav_bytes, mime_type)."""
    clean_voice = voice.strip()
    if not clean_voice:
        raise AudioBuildError(
            "Voice name must be set via --voice / --tts-voice or GEMINI_TTS_VOICE "
            "when using --tts-engine gcp-tts."
        )
    creds = credentials if credentials is not None else _load_gcp_credentials(credentials_file)
    opener = urlopen_fn if urlopen_fn is not None else urllib.request.urlopen

    payload = {
        "input": {"text": en_text},
        "voice": {
            "languageCode": _derive_gcp_language_code(clean_voice, locale),
            "name": clean_voice,
        },
        "audioConfig": {
            "audioEncoding": "LINEAR16",
            "sampleRateHertz": 24000,
        },
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            token, quota_project = _get_gcp_access_token(creds)
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=utf-8",
            }
            if quota_project:
                headers["x-goog-user-project"] = quota_project
            req = urllib.request.Request(
                GCP_TTS_ENDPOINT,
                data=body,
                headers=headers,
                method="POST",
            )
            with opener(req, timeout=30) as resp:
                raw_json = resp.read().decode("utf-8")
            parsed = json.loads(raw_json)
            audio_b64 = parsed.get("audioContent")
            if not audio_b64 or not isinstance(audio_b64, str):
                raise AudioBuildError(
                    f"GCP TTS returned empty audioContent for {en_text!r}."
                )
            audio_bytes = base64.b64decode(audio_b64)
            if not audio_bytes:
                raise AudioBuildError(
                    f"GCP TTS decoded empty audio bytes for {en_text!r}."
                )
            return audio_bytes, "audio/wav"
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                detail = str(exc.reason)
            if exc.code in (400, 401, 403, 404):
                raise AudioBuildError(
                    f"GCP TTS HTTP {exc.code} for {en_text!r}: {detail}"
                ) from exc
            err = AudioBuildError(f"GCP TTS HTTP {exc.code} for {en_text!r}: {detail}")
            last_exc = err
            if attempt < MAX_RETRIES - 1 and (exc.code == 429 or 500 <= exc.code < 600):
                delay = _retry_delay_seconds(err, attempt)
                print(
                    f"[tts retry {attempt + 1}/{MAX_RETRIES - 1}] {en_text!r}: "
                    f"{err} (wait {delay:.1f}s)",
                    file=sys.stderr,
                    flush=True,
                )
                sleep_fn(delay)
                continue
            raise err from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < MAX_RETRIES - 1:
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
    tts_engine: str | None = None,
    credentials_file: Path | None = None,
    voice_map_file: Path | None = None,
    api_key_file: Path | None = None,
    model: str | None = None,
    voice: str | None = None,
    zh_voice: str | None = None,
    prompt_version: str | None = None,
    api_version: str | None = None,
    delay_sec: float | None = None,
) -> dict[str, Any]:
    env_engine = os.environ.get("TTS_ENGINE", "").strip().lower() or DEFAULT_TTS_ENGINE
    resolved_engine = (
        tts_engine if tts_engine is not None else env_engine
    ).strip().lower() or DEFAULT_TTS_ENGINE
    if resolved_engine not in SUPPORTED_TTS_ENGINES:
        raise AudioBuildError(
            f"Unsupported TTS engine {resolved_engine!r}; expected one of {SUPPORTED_TTS_ENGINES}."
        )

    env_creds = (
        os.environ.get("GCP_TTS_CREDENTIALS_FILE", "").strip()
        or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    )
    resolved_creds = (
        Path(credentials_file).expanduser()
        if credentials_file is not None
        else (Path(env_creds).expanduser() if env_creds else None)
    )
    env_voice_map = os.environ.get("TTS_VOICE_MAP_FILE", "").strip()
    resolved_voice_map = (
        Path(voice_map_file).expanduser()
        if voice_map_file is not None
        else (Path(env_voice_map).expanduser() if env_voice_map else None)
    )

    env_key_file = os.environ.get("GEMINI_API_KEY_FILE", "").strip()
    env_model = os.environ.get("GEMINI_TTS_MODEL", "").strip()
    env_voice = os.environ.get("GEMINI_TTS_VOICE", "").strip()
    env_zh_voice = os.environ.get("GCP_TTS_ZH_VOICE", "").strip()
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
    resolved_zh_voice = (zh_voice if zh_voice is not None else env_zh_voice).strip()
    resolved_prompt_ver = (
        prompt_version if prompt_version is not None else env_prompt_ver
    ).strip() or "v1"
    resolved_api_version = (
        api_version if api_version is not None else env_api_version
    ).strip() or DEFAULT_TTS_API_VERSION
    resolved_delay = max(0.0, float(delay_sec)) if delay_sec is not None else env_delay

    return {
        "tts_engine": resolved_engine,
        "credentials_file": resolved_creds,
        "voice_map_file": resolved_voice_map,
        "api_key_file": resolved_key_file,
        "model": resolved_model,
        "voice": resolved_voice,
        "zh_voice": resolved_zh_voice,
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
            elif pool["interaction_type"] in {"english_quest_v1", "chinese_quest_v1"}:
                payload = variant["payload"]
                _apply(payload["prompt_cue"])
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
    tts_engine: str | None = None,
    credentials_file: Path | None = None,
    voice_map_file: Path | None = None,
    api_key_file: Path | None = None,
    model: str | None = None,
    voice: str | None = None,
    zh_voice: str | None = None,
    include_zh_audio: bool = False,
    prompt_version: str | None = None,
    api_version: str | None = None,
    delay_sec: float | None = None,
    max_new: int | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Generate/cache all AOT audio .m4a files and return audio_manifest dict."""
    cfg = _resolve_tts_config(
        tts_engine=tts_engine,
        credentials_file=credentials_file,
        voice_map_file=voice_map_file,
        api_key_file=api_key_file,
        model=model,
        voice=voice,
        zh_voice=zh_voice,
        prompt_version=prompt_version,
        api_version=api_version,
        delay_sec=delay_sec,
    )
    vm_default_voice, vm_speaker_voices = _load_voice_map(cfg["voice_map_file"])
    cues = collect_audio_cues(expanded)
    resolved_cue_voices: dict[str, tuple[str, str]] = {
        asset_id: _resolve_cue_voice(
            cue,
            fallback_voice=cfg["voice"],
            default_voice=vm_default_voice,
            speaker_voices=vm_speaker_voices,
        )
        for asset_id, cue in cues.items()
    }
    zh_cues: dict[str, dict[str, Any]] = {}
    resolved_zh_voices: dict[str, tuple[str, str]] = {}
    if include_zh_audio:
        zh_vm_default, zh_vm_speakers = _load_zh_voice_map(cfg["voice_map_file"])
        zh_cues = collect_zh_audio_cues(expanded)
        resolved_zh_voices = {
            zk: _resolve_cue_voice(
                zc,
                fallback_voice=cfg["zh_voice"],
                default_voice=zh_vm_default,
                speaker_voices=zh_vm_speakers,
            )
            for zk, zc in zh_cues.items()
        }

    api_key = ""
    gcp_creds: Any | None = None
    if not mock_silence:
        if cfg["tts_engine"] == "gcp-tts":
            missing_voice_ids = [
                aid for aid, (v_name, _spk) in resolved_cue_voices.items() if not v_name
            ]
            if (not cues and not cfg["voice"] and not vm_default_voice) or missing_voice_ids:
                raise AudioBuildError(
                    "Voice name must be set via --voice / --tts-voice, --voice-map-file, "
                    "or GEMINI_TTS_VOICE when using --tts-engine gcp-tts."
                )
            if include_zh_audio:
                missing_zh = [zk for zk, (vn, _sp) in resolved_zh_voices.items() if not vn]
                if missing_zh:
                    raise AudioBuildError(
                        "Taiwan Mandarin voice must be configured via voice_map.zh_tw, "
                        "--tts-zh-voice / --zh-voice, or GCP_TTS_ZH_VOICE when using "
                        "--with-zh-audio with --tts-engine gcp-tts."
                    )
            gcp_creds = _load_gcp_credentials(cfg["credentials_file"])
        else:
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

    total_cues = len(cues)
    cache_dir.mkdir(parents=True, exist_ok=True)
    audio_out_dir = output_dir / "audio"
    audio_out_dir.mkdir(parents=True, exist_ok=True)

    manifest_files: dict[str, dict[str, Any]] = {}
    generated_new = 0
    cached_reused = 0
    remaining_uncached = 0
    live_requests = 0

    cache_model = "gcp-tts" if cfg["tts_engine"] == "gcp-tts" else (cfg["model"] or "unset")
    for idx, (asset_id, cue) in enumerate(sorted(cues.items()), start=1):
        en_text = str(cue["text"])
        cue_voice, resolved_speaker = resolved_cue_voices[asset_id]
        cache_key = compute_tts_cache_key(
            en_text,
            model=cache_model,
            voice=cue_voice or "unset",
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
                if cfg["tts_engine"] == "gcp-tts":
                    raw_bytes, mime_type = generate_gcp_tts_audio(
                        en_text,
                        voice=cue_voice,
                        locale=str(cue["locale"]),
                        credentials=gcp_creds,
                        sleep_fn=sleep_fn,
                    )
                else:
                    raw_bytes, mime_type = generate_gemini_tts_audio(
                        en_text,
                        api_key=api_key,
                        model=cfg["model"],
                        voice=cue_voice,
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
                        "voice": cue_voice,
                        "speaker_id": resolved_speaker,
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
            "voice": cue_voice,
            "speaker_id": resolved_speaker,
            "human_verified": human_verified,
        }

    _update_cue_durations(expanded, manifest_files)

    zh_manifest_files: dict[str, dict[str, Any]] = {}
    zh_generated_new = 0
    zh_cached_reused = 0
    zh_remaining_uncached = 0
    if include_zh_audio:
        zh_out_dir = audio_out_dir / "zh"
        zh_out_dir.mkdir(parents=True, exist_ok=True)
        total_zh = len(zh_cues)
        for z_idx, (zh_key, z_cue) in enumerate(sorted(zh_cues.items()), start=1):
            zh_text = str(z_cue["text"])
            z_voice, z_speaker = resolved_zh_voices[zh_key]
            z_cache_key = compute_tts_cache_key(
                zh_text,
                model=cache_model,
                voice=z_voice or "unset",
                prompt_version=cfg["prompt_version"],
                mock_silence=mock_silence,
                locale="cmn-TW",
                atempo=ZH_ATEMPO,
            )
            z_cached_m4a = cache_dir / f"{z_cache_key}.m4a"
            z_cached_meta = cache_dir / f"{z_cache_key}.json"
            z_verified = False
            if z_cached_m4a.is_file():
                z_duration_ms = probe_audio_duration_ms(z_cached_m4a, max_sec=MAX_ZH_AUDIO_SEC)
                if z_cached_meta.is_file():
                    try:
                        z_meta_obj = json.loads(z_cached_meta.read_text(encoding="utf-8"))
                        z_verified = bool(z_meta_obj.get("human_verified", False))
                    except (OSError, ValueError):
                        z_verified = False
                zh_cached_reused += 1
            else:
                if max_new is not None and (generated_new + zh_generated_new) >= max_new:
                    zh_remaining_uncached += 1
                    continue
                if mock_silence:
                    z_duration_ms = synthesize_mock_silence_m4a(
                        zh_text, z_cached_m4a, is_zh=True, max_sec=MAX_ZH_AUDIO_SEC
                    )
                else:
                    if live_requests > 0 and cfg["delay_sec"] > 0.0:
                        sleep_fn(cfg["delay_sec"])
                    if cfg["tts_engine"] == "gcp-tts":
                        z_raw, z_mime = generate_gcp_tts_audio(
                            zh_text,
                            voice=z_voice,
                            locale="cmn-TW",
                            credentials=gcp_creds,
                            sleep_fn=sleep_fn,
                        )
                    else:
                        z_raw, z_mime = generate_gemini_tts_audio(
                            zh_text,
                            api_key=api_key,
                            model=cfg["model"],
                            voice=z_voice,
                            prompt_version=cfg["prompt_version"],
                            api_version=cfg["api_version"],
                            sleep_fn=sleep_fn,
                        )
                    live_requests += 1
                    z_duration_ms = transcode_tts_to_m4a(
                        z_raw,
                        z_mime,
                        z_cached_m4a,
                        atempo=ZH_ATEMPO,
                        max_sec=MAX_ZH_AUDIO_SEC,
                    )
                zh_generated_new += 1
                z_cached_meta.write_text(
                    json.dumps(
                        {
                            "asset_id": zh_key,
                            "locale": "cmn-TW",
                            "text": zh_text,
                            "duration_ms": z_duration_ms,
                            "voice": z_voice,
                            "speaker_id": z_speaker,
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
                        f"[zh-tts {z_idx}/{total_zh}] generated {zh_key} ({z_duration_ms}ms)",
                        file=sys.stderr,
                        flush=True,
                    )

            z_bytes = z_cached_m4a.read_bytes()
            z_sha = hashlib.sha256(z_bytes).hexdigest()
            z_rel = f"audio/zh/{zh_key}.{z_sha[:8]}.m4a"
            shutil.copy2(z_cached_m4a, output_dir / z_rel)
            zh_manifest_files[zh_key] = {
                "file": z_rel,
                "sha256": z_sha,
                "duration_ms": z_duration_ms,
                "locale": "cmn-TW",
                "text": zh_text,
                "voice": z_voice,
                "speaker_id": z_speaker,
                "human_verified": z_verified,
            }

    audio_manifest = {
        "schema_version": "1.0",
        "mock_silence": mock_silence,
        "generated_new": generated_new + zh_generated_new,
        "cached_reused": cached_reused + zh_cached_reused,
        "remaining_uncached": remaining_uncached + zh_remaining_uncached,
        "files": manifest_files,
        "zh_files": zh_manifest_files,
        "zh_audio_count": len(zh_manifest_files),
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
    parser.add_argument(
        "--tts-engine",
        type=str,
        choices=list(SUPPORTED_TTS_ENGINES),
        default=None,
    )
    parser.add_argument("--credentials-file", type=Path, default=None)
    parser.add_argument("--voice-map-file", type=Path, default=None)
    parser.add_argument("--api-key-file", type=Path, default=None)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--voice", type=str, default=None)
    parser.add_argument("--zh-voice", type=str, default=None)
    parser.add_argument("--with-zh-audio", action="store_true")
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
        tts_engine=args.tts_engine,
        credentials_file=args.credentials_file,
        voice_map_file=args.voice_map_file,
        api_key_file=args.api_key_file,
        model=args.model,
        voice=args.voice,
        zh_voice=args.zh_voice,
        include_zh_audio=args.with_zh_audio,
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
