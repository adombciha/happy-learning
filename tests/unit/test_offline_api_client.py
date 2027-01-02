"""Unit tests for OfflineApiClient parity, zero-network guarantee, and PIN/recovery flows."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from tools.build_offline import build_offline

REPO_ROOT = Path(__file__).resolve().parents[2]
API_CLIENT_JS = REPO_ROOT / "web" / "js" / "api_client.js"
OFFLINE_CLIENT_JS = REPO_ROOT / "web" / "js" / "offline" / "offline_api_client.js"
STORAGE_JS = REPO_ROOT / "web" / "js" / "offline" / "storage_idb.js"
PACK_VERSION = "v1.9.0"


def _run_node_esm(script: str) -> dict:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, (
        f"Node ESM script failed (rc={proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    return json.loads(lines[-1])


def test_offline_api_client_method_parity_and_demo_flow(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "demo_bundle"
    build_offline(
        pack_version=PACK_VERSION,
        mode="demo",
        out_dir=bundle_dir,
        packs_dir=REPO_ROOT / "content_packs",
        world_dir=REPO_ROOT / "world_registry",
        web_dir=REPO_ROOT / "web",
    )

    api_client_uri = API_CLIENT_JS.as_uri()
    offline_client_uri = OFFLINE_CLIENT_JS.as_uri()
    storage_uri = STORAGE_JS.as_uri()

    script = f"""
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {{ ApiClient, ApiError, getTransportCapabilities }} from {json.dumps(api_client_uri)};
import {{ OfflineApiClient }} from {json.dumps(offline_client_uri)};
import {{ OfflineStorage }} from {json.dumps(storage_uri)};

const bundleDir = {json.dumps(str(bundle_dir))};
const apiCalls = [];

function createBundleFetch() {{
  return async (rawUrl) => {{
    const urlStr = String(rawUrl);
    if (urlStr.includes("/api/v1/") || urlStr.includes("/healthz")) {{
      apiCalls.push(urlStr);
      throw new Error(`Forbidden network API call in offline mode: ${{urlStr}}`);
    }}
    const cleanRel = urlStr.replace(/^\\.\\//, "").replace(/^\\//, "").split("?")[0];
    const filePath = path.join(bundleDir, cleanRel);
    if (!fs.existsSync(filePath)) {{
      return {{
        ok: false,
        status: 404,
        async json() {{ return {{}}; }},
      }};
    }}
    const text = fs.readFileSync(filePath, "utf-8");
    return {{
      ok: true,
      status: 200,
      async json() {{ return JSON.parse(text); }},
    }};
  }};
}}

// 1. Verify exact method-name parity with ApiClient.prototype
const apiMethods = Object.getOwnPropertyNames(ApiClient.prototype)
  .filter((name) => name !== "constructor" && !name.startsWith("_"))
  .sort();
for (const name of apiMethods) {{
  assert.equal(
    typeof OfflineApiClient.prototype[name],
    "function",
    `OfflineApiClient missing ApiClient method: ${{name}}`
  );
}}
for (const extra of [
  "ensureReady",
  "exportReportData",
  "exportBackup",
  "importBackup",
  "resetDemo",
  "isPinConfigured",
  "setupInitialPin",
  "resetPinWithRecoveryCode",
  "createStarterProfile",
  "getPrecacheGroups",
  "getCapabilities",
  "downloadReport",
]) {{
  assert.equal(typeof OfflineApiClient.prototype[extra], "function");
}}

// 1b. Verify capability descriptors and shared ApiClient defaults
const onlineClient = new ApiClient();
const onlineCaps = onlineClient.getCapabilities();
assert.equal(onlineCaps.mode, "online");
assert.equal(onlineCaps.isOffline, false);
assert.equal(onlineCaps.requiresDevicePair, true);
assert.equal(onlineCaps.supportsVision, true);
assert.equal(onlineCaps.supportsBiometricEnroll, true);
assert.equal(onlineCaps.supportsFontAudit, true);
assert.equal(onlineCaps.supportsPairCode, true);
assert.equal(onlineCaps.supportsPinSetup, false);
assert.equal(onlineCaps.supportsPinRecovery, false);
assert.equal(onlineCaps.supportsBackupRestore, false);
assert.equal(onlineCaps.supportsPrecache, false);
assert.equal(onlineCaps.supportsDemoReset, false);
assert.equal(onlineCaps.supportsStarterProfile, false);
assert.equal(onlineCaps.showDemoBanner, false);
assert.equal(onlineCaps.showDemoPinHint, false);
assert.equal(onlineCaps.routeMode, "history");
assert.equal(onlineCaps.parentHref, "/parent");
assert.equal(onlineCaps.childHref, "/");
assert.deepEqual(getTransportCapabilities(), onlineCaps);
assert.equal(await onlineClient.isPinConfigured(), true);
assert.deepEqual(await onlineClient.getPrecacheGroups(), []);
assert.equal(onlineClient.getExportUrl("json"), "/api/v1/parent/export?format=json");
assert.equal(
  onlineClient.getExportUrl("csv", "en-US"),
  "/api/v1/parent/export?format=csv&lang=en-US"
);
const dlOnlineRes = await onlineClient.downloadReport("csv", "en-US");
assert.equal(dlOnlineRes.url, "/api/v1/parent/export?format=csv&lang=en-US");

// 2. Direct parent.html boot on fresh DB auto-seeds demo_seed.json via ensureReady()
let nowSec = 1798800000;
const storage = new OfflineStorage({{ inMemory: true, mode: "demo" }});
const client = new OfflineApiClient(
  {{
    mode: "demo",
    assetBase: ".",
    packVersion: {json.dumps(PACK_VERSION)},
    fontSource: "BpmfGenSenRounded-Regular",
    ivsVerified: true,
    demoRelaxedQuota: true,
    showDemoBanner: true,
  }},
  {{
    storage,
    fetchFn: createBundleFetch(),
    sessionStorage: null,
    nowFn: () => nowSec,
  }}
);

await client.parentLogin("1234");
const demoCaps = client.getCapabilities();
assert.equal(demoCaps.mode, "offline_demo");
assert.equal(demoCaps.isOffline, true);
assert.equal(demoCaps.requiresDevicePair, false);
assert.equal(demoCaps.supportsVision, false);
assert.equal(demoCaps.supportsPinSetup, false);
assert.equal(demoCaps.supportsDemoReset, true);
assert.equal(demoCaps.showDemoBanner, true);
assert.equal(demoCaps.showDemoPinHint, true);
assert.equal(demoCaps.routeMode, "hash");
assert.equal(demoCaps.parentHref, "./parent.html");
assert.equal(demoCaps.childHref, "./index.html");
const initialOverview = await client.getParentOverview();
assert.equal(initialOverview.twins.length, 2);
assert.deepEqual(
  initialOverview.twins.map((t) => t.profile_id),
  ["demo_hero", "demo_rookie"]
);
assert.equal(initialOverview.system_health.core_ready, true);
assert.equal(initialOverview.system_health.vision_ready, false);
assert.equal(initialOverview.system_health.font_source, "BpmfGenSenRounded-Regular");
assert.equal(initialOverview.system_health.ivs_verified, true);
await client.parentLogout();
await assert.rejects(
  () => client.getParentOverview(),
  (e) => e instanceof ApiError && e.status === 401
);

// 3. Health, Vision stubs, and Profiles
const health = await client.getHealth();
assert.equal(health.core_ready, true);
assert.equal(health.vision_ready, false);
assert.equal(health.active_pack_version, {json.dumps(PACK_VERSION)});

const faceRes = await client.faceScan(new Uint8Array([1, 2, 3]));
assert.equal(faceRes.ml_available, false);
assert.equal(faceRes.decision, "unavailable");

const frameRes = await client.sendVisionFrame(new Uint8Array([1, 2, 3]), "ENCOUNTER", 1);
assert.equal(frameRes.ml_available, false);

const actRes = await client.sendVisionAction(new Uint8Array([1, 2, 3]), "nod_yes");
assert.equal(actRes.ml_available, false);
assert.equal(actRes.matched, false);
assert.equal(actRes.feedback_code, "touch_only_mode");

const localesRes = await client.getLocales();
assert.ok(Array.isArray(localesRes.languages) && localesRes.languages.length >= 3);
assert.ok(Array.isArray(localesRes.voices) && localesRes.voices.length >= 5);
assert.equal(localesRes.active_global_language, "zh-TW-bpmf");
assert.equal(localesRes.active_global_voice, "en-US");

const pairRes = await client.pairDevice("123456", "node-test");
assert.equal(pairRes.paired, true);

const profResp = await client.getProfiles();
assert.equal(profResp.profiles.length, 2);
assert.equal(profResp.profiles[0].ui_language, "zh-TW-bpmf");
assert.equal(profResp.profiles[0].voice_locale, "en-US");

// 4. Child Session + Gameplay (two_lock_math_v1, chinese body_action, stateful checkpoint)
const sessHero = await client.startSession("demo_hero", "fallback_tap");
assert.equal(sessHero.ui_phase, "STAGE_MAP");
assert.ok(sessHero.unclaimed_gift_count >= 1);
assert.ok(sessHero.outfits.length >= 2);
assert.ok(sessHero.secret_base);

// 4a. Stateful puzzle checkpoint parks on STAGE_MAP with active_variant populated
const hanoiEnc = await client.startEncounter("stg_logic_hanoi2_01", {{ resume: false }});
assert.equal(hanoiEnc.ui_phase, "ENCOUNTER");
const hanoiStep = await client.submitAttempt({{
  attempt_id: "att-hanoi-1",
  turn_seq: 1,
  stage_id: "stg_logic_hanoi2_01",
  slot_id: hanoiEnc.variant.slot_id,
  variant_id: hanoiEnc.variant.variant_id,
  lock_step: null,
  expected_step_seq: 0,
  answer_payload: {{ action: "move", from_peg: 0, to_peg: 1 }},
  latency_ms: 400,
}});
assert.equal(hanoiStep.step_status, "applied");

const parkedStatefulSess = await client.startSession("demo_hero", "fallback_tap");
assert.equal(parkedStatefulSess.ui_phase, "STAGE_MAP");
assert.ok(parkedStatefulSess.checkpoint);
assert.equal(parkedStatefulSess.checkpoint.stage_id, "stg_logic_hanoi2_01");
assert.ok(parkedStatefulSess.checkpoint.active_variant);

// 4b. Non-stateful checkpoint resumes directly to ENCOUNTER
const mathEnc = await client.startEncounter("stg_math_addsub10_001", {{ resume: false }});
assert.equal(mathEnc.ui_phase, "ENCOUNTER");
const parkedMathSess = await client.startSession("demo_hero", "fallback_tap");
assert.equal(parkedMathSess.ui_phase, "ENCOUNTER");
assert.equal(parkedMathSess.checkpoint.stage_id, "stg_math_addsub10_001");
assert.ok(parkedMathSess.checkpoint.active_variant);

// Complete remaining slots in stg_math_addsub10_001 using pool lookup to find answers
const stgMath = parkedMathSess.stage_manifest.stages.find(
  (s) => s.stage_id === "stg_math_addsub10_001"
);
let activeVar = parkedMathSess.checkpoint.active_variant;
let seq = 1;
while (activeVar) {{
  const pool = await client.packStore.getPool(activeVar.pool_id);
  const rawV = pool.variants.find((v) => v.variant_id === activeVar.variant_id);
  const ansPayload = activeVar.interaction_type === "two_lock_math_v1"
    ? (activeVar.lock1_passed
        ? {{ answer: rawV.payload.lock2_answer }}
        : {{ op: rawV.payload.lock1_answer }})
    : {{ option_id: rawV.payload.correct_option_id }};
  const lockStep = activeVar.interaction_type === "two_lock_math_v1"
    ? (activeVar.lock1_passed ? 2 : 1)
    : null;
  const res = await client.submitAttempt({{
    attempt_id: `att-math-${{seq}}`,
    turn_seq: seq,
    stage_id: "stg_math_addsub10_001",
    slot_id: activeVar.slot_id,
    variant_id: activeVar.variant_id,
    lock_step: lockStep,
    answer_payload: ansPayload,
    latency_ms: 500,
  }});
  seq += 1;
  if (res.stage_cleared) {{
    assert.equal(res.ui_phase, "REWARD_EQUIP");
    activeVar = null;
    break;
  }}
  activeVar = res.next_variant;
}}
assert.ok(stgMath);

// 4c. Chinese body_action stage completes via pure-tap touch payload
const zhEnc = await client.startEncounter("stg_zh_04", {{ resume: false }});
let zhVar = zhEnc.variant;
while (zhVar) {{
  const pool = await client.packStore.getPool(zhVar.pool_id);
  const rawV = pool.variants.find((v) => v.variant_id === zhVar.variant_id);
  let ansPayload;
  if (rawV.payload.mode === "body_action") {{
    ansPayload = {{ action: rawV.payload.expected_action, via: "touch" }};
  }} else if (rawV.payload.mode === "order_blocks") {{
    ansPayload = {{ order: rawV.payload.expected_order }};
  }} else if (rawV.payload.mode === "condition_pick") {{
    ansPayload = {{ selected_ids: rawV.payload.expected_ids }};
  }} else {{
    ansPayload = {{ placements: rawV.payload.expected_placements }};
  }}
  const res = await client.submitAttempt({{
    attempt_id: `att-zh-${{seq}}`,
    turn_seq: seq,
    stage_id: "stg_zh_04",
    slot_id: zhVar.slot_id,
    variant_id: zhVar.variant_id,
    lock_step: null,
    answer_payload: ansPayload,
    latency_ms: 600,
  }});
  seq += 1;
  if (res.stage_cleared) {{
    zhVar = null;
    break;
  }}
  zhVar = res.next_variant;
}}

// 5. Heartbeat, Locker, Equipment, Outfit, Secret Base, Daily Gift, Telemetry
const hb = await client.heartbeat(parkedMathSess.session_id, 2, "stage_map");
assert.equal(hb.ledger_status, "active");

const lockerEnter = await client.enterLocker(parkedMathSess.session_id);
assert.equal(lockerEnter.active, true);
assert.equal(lockerEnter.locker_remaining_sec, 60);

const eqRes = await client.updateEquipment(
  "demo_hero",
  {{ pet_companion: "pet_eagle" }},
  "gear_locker"
);
assert.equal(eqRes.equipped_parts.pet_companion, "pet_eagle");

const outfitRes = await client.saveOutfit("demo_hero", 3, {{
  label: "測試穿搭",
  partner_id: "captain_milo",
  equipped_parts: {{ pet_companion: "pet_eagle" }},
  source: "gear_locker",
}});
assert.equal(outfitRes.slot_index, 3);

const baseRes = await client.saveSecretBase("demo_hero", {{
  scene_bg_part_id: "bg_treehouse_picnic",
  placed_items: [{{ part_id: "pet_eagle", slot_index: 1 }}],
}});
assert.equal(baseRes.placed_items.length, 1);

const lockerExit = await client.exitLocker(parkedMathSess.session_id);
assert.equal(lockerExit.active, false);

const giftRes = await client.claimDailyGift(parkedMathSess.session_id);
assert.equal(giftRes.already_claimed, false);
assert.ok(giftRes.claimed_part_id);

await client.reportBehaviorTelemetry(
  "attempt_lock1",
  {{ is_first_attempt: true, is_correct: true }},
  {{
    profile_id: "demo_hero",
    stage_id: "stg_math_addsub10_001",
  }}
);
await client.reportBehaviorTelemetry("attempt_lock2", {{ latency_ms: 4500 }}, {{
  profile_id: "demo_hero",
  stage_id: "stg_math_addsub10_001",
}});
await client.reportBehaviorTelemetry("puzzle_step_violation", {{ rule_id: "RULE_TOP_ONLY" }}, {{
  profile_id: "demo_hero",
  stage_id: "stg_logic_hanoi2_01",
}});
await client.endSession(parkedMathSess.session_id);

// 6. Parent Login, Profile CRUD, Avatar Upload, Settings, Overview, Export, Backup/Reset
await client.parentLogin("1234");
const createdProf = await client.createParentProfile({{
  display_name: "小橘貓",
  theme_color: "#FF8C42",
  partner_id: "captain_milo",
}});
assert.equal(createdProf.display_name, "小橘貓");

const updatedProf = await client.updateParentProfile(createdProf.profile_id, {{
  display_name: "大橘貓",
  show_zhuyin_override: "off",
}});
assert.equal(updatedProf.display_name, "大橘貓");
assert.equal(updatedProf.show_zhuyin_override, "off");

const avatarUpload = await client.uploadAvatar(
  "demo_hero",
  new Uint8Array([82, 73, 70, 70]),
  {{ style: "cartoon", cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0 }}
);
assert.ok(avatarUpload.avatar_url.startsWith("data:"));

const settingsAfter = await client.updateParentSettings({{
  sfx_enabled: false,
  show_zhuyin: false,
  zh_speech_mode: "on_tap",
  turn_soft_cap_seconds: 1800,
}});
assert.equal(settingsAfter.settings.sfx_enabled, false);
assert.equal(settingsAfter.settings.turn_soft_cap_seconds, 1800);
assert.equal(settingsAfter.settings.ui_language, "zh-TW");
assert.equal(settingsAfter.settings.voice_locale, "en-US+cmn-TW-tap");

// Invalid ui_language or voice_locale must return 422
await assert.rejects(
  () => client.updateParentSettings({{ ui_language: "xx-UNKNOWN" }}),
  (e) => e instanceof ApiError && e.status === 422
);
await assert.rejects(
  () => client.updateParentSettings({{ voice_locale: "xx-VOICE" }}),
  (e) => e instanceof ApiError && e.status === 422
);

// Update new dual-axis settings directly and verify getLocales() reflects them
const dualSettings = await client.updateParentSettings({{
  ui_language: "en-US",
  voice_locale: "cmn-TW",
}});
assert.equal(dualSettings.settings.ui_language, "en-US");
assert.equal(dualSettings.settings.show_zhuyin, false);
assert.equal(dualSettings.settings.voice_locale, "cmn-TW");
assert.equal(dualSettings.settings.zh_speech_mode, "off");

const localesAfterUpdate = await client.getLocales();
assert.equal(localesAfterUpdate.active_global_language, "en-US");
assert.equal(localesAfterUpdate.active_global_voice, "cmn-TW");

const overview = await client.getParentOverview();
const heroDiag = overview.twins.find((t) => t.profile_id === "demo_hero");
assert.ok(heroDiag);
assert.equal(heroDiag.lock1_first_attempt_rate, 1);
assert.equal(heroDiag.lock2_mean_sec, 4.5);
assert.equal(heroDiag.reasoning_diagnostics.total_violations, 1);
assert.equal(heroDiag.face_scan_audit.total_scans, 0);
assert.equal(heroDiag.expression_diagnostics.total_samples, 0);
assert.ok(heroDiag.avatar_url.startsWith("data:"));
assert.equal(heroDiag.ui_language_override, "inherit");
assert.equal(heroDiag.voice_locale_override, "inherit");
assert.ok(overview.rewards_copy?.missions?.explore_new?.title_en);
assert.ok(heroDiag.daily_missions_summary?.missions?.every((m) => Boolean(m.title_en)));

const jsonReport = await client.exportReportData("json");
assert.equal(jsonReport.filename, "meow_quest_report.json");
const parsedJsonReport = JSON.parse(jsonReport.content);
assert.equal(parsedJsonReport.redacted, true);
assert.equal(parsedJsonReport.locale, "en-US");

const csvReport = await client.exportReportData("csv");
assert.equal(csvReport.filename, "meow_quest_report.csv");
assert.ok(csvReport.content.includes("record_type,profile_id"));
const dlOfflineReport = await client.downloadReport("json");
assert.equal(dlOfflineReport.filename, "meow_quest_report.json");
assert.equal(client.getExportUrl("csv", "en-US"), "#export-csv&lang=en-US");

// Backup -> archive created profile -> restore -> verify restored + avatar preserved
const backup = await client.exportBackup();
await client.archiveParentProfile(createdProf.profile_id);
await client.deleteAvatar("demo_hero");
await client.importBackup(backup);
const overviewRestored = await client.getParentOverview();
assert.ok(overviewRestored.twins.some((t) => t.profile_id === createdProf.profile_id));
const restoredHero = overviewRestored.twins.find((t) => t.profile_id === "demo_hero");
assert.ok(restoredHero.avatar_url.startsWith("data:"));

// Cannot archive last active profile -> 409
await client.archiveParentProfile(createdProf.profile_id);
await client.archiveParentProfile("demo_rookie");
await assert.rejects(
  () => client.archiveParentProfile("demo_hero"),
  (e) => e instanceof ApiError && e.status === 409
);

// Precache groups + Reset demo
const groups = await client.getPrecacheGroups();
assert.ok(Array.isArray(groups) && groups.length > 0);

await client.resetDemo();
const afterResetProfiles = await client.getProfiles();
assert.deepEqual(
  afterResetProfiles.profiles.map((p) => p.profile_id),
  ["demo_hero", "demo_rookie"]
);

assert.equal(apiCalls.length, 0);
console.log(JSON.stringify({{ ok: true, apiCalls: apiCalls.length }}));
"""
    result = _run_node_esm(script)
    assert result == {"ok": True, "apiCalls": 0}


def test_offline_api_client_full_mode_pin_setup_recovery_and_lockout(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "full_bundle"
    build_offline(
        pack_version=PACK_VERSION,
        mode="demo",
        out_dir=bundle_dir,
        packs_dir=REPO_ROOT / "content_packs",
        world_dir=REPO_ROOT / "world_registry",
        web_dir=REPO_ROOT / "web",
    )
    # Remove demo_seed.json to prove full mode never requests or relies on it.
    (bundle_dir / "demo_seed.json").unlink(missing_ok=True)

    offline_client_uri = OFFLINE_CLIENT_JS.as_uri()
    storage_uri = STORAGE_JS.as_uri()
    api_client_uri = API_CLIENT_JS.as_uri()

    script = f"""
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {{ ApiError }} from {json.dumps(api_client_uri)};
import {{ OfflineApiClient }} from {json.dumps(offline_client_uri)};
import {{ OfflineStorage }} from {json.dumps(storage_uri)};

const bundleDir = {json.dumps(str(bundle_dir))};
function createBundleFetch() {{
  return async (rawUrl) => {{
    const urlStr = String(rawUrl);
    if (urlStr.includes("/api/v1/") || urlStr.includes("/healthz")) {{
      throw new Error(`Forbidden network API call in full offline mode: ${{urlStr}}`);
    }}
    const cleanRel = urlStr.replace(/^\\.\\//, "").replace(/^\\//, "").split("?")[0];
    const filePath = path.join(bundleDir, cleanRel);
    if (!fs.existsSync(filePath)) {{
      return {{ ok: false, status: 404, async json() {{ return {{}}; }} }};
    }}
    const text = fs.readFileSync(filePath, "utf-8");
    return {{ ok: true, status: 200, async json() {{ return JSON.parse(text); }} }};
  }};
}}

let nowSec = 1798800000;
const storage = new OfflineStorage({{ inMemory: true, mode: "full" }});
const client = new OfflineApiClient(
  {{
    mode: "full",
    assetBase: ".",
    packVersion: {json.dumps(PACK_VERSION)},
    demoRelaxedQuota: false,
    showDemoBanner: false,
  }},
  {{
    storage,
    fetchFn: createBundleFetch(),
    sessionStorage: null,
    nowFn: () => nowSec,
  }}
);

// 1. Fresh full DB: no profiles, PIN not configured, login rejected (403)
const fullCaps = client.getCapabilities();
assert.equal(fullCaps.mode, "offline_full");
assert.equal(fullCaps.supportsPinSetup, true);
assert.equal(fullCaps.supportsPinRecovery, true);
assert.equal(fullCaps.supportsDemoReset, false);
assert.equal(fullCaps.showDemoBanner, false);
assert.equal(fullCaps.showDemoPinHint, false);
assert.equal(await client.isPinConfigured(), false);
assert.equal((await client.getProfiles()).profiles.length, 0);
await assert.rejects(
  () => client.parentLogin("1234"),
  (e) => e instanceof ApiError && e.status === 403
);
await assert.rejects(
  () => client.resetDemo(),
  (e) => e instanceof ApiError && e.status === 403
);

// 2. Setup initial PIN (<4 chars rejected, >=4 succeeds and returns single-use recovery code)
await assert.rejects(
  () => client.setupInitialPin("12"),
  (e) => e instanceof ApiError && e.status === 422
);
const setupRes = await client.setupInitialPin("5678");
assert.equal(setupRes.authenticated, true);
assert.match(setupRes.recovery_code, /^[A-HJ-NP-Z2-9]{{4}}-[A-HJ-NP-Z2-9]{{4}}$/);
assert.equal(await client.isPinConfigured(), true);

await client.parentLogout();
await client.parentLogin("5678");
await client.parentLogout();

// 3. Single-use recovery code reset + reuse rejection
await assert.rejects(
  () => client.resetPinWithRecoveryCode("WRONG-CODE", "9999"),
  (e) => e instanceof ApiError && e.status === 401
);
const resetRes = await client.resetPinWithRecoveryCode(
  setupRes.recovery_code.toLowerCase(),
  "9999"
);
assert.equal(resetRes.reset, true);
assert.equal(resetRes.authenticated, true);

// Reuse must be rejected
await assert.rejects(
  () => client.resetPinWithRecoveryCode(setupRes.recovery_code, "1111"),
  (e) => e instanceof ApiError && e.status === 401
);

// Old PIN rejected, new PIN works
await client.parentLogout();
await assert.rejects(
  () => client.parentLogin("5678"),
  (e) => e instanceof ApiError && e.status === 401
);
await client.parentLogin("9999");
await client.parentLogout();

// 4. 5-fail lockout for 60s
for (let i = 0; i < 4; i += 1) {{
  await assert.rejects(
    () => client.parentLogin("0000"),
    (e) => e instanceof ApiError && e.status === 401
  );
}}
await assert.rejects(
  () => client.parentLogin("0000"),
  (e) => e instanceof ApiError && e.status === 429
);
await assert.rejects(
  () => client.parentLogin("9999"),
  (e) => e instanceof ApiError && e.status === 429
);
nowSec += 61;
await client.parentLogin("9999");

// 5. Starter profile creation idempotency
const starter1 = await client.createStarterProfile();
const starter2 = await client.createStarterProfile();
assert.equal(starter1.profile_id, starter2.profile_id);
assert.equal((await client.getProfiles()).profiles.length, 1);

console.log(JSON.stringify({{ ok: true }}));
"""
    result = _run_node_esm(script)
    assert result == {"ok": True}


def test_parent_dashboard_hashchange_no_double_render_and_telemetry_drain() -> None:
    parent_dash_uri = (REPO_ROOT / "web" / "js" / "parent_dashboard.js").as_uri()
    offline_client_uri = OFFLINE_CLIENT_JS.as_uri()
    storage_uri = STORAGE_JS.as_uri()

    script = f"""
import assert from "node:assert/strict";

// Minimal DOM/window stub before importing parent_dashboard.js
const windowListeners = new Map();
let currentHash = "";
const locationStub = {{
  pathname: "/happy-learning/parent.html",
  search: "",
  get hash() {{
    return currentHash;
  }},
  set hash(val) {{
    const next = String(val || "");
    if (next !== currentHash) {{
      currentHash = next;
      for (const fn of windowListeners.get("hashchange") || []) {{
        fn();
      }}
    }}
  }},
}};
globalThis.window = {{
  location: locationStub,
  isSecureContext: false,
  addEventListener(type, fn) {{
    if (!windowListeners.has(type)) windowListeners.set(type, []);
    windowListeners.get(type).push(fn);
  }},
}};
globalThis.location = locationStub;

function makeElStub() {{
  const listeners = new Map();
  return {{
    value: "",
    addEventListener(type, fn) {{
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    }},
    trigger(type, ev = {{ preventDefault() {{}} }}) {{
      for (const fn of listeners.get(type) || []) {{
        fn(ev);
      }}
    }},
  }};
}}

let rootHtml = "";
const rootStub = {{
  _elements: new Map(),
  get innerHTML() {{
    return rootHtml;
  }},
  set innerHTML(val) {{
    rootHtml = String(val || "");
    this._elements = new Map([
      ["#nav-status", makeElStub()],
      ["#nav-enroll", makeElStub()],
      ["#parent-view-body", makeElStub()],
      ["#btn-parent-logout", makeElStub()],
      ["#input-parent-pin", makeElStub()],
    ]);
  }},
  querySelector(sel) {{
    return this._elements.get(sel) || null;
  }},
  querySelectorAll() {{
    return [];
  }},
}};
rootStub._elements.set("#input-parent-pin", makeElStub());

globalThis.document = {{
  getElementById(id) {{
    if (id === "mq-offline-config") {{
      return {{
        textContent: JSON.stringify({{
          mode: "full",
          assetBase: ".",
          packVersion: "v1.9.0",
        }}),
      }};
    }}
    return null;
  }},
}};

const {{ ParentDashboard }} = await import({json.dumps(parent_dash_uri)});
const {{ OfflineApiClient }} = await import({json.dumps(offline_client_uri)});
const {{ OfflineStorage }} = await import({json.dumps(storage_uri)});

// 1. Verify ParentDashboard hashchange behavior
const dash = new ParentDashboard(rootStub);
assert.equal(dash.capabilities.mode, "offline_full");
assert.equal(dash.capabilities.routeMode, "hash");
let renderCount = 0;
const origRender = dash.render.bind(dash);
dash.render = () => {{
  renderCount += 1;
  origRender();
}};
dash._renderStatusView = (bodyEl) => {{
  bodyEl.innerHTML = "<div data-testid='status-view'></div>";
}};
dash._renderEnrollView = (bodyEl) => {{
  bodyEl.innerHTML = "<div data-testid='enroll-view'></div>";
}};

// 1a. While unauthenticated, hashchange must NOT re-render or wipe typed PIN input
dash.authenticated = false;
dash.pinConfigured = true;
dash.render();
assert.equal(renderCount, 1);
const pinInput = rootStub.querySelector("#input-parent-pin");
pinInput.value = "123";
locationStub.hash = "#/enroll";
assert.equal(renderCount, 1);
assert.equal(rootStub.querySelector("#input-parent-pin").value, "123");

// 1b. While authenticated, nav-parent-enroll / nav-parent-status click renders exactly once
currentHash = "";
dash.authenticated = true;
dash.route = "status";
dash.overview = {{ system_health: {{}}, twins: [] }};
renderCount = 0;
dash.render();
assert.equal(renderCount, 1);

rootStub.querySelector("#nav-enroll").trigger("click");
assert.equal(dash.route, "enroll");
assert.equal(currentHash, "#/enroll");
assert.equal(renderCount, 2);

rootStub.querySelector("#nav-status").trigger("click");
assert.equal(dash.route, "status");
assert.equal(currentHash, "#/status");
assert.equal(renderCount, 3);

// 1c. Browser Back/Forward hashchange to a different route renders once
locationStub.hash = "#/enroll";
assert.equal(dash.route, "enroll");
assert.equal(renderCount, 4);

// 2. Verify OfflineApiClient.flushTelemetry() drains back-to-back un-awaited calls
const storage = new OfflineStorage({{ inMemory: true, mode: "full" }});
const client = new OfflineApiClient(
  {{ mode: "full", assetBase: ".", packVersion: "v1.9.0" }},
  {{
    storage,
    fetchFn: async (url) => {{
      const s = String(url);
      const okJson = (obj) => ({{ ok: true, status: 200, async json() {{ return obj; }} }});
      if (s.includes("curriculum_graph")) {{
        return okJson({{ chapters: [], stages: [] }});
      }}
      if (s.includes("audio_manifest")) {{
        return okJson({{ files: {{}}, zh_files: {{}} }});
      }}
      if (s.includes("rule_feedback_catalog")) {{
        return okJson({{ cues: {{}} }});
      }}
      if (s.includes("world_manifest")) {{
        return okJson({{ characters: {{}}, avatar_parts: {{}} }});
      }}
      return {{ ok: false, status: 404, async json() {{ return {{}}; }} }};
    }},
    sessionStorage: null,
  }}
);

await client.ensureReady();
// Graceful 404 fallback on locales/index.json in minimal unit mocks
const fallbackLocales = await client.getLocales();
assert.equal(fallbackLocales.active_global_language, "zh-TW-bpmf");
assert.equal(fallbackLocales.active_global_voice, "en-US");
const p1 = client.reportBehaviorTelemetry("rapid_tap_burst", {{ count: 3 }});
const p2 = client.reportBehaviorTelemetry("position_bias", {{ idx: 0 }});
const p3 = client.reportClientHealth("audio_error", {{ code: 1 }});
await Promise.all([p1, p2, p3]);
assert.equal(client._telemetryQueue.length, 0);
const storedEvents = await storage.getAll("telemetry_events");
assert.equal(storedEvents.length, 3);

// 3. Verify ParentDashboard accepts injected api and resolves capabilities synchronously
const injectedDash = new ParentDashboard(rootStub, {{ api: client }});
assert.equal(injectedDash.capabilities.mode, "offline_full");
assert.equal(injectedDash.pinConfigured, false);

console.log(JSON.stringify({{ ok: true, renderCount, storedEvents: storedEvents.length }}));
"""
    result = _run_node_esm(script)
    assert result == {"ok": True, "renderCount": 4, "storedEvents": 3}

