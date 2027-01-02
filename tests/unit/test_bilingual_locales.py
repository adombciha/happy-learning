"""Unit & black-box tests for capability-driven web/locales, i18n.js, and locale routes."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import login_parent, pair_device

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCALES_DIR = REPO_ROOT / "web" / "locales"
I18N_JS_URL = (REPO_ROOT / "web" / "js" / "i18n.js").as_uri()

PLURAL_CATEGORIES = frozenset({"zero", "one", "two", "few", "many", "other"})
PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3100-\u312f]")
FORBIDDEN_CHILD_WORDS = ("錯題", "弱項", "補救", "表情分析", "困惑")
VISION_FEEDBACK_CODES = (
    "touch_only_mode",
    "detection_busy",
    "gesture_model_missing",
    "low_light",
    "face_or_hand_missing",
    "action_matched",
    "nod_progress",
    "nod_prompt",
    "shake_progress",
    "shake_prompt",
    "hold_progress",
    "action_prompt",
)


def _flatten_dict(obj: Any, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.update(_flatten_dict(v, full))
            elif isinstance(v, str):
                out[full] = v
            else:
                raise AssertionError(f"Unexpected non-dict/non-str locale value at {full}: {v!r}")
    return out


def _group_plural_keys(flat: dict[str, str]) -> dict[str, dict[str, str]]:
    """Group plural variants (`foo.one`, `foo.other`) under `foo`, preserving non-plural keys."""
    grouped: dict[str, dict[str, str]] = {}
    for key, val in flat.items():
        if "." in key:
            base, suffix = key.rsplit(".", 1)
            if suffix in PLURAL_CATEGORIES:
                grouped.setdefault(base, {})[suffix] = val
                continue
        grouped.setdefault(key, {})["_exact"] = val
    return grouped


def _run_node_i18n(script_body: str) -> dict[str, Any]:
    harness = f"""
import assert from "node:assert/strict";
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


def test_locales_index_capability_flags_and_fallbacks() -> None:
    index_path = LOCALES_DIR / "index.json"
    assert index_path.is_file(), "web/locales/index.json must exist"
    manifest = json.loads(index_path.read_text(encoding="utf-8"))

    assert manifest["schema_version"] == 1
    assert manifest["default_language"] == "zh-TW-bpmf"
    assert manifest["default_voice"] == "en-US"

    languages = manifest["languages"]
    voices = manifest["voices"]
    lang_codes = [entry["code"] for entry in languages]
    voice_codes = [entry["code"] for entry in voices]
    assert len(lang_codes) == len(set(lang_codes)), "Language codes must be unique"
    assert len(voice_codes) == len(set(voice_codes)), "Voice codes must be unique"
    assert manifest["default_language"] in lang_codes
    assert manifest["default_voice"] in voice_codes

    by_lang = {entry["code"]: entry for entry in languages}
    assert {"zh-TW-bpmf", "zh-TW", "en-US"}.issubset(by_lang)

    # Pure-Chinese display under zh-TW-bpmf & zh-TW: show_en_subtitle MUST be False on BOTH
    assert by_lang["zh-TW-bpmf"]["show_en_subtitle"] is False
    assert by_lang["zh-TW"]["show_en_subtitle"] is False
    assert by_lang["en-US"]["show_en_subtitle"] is True

    assert by_lang["zh-TW-bpmf"]["show_zhuyin"] is True
    assert by_lang["zh-TW"]["show_zhuyin"] is False
    assert by_lang["en-US"]["show_zhuyin"] is False

    assert by_lang["zh-TW-bpmf"]["hide_zh_hints"] is False
    assert by_lang["zh-TW"]["hide_zh_hints"] is False
    assert by_lang["en-US"]["hide_zh_hints"] is True

    assert by_lang["zh-TW-bpmf"]["allow_zh_story_audio"] is True
    assert by_lang["zh-TW"]["allow_zh_story_audio"] is True
    assert by_lang["en-US"]["allow_zh_story_audio"] is False

    assert by_lang["zh-TW-bpmf"]["writing_mode"] == "vertical-zh"
    assert by_lang["zh-TW"]["writing_mode"] == "vertical-zh"
    assert by_lang["en-US"]["writing_mode"] == "horizontal"
    assert by_lang["zh-TW-bpmf"]["is_default"] is True

    # Validate resource_file, optional content_overlay_file, and cycle-free fallback chains
    locales_root = LOCALES_DIR.resolve()
    for code, entry in by_lang.items():
        res_path = (locales_root / entry["resource_file"]).resolve()
        assert locales_root in res_path.parents and res_path.is_file(), (
            f"Missing resource_file for {code}: {entry['resource_file']}"
        )
        overlay = entry.get("content_overlay_file")
        if overlay is not None:
            ov_path = (locales_root / overlay).resolve()
            assert locales_root in ov_path.parents and ov_path.is_file()

        seen: set[str] = {code}
        cur = entry.get("fallback_language")
        while cur is not None:
            assert cur in by_lang, f"Unknown fallback_language {cur!r} from {code}"
            assert cur not in seen, f"Cycle detected in fallback_language chain at {cur!r}"
            seen.add(cur)
            cur = by_lang[cur].get("fallback_language")

    by_voice = {entry["code"]: entry for entry in voices}
    assert set(by_voice) == {
        "en-US",
        "cmn-TW",
        "en-US+cmn-TW-tap",
        "en-US+cmn-TW-auto",
        "off",
    }
    assert by_voice["en-US"]["is_default"] is True
    assert by_voice["en-US"]["primary_audio_locale"] == "en-US"
    assert by_voice["en-US"]["secondary_trigger"] == "none"
    assert by_voice["cmn-TW"]["primary_audio_locale"] == "cmn-TW"
    assert by_voice["cmn-TW"]["secondary_trigger"] == "none"
    assert by_voice["cmn-TW"]["fallback_audio_locale"] == "en-US"
    assert by_voice["en-US+cmn-TW-tap"]["secondary_trigger"] == "on_tap"
    assert by_voice["en-US+cmn-TW-tap"]["secondary_audio_locale"] == "cmn-TW"
    assert by_voice["en-US+cmn-TW-auto"]["secondary_trigger"] == "auto"
    assert by_voice["en-US+cmn-TW-auto"]["secondary_audio_locale"] == "cmn-TW"
    assert by_voice["off"]["primary_audio_locale"] is None
    assert by_voice["off"]["secondary_trigger"] == "none"


def test_locale_dictionary_key_placeholder_symmetry_and_guardrails() -> None:
    manifest = json.loads((LOCALES_DIR / "index.json").read_text(encoding="utf-8"))
    resource_files = sorted({entry["resource_file"] for entry in manifest["languages"]})
    assert len(resource_files) >= 2

    dicts: dict[str, dict[str, str]] = {}
    grouped: dict[str, dict[str, dict[str, str]]] = {}
    for rel in resource_files:
        raw = json.loads((LOCALES_DIR / rel).read_text(encoding="utf-8"))
        flat = _flatten_dict(raw)
        dicts[rel] = flat
        grouped[rel] = _group_plural_keys(flat)

    ref_file = manifest["languages"][0]["resource_file"]
    ref_grouped = grouped[ref_file]
    ref_keys = set(ref_grouped.keys())

    for rel, grp in grouped.items():
        assert set(grp.keys()) == ref_keys, (
            f"Key mismatch between {ref_file} and {rel}: "
            f"missing={sorted(ref_keys - set(grp.keys()))[:10]}, "
            f"extra={sorted(set(grp.keys()) - ref_keys)[:10]}"
        )
        for base_key in sorted(ref_keys):
            ref_variants = ref_grouped[base_key]
            cur_variants = grp[base_key]
            # Require at least one variant in each and identical {var} placeholder sets
            ref_placeholders = {
                tuple(sorted(PLACEHOLDER_RE.findall(txt))) for txt in ref_variants.values()
            }
            cur_placeholders = {
                tuple(sorted(PLACEHOLDER_RE.findall(txt))) for txt in cur_variants.values()
            }
            assert ref_placeholders == cur_placeholders, (
                f"Placeholder mismatch at {base_key} ({ref_file} vs {rel}): "
                f"{ref_placeholders} != {cur_placeholders}"
            )
            for variant_val in cur_variants.values():
                assert variant_val.strip() != "", f"Empty translation at {rel}:{base_key}"

    # Verify all 12 vision_feedback keys exist in every dictionary
    for rel, flat in dicts.items():
        for code in VISION_FEEDBACK_CODES:
            assert f"vision_feedback.{code}" in flat, (
                f"Missing vision_feedback.{code} in {rel}"
            )

    # Verify en-US dictionary contains zero CJK characters
    en_res = next(e["resource_file"] for e in manifest["languages"] if e["code"] == "en-US")
    for k, val in dicts[en_res].items():
        assert not CJK_RE.search(val), f"Unexpected CJK character in {en_res} at {k}: {val!r}"

    # zh-TW.json E2E wording & non-spoiling guardrails
    zh_res = next(e["resource_file"] for e in manifest["languages"] if e["code"] == "zh-TW")
    zh_flat = dicts[zh_res]
    parent_vals = [v for k, v in zh_flat.items() if k.startswith("parent.")]
    assert any("靜音模式" in v for v in parent_vals), "parent must keep '靜音模式' for E2E"
    locker_vals = [v for k, v in zh_flat.items() if k.startswith("gear_locker.")]
    assert any("禮盒" in v for v in locker_vals), "gear_locker must keep '禮盒' for E2E"
    secret_vals = [v for k, v in zh_flat.items() if k.startswith("secret_base.")]
    for val in secret_vals:
        assert "連續" not in val and "歸零" not in val, (
            f"secret_base must not contain guilt wording ('連續'/'歸零'): {val!r}"
        )

    for rel, flat in dicts.items():
        for k, val in flat.items():
            if k.startswith("parent."):
                continue
            for bad in FORBIDDEN_CHILD_WORDS:
                assert bad not in val, f"Forbidden child word {bad!r} in {rel}:{k}: {val!r}"
        # L0 non-spoiling English Quest prompts must exist and never reveal {target_en}
        for mode_key in (
            "encounter.english_quest.prompt_listen_picture",
            "encounter.english_quest.prompt_phonics_letter",
            "encounter.english_quest.prompt_sentence_scene",
        ):
            assert mode_key in flat, f"Missing non-spoiling prompt key {mode_key} in {rel}"
            assert "{target_en}" not in flat[mode_key]


def test_locales_api_and_static_routes(client: TestClient) -> None:
    # Unauthenticated GET /api/v1/locales
    r_loc = client.get("/api/v1/locales")
    assert r_loc.status_code == 200, r_loc.text
    payload = r_loc.json()
    assert payload["schema_version"] == 1
    assert payload["default_language"] == "zh-TW-bpmf"
    assert payload["default_voice"] == "en-US"
    assert payload["active_global_language"] == "zh-TW-bpmf"
    assert payload["active_global_voice"] == "en-US"
    assert any(lang["code"] == "en-US" for lang in payload["languages"])
    assert any(v["code"] == "cmn-TW" for v in payload["voices"])

    # Unauthenticated GET /locales/<file>
    r_idx = client.get("/locales/index.json")
    assert r_idx.status_code == 200
    assert "application/json" in r_idx.headers.get("content-type", "")
    assert "no-cache" in r_idx.headers.get("cache-control", "")

    for lang in payload["languages"]:
        r_res = client.get(f"/locales/{lang['resource_file']}")
        assert r_res.status_code == 200
        assert "application/json" in r_res.headers.get("content-type", "")
        assert "no-cache" in r_res.headers.get("cache-control", "")

    # Path traversal & missing files must return 404
    for bad_path in (
        "/locales/../index.html",
        "/locales/%2e%2e/app/main.py",
        "/locales/../../etc/passwd",
        "/locales/nonexistent_locale.json",
    ):
        r_bad = client.get(bad_path)
        assert r_bad.status_code == 404, f"Expected 404 for {bad_path}, got {r_bad.status_code}"

    # Parent settings update reflects in /api/v1/locales active_global_*
    pair_device(client)
    login_parent(client)
    r_set = client.post(
        "/api/v1/parent/settings",
        json={"ui_language": "en-US", "voice_locale": "cmn-TW"},
    )
    assert r_set.status_code == 200, r_set.text
    r_loc2 = client.get("/api/v1/locales")
    assert r_loc2.status_code == 200
    assert r_loc2.json()["active_global_language"] == "en-US"
    assert r_loc2.json()["active_global_voice"] == "cmn-TW"


def test_i18n_js_3_tier_pick_localized_plural_cycle_guard_and_dom_safety() -> None:
    res = _run_node_i18n(
        f"""
// 1. Minimal DOM-stub & uninitialized safety BEFORE loadLocales()
globalThis.document = {{}};
const i18n = await import({json.dumps(I18N_JS_URL)});

assert.equal(typeof i18n.t("common.confirm"), "string");
assert.equal(typeof i18n.formatNumber(1234), "string");
assert.equal(typeof i18n.formatDate(new Date(1700000000000)), "string");
assert.equal(i18n.pickLocalized({{ title_zh: "你好", title_en: "Hello" }}, "title"), "你好");
i18n.applyDocumentLocale(); // Must NOT throw when documentElement/body are absent

// 2. Full DOM stub + mock 3rd-lang overlay + RTL + fallback cycle + Intl.PluralRules
const docEl = {{ lang: "", dir: "" }};
const bodyEl = {{ dataset: {{}} }};
globalThis.document = {{ documentElement: docEl, body: bodyEl }};

const mockManifest = {{
  schema_version: 1,
  default_language: "zh-TW-bpmf",
  default_voice: "en-US",
  languages: [
    {{
      code: "zh-TW-bpmf",
      base_locale: "zh-TW",
      label: "繁體中文（注音）",
      short_label: "注音",
      html_lang: "zh-Hant-TW",
      dir: "ltr",
      writing_mode: "vertical-zh",
      show_zhuyin: true,
      show_en_subtitle: false,
      hide_zh_hints: false,
      allow_zh_story_audio: true,
      fallback_language: null,
      resource_file: "zh-TW.json",
      content_overlay_file: null,
      is_default: true,
    }},
    {{
      code: "en-US",
      base_locale: "en-US",
      label: "English (US)",
      short_label: "EN",
      html_lang: "en-US",
      dir: "ltr",
      writing_mode: "horizontal",
      show_zhuyin: false,
      show_en_subtitle: true,
      hide_zh_hints: true,
      allow_zh_story_audio: false,
      fallback_language: "cyc-B",
      resource_file: "en-US.json",
      content_overlay_file: null,
      is_default: false,
    }},
    {{
      code: "ar-SA",
      base_locale: "ar-SA",
      label: "العربية",
      short_label: "AR",
      html_lang: "ar-SA",
      dir: "rtl",
      writing_mode: "horizontal",
      show_zhuyin: false,
      show_en_subtitle: true,
      hide_zh_hints: true,
      allow_zh_story_audio: false,
      fallback_language: "en-US",
      resource_file: "ar-SA.json",
      content_overlay_file: "ar-SA-overlay.json",
      is_default: false,
    }},
    {{
      code: "cyc-A",
      base_locale: "cyc-A",
      label: "Cycle A",
      short_label: "CA",
      html_lang: "en-US",
      dir: "ltr",
      writing_mode: "horizontal",
      show_zhuyin: false,
      show_en_subtitle: false,
      hide_zh_hints: true,
      allow_zh_story_audio: false,
      fallback_language: "cyc-B",
      resource_file: "cyc-A.json",
      content_overlay_file: null,
      is_default: false,
    }},
    {{
      code: "cyc-B",
      base_locale: "cyc-B",
      label: "Cycle B",
      short_label: "CB",
      html_lang: "en-US",
      dir: "ltr",
      writing_mode: "horizontal",
      show_zhuyin: false,
      show_en_subtitle: false,
      hide_zh_hints: true,
      allow_zh_story_audio: false,
      fallback_language: "cyc-A",
      resource_file: "cyc-B.json",
      content_overlay_file: null,
      is_default: false,
    }},
  ],
  voices: [
    {{ code: "en-US", primary_audio_locale: "en-US", secondary_trigger: "none", is_default: true }},
    {{ code: "off", primary_audio_locale: null, secondary_trigger: "none", is_default: false }},
  ],
  active_global_language: "ar-SA",
  active_global_voice: "en-US",
}};

const mockFiles = {{
  "zh-TW.json": {{
    common: {{ confirm: "確定" }},
    stars: {{ other: "{{count}} 顆星星" }},
  }},
  "en-US.json": {{
    common: {{ confirm: "OK" }},
    stars: {{ one: "{{count}} star", other: "{{count}} stars" }},
  }},
  "ar-SA.json": {{
    common: {{ confirm: "تأكيد" }},
  }},
  "ar-SA-overlay.json": {{
    stages: {{
      stg_1: {{ title: "مهمة القمر" }},
    }},
  }},
  "cyc-A.json": {{}},
  "cyc-B.json": {{}},
}};

globalThis.fetch = async (url) => {{
  const name = String(url).split("/").pop().split("?")[0];
  if (name in mockFiles) {{
    return {{ ok: true, status: 200, async json() {{ return mockFiles[name]; }} }};
  }}
  return {{ ok: false, status: 404, async json() {{ return {{}}; }} }};
}};

const fakeApi = {{
  async getLocales() {{
    return mockManifest;
  }},
}};

await i18n.loadLocales(fakeApi);

// RTL DOM application
assert.equal(docEl.lang, "ar-SA");
assert.equal(docEl.dir, "rtl");
assert.equal(bodyEl.dataset.language, "ar-SA");
assert.equal(bodyEl.dataset.writingMode, "horizontal");
assert.equal(bodyEl.dataset.zhuyin, "off");

// 3-tier pickLocalized under ar-SA
// Tier 1: overlay wins over inline i18n & suffix
const t1 = i18n.pickLocalized(
  {{ title_en: "Moon", i18n: {{ "ar-SA": {{ title: "Inline AR" }} }} }},
  "title",
  {{ namespace: "stages", entityId: "stg_1" }}
);
assert.equal(t1, "مهمة القمر");

// Tier 2: inline obj.i18n[code] wins when not in overlay
const t2 = i18n.pickLocalized(
  {{ title_en: "Sun", i18n: {{ "ar-SA": {{ title: "مهمة الشمس" }} }} }},
  "title",
  {{ namespace: "stages", entityId: "stg_2" }}
);
assert.equal(t2, "مهمة الشمس");

// Tier 3 + fallback_language: missing in ar-SA -> falls back to en-US -> title_en
const t3 = i18n.pickLocalized(
  {{ title_zh: "太空", title_en: "Space" }},
  "title",
  {{ namespace: "stages", entityId: "stg_3" }}
);
assert.equal(t3, "Space");

// Intl.PluralRules under en-US
await i18n.setLanguage("en-US");
assert.equal(i18n.t("stars", {{ count: 1 }}), "1 star");
assert.equal(i18n.t("stars", {{ count: 5 }}), "5 stars");
assert.equal(docEl.dir, "ltr");
assert.equal(bodyEl.dataset.writingMode, "horizontal");

// zh-TW-bpmf prefers _ivs over _zh and sets vertical-zh + zhuyin="on"
await i18n.setLanguage("zh-TW-bpmf");
assert.equal(bodyEl.dataset.writingMode, "vertical-zh");
assert.equal(bodyEl.dataset.zhuyin, "on");
assert.equal(
  i18n.pickLocalized({{ title_ivs: "IVS_STR", title_zh: "ZH_STR" }}, "title"),
  "IVS_STR"
);

// Fallback cycle guard (cyc-A <-> cyc-B) must terminate without throwing
await i18n.setLanguage("cyc-A");
const missingCycle = i18n.t("nonexistent.key");
const pickCycle = i18n.pickLocalized({{ title_zh: "最後退路" }}, "title");

// Unknown language / voice falls back to manifest defaults
await i18n.setLanguage("unknown-XX");
const afterUnknownLang = i18n.getLanguageMeta().code;
i18n.setVoice("unknown-YY");
const afterUnknownVoice = i18n.getVoiceMeta().code;

console.log(JSON.stringify({{
  ok: true,
  missingCycle,
  pickCycle,
  afterUnknownLang,
  afterUnknownVoice,
}}));
"""
    )
    assert res["ok"] is True
    assert res["afterUnknownLang"] == "zh-TW-bpmf"
    assert res["afterUnknownVoice"] == "en-US"
    assert isinstance(res["missingCycle"], str)


def test_static_scan_no_hardcoded_locale_filenames_or_en_prefix_checks() -> None:
    hardcoded_filename_re = re.compile(r"""(["'])(zh-TW|en-US)\.json\1""")
    starts_with_en_re = re.compile(r"""startsWith\(\s*(["'])en\1""")
    data_locale_prefix_re = re.compile(r"""data-locale\^\s*=""")

    scan_roots = [
        REPO_ROOT / "app",
        REPO_ROOT / "web" / "js",
        REPO_ROOT / "web" / "styles",
        REPO_ROOT / "tools",
    ]
    violations: list[str] = []
    for root in scan_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix not in {".py", ".js", ".css", ".html", ".sql"}:
                continue
            text = path.read_text(encoding="utf-8")
            for idx, line in enumerate(text.splitlines(), start=1):
                if hardcoded_filename_re.search(line):
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{idx} hardcoded filename")
                if starts_with_en_re.search(line):
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{idx} startsWith('en')")
                if data_locale_prefix_re.search(line):
                    violations.append(f"{path.relative_to(REPO_ROOT)}:{idx} data-locale^=")

    assert violations == [], f"Forbidden hardcoded locale checks found: {violations}"
