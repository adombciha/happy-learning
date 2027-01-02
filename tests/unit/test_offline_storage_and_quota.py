"""Unit tests for offline IndexedDB storage adapter, PackStore, and QuotaEngine."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from app import config as app_config
from app.services.quota_service import get_local_date_and_next_midnight

REPO_ROOT = Path(__file__).resolve().parents[2]
OFFLINE_DIR = REPO_ROOT / "web" / "js" / "offline"


def _run_node_module(script_body: str) -> dict:
    """Execute an ES module snippet in Node.js and parse its JSON stdout."""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script_body],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, (
        f"Node script failed (rc={proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    return json.loads(lines[-1])


def test_storage_idb_11_stores_compound_keys_indexes_and_missing_null() -> None:
    storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
    result = _run_node_module(
        f"""
        import assert from "node:assert/strict";
        import {{
          DB_NAME,
          DB_VERSION,
          STORE_NAMES,
          OfflineStorage,
        }} from {json.dumps(storage_url)};

        assert.equal(DB_NAME, "meow_quest_offline_v1");
        assert.equal(DB_VERSION, 1);
        assert.deepEqual(STORE_NAMES, [
          "profiles",
          "stage_progress",
          "variant_exposure",
          "active_encounter_checkpoint",
          "daily_missions",
          "profile_reward_meta",
          "profile_outfits",
          "profile_secret_base",
          "telemetry_events",
          "parent_settings",
          "avatars",
        ]);

        const storage = new OfflineStorage({{ inMemory: true, mode: "demo" }});
        await storage.open();

        // Missing key returns null, never undefined.
        assert.equal(await storage.get("profiles", "missing"), null);
        assert.equal(await storage.get("stage_progress", ["p1", "stg_1"]), null);

        // Profiles + by_active index (boolean is_active normalized to 1/0 for IDB parity).
        await storage.put("profiles", {{
          profile_id: "p1",
          display_name: "A",
          is_active: true,
        }});
        await storage.put("profiles", {{
          profile_id: "p2",
          display_name: "B",
          is_active: 0,
        }});
        const activeProfiles = await storage.getAllByIndex("profiles", "by_active", 1);
        assert.deepEqual(activeProfiles.map((p) => p.profile_id), ["p1"]);

        // Compound keys: stage_progress, variant_exposure, daily_missions, profile_outfits.
        await storage.put("stage_progress", {{
          profile_id: "p1",
          stage_id: "stg_1",
          status: "cleared",
          stars: 3,
        }});
        const sp = await storage.get("stage_progress", ["p1", "stg_1"]);
        assert.equal(sp.stars, 3);
        const byProfStages = await storage.getAllByIndex("stage_progress", "by_profile", "p1");
        assert.equal(byProfStages.length, 1);

        await storage.put("variant_exposure", {{
          profile_id: "p1",
          pool_id: "pool_a",
          variant_id: "v1",
          seen_count: 1,
        }});
        await storage.put("variant_exposure", {{
          profile_id: "p1",
          pool_id: "pool_b",
          variant_id: "v2",
          seen_count: 2,
        }});
        const expPoolA = await storage.getAllByIndex(
          "variant_exposure",
          "by_profile_pool",
          ["p1", "pool_a"]
        );
        assert.equal(expPoolA.length, 1);
        assert.equal(expPoolA[0].variant_id, "v1");

        await storage.put("daily_missions", {{
          profile_id: "p1",
          local_date: "2027-01-02",
          completed_count: 2,
        }});
        const dm = await storage.get("daily_missions", ["p1", "2027-01-02"]);
        assert.equal(dm.completed_count, 2);

        await storage.put("profile_outfits", {{
          profile_id: "p1",
          slot_index: 1,
          label: "My Outfit",
          partner_id: "captain_milo",
        }});
        const outfit = await storage.get("profile_outfits", ["p1", 1]);
        assert.equal(outfit.label, "My Outfit");

        // Telemetry indexes (null profile_id skipped in by_profile_ts, kept in by_type_ts).
        await storage.put("telemetry_events", {{
          event_uuid: "e1",
          profile_id: "p1",
          event_type: "attempt_lock1",
          ts_ms: 1000,
        }});
        await storage.put("telemetry_events", {{
          event_uuid: "e2",
          profile_id: null,
          event_type: "client_health",
          ts_ms: 2000,
        }});
        const byProf = await storage.getAllByIndex(
          "telemetry_events",
          "by_profile_ts",
          {{ lower: ["p1", 0], upper: ["p1", 9999] }}
        );
        assert.deepEqual(byProf.map((e) => e.event_uuid), ["e1"]);
        const byType = await storage.getAllByIndex(
          "telemetry_events",
          "by_type_ts",
          {{ lower: ["client_health", 0], upper: ["client_health", 9999] }}
        );
        assert.deepEqual(byType.map((e) => e.event_uuid), ["e2"]);

        // Remaining stores roundtrip + delete.
        await storage.put("active_encounter_checkpoint", {{
          profile_id: "p1",
          stage_id: "stg_1",
        }});
        await storage.put("profile_reward_meta", {{
          profile_id: "p1",
          reward_days_completed: 2,
        }});
        await storage.put("profile_secret_base", {{
          profile_id: "p1",
          placed_items: [],
        }});
        await storage.put("parent_settings", {{ key: "sfx_enabled", value: false }});
        await storage.put("avatars", {{
          profile_id: "p1",
          data_url: "data:image/webp;base64,QUFB",
        }});

        await storage.delete("stage_progress", ["p1", "stg_1"]);
        assert.equal(await storage.get("stage_progress", ["p1", "stg_1"]), null);

        console.log(JSON.stringify({{ ok: true, stores: storage.storeNames.length }}));
        """
    )
    assert result == {"ok": True, "stores": 11}


def test_storage_backup_export_import_seed_reset_and_crypto() -> None:
    storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
    result = _run_node_module(
        f"""
        import assert from "node:assert/strict";
        import {{
          OfflineStorage,
          hashSecret,
          verifySecret,
          createRecoveryCode,
        }} from {json.dumps(storage_url)};

        const storage = new OfflineStorage({{ inMemory: true, mode: "demo" }});
        const seedData = {{
          profiles: [
            {{
              profile_id: "demo_hero",
              display_name: "Hero",
              partner_id: "captain_milo",
              is_active: 1,
            }},
          ],
          stage_progress: [
            {{ profile_id: "demo_hero", stage_id: "stg_1", status: "cleared", stars: 3 }},
          ],
          parent_settings: {{ sfx_enabled: true }},
        }};

        assert.equal(await storage.seedIfEmpty(seedData), true);
        assert.equal(await storage.seedIfEmpty(seedData), false);

        // Even if profiles are deleted later, __demo_seeded prevents unexpected re-seed.
        await storage.clear("profiles");
        assert.equal(await storage.seedIfEmpty(seedData), false);

        await storage.resetDemoData(seedData);
        assert.equal((await storage.getAll("profiles")).length, 1);

        // Web Crypto PIN + single-use recovery code.
        const pinRecord = await hashSecret("2468");
        assert.equal(pinRecord.alg, "sha256");
        assert.equal(await verifySecret("2468", pinRecord), true);
        assert.equal(await verifySecret("1234", pinRecord), false);
        assert.equal(await verifySecret("2468", null), false);

        const recCode = createRecoveryCode();
        assert.match(recCode, /^[A-HJ-NP-Z2-9]{{4}}-[A-HJ-NP-Z2-9]{{4}}$/);
        const recRecord = await hashSecret(recCode);

        // Store sensitive settings, receipts, telemetry, and avatar WebP data URL.
        await storage.put("parent_settings", {{ key: "pin_hash_sha256", value: pinRecord }});
        await storage.put("parent_settings", {{
          key: "recovery_code_hash_sha256",
          value: recRecord,
        }});
        await storage.put("parent_settings", {{
          key: "__receipts:demo_hero",
          value: [{{ attempt_id: "a1" }}],
        }});
        await storage.put("telemetry_events", {{
          event_uuid: "evt-1",
          profile_id: "demo_hero",
          event_type: "attempt_lock1",
          ts_ms: 12345,
        }});
        await storage.put("avatars", {{
          profile_id: "demo_hero",
          data_url: "data:image/webp;base64,UklGRh4AAABXRUJQVlA4",
          updated_at: 100,
        }});

        const backup = await storage.exportBackupJson();
        assert.equal(backup.schema_version, "mq_offline_backup_v1");
        assert.equal("telemetry_events" in backup.data, false);
        assert.equal(backup.data.avatars.length, 1);
        assert.equal(
          backup.data.avatars[0].data_url,
          "data:image/webp;base64,UklGRh4AAABXRUJQVlA4"
        );
        const exportedKeys = backup.data.parent_settings.map((e) => e.key);
        assert.equal(exportedKeys.includes("pin_hash_sha256"), false);
        assert.equal(exportedKeys.includes("recovery_code_hash_sha256"), false);
        assert.equal(exportedKeys.includes("__receipts:demo_hero"), false);
        assert.equal(exportedKeys.includes("sfx_enabled"), true);

        // Corrupt backup must throw without mutating existing stores.
        await assert.rejects(
          () => storage.importBackupJson({{
            schema_version: "bad_v0",
            data: {{ profiles: [] }},
          }}),
          /Unsupported backup schema_version/
        );
        await assert.rejects(
          () => storage.importBackupJson({{
            schema_version: "mq_offline_backup_v1",
            data: {{ profiles: [{{}}] }},
          }}),
          /profile_id and display_name/
        );
        assert.equal((await storage.getAll("profiles")).length, 1);

        // Overwrite profile then import backup; avatar & progress restore, PIN stays intact.
        await storage.put("profiles", {{
          profile_id: "other",
          display_name: "Other",
          is_active: 1,
        }});
        await storage.clear("avatars");
        await storage.importBackupJson(backup);

        assert.deepEqual(
          (await storage.getAll("profiles")).map((p) => p.profile_id),
          ["demo_hero"]
        );
        assert.equal(
          (await storage.get("avatars", "demo_hero")).data_url,
          "data:image/webp;base64,UklGRh4AAABXRUJQVlA4"
        );
        assert.equal((await storage.getAll("telemetry_events")).length, 0);
        const storedPin = (await storage.get("parent_settings", "pin_hash_sha256")).value;
        assert.equal(await verifySecret("2468", storedPin), true);

        console.log(JSON.stringify({{ ok: true, recCode }}));
        """
    )
    assert result["ok"] is True


def test_pack_store_bootstrap_lazy_pool_cache_and_visible_parts() -> None:
    pack_url = (OFFLINE_DIR / "pack_store.js").as_uri()
    result = _run_node_module(
        f"""
        import assert from "node:assert/strict";
        import {{ PackStore }} from {json.dumps(pack_url)};

        const calls = [];
        const fixtures = {{
          "./pack-assets/curriculum_graph.json": {{
            schema_version: "1.0",
            chapters: [
              {{ chapter_index: 1, title_zh: "Ch1", title_ivs: "Ch1", biome_id: "b1" }},
            ],
            stages: [
              {{
                stage_id: "stg_1",
                order: 1,
                title_zh: "S1",
                slots: [{{ slot_id: "sl_1", pool_ref: "pool_math_01" }}],
              }},
            ],
          }},
          "./pack-assets/audio_manifest.json": {{
            schema_version: "1.0",
            files: {{ aud_1: {{ file: "audio/aud_1.m4a", locale: "en-US" }} }},
            zh_files: {{ aud_1: {{ file: "audio/aud_1_zh.m4a", locale: "cmn-TW" }} }},
          }},
          "./pack-assets/rule_feedback_catalog.json": {{
            schema_version: "1.0",
            cues: {{
              RULE_TOP_ONLY: {{ rule_badge_id: "b_top", cue: {{ cue_role: "feedback" }} }},
            }},
          }},
          "./world-assets/world_manifest.json": {{
            world_assets_sha8: "deadbeef",
            hq_name: "喵喵樹屋基地",
            avatar_parts: {{
              badge_rookie: {{
                part_id: "badge_rookie",
                layer: "chest_badge",
                unlock_stage_id: "stg_1",
              }},
              badge_future: {{
                part_id: "badge_future",
                layer: "chest_badge",
                unlock_stage_id: "stg_999",
              }},
              pet_panda: {{
                part_id: "pet_panda",
                layer: "pet_companion",
                unlock_source: "daily_gift",
              }},
              hat_star: {{
                part_id: "hat_star",
                layer: "headgear",
                unlock_source: "star_milestone",
                star_cost: 6,
              }},
            }},
          }},
          "./pack-assets/pools/pool_math_01.json": {{
            pool_id: "pool_math_01",
            interaction_type: "two_lock_math_v1",
            concept_id: "add_10",
            variants: [{{ variant_id: "v1", pool_id: "pool_math_01", active: true }}],
          }},
        }};

        const fetchFn = async (url) => {{
          calls.push(url);
          if (!(url in fixtures)) {{
            return {{ ok: false, status: 404, json: async () => ({{}}) }};
          }}
          return {{ ok: true, status: 200, json: async () => fixtures[url] }};
        }};

        const store = new PackStore({{ config: {{ assetBase: "./" }}, fetchFn }});
        await store.loadBootstrap();
        await store.loadBootstrap();
        assert.equal(calls.length, 4);

        assert.equal(store.getStageSpec("stg_1").title_zh, "S1");
        assert.equal(store.getStageSpec("missing"), null);
        assert.equal(store.getRuleFeedbackCatalog().RULE_TOP_ONLY.rule_id, "RULE_TOP_ONLY");

        const visible = store.getVisibleAvatarParts();
        assert.deepEqual(
          Object.keys(visible).sort(),
          ["badge_rookie", "hat_star", "pet_panda"]
        );
        assert.equal(visible.badge_rookie.unlock_source, "stage");
        assert.equal(visible.badge_rookie.rarity, "common");

        // Concurrent + repeated getPool() uses Map cache and fetches only once.
        const [pA, pB] = await Promise.all([
          store.getPool("pool_math_01"),
          store.getPool("pool_math_01.json"),
        ]);
        const pC = await store.getPool("pool_math_01");
        assert.equal(pA.pool_id, "pool_math_01");
        assert.equal(pB, pA);
        assert.equal(pC, pA);
        assert.equal(calls.filter((u) => u.includes("pools/")).length, 1);

        console.log(JSON.stringify({{ ok: true, calls }}));
        """
    )
    assert result["ok"] is True


def test_quota_engine_constants_standard_flow_and_demo_relaxed() -> None:
    quota_url = (OFFLINE_DIR / "quota_engine.js").as_uri()
    sample_ts = 1_767_340_800  # 2026-01-02T08:00:00Z
    py_local_date, py_next_midnight = get_local_date_and_next_midnight("Asia/Taipei", sample_ts)

    result = _run_node_module(
        f"""
        import assert from "node:assert/strict";
        import * as q from {json.dumps(quota_url)};

        assert.equal(q.TURN_SOFT_CAP_SEC, {app_config.TURN_SOFT_CAP_SEC});
        assert.equal(q.TURN_COOLDOWN_SEC, {app_config.TURN_COOLDOWN_SEC});
        assert.equal(q.SINGLE_REST_SEC, {app_config.SINGLE_REST_SEC});
        assert.equal(q.DAILY_ACTIVE_QUOTA_SEC, {app_config.DAILY_ACTIVE_QUOTA_SEC});
        assert.equal(q.DAILY_WALL_CAP_SEC, {app_config.DAILY_WALL_CAP_SEC});
        assert.equal(q.TWILIGHT_TURN_REMAINING_SEC, {app_config.TWILIGHT_TURN_REMAINING_SEC});
        assert.equal(q.TWILIGHT_DAILY_REMAINING_SEC, {app_config.TWILIGHT_DAILY_REMAINING_SEC});
        assert.equal(q.GRACE_CAP_SEC, {app_config.GRACE_CAP_SEC});
        assert.equal(q.HEARTBEAT_DELTA_MAX_SEC, {app_config.HEARTBEAT_DELTA_MAX_SEC});
        assert.equal(q.TOUCH_OVERRIDE_SEC, {app_config.TOUCH_OVERRIDE_SEC});
        assert.equal(
          q.GEAR_LOCKER_MAX_VISITS_PER_TURN,
          {app_config.GEAR_LOCKER_MAX_VISITS_PER_TURN}
        );
        assert.equal(q.GEAR_LOCKER_MAX_SEC, {app_config.GEAR_LOCKER_MAX_SEC});

        const tzInfo = q.getLocalDateAndNextMidnight("Asia/Taipei", {sample_ts});
        assert.equal(tzInfo.local_date, {json.dumps(py_local_date)});
        assert.equal(tzInfo.next_midnight_ts, {py_next_midnight});

        // Standard quota mode (demoRelaxedQuota = false):
        // Active -> twilight -> grace -> single_rest / turn_cooldown / daily_locked.
        let ledger = q.createEmptyLedger("p1", tzInfo.local_date);
        let session = {{ session_id: "s1", profile_id: "p1", last_heartbeat_ts: 1000 }};

        // Clamped delta [0, 30]: 120s jump bills only 30s; inactive touch (> 20s) bills wall only.
        let step = q.evaluateHeartbeat({{
          ledger,
          session,
          lastTouchAgeSec: 25,
          clientState: "STAGE_MAP",
          nowTs: 1120,
          demoRelaxedQuota: false,
        }});
        assert.equal(step.ledger.wall_seconds_used, 30);
        assert.equal(step.ledger.active_seconds_used, 0);

        // Near turn soft cap (600 - 490 = 110 <= 120) -> twilight.
        ledger = {{
          ...q.createEmptyLedger("p1", tzInfo.local_date),
          turn_active_seconds: 470,
          active_seconds_used: 470,
          wall_seconds_used: 470,
        }};
        session = {{ session_id: "s1", profile_id: "p1", last_heartbeat_ts: 2000 }};
        step = q.evaluateHeartbeat({{
          ledger,
          session,
          lastTouchAgeSec: 2,
          clientState: "ENCOUNTER",
          nowTs: 2020,
          demoRelaxedQuota: false,
        }});
        assert.equal(step.response.ledger_status, "twilight");
        assert.equal(step.response.ui_phase, "ENCOUNTER");

        // Hit turn cap -> grace -> after 90s settles to single_rest or turn_cooldown.
        ledger = {{
          ...step.ledger,
          turn_active_seconds: 590,
          active_seconds_used: 590,
          wall_seconds_used: 590,
        }};
        step = q.evaluateHeartbeat({{
          ledger,
          session: step.session,
          lastTouchAgeSec: 1,
          clientState: "ENCOUNTER",
          nowTs: 2035,
          demoRelaxedQuota: false,
        }});
        assert.equal(step.response.ledger_status, "grace");

        const settledSingle = q.settleGraceOrCap(
          step.ledger,
          null,
          2125,
          {{ siblingCanPlayToday: false }}
        );
        assert.equal(settledSingle.status, "single_rest");
        assert.equal(
          q.computeProfileQuotaStatus(settledSingle, null, 2125).status,
          "single_rest"
        );
        assert.throws(() => q.prepareLedgerForSessionStart(settledSingle, null, 2150), /resting/);

        // After rest expires -> new turn starts cleanly.
        const nextTurn = q.prepareLedgerForSessionStart(
          settledSingle,
          null,
          2125 + q.SINGLE_REST_SEC
        );
        assert.equal(nextTurn.status, "active");
        assert.equal(nextTurn.turn_index, 1);

        const settledSibling = q.settleGraceOrCap(
          step.ledger,
          null,
          2125,
          {{ siblingCanPlayToday: true }}
        );
        assert.equal(settledSibling.status, "turn_cooldown");

        // Parent unlock_today resets lock.
        const unlocked = q.applyUnlockToday(
          {{
            ...q.createEmptyLedger("p1", tzInfo.local_date),
            status: "daily_locked",
            active_seconds_used: 1800,
            wall_seconds_used: 1800,
          }},
          null,
          {{ extra_active_seconds: 900, reset_cooldown: true }},
          3000
        );
        assert.equal(unlocked.ledger.status, "active");
        assert.equal(unlocked.snapshot.active_remaining_sec, 900);

        // Demo relaxed mode (demoRelaxedQuota = true):
        // Tracks seconds and keeps 60s locker + 1-visit-per-turn guard, without rest/daily locks.
        let demoLedger = {{
          ...q.createEmptyLedger("demo_hero", tzInfo.local_date),
          active_seconds_used: 2000,
          wall_seconds_used: 3000,
          turn_active_seconds: 700,
          status: "daily_locked",
        }};
        assert.equal(
          q.computeProfileQuotaStatus(demoLedger, null, 4000, {{ demoRelaxedQuota: true }}).status,
          "available"
        );
        demoLedger = q.prepareLedgerForSessionStart(
          demoLedger,
          null,
          4000,
          {{ demoRelaxedQuota: true }}
        );
        assert.equal(demoLedger.status, "active");

        const entered = q.startLockerWindow(demoLedger, 4000);
        assert.equal(entered.response.active, true);
        assert.equal(entered.response.locker_remaining_sec, 60);
        assert.equal(q.isLockerWindowActive(entered.ledger, 4030), true);
        assert.throws(() => q.startLockerWindow(entered.ledger, 4010), /1 visit per turn/);

        // Within 60s window -> ui_phase GEAR_LOCKER; at +60s -> expires and assert throws 409.
        const demoHb1 = q.evaluateHeartbeat({{
          ledger: entered.ledger,
          session: {{ session_id: "s_demo", profile_id: "demo_hero", last_heartbeat_ts: 4000 }},
          lastTouchAgeSec: 1,
          clientState: "STAGE_MAP",
          nowTs: 4030,
          demoRelaxedQuota: true,
        }});
        assert.equal(demoHb1.response.ledger_status, "active");
        assert.equal(demoHb1.response.ui_phase, "GEAR_LOCKER");
        assert.equal(demoHb1.ledger.active_seconds_used, 2030);
        assert.throws(() => q.assertLockerWindowActive(demoHb1.ledger, 4061), /expired/);

        const demoHb2 = q.evaluateHeartbeat({{
          ledger: demoHb1.ledger,
          session: demoHb1.session,
          lastTouchAgeSec: 1,
          clientState: "STAGE_MAP",
          nowTs: 4065,
          demoRelaxedQuota: true,
        }});
        assert.equal(demoHb2.ledger.locker_opened_at_ts, null);
        assert.equal(demoHb2.response.ui_phase, "STAGE_MAP");

        console.log(JSON.stringify({{ ok: true }}));
        """
    )
    assert result == {"ok": True}


def test_storage_browser_idb_range_conversion_and_versionchange() -> None:
    storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
    result = _run_node_module(
        f"""
        import assert from "node:assert/strict";
        import {{ OfflineStorage }} from {json.dumps(storage_url)};

        class FakeIDBKeyRange {{
          constructor(kind, args) {{
            this.kind = kind;
            this.args = args;
          }}
          static bound(lower, upper, lowerOpen = false, upperOpen = false) {{
            return new FakeIDBKeyRange("bound", [lower, upper, lowerOpen, upperOpen]);
          }}
          static lowerBound(lower, open = false) {{
            return new FakeIDBKeyRange("lowerBound", [lower, open]);
          }}
          static upperBound(upper, open = false) {{
            return new FakeIDBKeyRange("upperBound", [upper, open]);
          }}
        }}

        const seenQueries = [];
        let openCount = 0;
        let closedCount = 0;
        let lastDb = null;

        globalThis.IDBKeyRange = FakeIDBKeyRange;
        globalThis.indexedDB = {{
          open() {{
            openCount += 1;
            const req = {{}};
            queueMicrotask(() => {{
              const db = {{
                objectStoreNames: {{ contains: () => true }},
                close() {{
                  closedCount += 1;
                }},
                transaction() {{
                  return {{
                    objectStore() {{
                      return {{
                        index() {{
                          return {{
                            getAll(q) {{
                              seenQueries.push(q);
                              const idxReq = {{}};
                              queueMicrotask(() => {{
                                idxReq.result = [{{ event_uuid: "evt-1" }}];
                                idxReq.onsuccess?.();
                              }});
                              return idxReq;
                            }},
                          }};
                        }},
                      }};
                    }},
                  }};
                }},
              }};
              lastDb = db;
              req.result = db;
              req.onsuccess?.({{ target: {{ result: db }} }});
            }});
            return req;
          }},
        }};

        const storage = new OfflineStorage({{ inMemory: false }});
        const rowsBound = await storage.getAllByIndex(
          "telemetry_events",
          "by_profile_ts",
          {{ lower: ["p1", 100], upper: ["p1", 200], lowerOpen: true, upperOpen: false }}
        );
        assert.equal(rowsBound.length, 1);
        assert.ok(seenQueries[0] instanceof FakeIDBKeyRange);
        assert.equal(seenQueries[0].kind, "bound");
        assert.deepEqual(seenQueries[0].args, [["p1", 100], ["p1", 200], true, false]);

        await storage.getAllByIndex(
          "telemetry_events",
          "by_profile_ts",
          {{ lower: ["p1", 100] }}
        );
        assert.ok(seenQueries[1] instanceof FakeIDBKeyRange);
        assert.equal(seenQueries[1].kind, "lowerBound");

        await storage.getAllByIndex(
          "telemetry_events",
          "by_profile_ts",
          {{ upper: ["p1", 200], upperOpen: true }}
        );
        assert.ok(seenQueries[2] instanceof FakeIDBKeyRange);
        assert.equal(seenQueries[2].kind, "upperBound");

        // Triggering onversionchange must clear _openPromise so subsequent open() reopens.
        lastDb.onversionchange();
        assert.equal(closedCount, 1);
        await storage.open();
        assert.equal(openCount, 2);

        console.log(JSON.stringify({{ ok: true, queries: seenQueries.length, openCount }}));
        """
    )
    assert result == {"ok": True, "queries": 3, "openCount": 2}


def test_storage_import_backup_atomic_on_later_store_keypath_error() -> None:
    storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
    result = _run_node_module(
        f"""
        import assert from "node:assert/strict";
        import {{ OfflineStorage }} from {json.dumps(storage_url)};

        const storage = new OfflineStorage({{ inMemory: true, mode: "full" }});
        await storage.put("profiles", {{
          profile_id: "p_orig",
          display_name: "Original Kid",
          partner_id: "captain_milo",
          is_active: 1,
        }});
        await storage.put("stage_progress", {{
          profile_id: "p_orig",
          stage_id: "stg_orig",
          status: "cleared",
          stars: 3,
        }});

        // Valid profiles array, but stage_progress has missing stage_id keyPath.
        await assert.rejects(
          () => storage.importBackupJson({{
            schema_version: "mq_offline_backup_v1",
            data: {{
              profiles: [
                {{
                  profile_id: "p_new",
                  display_name: "New Kid",
                  partner_id: "captain_milo",
                  is_active: 1,
                }},
              ],
              stage_progress: [{{ profile_id: "p_new" }}],
            }},
          }}),
          /Invalid keyPath value for store 'stage_progress'/
        );

        // Original profiles and stage_progress must remain 100% intact.
        const profiles = await storage.getAll("profiles");
        assert.deepEqual(profiles.map((p) => p.profile_id), ["p_orig"]);
        const stages = await storage.getAll("stage_progress");
        assert.equal(stages.length, 1);
        assert.equal(stages[0].stage_id, "stg_orig");

        console.log(JSON.stringify({{ ok: true }}));
        """
    )
    assert result == {"ok": True}
