# `v0.22.0` 零伺服器單機離線版與 Demo 建置 設計文件

- **日期**：2027-01-02
- **狀態**：定稿（待家長審閱核准）
- **排程依賴**：排在 **`v0.21.0`（含原規格 Milestone 1 可愛紙娃娃／每日禮盒／SFX 與 Milestone 2 最愛穿搭／秘密基地，由 Teamwork 合併執行為 `v0.21.0`）全部完成並驗收後** 再開始規劃與實作，確保單機引擎一次完整對齊 `v0.21.0` 契約。
- **選定方案**：方案 1（純靜態網頁／PWA 單機引擎 `OfflineApiClient` ＋ `IndexedDB` ＋ `demo`／`full` 雙模式建置）
- **規模評估**：中大型專案，單一 `v0.22.0` 里程碑（約 6 個實作任務）。

---

## 1. 專案意圖與核心背景（Intent & Why）

- **當下主要目標（Demo）**：產出一份**不需要啟動任何 Python Server、不用安裝環境、不用配對碼**的純靜態展示包，可直接放到 GitHub Pages／Cloudflare Pages／Netlify 貼連結讓人秒開體驗，或帶去沒網路的地方以離線 PWA 展示。
- **未來延伸目標（Friend Release）**：同一套單機架構日後可直接切換成 `--mode full` 打包完整 160 關給其他朋友家的孩子離線遊玩，零重工。
- **既有架構優勢（Read-only Codebase Recon）**：
  - 前端所有網路呼叫皆集中於 [`web/js/api_client.js`](file:///home/oss-gp/happy-learning/web/js/api_client.js)，20 多個 UI 元件不直接呼叫後端路由。
  - `web/` 約 **588 KB**、`world_registry/assets/` 約 **1.4 MB**，體積主要來自 `content_packs/`（約 **144 MB**，5,690 個 `.m4a` 語音檔＋注音字型）與本機視覺模型 `models/`（**49 MB**）。

---

## 2. 目標、非目標與反目標（Goals, Non-Goals & Anti-Goals）

### 目標（Goals）
- **G1 零改動 UI 的單機傳輸層**：在 `web/js/api_client.js` 後方建立 `OfflineApiClient` ＋ `IndexedDB`，讓現有 20 多個兒童端與家長端 UI 元件無須重寫即可脫離 FastAPI 運作。
- **G2 `demo`／`full` 雙模式靜態建置工具（`tools/build_offline.py`）**：
  - `--mode demo`（目標 **15–25 MB**）：精選跨 4 軌道的 12–16 個招牌關卡、只打包對應音檔與題池、內建 2 組示範角色（含已解鎖可愛裝備／許願小動物／可一鍵開箱的驚喜禮盒／秘密基地）與「重置體驗」按鈕。
  - `--mode full`（目標 **~150 MB** ＋ PWA 按需／可選全量快取）：完整 160 關與 330 個題池，無 Demo 提示、正常家長配額與 PIN 設定，可直接 Release 給朋友家庭使用。
- **G3 子路徑安全（Subpath-Safe）靜態資源解析**：確保同一份 `dist/offline/` 無論掛在根網域 `/`、GitHub Pages 子路徑 `/happy-learning/`，或本機靜態伺服器都能正確載入字型、圖片、SVG、SFX 與 `.m4a` 音檔。
- **G4 完整離線家長後台（`parent.html`）**：支援新增／編輯／封存孩童角色、注音／中文語音／SFX 開關、本機 Canvas 裁切頭像存入 IndexedDB、JSON／CSV 報表匯出與存檔備份還原。
- **G5 無相機情境友善降級**：離線模式自動略過裝置配對與人臉登入（直達大按鈕選角），並將國語 `body_action` 動作題自動轉為友善純點擊確認互動。
- **G6 嚴格隱私打包閘門**：`tools/build_offline.py` 建置結束前強制檢查，保證 `dist/offline/` **絕不包含** `world_registry/local/`、`data/`、`models/` 或任何私人家庭資料。

### 非目標（Non-Goals）
- 不使用 Pyodide／Python WASM（避免 25–40 MB 冷啟動延遲與 iOS Safari 記憶體閃退）。
- 不做 Electron／PyInstaller 桌面安裝檔打包（避免無法分享網址、無法跑在平板與未簽章警告）。
- 不做雲端同步、會員系統或遠端遙測伺服器。
- `v0.22.0` 不在瀏覽器內執行 MediaPipe 人臉登入或 52 維表情分析（若有需要留待未來獨立 WASM 外掛評估）。

### 反目標（Anti-Goals — 即使技術上能跑也算失敗）
- **絕不**將 `world_registry/local/`、`data/`、`models/` 或任何真實家庭照片／貓名／孩子資料打進 `dist/offline/`。
- **絕不**破壞既有 FastAPI 區網 Server 模式的任何功能或 API 契約。
- **絕不**在離線模式發出任何 `/api/v1/*` 網路請求（必須 100% 本地完成）。
- **絕不**因硬編碼 `/` 開頭路徑導致 GitHub Pages 子路徑部署出現 404。
- **絕不**違反 `DESIGN.md` 無障礙規範（`>= 64px` 純點擊目標、無臨床灰、`.zh-vertical` 不裁切、`prefers-reduced-motion`）。

---

## 3. 限制與不變條件（Constraints）

- 零新增 npm／Python 套件；維持零建置原生 ES Modules（無 Vite／Webpack）。
- 支援 PWA Service Worker（`web/sw.js`）與 `manifest.webmanifest`，首次載入完成後可完全斷網運作。
- Python 後端引擎與 JS 單機引擎的核心結算規則必須通過**跨語言一致性測試**（Node.js 執行 JS 模組並比對 Python `app/services/` 輸出）。
- 維持 `tools/build_offline.py` 輸出的純靜態目錄可直接部署至 GitHub Pages、Cloudflare Pages、Netlify。
- 註解使用英文，使用者介面維持繁體中文。

---

## 4. 方案比較與選擇（Approaches）

| 方案 | 核心作法 | 優點 | 取捨／缺點 |
|---|---|---|---|
| **方案 1（已選定）**：純靜態網頁／PWA 單機引擎 ＋ `demo`/`full` 雙模式建置 | 新增 `web/js/offline/` ＋ `IndexedDB`，透過 `tools/build_offline.py` 打包輕量 `demo`（~15–25 MB）與完整 `full`（~150 MB） | 網址秒開 Demo、零安裝、可裝成離線 PWA、同一套程式直接銜接未來朋友 Release、嚴格隔離隱私 | 需以純 JS 移植核心結算與謎題邏輯（透過跨語言一致性測試鎖定不飄移） |
| **方案 2**：瀏覽器跑 Pyodide（Python WASM）＋ SW 攔截 API | 直接在瀏覽器執行現有 `app/services/*.py` | 商業邏輯只有一份 Python | 冷啟動需下載 25–40 MB WASM、平板易卡頓或閃退，傷害 Demo 第一印象 |
| **方案 3**：PyInstaller／Electron 桌面執行檔 | 將 Python Server 整包封裝成 `.exe`／`.app` | 零邏輯重寫且可保留相機 | 無法給網址秒開、無法在平板玩、安裝包 250–400 MB、未簽章會被系統阻擋 |

家長已明確選擇 **方案 1**。

---

## 5. 詳細架構與介面契約（Detailed Architecture & Contracts）

### 5.1 模式偵測與資源路徑解析
- **`web/js/api_client.js`**：
  - 保留原 `ApiClient` 供區網 FastAPI Server 模式使用（100% 向下相容）。
  - 新增工廠函式 `createApiClient()`：若頁面存在 `<script id="mq-offline-config" type="application/json">` 或網址含 `?mode=offline`，動態載入並回傳 `OfflineApiClient`；否則回傳原 `ApiClient`。
- **`web/js/asset_urls.js`（新增共用模組）**：
  - 集中管理所有素材路徑組裝：`worldAssetUrl(relPath, sha8)`、`packAssetUrl(packVersion, relPath)`、`poolJsonUrl(packVersion, poolId)`。
  - 從 `#mq-offline-config` 讀取 `assetBase`：
    - Server 模式預設 `""` → `/world-assets/...`、`/assets/<ver>/...`。
    - 靜態離線模式設為 `"."` → `./world-assets/...`、`./pack-assets/...`。
  - 離線模式的 `@font-face`（`BpmfSubset`）與 `css`/`js` 引用全採相對路徑，確保在 `/happy-learning/` 子路徑下零 404。

### 5.2 模組化純 JS 單機引擎（`web/js/offline/`）
每個模組對應既有後端單一職責，維持精簡可測：

1. **`storage_idb.js`**：
   - IndexedDB 資料庫名稱：`meow_quest_offline_v1`。
   - Object Stores 對應核心資料表：`profiles`、`stage_progress`、`variant_exposure`、`active_encounter_checkpoint`、`daily_missions`、`profile_reward_meta`、`profile_outfits`、`profile_secret_base`、`telemetry_events`、`parent_settings`、`avatars`（存裁切後 WebP data URL／Blob）。
   - 提供 `exportBackupJson()`（含 `profiles`、`stage_progress`、獎勵／穿搭／秘密基地、`parent_settings` 與 `avatars` WebP data URL；不含冗長的原始 `telemetry_events`）、`importBackupJson(payload)`（經明確確認後覆寫還原）與 `resetDemoData()`（僅限 `demo` 模式使用）。
2. **`pack_store.js`**：
   - 題池 `./pack-assets/pools/<pool_id>.json` 採懶載入並快取於記憶體 `Map`。
   - **對齊既有 `content_packs/` 實際檔名（審查修正）**：載入 `curriculum_graph.json`（非 `curriculum.json`）、`audio_manifest.json`（`v1.9.0` 實測含 `en-US` 2,603 檔 / 54.6 MB、`cmn-TW` 3,087 檔 / 67.8 MB，磁碟共 ~134 MB）、`rule_feedback_catalog.json` 與由建置腳本預合成的 `world-assets/world_manifest.json`。
   - **既有 UI 離線相容細節（審查修正）**：`parent_dashboard.js` 離線模式不使用 `history.pushState("/parent/...")`（改用 hash 切換）；`data:` 頭像不附加 `?t=...`；匯出改採 `Blob` 下載；`index.html` 新增 `家長後台` 入口鈕（`demo` 模式明顯顯示，`full` 模式精簡置於頁首）；`parent.html` 隱藏相機／生物辨識／校正區塊與 `/dev/font-audit`（不打包 `font_audit.html`）。
3. **`puzzle_engine.js`**：
   - 純 JS 移植 `tower_hanoi_v1`、`rule_grid_v1`、`math_path_v1` 的棋盤初始化、合法步驗證、BFS 最短路徑／naked-single 提示、undo/reset、迴圈救援與 rule-check。
4. **`encounter_engine.js`**：
   - 完整涵蓋 9 種互動題型（`two_lock_math_v1`、`micro_comic_v1`、`clock_face_v1`、`fraction_v1`、`tower_hanoi_v1`、`rule_grid_v1`、`math_path_v1`、`english_quest_v1`、`chinese_quest_v1`）。
   - 針對 `chinese_quest_v1` 內的 `body_action` 題型：因單機版無後端視覺模型，自動切換為友善純點擊確認選項（孩子看圖示／情境選出對應動作即可完成，絕不卡關）。
5. **`reward_engine.js`**：
   - 完整對應 `v0.21.0` 的每日 3 任務、`stars_earned_today`、溫柔弱項瀑布流（無表情資料時依 `low_mastery` → `spaced_review` → `track_variety` 運作）、累積星星里程碑＋登入溯及解鎖、公平不重複驚喜禮盒（含奇數次優先抽許願動物與全收集退場）、3 組最愛穿搭與 5 槽位秘密基地驗證。
6. **`quota_engine.js`**：
   - 純 JS 版每日／單輪／裝備櫃 60 秒計時帳本。
   - 在 `--mode demo` 下預設 `demo_relaxed_quota: true`（關閉強制 10 分鐘休息鎖定，讓評估者不會看到一半被鎖住；仍可在家長後台手動切回標準配額體驗休息畫面）。
7. **`offline_api_client.js`**：
   - 完整實作 `ApiClient` 介面契約（含 `startSession`、`startEncounter`、`submitAttempt`、`claimDailyGift`、`updateEquipment`、`saveOutfit`、`saveSecretBase`、`parentLogin`、`getParentOverview`、`updateParentSettings`、角色 CRUD、前端 Canvas 頭像裁切儲存與 JSON/CSV 匯出）。
   - 離線模式下 `parent.html` 支援本地 PIN 驗證（`--mode demo` 預設 PIN `1234` 並顯示提示；`--mode full` 於首次開啟家長後台時由家長自訂 PIN，使用 Web Crypto API SHA-256 雜湊保存，**同時產生一組一次性復原碼雜湊供忘記 PIN 時本機重設**，並於安全環境 `https://` / `localhost` 以外優雅停用 SW 註冊不報錯）。
   - `sendVisionFrame`／`faceScan` 安全回傳 `{ ml_available: false }`，讓前端自動進入大按鈕選角。

### 5.3 靜態打包與隱私稽核工具（`tools/build_offline.py`）
- **CLI 介面**：
  ```bash
  .venv/bin/python -m tools.build_offline --pack-version <ver> --mode demo|full --out dist/offline [--base-path .]
  ```
- **`--mode demo` 裁剪邏輯**：
  - 挑選 12–16 個橫跨 4 大軌道（Core Math、Logic、English、Mandarin）且覆蓋全部 9 種互動題型的代表關卡。
  - 只複製這些關卡引用到的 `pools/*.json`、`audio/*.m4a`（en-US + cmn-TW）、`BpmfSubset.woff2`、`web/` 與公開 `world_registry/assets/`，目標總大小 **15–25 MB**。
  - **重寫關卡解鎖鏈（審查修正）**：因既有 `curriculum_graph.json` 僅有 3 關是 root（其餘 157 關線性串接），`tools/build_offline.py` 必須為裁剪後的 12–16 關重新串接 `unlock_after_stage_id`（每條軌道首關設為 `null`）；此外 `demo_hero` 預設全部 12–16 個展示關卡皆已解鎖，`demo_rookie` 則走重串後的循序解鎖鏈。
  - **空資料庫首啟引導（`--mode full`，審查修正）**：因 `login_scanner.js` 在 `profiles=[]` 時原本沒有空狀態引導，離線 `full` 模式首啟時顯示友善歡迎卡，引導前往 `parent.html` 建立角色與自訂 PIN（並提供一鍵建立預設新手角色選項）。
  - 產生 `demo_seed.json` 內建 2 個示範帳號：
    - `demo_hero`（「示範小隊長」）：已解鎖可愛套裝、數隻許願小動物夥伴、1 份立即可開的驚喜禮盒、預設秘密基地擺設、12–16 關全解鎖，讓 Demo 者一進去就能立刻體驗所有亮點。
    - `demo_rookie`（「新手探險家」）：從各軌道第 1 關開始，體驗完整新手引導與解鎖節奏。
- **`--mode full` 打包與分章離線快取策略**：
  - `demo` 與 `full` 產出為獨立發布物（避免公開 GitHub Pages Demo 變肥）。
  - 複製完整 160 關、330 題池與全部語音檔（`en-US` ~54.6 MB、`cmn-TW` ~67.8 MB，合計 ~134 MB 磁碟）；關閉 Demo 橫幅、關閉重置示範鈕、關閉預設 PIN 提示、恢復標準家長配額。
  - **PWA 離線資源與 iOS Safari 容量對策**：自動產生 `manifest.webmanifest`、`sw.js`（App Shell＋字型＋SVG＋SFX 預快取；`.m4a` 音檔採 `stale-while-revalidate` 邊玩邊快取）與依章節／語系（`en-US` / `cmn-TW`）分組的快取清單；`full` 模式的家長後台提供「依章節／僅英文預先快取」選項，避免 iOS Safari Cache Storage 配額限制導致整包快取失敗。
- **硬性隱私稽核（建置閘門，失敗即 exit 1）**：
  - 檢查輸出目錄內絕不包含任何來自 `world_registry/local/`、`data/`、`models/` 的檔案或檔名特徵。
  - 掃描輸出的 HTML/JSON 確認無私人路徑、金鑰或個人化名稱覆蓋殘留。
- **注入設定區塊**：
  - 於產出的 `index.html`、`parent.html` 注入 `<script id="mq-offline-config" type="application/json">`，寫入 `{"mode":"demo","assetBase":".","packVersion":"...","demoRelaxedQuota":true,"showDemoBanner":true}`。

### 5.4 驗證策略
1. **跨語言一致性測試（`tests/unit/test_offline_parity.py`）**：透過 Node.js 呼叫 `web/js/offline/` 模組，與 Python `app/services/`（`puzzle_engine`、`encounter_service`、`reward_service`）對同一組題目與操作序列比對輸出，確保雙引擎不飄移。
2. **建置與隱私稽核測試（`tests/unit/test_build_offline.py`）**：驗證 `demo` 模式下檔案體積受控、關卡與音檔引用完整、無任何 `world_registry/local/` 或 `data/` 檔案滲漏、以及 `sw.js` / `#mq-offline-config` 內容正確。
3. **零伺服器 Playwright E2E（`tests/e2e/test_offline_standalone_playwright.py`）**：以極簡靜態 HTTP Server 把 `dist/offline/` 掛在子路徑 `/happy-learning/`（**完全不啟動 FastAPI**），驗證 0 筆 `/api/v1/*` 請求、0 console/404 錯誤，並實測選角、各軌道答題、紙娃娃換裝、驚喜禮盒開箱、秘密基地、家長後台與 Demo 重置。

---

## 6. 我們的設計決定（Calls We Made — 供家長確認）

1. **排在 `v0.21.0` 之後執行**：先等 Teamwork 完成 `v0.21.0`，再一次把完整功能移植成 `v0.22.0` 單機版，避免重複改兩次。
2. **全相對路徑（`./`）設計**：確保同一份 `dist/offline/` 可直接放上 GitHub Pages 子路徑（如 `/happy-learning/`）、Cloudflare Pages 或本機靜態伺服器，免重編。
3. **`demo` 模式降低觀賞門檻**：預設放寬休息鎖定、提供「示範模式 · 重置體驗」按鈕、內建 2 組示範角色（其中一組預先解鎖亮點裝備與可開箱禮盒）、家長後台預設 PIN `1234` 並顯示提示；`full` 模式則全部回歸正式家庭體驗。
4. **無相機流程自動降級**：略過裝置配對與人臉掃描直達大按鈕選角；國語 `body_action` 自動轉為友善純點擊確認，確保單機版任何題目都能 100% 通關。
5. **雙模式統一由 `tools/build_offline.py` 產出為獨立發布物**：`demo`（~15–25 MB）供公開網址秒開、`full`（~150 MB）供日後朋友家庭完整版 Release，並支援依章節／語系分組快取以友善應對 iOS Safari 容量上限。
6. **審查修正決議（6 項全部納入）**：
   - `v0.22.0` 嚴格排在 `v0.21.0`（含原 M1+M2）驗收完成後再規劃實作。
   - `--mode demo` 重寫 `unlock_after_stage_id` 解鎖鏈（`demo_hero` 全解鎖、`demo_rookie` 每軌首關開啟循序推進）；`--mode full` 空庫首啟顯示引導卡片前往 `parent.html`。
   - `index.html` 加 `家長後台` 入口鈕；`parent.html` 隱藏相機／生物辨識／校正區塊與 `font_audit.html`。
   - 備份匯出含 `avatars` WebP data URL、不含冗長原始 `telemetry_events`；匯入經確認後覆寫還原。
   - 部署目標鎖定 HTTPS 靜態託管與 `localhost`（非安全環境優雅停用 SW 不報錯）。
   - `--mode full` 首次設定家長 PIN 時同步產生本機一次性復原碼雜湊，防止忘記密碼誤刪進度。

---

## 7. 交由實作決定（Left to the Builder）

- `--mode demo` 挑選的 12–16 個代表性 `stage_id` 確切清單（須覆蓋全部 4 條學習軌道與 9 種互動題型）。
- IndexedDB object store index 設計與 Service Worker cache version 命名規則。
- `test_offline_parity.py` 呼叫 Node.js 的測試輔助腳本結構。
- `web/js/offline/` 各模組內部的私有輔助函式拆分。
