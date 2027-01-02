"""Unit tests for subpath-safe asset URL resolution and createApiClient() factory."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSET_URLS_JS = REPO_ROOT / "web" / "js" / "asset_urls.js"
API_CLIENT_JS = REPO_ROOT / "web" / "js" / "api_client.js"
WEB_JS_DIR = REPO_ROOT / "web" / "js"


def _run_node_esm(script: str) -> dict:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Node ESM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip())


def test_asset_urls_server_and_offline_modes() -> None:
    asset_urls_uri = ASSET_URLS_JS.as_uri()
    api_client_uri = API_CLIENT_JS.as_uri()
    script = f"""
import assert from "node:assert/strict";
import {{
  getOfflineConfig,
  isOfflineMode,
  getAssetBase,
  worldAssetUrl,
  packAssetUrl,
  poolJsonUrl,
  resolveAvatarUrl,
  parentPageUrl,
  childPageUrl,
}} from {json.dumps(asset_urls_uri)};
import {{ ApiClient, createApiClient }} from {json.dumps(api_client_uri)};

// 1. Node-safe server mode defaults (no document, no location)
assert.equal(getOfflineConfig(), null);
assert.equal(isOfflineMode(), false);
assert.equal(getAssetBase(), "");
assert.equal(
  worldAssetUrl("parts/badge_rookie.svg", "abcd1234"),
  "/world-assets/parts/badge_rookie.svg?v=abcd1234"
);
assert.equal(
  worldAssetUrl("/world-assets/parts/badge_rookie.svg"),
  "/world-assets/parts/badge_rookie.svg"
);
assert.equal(
  worldAssetUrl("world-assets/items/star.svg", "1122"),
  "/world-assets/items/star.svg?v=1122"
);
assert.equal(
  packAssetUrl("v1.9.0", "audio/aud_001.m4a"),
  "/assets/v1.9.0/audio/aud_001.m4a"
);
assert.equal(
  packAssetUrl("v1.9.0", "/assets/v1.9.0/audio/aud_001.m4a"),
  "/assets/v1.9.0/audio/aud_001.m4a"
);
assert.equal(
  packAssetUrl("v1.9.0", "pack-assets/audio/aud_001.m4a"),
  "/assets/v1.9.0/audio/aud_001.m4a"
);
assert.equal(
  poolJsonUrl("v1.9.0", "pool_math_01"),
  "/assets/v1.9.0/pools/pool_math_01.json"
);
assert.equal(
  poolJsonUrl("v1.9.0", "pool_math_01.json"),
  "/assets/v1.9.0/pools/pool_math_01.json"
);
assert.equal(parentPageUrl(), "/parent");
assert.equal(childPageUrl(), "/");

const serverClient = await createApiClient();
assert.equal(serverClient instanceof ApiClient, true);

// 2. Avatar resolution invariants
assert.equal(
  resolveAvatarUrl("data:image/webp;base64,AAA", 123),
  "data:image/webp;base64,AAA"
);
assert.equal(
  resolveAvatarUrl("blob:https://example.com/item-1", 456),
  "blob:https://example.com/item-1"
);
assert.equal(
  resolveAvatarUrl("/api/v1/avatars/a.webp", 123),
  "/api/v1/avatars/a.webp?t=123"
);
assert.equal(
  resolveAvatarUrl("/api/v1/avatars/a.webp?v=1", 123),
  "/api/v1/avatars/a.webp?v=1&t=123"
);
assert.equal(resolveAvatarUrl(null, 123), null);
assert.equal(resolveAvatarUrl("/api/v1/avatars/a.webp"), "/api/v1/avatars/a.webp");

// 3. Offline #mq-offline-config with default relative "./" assetBase
globalThis.document = {{
  getElementById(id) {{
    if (id !== "mq-offline-config") return null;
    return {{
      textContent: JSON.stringify({{
        mode: "demo",
        assetBase: ".",
        packVersion: "v1.9.0",
      }}),
    }};
  }},
}};
assert.equal(isOfflineMode(), true);
assert.equal(getAssetBase(), ".");
assert.equal(
  worldAssetUrl("parts/badge_rookie.svg", "abcd1234"),
  "./world-assets/parts/badge_rookie.svg?v=abcd1234"
);
assert.equal(
  worldAssetUrl("/world-assets/items/star.svg"),
  "./world-assets/items/star.svg"
);
assert.equal(
  packAssetUrl("v1.9.0", "audio/aud_001.m4a"),
  "./pack-assets/audio/aud_001.m4a"
);
assert.equal(
  packAssetUrl("v1.9.0", "/assets/v1.9.0/audio/aud_001.m4a"),
  "./pack-assets/audio/aud_001.m4a"
);
assert.equal(
  poolJsonUrl("v1.9.0", "pool_math_01"),
  "./pack-assets/pools/pool_math_01.json"
);
assert.equal(parentPageUrl(), "./parent.html");
assert.equal(childPageUrl(), "./index.html");

// 4. Offline #mq-offline-config with subpath assetBase (trailing slash stripped)
globalThis.document = {{
  getElementById(id) {{
    if (id !== "mq-offline-config") return null;
    return {{
      textContent: JSON.stringify({{
        mode: "full",
        assetBase: "/happy-learning/",
        packVersion: "v1.9.0",
      }}),
    }};
  }},
}};
const subpathCfg = getOfflineConfig();
assert.equal(subpathCfg.mode, "full");
assert.equal(subpathCfg.demoRelaxedQuota, false);
assert.equal(subpathCfg.showDemoBanner, false);
assert.equal(getAssetBase(), "/happy-learning");
assert.equal(
  worldAssetUrl("items/star.svg"),
  "/happy-learning/world-assets/items/star.svg"
);
assert.equal(
  packAssetUrl("v1.9.0", "curriculum_graph.json"),
  "/happy-learning/pack-assets/curriculum_graph.json"
);

// 5. Offline ?mode=offline query fallback
delete globalThis.document;
globalThis.location = {{ search: "?mode=offline" }};
const queryDemoCfg = getOfflineConfig();
assert.equal(isOfflineMode(), true);
assert.equal(queryDemoCfg.mode, "demo");
assert.equal(queryDemoCfg.demoRelaxedQuota, true);
assert.equal(queryDemoCfg.showDemoBanner, true);
assert.equal(
  worldAssetUrl("parts/badge_rookie.svg", "abcd1234"),
  "./world-assets/parts/badge_rookie.svg?v=abcd1234"
);
assert.equal(
  packAssetUrl("v1.9.0", "audio/aud_001.m4a"),
  "./pack-assets/audio/aud_001.m4a"
);

globalThis.location = {{ search: "?mode=offline&offline_mode=full" }};
const queryFullCfg = getOfflineConfig();
assert.equal(queryFullCfg.mode, "full");
assert.equal(queryFullCfg.demoRelaxedQuota, false);
assert.equal(queryFullCfg.showDemoBanner, false);

console.log(JSON.stringify({{ ok: true }}));
"""
    result = _run_node_esm(script)
    assert result == {"ok": True}


def test_component_modules_import_without_duplicate_world_asset_url() -> None:
    secret_base_uri = (WEB_JS_DIR / "components" / "secret_base.js").as_uri()
    paper_doll_uri = (WEB_JS_DIR / "components" / "paper_doll_svg.js").as_uri()
    script = f"""
import * as sb from {json.dumps(secret_base_uri)};
import * as pd from {json.dumps(paper_doll_uri)};
console.log(JSON.stringify({{
  hasSecretBase: typeof sb.renderSecretBase === "function",
  hasPaperDoll: typeof pd.renderPaperDollSvg === "function",
}}));
"""
    result = _run_node_esm(script)
    assert result == {"hasSecretBase": True, "hasPaperDoll": True}


def test_no_hardcoded_root_asset_paths_outside_asset_urls() -> None:
    pattern = re.compile(r"""["'`]/(world-assets|assets)/""")
    offenders: list[str] = []
    for js_file in sorted(WEB_JS_DIR.rglob("*.js")):
        if js_file == ASSET_URLS_JS:
            continue
        text = js_file.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                offenders.append(f"{js_file.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")
    assert offenders == [], "Found hardcoded root asset paths:\n" + "\n".join(offenders)
