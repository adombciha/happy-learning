"""Regression test verifying _handleStageClearedVictory preserves session reward/SFX state."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
UI_WORKSPACE_PATH = REPO_ROOT / "web" / "js" / "ui_workspace.js"


def test_stage_clear_preserves_sfx_outfits_secret_base_and_total_stars(tmp_path: Path) -> None:
    """Clearing a stage must not reset sfxEnabled, outfits, secretBase, or cumulative stars."""
    raw_src = UI_WORKSPACE_PATH.read_text(encoding="utf-8")
    js_dir_url = (REPO_ROOT / "web" / "js").as_uri() + "/"
    patched = (
        raw_src.replace('from "./', f'from "{js_dir_url}')
        .replace("class WorkspaceApp {", "export class WorkspaceApp {", 1)
    )
    boot_marker = 'const appRoot = document.getElementById("app-root");'
    assert boot_marker in patched
    patched = patched.split(boot_marker, 1)[0]

    mod_path = tmp_path / "ui_workspace_testable.mjs"
    mod_path.write_text(patched, encoding="utf-8")

    harness = f"""
globalThis.window = {{ addEventListener() {{}} }};
globalThis.document = {{
  getElementById() {{ return null; }},
  body: {{ dataset: {{}} }},
}};

const {{ WorkspaceApp }} = await import({json.dumps(mod_path.as_uri())});
const rootEl = {{
  dataset: {{}},
  innerHTML: "",
  querySelector() {{ return null; }},
  querySelectorAll() {{ return []; }},
}};
const app = new WorkspaceApp(rootEl);

app.activeProfile = {{
  profile_id: "twin_a",
  unlocked_parts: ["badge_rookie"],
  equipped_parts: {{}},
}};
app.stageManifest = {{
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

app.sfxEnabled = false;
app.totalStars = 12;
app.outfits = [
  {{
    slot_index: 1,
    label: "穿搭 1",
    partner_id: "red_panda",
    equipped_parts: {{ chest_badge: "badge_rookie" }},
    updated_at: 100,
  }},
];
app.secretBase = {{
  scene_bg_part_id: "bg_bamboo_forest",
  placed_items: [{{ part_id: "pet_panda", slot_index: 0 }}],
  updated_at: 100,
}};

app.render = () => {{}};
app.media.playCue = () => {{}};
const sfxCalls = [];
app.media.playSfx = (id, opts) => {{
  sfxCalls.push({{ id, opts }});
  return false;
}};

// Case 1: Clear new stage stg_s2 with 3 stars -> totalStars should advance 12 -> 15
app.currentStage = {{ stage_id: "stg_s2", order: 2 }};
app._handleStageClearedVictory({{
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
clearTimeout(app._dispatchTimer);

const afterNewStage = {{
  sfxEnabled: app.sfxEnabled,
  sfxCalls: [...sfxCalls],
  outfits: app.outfits,
  secretBase: app.secretBase,
  totalStars: app.totalStars,
}};

// Case 2: Replay already-3-star stage stg_s1 with 3 stars -> totalStars must stay 15
app.currentStage = {{ stage_id: "stg_s1", order: 1 }};
app._handleStageClearedVictory({{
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
clearTimeout(app._dispatchTimer);

console.log(JSON.stringify({{
  afterNewStage,
  totalStarsAfterReplay: app.totalStars,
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
    assert after_new["outfits"][0]["label"] == "穿搭 1"
    assert after_new["secretBase"]["scene_bg_part_id"] == "bg_bamboo_forest"
    assert after_new["secretBase"]["placed_items"] == [{"part_id": "pet_panda", "slot_index": 0}]
    assert after_new["totalStars"] == 15
    assert data["totalStarsAfterReplay"] == 15
