"""Regression test for MediaController AbortController & releaseAll() concurrency."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MEDIA_JS_URL = (REPO_ROOT / "web" / "js" / "media_controller.js").as_uri()
CAPTURE_JS_URL = (REPO_ROOT / "web" / "js" / "capture_jpeg.js").as_uri()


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
  {{ stage_id: "stg_test" }},
  {{ files: {{ cue1: "audio/cue1.m4a" }} }},
  {{ packVersion: "v1", assetIds: ["cue1"] }}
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
  {{ stage_id: "stg_test" }},
  {{ files: {{ cue_old: "audio/cue_old.m4a" }} }},
  {{ packVersion: "v1", assetIds: ["cue_old"] }}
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


def test_capture_jpeg_purity_backoff_mutex_and_media_controller_surface() -> None:
    """Verify capture_jpeg.js purity/backoff/mutex and MediaController surface."""
    harness = f"""
import assert from "node:assert/strict";

const captureMod = await import({json.dumps(CAPTURE_JS_URL)});
const mediaMod = await import({json.dumps(MEDIA_JS_URL)});

const {{ captureElementToJpegBlob, createFrameCapturer, readFileAsImage }} = captureMod;
const {{ MediaController }} = mediaMod;

assert.equal(typeof captureElementToJpegBlob, "function");
assert.equal(typeof createFrameCapturer, "function");
assert.equal(typeof readFileAsImage, "function");

// Legacy audio/capture methods must be removed; getVideoElement must exist
assert.equal(MediaController.prototype.playCue, undefined);
assert.equal(MediaController.prototype.playCueWithOptionalZh, undefined);
assert.equal(MediaController.prototype.captureJpegFrame, undefined);
assert.equal(typeof MediaController.prototype.getVideoElement, "function");

const mc = new MediaController();
const fakeVideoRef = {{ readyState: 2, videoWidth: 960, videoHeight: 720, srcObject: {{}} }};
mc.attachElements(fakeVideoRef, {{ ignored: true }});
assert.equal(mc.getVideoElement(), fakeVideoRef);

// Video with readyState < 2 returns null
assert.equal(
  await captureElementToJpegBlob({{ readyState: 1, videoWidth: 640, videoHeight: 480 }}),
  null
);

// Quality backoff + 480px maxDim bounding
const drawCalls = [];
const qualityAttempts = [];
let resolvePendingBlob = null;
const fakeCanvas = {{
  width: 0,
  height: 0,
  getContext(kind) {{
    assert.equal(kind, "2d");
    return {{
      drawImage(src, x, y, w, h) {{
        drawCalls.push({{ src, x, y, w, h }});
      }},
    }};
  }},
  toBlob(cb, mime, quality) {{
    assert.equal(mime, "image/jpeg");
    qualityAttempts.push(quality);
    if (resolvePendingBlob) {{
      const fn = resolvePendingBlob;
      resolvePendingBlob = null;
      fn(cb, quality);
      return;
    }}
    // First quality (0.78) exceeds 102400 bytes; second (0.6) fits
    const size = quality > 0.7 ? 150000 : 42000;
    cb({{ size, type: mime, quality }});
  }},
}};

const blob = await captureElementToJpegBlob(fakeVideoRef, {{ canvasEl: fakeCanvas }});
assert.equal(fakeCanvas.width, 480);
assert.equal(fakeCanvas.height, 360);
assert.deepEqual(qualityAttempts, [0.78, 0.6]);
assert.equal(blob.size, 42000);
assert.equal(drawCalls.length, 1);

// Image element scaling (tall image 600x1200 -> 240x480)
const imgBlob = await captureElementToJpegBlob(
  {{ naturalWidth: 600, naturalHeight: 1200 }},
  {{ canvasEl: fakeCanvas }}
);
assert.equal(fakeCanvas.width, 240);
assert.equal(fakeCanvas.height, 480);
assert.equal(imgBlob.size, 42000);

// createFrameCapturer inFlight mutex prevents overlapping captures
const capturer = createFrameCapturer({{ canvasEl: fakeCanvas }});
let heldCb = null;
resolvePendingBlob = (cb) => {{
  heldCb = cb;
}};
const p1 = capturer.capture(fakeVideoRef);
const p2 = capturer.capture(fakeVideoRef);
assert.equal(await p2, null);
heldCb({{ size: 1234, type: "image/jpeg" }});
const r1 = await p1;
assert.equal(r1.size, 1234);

console.log(JSON.stringify({{ ok: true }}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(proc.stdout.strip())["ok"] is True


def test_init_media_resumes_audiocontext_in_strict_order_on_non_ios() -> None:
    """initMedia must run getUserMedia -> AudioContext.resume -> audioSession on desktop."""
    harness = f"""
import assert from "node:assert/strict";

const order = [];
class FakeAudioContext {{
  constructor() {{
    this.state = "suspended";
    this.destination = {{}};
  }}
  resume() {{
    order.push("AudioContext.resume");
    this.state = "running";
    return Promise.resolve();
  }}
  close() {{ return Promise.resolve(); }}
}}

Object.defineProperty(globalThis, "navigator", {{
  configurable: true,
  value: {{
    userAgent: "Mozilla/5.0 (X11; Linux x86_64)",
    maxTouchPoints: 0,
    mediaDevices: {{
      async getUserMedia() {{
        order.push("getUserMedia");
        return {{ getTracks: () => [] }};
      }},
    }},
    audioSession: {{
      _type: "auto",
      get type() {{ return this._type; }},
      set type(v) {{
        this._type = v;
        order.push("audioSession");
      }},
    }},
  }},
}});
globalThis.AudioContext = FakeAudioContext;

const {{ MediaController }} = await import({json.dumps(MEDIA_JS_URL)});

// preloadStageAudio must NOT call AudioContext.resume (unlockAudio defaults to false)
const mcPreload = new MediaController();
globalThis.fetch = async () => ({{
  ok: true,
  status: 200,
  async arrayBuffer() {{ return new ArrayBuffer(8); }},
}});
mcPreload.preloadStageAudio(
  {{ stage_id: "s" }},
  {{ files: {{ c1: "audio/c1.m4a" }} }},
  {{ packVersion: "v1", assetIds: ["c1"] }}
);
await new Promise((r) => setTimeout(r, 0));
assert.deepEqual(order, []);

// initMedia must invoke getUserMedia -> AudioContext.resume -> audioSession
const mc = new MediaController();
await mc.initMedia({{ useCamera: true }});
assert.deepEqual(order, ["getUserMedia", "AudioContext.resume", "audioSession"]);

console.log(JSON.stringify({{ ok: true }}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(proc.stdout.strip())["ok"] is True
