"""Unit tests for V1.8.0 Zhuyin toggle and AOT cmn-TW Mandarin audio pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services.content_loader import load_pack_version
from tests.conftest import login_parent, pair_device
from tools.build_audio_gemini import (
    EN_ATEMPO,
    ZH_ATEMPO,
    AudioBuildError,
    _load_zh_voice_map,
    build_audio_assets,
    collect_zh_audio_cues,
    compute_tts_cache_key,
)


def _mini_expanded() -> dict[str, Any]:
    return {
        "curriculum_graph": {
            "schema_version": "1.0",
            "stages": [
                {
                    "stage_id": "stg_zh_01",
                    "dispatch_beat_id": "beat_zh_01",
                    "slots": [{"slot_id": "slot_zh_01_01", "pool_ref": "pool_zh_01_01"}],
                }
            ],
        },
        "mission_dispatch": {
            "beat_zh_01": {
                "partner_id": "red_panda",
                "dispatch_cue": {
                    "audio": {"asset_id": "aud_disp_01", "locale": "en-US", "duration_ms": 800},
                    "transcript": {
                        "en": "Let us go!",
                        "zh_tw": {"plain": "我們出發吧！", "ivs": "我們出發吧！"},
                    },
                },
                "victory_cue": {
                    "audio": {"asset_id": "aud_vic_01", "locale": "en-US", "duration_ms": 800},
                    "transcript": {
                        "en": "Great job!",
                        "zh_tw": {"plain": "做得好！", "ivs": "做得好！"},
                    },
                },
            }
        },
        "pools": {
            "pool_zh_01_01": {
                "interaction_type": "chinese_quest_v1",
                "variants": [
                    {
                        "variant_id": "v_zh_001",
                        "story_panels": [],
                        "payload": {
                            "story_lines_zh": ["小貓熊站在左邊", "老鷹停在右邊"],
                            "question_zh": "把老鷹放哪格？",
                            "evidence_zh": "老鷹停在右邊。",
                            "prompt_cue": {
                                "audio": {
                                    "asset_id": "aud_zh_p1",
                                    "locale": "en-US",
                                    "duration_ms": 800,
                                },
                                "transcript": {
                                    "en": "Read and place.",
                                    "zh_tw": {"plain": "讀一讀放好。", "ivs": "讀一讀放好。"},
                                },
                            },
                            "closure_cue": {
                                "audio": {
                                    "asset_id": "aud_zh_c1",
                                    "locale": "en-US",
                                    "duration_ms": 800,
                                },
                                "transcript": {
                                    "en": "Try again.",
                                    "zh_tw": {"plain": "再看一次線索。", "ivs": "再看一次線索。"},
                                },
                            },
                        },
                    }
                ],
            }
        },
        "rule_feedback_catalog": {},
    }


def test_cache_key_preserves_en_us_and_isolates_cmn_tw() -> None:
    import hashlib

    en_text = "Look at the eagle."
    raw_expected = f"{en_text}|gcp-tts|test-voice|v1|atempo=0.85"
    expected_hash = hashlib.sha256(raw_expected.encode("utf-8")).hexdigest()
    assert (
        compute_tts_cache_key(
            en_text,
            model="gcp-tts",
            voice="test-voice",
            prompt_version="v1",
            locale="en-US",
            atempo=EN_ATEMPO,
        )
        == expected_hash
    )

    zh_key = compute_tts_cache_key(
        en_text,
        model="gcp-tts",
        voice="test-voice",
        prompt_version="v1",
        locale="cmn-TW",
        atempo=ZH_ATEMPO,
    )
    assert zh_key != expected_hash


def test_collect_zh_cues_and_voice_map_parsing(tmp_path: Path) -> None:
    expanded = _mini_expanded()
    zh_cues = collect_zh_audio_cues(expanded)
    assert "aud_disp_01" in zh_cues
    assert "aud_zh_p1" in zh_cues
    assert "zh_story_v_zh_001" in zh_cues
    assert "zh_evidence_v_zh_001" in zh_cues
    assert zh_cues["zh_story_v_zh_001"]["locale"] == "cmn-TW"
    assert "老鷹停在右邊" in zh_cues["zh_story_v_zh_001"]["text"]
    assert zh_cues["zh_story_v_zh_001"]["speaker_id"] == "red_panda"

    vm_path = tmp_path / "voice_map.json"
    vm_path.write_text(
        json.dumps(
            {
                "default_voice": "test-en-default",
                "speakers": {"narrator": "test-en-narrator"},
                "zh_tw": {
                    "default_voice": "test-zh-default",
                    "speakers": {"red_panda": "test-zh-panda"},
                },
            }
        ),
        encoding="utf-8",
    )
    d_voice, spk_map = _load_zh_voice_map(vm_path)
    assert d_voice == "test-zh-default"
    assert spk_map == {"red_panda": "test-zh-panda"}


def test_build_audio_assets_with_zh_and_missing_voice_guard(tmp_path: Path) -> None:
    expanded = _mini_expanded()
    out_dir = tmp_path / "out"
    cache_dir = tmp_path / "cache"
    manifest = build_audio_assets(
        expanded,
        output_dir=out_dir,
        cache_dir=cache_dir,
        mock_silence=True,
        include_zh_audio=True,
    )
    assert manifest["zh_audio_count"] >= 4
    assert "zh_story_v_zh_001" in manifest["zh_files"]
    story_rel = manifest["zh_files"]["zh_story_v_zh_001"]["file"]
    assert story_rel.startswith("audio/zh/zh_story_v_zh_001.")
    assert (out_dir / story_rel).is_file()

    # Without include_zh_audio, backward compatible empty zh_files
    out_en = tmp_path / "out_en"
    manifest_en = build_audio_assets(
        expanded,
        output_dir=out_en,
        cache_dir=cache_dir,
        mock_silence=True,
        include_zh_audio=False,
    )
    assert manifest_en["zh_audio_count"] == 0
    assert manifest_en["zh_files"] == {}

    # Live gcp-tts with --with-zh-audio requires configured zh voice
    sa_path = tmp_path / "fake_sa.json"
    sa_path.write_text("{}", encoding="utf-8")
    vm_path = tmp_path / "en_only_vm.json"
    vm_path.write_text(json.dumps({"default_voice": "test-en-voice"}), encoding="utf-8")
    with pytest.raises(AudioBuildError, match="Taiwan Mandarin voice"):
        build_audio_assets(
            expanded,
            output_dir=tmp_path / "out_fail",
            cache_dir=cache_dir,
            mock_silence=False,
            tts_engine="gcp-tts",
            credentials_file=sa_path,
            voice_map_file=vm_path,
            include_zh_audio=True,
        )


def test_zhuyin_and_zh_speech_settings_and_per_child_overrides(client: TestClient) -> None:
    pair_device(client)
    login_parent(client)

    # Set global defaults: Zhuyin off, zh speech on_tap
    r_set = client.post(
        "/api/v1/parent/settings",
        json={"show_zhuyin": False, "zh_speech_mode": "on_tap"},
    )
    assert r_set.status_code == 200
    assert r_set.json()["settings"]["show_zhuyin"] is False
    assert r_set.json()["settings"]["zh_speech_mode"] == "on_tap"

    # Override twin_b to keep Zhuyin ON and auto speech
    r_ovr = client.patch(
        "/api/v1/parent/profiles/twin_b",
        json={"show_zhuyin_override": "on", "zh_speech_mode_override": "auto"},
    )
    assert r_ovr.status_code == 200
    assert r_ovr.json()["show_zhuyin_override"] == "on"
    assert r_ovr.json()["zh_speech_mode_override"] == "auto"

    # GET /api/v1/profiles reflects resolved prefs per child
    profs = {p["profile_id"]: p for p in client.get("/api/v1/profiles").json()["profiles"]}
    assert profs["twin_a"]["show_zhuyin"] is False
    assert profs["twin_a"]["zh_speech_mode"] == "on_tap"
    assert profs["twin_b"]["show_zhuyin"] is True
    assert profs["twin_b"]["zh_speech_mode"] == "auto"

    # POST /api/v1/sessions/start returns display_prefs
    sa = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": "twin_a", "login_method": "fallback_tap"},
    ).json()
    assert sa["display_prefs"]["show_zhuyin"] is False
    assert sa["display_prefs"]["zh_speech_mode"] == "on_tap"

    sb = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": "twin_b", "login_method": "fallback_tap"},
    ).json()
    assert sb["display_prefs"]["show_zhuyin"] is True
    assert sb["display_prefs"]["zh_speech_mode"] == "auto"

    # Overview exposes zh_audio_assets_count
    ov = client.get("/api/v1/parent/overview").json()
    assert "zh_audio_assets_count" in ov["system_health"]
    assert isinstance(ov["system_health"]["zh_audio_assets_count"], int)


def test_fast_pack_with_zh_audio_passes_integrity_check(tmp_path: Path) -> None:
    from tests.conftest import build_fast_v15_test_pack

    active_ptr = build_fast_v15_test_pack(
        tmp_path / "packs", version="v1.8.0-test", include_zh_audio=True
    )
    assert active_ptr.is_file()
    loaded = load_pack_version(tmp_path / "packs" / "v1.8.0-test")
    assert loaded.audio_manifest["zh_audio_count"] > 0
    assert "audio/zh/shared_mock_zh.m4a" in loaded.manifest.files_sha256
