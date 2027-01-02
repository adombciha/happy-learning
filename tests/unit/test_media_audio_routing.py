"""Unit tests for multi-locale audio routing in web/js/media_controller.js."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MEDIA_JS_URL = (REPO_ROOT / "web" / "js" / "media_controller.js").as_uri()


def _run_node_media_routing(script_body: str) -> dict[str, Any]:
    harness = f"""
import assert from "node:assert/strict";

const fetchedUrls = [];

class FakeGainNode {{
  constructor() {{
    this.gain = {{ value: 1 }};
  }}
  connect() {{}}
  disconnect() {{}}
}}

class FakeBufferSource {{
  constructor() {{
    this.buffer = null;
    this.onended = null;
  }}
  connect() {{}}
  disconnect() {{}}
  start() {{}}
  stop() {{}}
}}

class FakeAudioContext {{
  constructor() {{
    this.state = "running";
    this.destination = {{ kind: "destination" }};
  }}
  async resume() {{}}
  async decodeAudioData(arrBuf) {{
    return {{ duration: 0.25, byteLength: arrBuf.byteLength }};
  }}
  createBufferSource() {{
    return new FakeBufferSource();
  }}
  createGain() {{
    return new FakeGainNode();
  }}
}}

globalThis.AudioContext = FakeAudioContext;
globalThis.fetch = async (url) => {{
  fetchedUrls.push(String(url));
  return {{
    ok: true,
    status: 200,
    async arrayBuffer() {{
      return new ArrayBuffer(16);
    }},
  }};
}};

const mod = await import({json.dumps(MEDIA_JS_URL)});
{script_body}
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout.strip())


def test_resolve_audio_file_multi_locale_and_legacy_fallbacks() -> None:
    res = _run_node_media_routing(
        """
const { resolveAudioFile } = mod;
assert.equal(typeof resolveAudioFile, "function");

const manifest = {
  files: {
    aud_1: { file: "audio/aud_1.m4a", locale: "en-US" },
    aud_legacy_only: { file: "audio/aud_legacy.m4a", locale: "en-US" },
  },
  zh_files: {
    aud_1: { file: "audio/zh/aud_1.m4a", locale: "cmn-TW" },
    zh_story_v1: { file: "audio/zh/zh_story_v1.m4a", locale: "cmn-TW" },
  },
  locales: {
    "en-US": {
      aud_1: { file: "audio/en/aud_1_override.m4a", locale: "en-US" },
    },
    "ja-JP": {
      aud_1: { file: "audio/ja/aud_1.m4a", locale: "ja-JP" },
    },
  },
};

// 1. locales[targetAudioLocale] takes precedence over legacy files/zh_files
const enOverride = resolveAudioFile("aud_1", "en-US", manifest);
assert.deepEqual(enOverride, {
  locale: "en-US",
  entry: { file: "audio/en/aud_1_override.m4a", locale: "en-US" },
});

// 2. Legacy files fallback for en-US
const enLegacy = resolveAudioFile("aud_legacy_only", "en-US", manifest);
assert.deepEqual(enLegacy, {
  locale: "en-US",
  entry: { file: "audio/aud_legacy.m4a", locale: "en-US" },
});

// 3. Legacy zh_files fallback for cmn-TW
const zhLegacy = resolveAudioFile("zh_story_v1", "cmn-TW", manifest);
assert.deepEqual(zhLegacy, {
  locale: "cmn-TW",
  entry: { file: "audio/zh/zh_story_v1.m4a", locale: "cmn-TW" },
});

// 4. Future locale lookup (ja-JP) works via audioManifest.locales["ja-JP"]
const jaEntry = resolveAudioFile("aud_1", "ja-JP", manifest);
assert.deepEqual(jaEntry, {
  locale: "ja-JP",
  entry: { file: "audio/ja/aud_1.m4a", locale: "ja-JP" },
});

// 5. Missing entry in future locale does NOT accidentally leak legacy en-US/cmn-TW
assert.equal(resolveAudioFile("aud_legacy_only", "ja-JP", manifest), null);
assert.equal(resolveAudioFile("aud_missing", "en-US", manifest), null);
assert.equal(resolveAudioFile("aud_1", null, manifest), null);

console.log(JSON.stringify({ ok: true }));
"""
    )
    assert res["ok"] is True


def test_resolve_cue_playback_plan_all_7_matrix_rows() -> None:
    res = _run_node_media_routing(
        """
const { resolveCuePlaybackPlan } = mod;
assert.equal(typeof resolveCuePlaybackPlan, "function");

const langs = {
  "zh-TW-bpmf": { code: "zh-TW-bpmf", show_zhuyin: true, allow_zh_story_audio: true },
  "zh-TW": { code: "zh-TW", show_zhuyin: false, allow_zh_story_audio: true },
  "en-US": { code: "en-US", show_zhuyin: false, allow_zh_story_audio: false },
};

const voices = {
  "en-US": {
    code: "en-US",
    primary_audio_locale: "en-US",
    secondary_audio_locale: null,
    secondary_trigger: "none",
    fallback_audio_locale: null,
  },
  "cmn-TW": {
    code: "cmn-TW",
    primary_audio_locale: "cmn-TW",
    secondary_audio_locale: null,
    secondary_trigger: "none",
    fallback_audio_locale: "en-US",
  },
  "en-US+cmn-TW-tap": {
    code: "en-US+cmn-TW-tap",
    primary_audio_locale: "en-US",
    secondary_audio_locale: "cmn-TW",
    secondary_trigger: "on_tap",
    fallback_audio_locale: null,
  },
  "en-US+cmn-TW-auto": {
    code: "en-US+cmn-TW-auto",
    primary_audio_locale: "en-US",
    secondary_audio_locale: "cmn-TW",
    secondary_trigger: "auto",
    fallback_audio_locale: null,
  },
  "off": {
    code: "off",
    primary_audio_locale: null,
    secondary_audio_locale: null,
    secondary_trigger: "none",
    fallback_audio_locale: null,
  },
};

const manifest = {
  files: {
    aud_p1: { file: "audio/aud_p1.m4a" },
    aud_en_only: { file: "audio/aud_en_only.m4a" },
  },
  zh_files: {
    aud_p1: { file: "audio/zh/aud_p1.m4a" },
    zh_story_var1: { file: "audio/zh/zh_story_var1.m4a" },
    zh_evidence_var1: { file: "audio/zh/zh_evidence_var1.m4a" },
  },
};

const cue = { audio: { asset_id: "aud_p1", locale: "en-US", duration_ms: 800 } };

// Matrix Row 1: voice === "off" -> zero audio & zero preloads regardless of lang/interaction
for (const lCode of ["zh-TW-bpmf", "zh-TW", "en-US"]) {
  for (const itype of ["english_quest_v1", "chinese_quest_v1", "two_lock_math_v1"]) {
    const plan = resolveCuePlaybackPlan({
      cue,
      voiceMeta: voices.off,
      langMeta: langs[lCode],
      interactionType: itype,
      variantId: "var1",
      audioManifest: manifest,
    });
    assert.equal(plan.primaryKey, null);
    assert.equal(plan.primaryLocale, null);
    assert.equal(plan.secondaryKey, null);
    assert.equal(plan.secondaryLocale, null);
    assert.equal(plan.secondaryTrigger, "none");
    assert.equal(plan.preloadEn, false);
    assert.equal(plan.preloadZh, false);
  }
}

// Matrix Row 2: english_quest_v1 + cmn-TW -> target audio locked to en-US, no Chinese auto-chain
{
  const plan = resolveCuePlaybackPlan({
    cue,
    voiceMeta: voices["cmn-TW"],
    langMeta: langs["zh-TW-bpmf"],
    interactionType: "english_quest_v1",
    variantId: "var_eq",
    audioManifest: manifest,
  });
  assert.equal(plan.primaryLocale, "en-US");
  assert.equal(plan.primaryKey, "aud_p1");
  assert.equal(plan.secondaryTrigger, "none");
}

// Matrix Row 3: english_quest_v1 + en-US+cmn-TW-tap / auto -> primary en-US, secondary cmn-TW
for (const vCode of ["en-US+cmn-TW-tap", "en-US+cmn-TW-auto"]) {
  const plan = resolveCuePlaybackPlan({
    cue,
    voiceMeta: voices[vCode],
    langMeta: langs["en-US"],
    interactionType: "english_quest_v1",
    variantId: "var_eq",
    audioManifest: manifest,
  });
  assert.equal(plan.primaryLocale, "en-US");
  assert.equal(plan.primaryKey, "aud_p1");
  assert.equal(plan.secondaryLocale, "cmn-TW");
  assert.equal(plan.secondaryKey, "aud_p1");
  assert.equal(plan.secondaryTrigger, voices[vCode].secondary_trigger);
}

// Matrix Row 4: chinese_quest_v1 + allow_zh_story_audio=true + cmn-TW -> zh_story_ / zh_evidence_
for (const [isClosure, expectedKey] of [[false, "zh_story_var1"], [true, "zh_evidence_var1"]]) {
  const plan = resolveCuePlaybackPlan({
    cue,
    voiceMeta: voices["cmn-TW"],
    langMeta: langs["zh-TW"],
    interactionType: "chinese_quest_v1",
    variantId: "var1",
    isClosure,
    audioManifest: manifest,
  });
  assert.equal(plan.primaryLocale, "cmn-TW");
  assert.equal(plan.primaryKey, expectedKey);
  assert.equal(plan.secondaryTrigger, "none");
}

// Matrix Row 5: chinese_quest_v1 + allow_zh_story_audio=true + dual voice
for (const vCode of ["en-US+cmn-TW-tap", "en-US+cmn-TW-auto"]) {
  for (const [isClosure, expectedKey] of [[false, "zh_story_var1"], [true, "zh_evidence_var1"]]) {
    const plan = resolveCuePlaybackPlan({
      cue,
      voiceMeta: voices[vCode],
      langMeta: langs["zh-TW-bpmf"],
      interactionType: "chinese_quest_v1",
      variantId: "var1",
      isClosure,
      audioManifest: manifest,
    });
    assert.equal(plan.primaryLocale, "en-US");
    assert.equal(plan.primaryKey, "aud_p1");
    assert.equal(plan.secondaryLocale, "cmn-TW");
    assert.equal(plan.secondaryKey, expectedKey);
    assert.equal(plan.secondaryTrigger, voices[vCode].secondary_trigger);
  }
}

// Matrix Row 6: chinese_quest_v1 + allow_zh_story_audio=false -> block zh_story_*/evidence_*
{
  const planCmn = resolveCuePlaybackPlan({
    cue,
    voiceMeta: voices["cmn-TW"],
    langMeta: langs["en-US"],
    interactionType: "chinese_quest_v1",
    variantId: "var1",
    isClosure: true,
    audioManifest: manifest,
  });
  assert.equal(planCmn.primaryLocale, "cmn-TW");
  assert.equal(planCmn.primaryKey, "aud_p1");
  assert.notEqual(planCmn.primaryKey, "zh_evidence_var1");
  assert.equal(planCmn.secondaryTrigger, "none");

  for (const vCode of ["en-US", "en-US+cmn-TW-tap", "en-US+cmn-TW-auto"]) {
    const planEn = resolveCuePlaybackPlan({
      cue,
      voiceMeta: voices[vCode],
      langMeta: langs["en-US"],
      interactionType: "chinese_quest_v1",
      variantId: "var1",
      isClosure: false,
      audioManifest: manifest,
    });
    assert.equal(planEn.primaryLocale, "en-US");
    assert.equal(planEn.primaryKey, "aud_p1");
    assert.equal(planEn.secondaryKey, null);
    assert.equal(planEn.secondaryTrigger, "none");
  }
}

// Matrix Row 7: Standard interaction types + fallback_audio_locale when cmn-TW missing
for (const itype of ["two_lock_math_v1", "micro_comic_v1", "tower_hanoi_v1", "mission_dispatch"]) {
  const planZh = resolveCuePlaybackPlan({
    cue,
    voiceMeta: voices["cmn-TW"],
    langMeta: langs["en-US"],
    interactionType: itype,
    variantId: "var_std",
    audioManifest: manifest,
  });
  assert.equal(planZh.primaryLocale, "cmn-TW");
  assert.equal(planZh.primaryKey, "aud_p1");

  const planFallback = resolveCuePlaybackPlan({
    cue: { audio: { asset_id: "aud_en_only", locale: "en-US", duration_ms: 800 } },
    voiceMeta: voices["cmn-TW"],
    langMeta: langs["en-US"],
    interactionType: itype,
    variantId: "var_std",
    audioManifest: manifest,
  });
  assert.equal(planFallback.primaryLocale, "en-US");
  assert.equal(planFallback.primaryKey, "aud_en_only");

  const planDual = resolveCuePlaybackPlan({
    cue,
    voiceMeta: voices["en-US+cmn-TW-tap"],
    langMeta: langs["zh-TW"],
    interactionType: itype,
    variantId: "var_std",
    audioManifest: manifest,
  });
  assert.equal(planDual.primaryLocale, "en-US");
  assert.equal(planDual.primaryKey, "aud_p1");
  assert.equal(planDual.secondaryLocale, "cmn-TW");
  assert.equal(planDual.secondaryKey, "aud_p1");
  assert.equal(planDual.secondaryTrigger, "on_tap");
}

console.log(JSON.stringify({ ok: true }));
"""
    )
    assert res["ok"] is True


def test_media_controller_preload_respects_voice_off_and_allow_zh_story_audio() -> None:
    res = _run_node_media_routing(
        """
const { MediaController } = mod;

const audioManifest = {
  files: {
    aud_p1: { file: "audio/aud_p1.m4a" },
  },
  zh_files: {
    aud_p1: { file: "audio/zh/aud_p1.m4a" },
    zh_story_var1: { file: "audio/zh/zh_story_var1.m4a" },
    zh_evidence_var1: { file: "audio/zh/zh_evidence_var1.m4a" },
  },
};

const stageData = {
  stage_id: "stg_zh_01",
  slots: [
    {
      slot_id: "slot_1",
      interaction_type: "chinese_quest_v1",
      variant: {
        variant_id: "var1",
        interaction_type: "chinese_quest_v1",
        story_panels: [],
        payload: {
          prompt_cue: { audio: { asset_id: "aud_p1", locale: "en-US", duration_ms: 800 } },
        },
      },
    },
  ],
};

// 1. voice === "off": zero .m4a fetches
const mcOff = new MediaController();
fetchedUrls.length = 0;
await mcOff.preloadStageAudio(stageData, audioManifest, {
  packVersion: "v1.9.0",
  voiceMeta: {
    code: "off",
    primary_audio_locale: null,
    secondary_audio_locale: null,
    secondary_trigger: "none",
  },
  langMeta: { code: "zh-TW-bpmf", allow_zh_story_audio: true },
});
assert.equal(fetchedUrls.length, 0);

// 2. en-US language (allow_zh_story_audio: false) + en-US+cmn-TW-auto:
//    MUST NOT fetch zh_story_var1 or zh_evidence_var1!
const mcEn = new MediaController();
fetchedUrls.length = 0;
await mcEn.preloadStageAudio(stageData, audioManifest, {
  packVersion: "v1.9.0",
  voiceMeta: {
    code: "en-US+cmn-TW-auto",
    primary_audio_locale: "en-US",
    secondary_audio_locale: "cmn-TW",
    secondary_trigger: "auto",
  },
  langMeta: { code: "en-US", allow_zh_story_audio: false },
});
assert.equal(
  fetchedUrls.some((u) => u.includes("zh_story_") || u.includes("zh_evidence_")),
  false
);

// 3. zh-TW language (allow_zh_story_audio: true) + cmn-TW:
//    DOES fetch zh_story_var1 / zh_evidence_var1
const mcZh = new MediaController();
fetchedUrls.length = 0;
await mcZh.preloadStageAudio(stageData, audioManifest, {
  packVersion: "v1.9.0",
  voiceMeta: {
    code: "cmn-TW",
    primary_audio_locale: "cmn-TW",
    secondary_audio_locale: null,
    secondary_trigger: "none",
  },
  langMeta: { code: "zh-TW", allow_zh_story_audio: true },
});
assert.equal(
  fetchedUrls.some((u) => u.includes("zh_story_var1")),
  true
);

console.log(JSON.stringify({ ok: true }));
"""
    )
    assert res["ok"] is True
