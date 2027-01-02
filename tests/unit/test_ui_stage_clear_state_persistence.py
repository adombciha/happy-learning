"""Direct Node ESM seam tests for headless WorkspaceCoordinator & stateless views."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
COORDINATOR_URL = (REPO_ROOT / "web" / "js" / "workspace_coordinator.js").as_uri()
STAGE_MAP_VIEW_URL = (REPO_ROOT / "web" / "js" / "views" / "stage_map_view.js").as_uri()
MISSIONS_VIEW_URL = (REPO_ROOT / "web" / "js" / "views" / "daily_missions_view.js").as_uri()
GIFT_VIEW_URL = (REPO_ROOT / "web" / "js" / "views" / "gift_modal_view.js").as_uri()


def test_workspace_coordinator_import_has_zero_dom_or_autoboot_side_effects() -> None:
    """Importing coordinator and view modules in bare Node must have no DOM side effects."""
    harness = f"""
import assert from "node:assert/strict";

assert.equal(typeof globalThis.document, "undefined");
assert.equal(typeof globalThis.window, "undefined");
assert.equal(typeof globalThis.localStorage, "undefined");

const coordMod = await import({json.dumps(COORDINATOR_URL)});
const stageViewMod = await import({json.dumps(STAGE_MAP_VIEW_URL)});
const missionsViewMod = await import({json.dumps(MISSIONS_VIEW_URL)});
const giftViewMod = await import({json.dumps(GIFT_VIEW_URL)});

assert.equal(typeof coordMod.WorkspaceCoordinator, "function");
assert.equal(typeof stageViewMod.renderStageMapView, "function");
assert.equal(typeof missionsViewMod.renderDailyMissionsBarHtml, "function");
assert.equal(typeof giftViewMod.renderDailyGiftUnboxModalHtml, "function");
console.log(JSON.stringify({{ ok: true }}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(proc.stdout.strip()) == {"ok": True}


def test_stage_clear_preserves_sfx_outfits_secret_base_and_total_stars() -> None:
    """Clearing a stage preserves sfxEnabled, outfits, secretBase, and cumulative stars."""
    harness = f"""
import assert from "node:assert/strict";
const {{ WorkspaceCoordinator }} = await import({json.dumps(COORDINATOR_URL)});

const scheduledTimeouts = [];
const scheduledIntervals = [];
let nextTimerId = 1;
const fakeTimers = {{
  setTimeout(fn, ms) {{
    const id = nextTimerId++;
    scheduledTimeouts.push({{ id, fn, ms, cleared: false }});
    return id;
  }},
  clearTimeout(id) {{
    const item = scheduledTimeouts.find((t) => t.id === id);
    if (item) item.cleared = true;
  }},
  setInterval(fn, ms) {{
    const id = nextTimerId++;
    scheduledIntervals.push({{ id, fn, ms, cleared: false }});
    return id;
  }},
  clearInterval(id) {{
    const item = scheduledIntervals.find((t) => t.id === id);
    if (item) item.cleared = true;
  }},
  now: () => 1700000000000,
  perfNow: () => 1000,
}};

const sfxCalls = [];
const snapshots = [];
const fakeApi = {{
  getCapabilities: () => ({{
    mode: "online",
    isOffline: false,
    requiresDevicePair: true,
    supportsVision: false,
    supportsStarterProfile: false,
    showDemoBanner: false,
    parentHref: "/parent",
  }}),
  reportClientHealth() {{}},
  reportBehaviorTelemetry() {{}},
}};
const fakeMedia = {{
  mediaStream: null,
  playCueForVoice() {{}},
  playZhCue() {{}},
  hasZhAudio: () => false,
  playSfx(id, opts) {{
    sfxCalls.push({{ id, opts }});
    return false;
  }},
  releaseStageAudio() {{}},
  releaseAll() {{}},
}};

const coord = new WorkspaceCoordinator({{
  api: fakeApi,
  media: fakeMedia,
  captureFrame: async () => null,
  timers: fakeTimers,
  onSnapshot: (snap, meta) => {{
    snapshots.push({{
      changeKind: meta.changeKind,
      topPhase: snap.topPhase,
      subPhase: snap.subPhase,
      totalStars: snap.totalStars,
    }});
  }},
}});

coord.activeProfile = {{
  profile_id: "twin_a",
  unlocked_parts: ["badge_rookie"],
  equipped_parts: {{}},
}};
coord.stageManifest = {{
  stages: [
    {{
      stage_id: "stg_s1",
      order: 1,
      progress: {{ status: "cleared", stars: 3, independent_rate: 1.0 }},
    }},
    {{
      stage_id: "stg_s2",
      order: 2,
      unlock_after_stage_id: "stg_s1",
      progress: {{ status: "available", stars: 0, independent_rate: 0.0 }},
    }},
  ],
}};

coord.sfxEnabled = false;
coord.totalStars = 12;
coord.outfits = [
  {{
    slot_index: 1,
    label: "Outfit 1",
    partner_id: "red_panda",
    equipped_parts: {{ chest_badge: "badge_rookie" }},
    updated_at: 100,
  }},
];
coord.secretBase = {{
  scene_bg_part_id: "bg_bamboo_forest",
  placed_items: [{{ part_id: "pet_panda", slot_index: 0 }}],
  updated_at: 100,
}};

// Case 1: Clear new stage stg_s2 with 3 stars -> totalStars should advance 12 -> 15
coord.currentStage = {{ stage_id: "stg_s2", order: 2 }};
coord.handleStageClearedVictory({{
  stars: 3,
  newly_unlocked_parts: ["hat_patrol_blue"],
  daily_missions: {{
    local_date: "2027-01-02",
    missions: [],
    completed_count: 1,
    gift_earned: false,
    gift_claimed: false,
  }},
  unclaimed_gift_count: 0,
  reward_days_completed: 0,
}});

const snapAfterNewStage = coord.getSnapshot();
const afterNewStage = {{
  sfxEnabled: snapAfterNewStage.sfxEnabled,
  sfxCalls: [...sfxCalls],
  outfits: snapAfterNewStage.outfits,
  secretBase: snapAfterNewStage.secretBase,
  totalStars: snapAfterNewStage.totalStars,
  unlockedParts: snapAfterNewStage.activeProfile.unlocked_parts,
  topPhase: snapAfterNewStage.topPhase,
  subPhase: snapAfterNewStage.subPhase,
}};

// Trigger victory payoff completion timer -> transitions to REWARD_EQUIP
const victoryTimeout = scheduledTimeouts.find((t) => !t.cleared && t.ms === 1600);
assert.ok(victoryTimeout, "Expected 1600ms victory payoff timeout");
victoryTimeout.fn();
assert.equal(coord.getSnapshot().topPhase, "REWARD_EQUIP");

// Case 2: Replay already-3-star stage stg_s1 with 3 stars -> totalStars must stay 15
coord.currentStage = {{ stage_id: "stg_s1", order: 1 }};
coord.handleStageClearedVictory({{
  stars: 3,
  newly_unlocked_parts: [],
  daily_missions: {{
    local_date: "2027-01-02",
    missions: [],
    completed_count: 2,
    gift_earned: false,
    gift_claimed: false,
  }},
  unclaimed_gift_count: 0,
  reward_days_completed: 0,
}});

coord.dispose();

console.log(JSON.stringify({{
  afterNewStage,
  totalStarsAfterReplay: coord.getSnapshot().totalStars,
  snapshots,
  allTimeoutsCleared: scheduledTimeouts
    .filter((t) => t.ms === 1600)
    .every((t) => t.cleared || t === victoryTimeout),
}}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout.strip())
    after_new = data["afterNewStage"]

    assert after_new["sfxEnabled"] is False
    assert after_new["sfxCalls"] == [{"id": "sfx_stage_clear", "opts": {"enabled": False}}]
    assert len(after_new["outfits"]) == 1
    assert after_new["outfits"][0]["label"] == "Outfit 1"
    assert after_new["secretBase"]["scene_bg_part_id"] == "bg_bamboo_forest"
    assert after_new["secretBase"]["placed_items"] == [{"part_id": "pet_panda", "slot_index": 0}]
    assert after_new["totalStars"] == 15
    assert "hat_patrol_blue" in after_new["unlockedParts"]
    assert after_new["topPhase"] == "ENCOUNTER"
    assert after_new["subPhase"] == "BOSS_PAYOFF"
    assert data["totalStarsAfterReplay"] == 15
    assert all(s["changeKind"] == "full" for s in data["snapshots"])


def test_coordinator_emits_chrome_for_heartbeat_and_locker_tick_and_full_for_transitions() -> None:
    """Heartbeat and gear-locker 1s countdown emit 'chrome', while phase changes emit 'full'."""
    harness = f"""
import assert from "node:assert/strict";
const {{ WorkspaceCoordinator }} = await import({json.dumps(COORDINATOR_URL)});

const intervals = [];
let nextId = 1;
const fakeTimers = {{
  setTimeout: () => nextId++,
  clearTimeout: () => {{}},
  setInterval: (fn, ms) => {{
    const entry = {{ id: nextId++, fn, ms, cleared: false }};
    intervals.push(entry);
    return entry.id;
  }},
  clearInterval: (id) => {{
    const item = intervals.find((x) => x.id === id);
    if (item) item.cleared = true;
  }},
  now: () => 1700000000000,
  perfNow: () => 1000,
}};

const emitted = [];
let beforeUnloadState = null;
const fakeApi = {{
  getCapabilities: () => ({{
    mode: "online",
    isOffline: false,
    requiresDevicePair: true,
    supportsVision: false,
    supportsStarterProfile: false,
    showDemoBanner: false,
    parentHref: "/parent",
  }}),
  async startSession() {{
    return {{
      session_id: "sess_1",
      ui_phase: "STAGE_MAP",
      stage_manifest: {{
        stages: [{{
          stage_id: "s1",
          order: 1,
          chapter: 1,
          progress: {{ status: "available", stars: 0 }},
        }}],
      }},
      world_manifest: {{}},
      quota: {{ ledger_status: "active", turn_remaining_sec: 600, active_remaining_sec: 1200 }},
      display_prefs: {{ ui_language: "zh-TW-bpmf", voice_locale: "en-US" }},
    }};
  }},
  async heartbeat() {{
    return {{
      ui_phase: "STAGE_MAP",
      ledger_status: "twilight",
      active_remaining_sec: 120,
      turn_remaining_sec: 90,
      wall_remaining_sec: 90,
      rest_remaining_sec: 0,
      nudge_ready: true,
    }};
  }},
  async enterLocker() {{
    return {{ locker_visits_this_turn: 1, locker_remaining_sec: 60 }};
  }},
  async exitLocker() {{}},
  reportClientHealth() {{}},
}};

const coord = new WorkspaceCoordinator({{
  api: fakeApi,
  timers: fakeTimers,
  onSnapshot: (snap, meta) => {{
    emitted.push({{
      changeKind: meta.changeKind,
      snapshotChangeKind: snap.changeKind,
      topPhase: snap.topPhase,
      quotaBanner: snap.quotaBanner,
      nudgeVisible: snap.nudgeVisible,
      lockerRemainingSec: snap.lockerRemainingSec,
    }});
  }},
  onBeforeUnloadGuard: (isActive) => {{
    beforeUnloadState = isActive;
  }},
}});

await coord.startProfileSession({{
  profile_id: "twin_a",
  unlocked_parts: [],
  equipped_parts: {{}},
}});
assert.equal(emitted.at(-1).changeKind, "full");
assert.equal(emitted.at(-1).topPhase, "STAGE_MAP");
assert.equal(beforeUnloadState, false);

// Trigger 15s heartbeat -> emits chrome-only snapshot
const hbInterval = intervals.find((x) => !x.cleared && x.ms === 15000);
assert.ok(hbInterval);
await hbInterval.fn();
assert.equal(emitted.at(-1).changeKind, "chrome");
assert.equal(emitted.at(-1).snapshotChangeKind, "chrome");
assert.equal(emitted.at(-1).quotaBanner, "TWILIGHT_BANNER");
assert.equal(emitted.at(-1).nudgeVisible, true);

// Enter Gear Locker -> full, then 1s countdown -> chrome
await coord.openGearLocker();
assert.equal(emitted.at(-1).changeKind, "full");
assert.equal(emitted.at(-1).topPhase, "GEAR_LOCKER");

const lockerInterval = intervals.find((x) => !x.cleared && x.ms === 1000);
assert.ok(lockerInterval);
lockerInterval.fn();
assert.equal(emitted.at(-1).changeKind, "chrome");
assert.equal(emitted.at(-1).lockerRemainingSec, 59);

coord.dispose();
assert.ok(intervals.every((x) => x.cleared), "dispose() must clear all intervals");
console.log(JSON.stringify({{ ok: true }}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(proc.stdout.strip()) == {"ok": True}
