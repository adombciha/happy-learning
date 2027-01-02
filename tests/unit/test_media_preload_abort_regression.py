"""Regression test for MediaController AbortController & releaseAll() concurrency."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MEDIA_JS_URL = (REPO_ROOT / "web" / "js" / "media_controller.js").as_uri()


def test_release_all_aborts_both_sfx_and_stage_preloads_without_null_audioctx_error() -> None:
    """Concurrent preloadSfx + preloadStageAudio followed by releaseAll() must abort both."""
    harness = f"""
const abortedUrls = [];
const healthIssues = [];
const pending = [];

class FakeGain {{
  constructor() {{ this.gain = {{ value: 1 }}; }}
  connect() {{}}
  disconnect() {{}}
}}
class FakeSrc {{
  connect() {{}}
  disconnect() {{}}
  start() {{}}
  stop() {{}}
}}
class FakeAudioContext {{
  constructor() {{
    this.state = "suspended";
    this.destination = {{}};
  }}
  async resume() {{ this.state = "running"; }}
  async close() {{}}
  async decodeAudioData() {{ return {{ duration: 0.25 }}; }}
  createBufferSource() {{ return new FakeSrc(); }}
  createGain() {{ return new FakeGain(); }}
}}

globalThis.AudioContext = FakeAudioContext;
globalThis.fetch = (url, opts = {{}}) =>
  new Promise((resolve, reject) => {{
    if (opts.signal) {{
      if (opts.signal.aborted) {{
        abortedUrls.push(url);
        const err = new Error("Aborted");
        err.name = "AbortError";
        return reject(err);
      }}
      opts.signal.addEventListener("abort", () => {{
        abortedUrls.push(url);
        const err = new Error("Aborted");
        err.name = "AbortError";
        reject(err);
      }});
    }}
    pending.push({{ url, resolve }});
  }});

const {{ MediaController }} = await import({json.dumps(MEDIA_JS_URL)});
const mc = new MediaController({{
  onHealthIssue: (kind, details) => healthIssues.push({{ kind, details }}),
}});

const pSfx = mc.preloadSfx({{
  sfx: [{{ sfx_id: "sfx_click", asset_path: "sfx/sfx_click.wav" }}],
}});
await new Promise((r) => setTimeout(r, 0));

const pStage = mc.preloadStageAudio(
  "v1",
  {{ files: {{ cue1: "audio/cue1.m4a" }} }},
  ["cue1"]
);
await new Promise((r) => setTimeout(r, 0));

mc.releaseAll();

for (const req of pending) {{
  req.resolve({{
    ok: true,
    status: 200,
    async arrayBuffer() {{ return new ArrayBuffer(8); }},
  }});
}}
await Promise.allSettled([pSfx, pStage]);

console.log(JSON.stringify({{
  abortedUrls,
  healthIssues,
  stageSize: mc._stageBuffers.size,
  sfxSize: mc._sfxBuffers.size,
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
    assert set(data["abortedUrls"]) == {
        "/world-assets/sfx/sfx_click.wav",
        "/assets/v1/audio/cue1.m4a",
    }
    assert data["healthIssues"] == []
    assert data["stageSize"] == 0
    assert data["sfxSize"] == 0


def test_release_stage_audio_aborts_inflight_stage_fetch() -> None:
    """Exiting a stage mid-preload must abort stage fetch and not leak stale buffers."""
    harness = f"""
const abortedUrls = [];
const pending = [];

class FakeAudioContext {{
  constructor() {{ this.state = "running"; this.destination = {{}}; }}
  async resume() {{}}
  async close() {{}}
  async decodeAudioData() {{ return {{ duration: 0.25 }}; }}
}}

globalThis.AudioContext = FakeAudioContext;
globalThis.fetch = (url, opts = {{}}) =>
  new Promise((resolve, reject) => {{
    if (opts.signal) {{
      opts.signal.addEventListener("abort", () => {{
        abortedUrls.push(url);
        const err = new Error("Aborted");
        err.name = "AbortError";
        reject(err);
      }});
    }}
    pending.push({{ url, resolve }});
  }});

const {{ MediaController }} = await import({json.dumps(MEDIA_JS_URL)});
const mc = new MediaController();

const pStage = mc.preloadStageAudio(
  "v1",
  {{ files: {{ cue_old: "audio/cue_old.m4a" }} }},
  ["cue_old"]
);
await new Promise((r) => setTimeout(r, 0));

mc.releaseStageAudio();

for (const req of pending) {{
  req.resolve({{
    ok: true,
    status: 200,
    async arrayBuffer() {{ return new ArrayBuffer(8); }},
  }});
}}
await Promise.allSettled([pStage]);

console.log(JSON.stringify({{
  abortedUrls,
  stageSize: mc._stageBuffers.size,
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
    assert data["abortedUrls"] == ["/assets/v1/audio/cue_old.m4a"]
    assert data["stageSize"] == 0
