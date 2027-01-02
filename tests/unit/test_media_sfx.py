"""Unit tests verifying independent non-interrupting Web Audio SFX in MediaController."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MEDIA_JS_URL = (REPO_ROOT / "web" / "js" / "media_controller.js").as_uri()


def _run_node_sfx_harness(script_body: str) -> dict:
    harness = f"""
const createdSources = [];
const createdGains = [];
const fetchedUrls = [];
let activeCueStopped = false;

class FakeGainNode {{
  constructor() {{
    this.gain = {{ value: 1 }};
    this.connectedTo = [];
  }}
  connect(dest) {{
    this.connectedTo.push(dest);
  }}
  disconnect() {{}}
}}

class FakeBufferSource {{
  constructor() {{
    this.buffer = null;
    this.connectedTo = [];
    this.started = false;
    this.stopped = false;
    this.onended = null;
  }}
  connect(dest) {{
    this.connectedTo.push(dest);
  }}
  disconnect() {{}}
  start(when) {{
    this.started = true;
    this.startedAt = when;
  }}
  stop() {{
    this.stopped = true;
  }}
}}

class FakeAudioContext {{
  constructor() {{
    this.state = "running";
    this.destination = {{ kind: "destination" }};
  }}
  async resume() {{
    this.state = "running";
  }}
  async decodeAudioData(arrBuf) {{
    return {{ duration: 0.25, byteLength: arrBuf.byteLength }};
  }}
  createBufferSource() {{
    const src = new FakeBufferSource();
    createdSources.push(src);
    return src;
  }}
  createGain() {{
    const g = new FakeGainNode();
    createdGains.push(g);
    return g;
  }}
}}

globalThis.AudioContext = FakeAudioContext;
globalThis.fetch = async (url) => {{
  fetchedUrls.push(url);
  return {{
    ok: true,
    status: 200,
    async arrayBuffer() {{
      return new ArrayBuffer(16);
    }},
  }};
}};

const {{ MediaController }} = await import({json.dumps(MEDIA_JS_URL)});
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


def test_preload_sfx_and_non_interrupting_playback() -> None:
    result = _run_node_sfx_harness(
        """
const mc = new MediaController();
await mc.preloadSfx({
  world_assets_sha8: "abc12345",
  sfx: {
    sfx_click: { sfx_id: "sfx_click", asset_path: "sfx/sfx_click.wav", volume: 0.6 },
    sfx_equip_pop: { sfx_id: "sfx_equip_pop", asset_path: "sfx/sfx_equip_pop.wav", volume: 0.75 },
    sfx_gift_open: { sfx_id: "sfx_gift_open", asset_path: "sfx/sfx_gift_open.wav", volume: 0.85 },
  },
});

// Simulate an active English/cmn-TW voice cue playing on _activeSource
const voiceSource = new FakeBufferSource();
mc._activeSource = voiceSource;
const origStop = mc.stopCurrentCue.bind(mc);
let stopCurrentCueCalled = false;
mc.stopCurrentCue = () => {
  stopCurrentCueCalled = true;
  return origStop();
};

const played = mc.playSfx("sfx_equip_pop", { enabled: true });
const sfxSrc = createdSources[createdSources.length - 1];
const sfxGain = createdGains[createdGains.length - 1];

console.log(JSON.stringify({
  fetchedUrls,
  bufferedKeys: Array.from(mc._sfxBuffers.keys()),
  volumeEquip: mc._sfxVolumes.get("sfx_equip_pop"),
  played,
  stopCurrentCueCalled,
  voiceStopped: voiceSource.stopped,
  activeSourceSame: mc._activeSource === voiceSource,
  createdSourcesCount: createdSources.length,
  sfxStarted: sfxSrc?.started === true,
  sfxConnectedToGain: sfxSrc?.connectedTo?.[0] === sfxGain,
  gainValue: sfxGain?.gain?.value,
  gainConnectedToDest: sfxGain?.connectedTo?.[0] === mc.audioCtx.destination,
}));
"""
    )
    assert result["fetchedUrls"] == [
        "/world-assets/sfx/sfx_click.wav?v=abc12345",
        "/world-assets/sfx/sfx_equip_pop.wav?v=abc12345",
        "/world-assets/sfx/sfx_gift_open.wav?v=abc12345",
    ]
    assert set(result["bufferedKeys"]) == {"sfx_click", "sfx_equip_pop", "sfx_gift_open"}
    assert result["volumeEquip"] == 0.75
    assert result["played"] is True
    assert result["stopCurrentCueCalled"] is False
    assert result["voiceStopped"] is False
    assert result["activeSourceSame"] is True
    assert result["createdSourcesCount"] == 1
    assert result["sfxStarted"] is True
    assert result["sfxConnectedToGain"] is True
    assert result["gainValue"] == 0.75
    assert result["gainConnectedToDest"] is True


def test_play_sfx_disabled_is_noop_and_missing_id_safe() -> None:
    result = _run_node_sfx_harness(
        """
const mc = new MediaController();
await mc.preloadSfx({
  sfx: [
    { sfx_id: "sfx_click", asset_path: "sfx/sfx_click.wav", volume: 0.6 },
  ],
});
const playedDisabled = mc.playSfx("sfx_click", { enabled: false });
const playedMissing = mc.playSfx("sfx_nonexistent", { enabled: true });
console.log(JSON.stringify({
  playedDisabled,
  playedMissing,
  createdSourcesCount: createdSources.length,
  createdGainsCount: createdGains.length,
}));
"""
    )
    assert result["playedDisabled"] is False
    assert result["playedMissing"] is False
    assert result["createdSourcesCount"] == 0
    assert result["createdGainsCount"] == 0
