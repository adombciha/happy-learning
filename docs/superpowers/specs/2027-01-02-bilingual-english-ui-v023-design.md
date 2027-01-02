# `v0.23.0` 雙軸多語架構（顯示語言 `language` × 語音語言 `voice` 獨立設定，含 i18n 擴充預留）設計文件

- **日期**：2027-01-02
- **狀態**：已核准（排在 `v0.21.0` 與 `v0.22.0` 驗收後展開實作規劃）
- **排程依賴**：排在 **`v0.21.0`（已完成實作，收尾驗收中）與 `v0.22.0`（零伺服器單機離線版與 Demo 建置，尚未建立）皆完成並驗收後** 再開始規劃與實作，確保同一套雙軸多語架構一次同步涵蓋區網 Server 模式與離線 `OfflineApiClient`／`demo`/`full` 靜態打包。
- **選定方案**：方案 1（獨立雙軸 `language` × `voice` ＋ 資料層共置 `*_en` 欄位 ＋ 能力驅動 `web/locales/index.json` i18n 擴充後路 ＋ 重用既有 `en-US`／`cmn-TW` `.m4a` 語音檔，零新增 TTS 成本）
- **規模評估**：中大型專案，單一 `v0.23.0` 里程碑（約 6 個實作任務）。

---

## 1. 專案意圖與核心背景（Intent & Why）

- **兩大核心支柱**：
  1. **顯示語言（`language`）與語音語言（`voice`）各自獨立設定**：
     - **`language`（介面與題目文字顯示）**：首發 3 種選項——
       - `zh-TW-bpmf`：繁體中文（含注音，預設）
       - `zh-TW`：繁體中文（純文字／無注音）
       - `en-US`：English（全英文介面與內容）
     - **`voice`（語音朗讀語言）**：首發 5 種選項——
       - `en-US`：英文語音（預設）
       - `cmn-TW`：中文語音
       - `en-US+cmn-TW-tap`：英文為主＋點擊播放中文
       - `en-US+cmn-TW-auto`：英文為主＋自動接播中文
       - `off`：關閉朗讀語音
     - 兩軸皆支援**全域預設＋單一孩童覆寫**，可自由混搭（例如：英文介面配英文語音、純繁中無注音配中文語音、含注音繁中配英文語音、或雙語靜音閱讀）。
  2. **預留零包袱的 i18n 擴充後路（未來新增第三種語言零重工）**：
     - 透過能力宣告式 `web/locales/index.json`、可選外掛內容覆寫檔 `content_overlay_file`／行內 `i18n` map、瀏覽器原生 `Intl.PluralRules`／`NumberFormat`／`DateTimeFormat`、屬性驅動 CSS（`data-writing-mode`／`dir`），以及多語音桶路由 `resolveAudioFile()`，未來若想加入日文（`ja-JP`）、韓文（`ko-KR`）、西班牙文（`es-ES`）等第三語系，**只需在 `web/locales/` 新增對應語言檔與覆寫檔並在 `index.json` 登記，零改動 DB migration、Python schema、330 個題池檔與前端業務邏輯**。
- **既有架構優勢（Read-only Codebase Recon，實測 `content_packs/v1.9.0`）**：
  - 全庫 **330 個題池、1,890 個變體**中，英文提示與語音原本就已經齊全：
    - `story_panels[].cue`：**2,641 / 2,641** 具 `transcript.en`
    - `payload.prompt_cue`：**486 / 486** 具 `transcript.en`（含 `chinese_quest_v1` **242 / 242**）
    - `payload.closure_cue`：**506 / 506** 具 `transcript.en`（含 `chinese_quest_v1` **242 / 242**）
    - `payload.panels[].cue`（`micro_comic_v1`）：**60 / 60** 具 `transcript.en`
  - [`audio_manifest.json`](file:///home/oss-gp/happy-learning/content_packs/v1.9.0/audio_manifest.json) 實測已含 **2,603 個 `en-US` `.m4a` 音檔** 與 **3,087 個 `cmn-TW` `.m4a` 音檔**（[`tools/build_audio_gemini.py`](file:///home/oss-gp/happy-learning/tools/build_audio_gemini.py#L120-L175) 已為 `english_quest_v1`、`chinese_quest_v1`、`micro_comic_v1`、`mission_dispatch`、`rule_feedback_catalog` 登記英文 cue）。
  - **尚未英文化的內容（經審查完整盤點）**：
    - `world_registry/`（220 件裝備、20 生態區、20 Boss、7 角色、4 載具、`rewards_copy.json` 3 大組）
    - `content_src/curriculum_v1.json`（20 章／160 關標題）
    - `chinese_quest_v1`（40 檔／242 題：`story_lines_en` 0/242、`question_en`、`clue_label_en`、`evidence_en`、`anchor_blocks[].label_en` 65 個、`blocks[].label_en`、`action_options[].label_en`）
    - `math_path_v1` rule-check 選項標籤（6 池／36 題／**72 個** `options[].label_zh`）
    - `micro_comic_v1` 情境徽章 `payload.theme_badge`（**3 題**：`ethics_quiet_01`、`ethics_safety_01`、`ethics_traffic_01`）
    - 後端 `VisionActionResponse.feedback_zh` 硬編碼中文（**13 句**）
  - **既有偏好繼承範式**：[`app/services/profile_service.py`](file:///home/oss-gp/happy-learning/app/services/profile_service.py) 與 [`app/db/migrations/003_learning_profile_management.sql`](file:///home/oss-gp/happy-learning/app/db/migrations/003_learning_profile_management.sql) 已建立「全域 `parent_settings` ＋ 孩童 `profiles.*` nullable 覆寫欄位」模式，可直接擴充為 `ui_language` 與 `voice_locale` 雙軸。

---

## 2. 目標、非目標與反目標（Goals, Non-Goals & Anti-Goals）

### 目標（Goals）
- **G1 獨立雙軸 `language` × `voice`**：將顯示語言（`zh-TW-bpmf` 繁中含注音、`zh-TW` 純繁中無注音、`en-US` English）與語音語言（`en-US`、`cmn-TW`、`en-US+cmn-TW-tap`、`en-US+cmn-TW-auto`、`off`）完全解耦，各自提供全域預設與單一孩童覆寫。
- **G2 能力驅動的動態 i18n 擴充架構**：以 `web/locales/index.json` 統一宣告 `languages[]` 與 `voices[]` 的能力旗標、字典檔與可選 `content_overlay_file`，配合 `i18n.js` 的 3 層 `pickLocalized()` 與原生 `Intl` 工具，保留零侵入新增第三種語言的後路。
- **G3 既有雙語音檔零成本重用**：直接重用現有 2,603 個 `en-US` `.m4a` 與 3,087 個 `cmn-TW` `.m4a`，**不重跑 TTS、零新增 API 費用**。
- **G4 全站文案、目錄、題庫與視覺回饋雙語齊備**：涵蓋兒童端 UI、家長控制台 [`web/parent.html`](file:///home/oss-gp/happy-learning/web/parent.html)、`v0.22.0` Demo 頁首、`world_registry/`（含動態 `rewards_copy`）、`curriculum_v1.json`、242 題 `chinese_quest_v1`（含 `anchor_blocks`）、`math_path_v1` rule-check 選項、`micro_comic_v1` `theme_badge` 與 `VisionActionResponse.feedback_code`。
- **G5 排版與學習防呆防護**：依 `langMeta` 能力旗標自動控制直／橫排（`data-writing-mode`）、文字方向（`dir`）、注音開關（`data-zhuyin`）、英文關卡是否隱藏 `hint_zh`，以及是否允許故事本文播放中文朗讀。
- **G6 雙模式一致支援**：FastAPI 區網 Server 模式與 `v0.22.0` 離線單機版（`OfflineApiClient`＋`tools/build_offline.py`）共用同一份 `web/locales/index.json` 與解析規則。

### 非目標（Non-Goals）
- 不為 242 題 `chinese_quest_v1` 的英文閱讀故事本文新產生 TTS 英文朗讀音檔（維持原本「故事默讀＋語音提示」設計；未來若需要可在 `audio_manifest.json` 的預留 `locales` 結構中補錄）。
- 不導入 i18next 等外部 npm／Python 套件，也不做即時機器翻譯 API 串接。
- 不變更既有關卡邏輯、計分規則、紙娃娃圖層或獎勵演算法。
- 不翻譯家長自行輸入的孩童暱稱或自由備註。
- `v0.23.0` 不實作第三種語言的翻譯檔（僅確保架構與測試驗證後路暢通）。

### 反目標（Anti-Goals — 即使技術上能跑也算失敗）
- **絕不**在程式碼、SQL `CHECK` 或 CSS 中硬編碼語系／語音檔名，或撰寫 `locale.startsWith(...)`／`data-locale^="..."` 類特判；一律以 `web/locales/index.json` 的能力屬性驅動。
- **絕不**在重建 content pack 時省略 `--with-zh-audio` 導致遺失現有 3,087 個 `cmn-TW` `.m4a` 音檔。
- **絕不**讓 `english_quest_v1` 的英文目標單字／自然發音音檔在 `voice = cmn-TW` 時誤切成中文或靜音（英文學習目標音檔永遠維持 `en-US`）。
- **絕不**在 `language` 顯示英文閱讀故事（`story_lines_en`）時播放 `cmn-TW` 中文故事朗讀。
- **絕不**讓開發階段驗證（`expand_and_validate.py`）放過漏翻鍵值或殘留未對齊的中文標籤。
- **絕不**將私人家庭貓名或 `world_registry/local/` 個人化資料寫進 git 追蹤的語言檔、`*_en` 欄位或離線建置產物。

---

## 3. 限制與不變條件（Constraints）

- 零新增 npm／Python 套件；維持零建置原生 ES Modules。
- 所有新增資料欄位與 API 欄位皆採**向下相容 additive 設計**（保留現有 `*_zh`、`*_ivs`、`hint_zh`、`feedback_zh`、`show_zhuyin`、`zh_speech_mode` 欄位投影）。
- 資料庫升級接續 [`005_learning_cute_rewards.sql`](file:///home/oss-gp/happy-learning/app/db/migrations/005_learning_cute_rewards.sql)，新增 **`006_learning_ui_locale.sql`**，**不含寫死的 SQL `CHECK` 語系列表**。
- 遵守 `DESIGN.md` 無障礙規範（兒童互動目標 `>= 64px`、`prefers-reduced-motion`、無文字裁切），新增的 i18n 控制元件採 CSS logical properties（`margin-inline`、`padding-inline`、`text-align: start`）以相容未來 RTL 語系。
- 註解使用英文；回覆家長使用繁體中文。

---

## 4. 方案比較與選擇（Approaches）

| 方案 | 核心作法 | 優點 | 取捨／缺點 |
|---|---|---|---|
| **方案 1（已選定）**：雙軸 `language` × `voice` ＋ 共置 `*_en` ＋ `web/locales/index.json` i18n 擴充後路 | 針對首發 `zh-TW-bpmf`／`zh-TW`／`en-US` 採共置 `*_en` 欄位；同時以能力宣告 manifest、可選 `content_overlay_file`／行內 `i18n`、原生 `Intl` 與 `resolveAudioFile()` 預留擴充介面 | 延續既有 `*_zh`/`*_ivs` 慣例、`demo` 裁剪自動帶著英文、零 TTS 成本、且未來新增第三語系零改動程式碼與 DB schema | 本次需一次性補齊 `world_registry/`、`curriculum_v1.json`、`zh_*.json`、`math_path_v1` rule-check 與 `theme_badge` 的 `*_en` 欄位 |
| **方案 2**：完全外掛式覆寫表（連 `en-US` 也全放外掛表） | 不在既有 JSON 新增 `*_en`，全部靠外部對照表覆蓋 | 不碰原始 `world_registry/` 與 `content_src/` 檔案 | 容易與內容增刪飄移產生 orphan key，`tools/build_offline.py --mode demo` 裁剪與驗證變複雜 |

家長已明確要求 **分開 `voice` 與 `language`（含繁中含注音與純繁中），並留一條 i18n 後路**，因此採用 **方案 1（含擴充後路）**。

---

## 5. 詳細架構與介面契約（Detailed Architecture & Contracts）

### 5.1 能力驅動 `web/locales/index.json`、未驗證探索端點與 `web/js/i18n.js`
- **`web/locales/index.json`（單一來源，零硬編碼檔名）**：
  - 同時宣告 **`languages[]`**（顯示語言）與 **`voices[]`**（語音語言）兩組獨立註冊表：
  ```json
  {
    "schema_version": 1,
    "default_language": "zh-TW-bpmf",
    "default_voice": "en-US",
    "languages": [
      {
        "code": "zh-TW-bpmf",
        "base_locale": "zh-TW",
        "label": "繁體中文（含注音）",
        "short_label": "注",
        "html_lang": "zh-Hant-TW",
        "dir": "ltr",
        "writing_mode": "vertical-zh",
        "show_zhuyin": true,
        "show_en_subtitle": false,
        "hide_zh_hints": false,
        "allow_zh_story_audio": true,
        "fallback_language": null,
        "resource_file": "<zh_ui_file>",
        "content_overlay_file": null,
        "is_default": true
      },
      {
        "code": "zh-TW",
        "base_locale": "zh-TW",
        "label": "繁體中文（無注音）",
        "short_label": "繁",
        "html_lang": "zh-Hant-TW",
        "dir": "ltr",
        "writing_mode": "vertical-zh",
        "show_zhuyin": false,
        "show_en_subtitle": false,
        "hide_zh_hints": false,
        "allow_zh_story_audio": true,
        "fallback_language": "zh-TW-bpmf",
        "resource_file": "<zh_ui_file>",
        "content_overlay_file": null,
        "is_default": false
      },
      {
        "code": "en-US",
        "base_locale": "en-US",
        "label": "English",
        "short_label": "EN",
        "html_lang": "en-US",
        "dir": "ltr",
        "writing_mode": "horizontal",
        "show_zhuyin": false,
        "show_en_subtitle": true,
        "hide_zh_hints": true,
        "allow_zh_story_audio": false,
        "fallback_language": "zh-TW",
        "resource_file": "<en_ui_file>",
        "content_overlay_file": null,
        "is_default": false
      }
    ],
    "voices": [
      {
        "code": "en-US",
        "label": "English voice",
        "short_label": "EN",
        "primary_audio_locale": "en-US",
        "secondary_audio_locale": null,
        "secondary_trigger": "none",
        "fallback_audio_locale": "en-US",
        "is_default": true
      },
      {
        "code": "cmn-TW",
        "label": "中文語音",
        "short_label": "中",
        "primary_audio_locale": "cmn-TW",
        "secondary_audio_locale": null,
        "secondary_trigger": "none",
        "fallback_audio_locale": "en-US",
        "is_default": false
      },
      {
        "code": "en-US+cmn-TW-tap",
        "label": "英文為主＋點擊中文",
        "short_label": "EN+點中",
        "primary_audio_locale": "en-US",
        "secondary_audio_locale": "cmn-TW",
        "secondary_trigger": "on_tap",
        "fallback_audio_locale": "en-US",
        "is_default": false
      },
      {
        "code": "en-US+cmn-TW-auto",
        "label": "英文為主＋自動接播中文",
        "short_label": "EN+自動中",
        "primary_audio_locale": "en-US",
        "secondary_audio_locale": "cmn-TW",
        "secondary_trigger": "auto",
        "fallback_audio_locale": "en-US",
        "is_default": false
      },
      {
        "code": "off",
        "label": "關閉語音",
        "short_label": "靜音",
        "primary_audio_locale": null,
        "secondary_audio_locale": null,
        "secondary_trigger": "none",
        "fallback_audio_locale": null,
        "is_default": false
      }
    ]
  }
  ```
  - 註：`zh-TW-bpmf` 與 `zh-TW` 可透過 manifest 的 `resource_file` 共用同一份繁中 UI 字典檔，無需重複維護兩份字串。
  - UI 字典檔涵蓋：`common`、`login`、`stage_map`、`dispatch`、`encounter`（含 9 種題型提示）、`gear_locker`、`rewards`、`secret_base`、`rest_lock`、`vision_feedback`（13 句視覺回饋代碼）、`parent`（全家長控制台與錯誤／匯出欄位）、`offline_demo`（Demo 橫幅、重置體驗、空庫歡迎卡）。

- **未驗證端點 `GET /api/v1/locales` 與靜態路由 `GET /locales/{file_path:path}`（修正審查發現 #2、第 2 輪 #6）**：
  - 於 [`app/routes/assets.py`](file:///home/oss-gp/happy-learning/app/routes/assets.py) 新增未驗證靜態路由 **`GET /locales/{file_path:path}`**（與既有的 `/js/`、`/styles/` 一致，具 path containment 防護與快取標頭），並與 `v0.22.0` 離線版的 `./locales/...` 路徑完全同構，讓 `web/js/i18n.js` 在雙模式共用完全相同的字典與 `content_overlay_file` fetch 邏輯。
  - `GET /api/v1/locales` 動態讀取 `web/locales/index.json`，同時附上伺服器目前的全域預設：
    - `active_global_language`（讀自 `parent_settings["ui_language"]`，缺省時映射既有 `show_zhuyin` → `zh-TW-bpmf`／`zh-TW`，再退回 manifest `default_language`）
    - `active_global_voice`（讀自 `parent_settings["voice_locale"]`，缺省時映射既有 `zh_speech_mode`，再退回 manifest `default_voice`）
  - **語系與語音優先序**：
    - **已登入孩童（`index.html`）**：該孩童 profile 解析後的 `ui_language`／`voice_locale`（profile 覆寫 → 伺服器全域設定 → manifest 預設）。
    - **未登入孩童登入頁（`index.html`）與 `parent.html`（PIN 頁／登入後）**：預設跟隨 `GET /api/v1/locales` 回傳的 `active_global_language`／`active_global_voice`；若使用者在頁首主動點選快速切換鈕，僅在當前瀏覽器以 `localStorage` 暫時覆寫；家長於 `parent.html` 儲存全域設定後寫入 DB 並立即清除衝突暫存、同步更新畫面。
  - **快速切換鈕出現範圍**：提供於 `v0.22.0` Demo 頁首、`parent.html` 頁首與 `index.html` 未登入選角頁（低干擾設計）；LAN／`full` 模式的孩童**遊戲關卡進行中不顯示切換鈕**，避免小朋友誤觸中斷節奏。
  - `v0.22.0` 離線模式由 `OfflineApiClient` 直接讀取打包後的 `./locales/index.json` 與 IndexedDB `parent_settings`。

- **`web/js/i18n.js`（新增零依賴共用模組，含 3 層 i18n 後路與原生 `Intl`）**：
  - `loadLocales()` / `setLanguage(code)` / `setVoice(code)` / `getAvailableLanguages()` / `getAvailableVoices()`
  - `t(key, vars)`：
    - 支援具名插值 `{name}`、`{count}`。
    - 當 `typeof vars?.count === "number"` 時，透過原生 **`Intl.PluralRules(langMeta.html_lang).select(vars.count)`** 先查詢 `${key}.${category}`（例如 `one`／`other`／`zero`），找不到再回退 `${key}`，最後依 `fallback_language` 鏈（含 cycle guard）回退。
  - `formatNumber(value, options)` / `formatDate(timestamp, options)`：封裝原生 `Intl.NumberFormat`／`Intl.DateTimeFormat`，供 `parent_dashboard.js` 與計數顯示使用。
  - **3 層 `pickLocalized(obj, baseKey, { namespace, entityId, language })`（i18n 擴充後路核心）**：
    1. **可選外掛覆寫檔**：若當前 `langMeta.content_overlay_file` 不為 `null`，先查 `overlay[namespace]?.[entityId]?.[baseKey]`（未來新增第三種語言時，無需碰 330 題池與 Python schema）。
    2. **可選行內 `i18n` 映射**：查 `obj.i18n?.[langMeta.code]?.[baseKey]` → `obj.i18n?.[langMeta.base_locale]?.[baseKey]`。
    3. **既有共置後綴欄位**：依語言能力／BCP-47 主標記讀取——
       - `langMeta.show_zhuyin === true`（如 `zh-TW-bpmf`）：`${baseKey}_ivs` → `${baseKey}_zh`
       - `langMeta.base_locale === "zh-TW"` 且 `show_zhuyin === false`（如 `zh-TW`）：`${baseKey}_zh` → `${baseKey}_ivs`
       - 通用主語系後綴：`${baseKey}_${primarySubtag}`（如 `en-US` → `${baseKey}_en`、`transcript.en`；未來 `ja-JP` → `${baseKey}_ja`）
    4. **`fallback_language` 遞迴回退鏈**（含 `visited` set 防無窮迴圈，終止於 `default_language`）。

### 5.2 資料庫遷移、後端服務、本地覆寫與 Schema 契約
- **新遷移檔 `app/db/migrations/006_learning_ui_locale.sql`（含一次性舊覆寫 backfill，修正第 2 輪 #3a）**：
  ```sql
  -- Independent display language and voice language overrides per profile.
  -- Valid values are resolved dynamically from web/locales/index.json (no hardcoded CHECK).

  ALTER TABLE profiles ADD COLUMN ui_language TEXT NULL;
  ALTER TABLE profiles ADD COLUMN voice_locale TEXT NULL;

  -- Preserve explicit legacy per-child overrides; NULL ('inherit') stays NULL to follow global defaults.
  UPDATE profiles
  SET ui_language = CASE
    WHEN show_zhuyin = 1 THEN 'zh-TW-bpmf'
    WHEN show_zhuyin = 0 THEN 'zh-TW'
    ELSE NULL
  END
  WHERE show_zhuyin IS NOT NULL AND ui_language IS NULL;

  UPDATE profiles
  SET voice_locale = CASE
    WHEN zh_speech_mode = 'off' THEN 'en-US'
    WHEN zh_speech_mode = 'on_tap' THEN 'en-US+cmn-TW-tap'
    WHEN zh_speech_mode = 'auto' THEN 'en-US+cmn-TW-auto'
    ELSE NULL
  END
  WHERE zh_speech_mode IS NOT NULL AND voice_locale IS NULL;
  ```
  - `NULL` 代表 `inherit`（跟隨全域 `parent_settings["ui_language"]`／`parent_settings["voice_locale"]`）；原本明確設定過個人覆寫（非 `NULL`）的舊孩童，升級後會完整保留其個人偏好，不會被新的全域語言覆蓋。
  - 寫入前於 Python 驗證代碼必須存在於 `web/locales/index.json` 的 `languages[].code`／`voices[].code`（或 `NULL`／`"inherit"`）。

- **`app/services/profile_service.py` 雙軸解析與向下相容寫入／投影（修正第 2 輪 #3b）**：
  - `_read_global_display_prefs()` 讀取 `parent_settings` 中的 `ui_language`、`voice_locale`、`show_zhuyin`、`zh_speech_mode`。
  - **舊設定無痛升級映射**（當全域 `ui_language` 或 `voice_locale` 尚未設定時）：
    - `show_zhuyin=True` → `zh-TW-bpmf`；`show_zhuyin=False` → `zh-TW`。
    - `zh_speech_mode="off"` → `en-US`；`"on_tap"` → `en-US+cmn-TW-tap`；`"auto"` → `en-US+cmn-TW-auto`。
  - **舊 API 寫入同步鏡像**：當呼叫端（含既有 4 個測試檔）透過 `POST /api/v1/parent/settings` 或 `PATCH /api/v1/parent/profiles/{id}` **僅寫入** `show_zhuyin`／`zh_speech_mode`（或 `*_override`）而未帶 `ui_language`／`voice_locale` 時，後端同步轉寫對應的新欄位（反之 `ui_language`／`voice_locale` 寫入也同步投影回舊欄位），避免新舊欄位彼此遮蔽。
  - `resolve_effective_display_prefs()` 優先讀 `ui_language`／`voice_locale`（profile → global → legacy global → manifest default），並同時回傳：
    - 雙軸新欄位：`ui_language`、`ui_language_override`、`voice_locale`、`voice_locale_override`
    - 向下相容舊欄位投影：`show_zhuyin`（取自生效 `langMeta.show_zhuyin`）、`zh_speech_mode`（取自生效 `voiceMeta.secondary_trigger`，`"none"` 投影為 `"off"`）
  - **重要**：兩軸**完全獨立**——切換 `ui_language` 為 `en-US` 時**不會**強制修改或覆寫 `voice_locale`，使用者可自由決定搭配 `en-US`、`cmn-TW` 或 `off`。
  - `create_profile()`、`update_profile()`、`list_archived_profiles()` 與 `app/routes/parent.py`、`app/routes/profiles.py`、`app/routes/sessions.py` 同步支援上述新欄位。

- **`world_registry/local/names.json` 私人覆寫保護與英文回退（修正審查發現 #1）**：
  - 擴充 `LocalNameOverrides`（仍位於 gitignore 的 `world_registry/local/names.json`）：
    - 選填 `hq_name_en: str | None = None`、`hq_name_i18n: dict[str, str] | None = None`
    - 每角色選填 `display_name_en: str | None = None`、`i18n: dict[str, str] | None = None`
  - 修正 [`app/services/content_loader.py`](file:///home/oss-gp/happy-learning/app/services/content_loader.py#L310-L408) 的 `_apply_character_override()`：合併本地中文 `display_name`／`zh_ivs` 時**不得覆寫掉**公開 `characters.json` 既有的通用 `display_name_en` 與 `role_callsign`。
  - 非中文語系顯示規則：若本地 `local/names.json` 有提供對應 `display_name_en`／`hq_name_en`（或 `i18n[locale]`）則在區網 Server 模式使用該本地值；若未提供，則優雅顯示公開的通用英文 `display_name_en`（如 `role_callsign`）與語系字典預設基地名。`tools/build_offline.py` 依舊嚴格排除整個 `world_registry/local/`。

- **`rewards_copy.json` 匯出與 `daily_missions` 動態解析（修正審查發現 #3e）**：
  - 在 `app/services/content_loader.py` 的 `LoadedWorldRegistry.to_manifest_dict()` 補輸出 `rewards_copy`（解決目前 `gear_locker.js` 試圖讀取卻未輸出的缺口）。
  - `daily_missions` 顯示標題改於**讀取／渲染時依 `mission.kind`（`explore_new`、`animal_helper_review`、`earn_stars`）從 `rewards_copy` 透過 `pickLocalized()` 動態解析**（SQLite 內既有快照 `title_zh`／`title_ivs` 僅保留作為 legacy fallback），確保孩童同一天中途切換語言立刻生效，且未來第三語系自動支援。

- **`VisionActionResponse.feedback_code` 語系中立化（修正審查發現 #3d）**：
  - 在 `VisionActionResponse` 新增選填 `feedback_code: str | None = None`，將分散於 `app/services/vision_port.py:226`、`app/vision/manager.py:576`、`app/vision/attention_engine.py:507-675` 的 **13 句**硬編碼中文回饋對應至穩定代碼，寫入 `web/locales/` 的 `vision_feedback.*` 字典由前端 `t()` 翻譯；保留 `feedback_zh` 以維持 API 向下相容。

- **`app/schemas.py` additive 欄位擴充（修正第 2 輪 #4，對齊實際類別名）**：
  - 共用可選預留欄位：`i18n: dict[str, dict[str, Any]] | None = None`（僅於有值時輸出，避免空物件膨脹）。
  - `AvatarPartSpec`、`BiomeItem`、`BossItem`、`VehicleItem`：`name_en: str | None = None`
  - `CharacterItem` / `CharacterNameOverride`：`display_name_en: str | None = None`
  - `ChapterSpec`、`StageSpec`：`title_en: str | None = None`
  - **家長控制台與診斷／匯出完整雙語**：`ChapterDiagnostics`、`StageProgressSummary`、`StageExpressionHotspot`、`ParentDailyMissionItem` 皆補上選填 `title_en: str | None = None`（更新 `app/services/telemetry_service.py` 與 `build_parent_mission_summary()`），且 `ParentOverviewResponse` 附帶 `rewards_copy` 讓 `parent.html` 免額外抓 manifest 即可依 `mission.kind` 動態渲染每日任務標題；CSV／JSON 匯出在目前生效語系下同步輸出對應標題。
  - `RewardsCopy`：對應 `title_en`、`text_en`、`heading_en`、`subtitle_en`、`collected_all_en`、`*_btn_en`
  - `ChineseQuestPayload`：`story_lines_en`、`question_en`、`clue_label_en`、`evidence_en`、`anchor_blocks[].label_en`、`blocks[].label_en`、`action_options[].label_en`
  - `MathPathRuleCheckOption`：`label_en: str | None = None`
  - `MicroComicPayload`：`theme_badge_en: str | None = None`

### 5.3 屬性驅動 CSS、元件顯示規則與多語音桶路由
- **DOM 狀態屬性（由 `web/js/i18n.js` 統一寫入）**：
  - `document.documentElement.lang = langMeta.html_lang`
  - `document.documentElement.dir = langMeta.dir`
  - `document.body.dataset.language = langMeta.code`
  - `document.body.dataset.writingMode = langMeta.writing_mode`
  - `document.body.dataset.zhuyin = langMeta.show_zhuyin ? "on" : "off"`
- **CSS 規則（擴充 [`web/styles/base.css`](file:///home/oss-gp/happy-learning/web/styles/base.css#L171-L200)）**：
  - 橫排語系（所有 `writing_mode === "horizontal"` 語系，無硬編碼語系名）：
    ```css
    body[data-writing-mode="horizontal"] .zh-vertical,
    body[data-writing-mode="horizontal"] .zh-inline-bpmf {
      font-family: var(--font-ui);
      writing-mode: horizontal-tb;
      text-orientation: mixed;
      letter-spacing: 0.01em;
      line-height: 1.5;
      overflow-wrap: break-word;
    }
    ```
  - 繁體中文（無注音，`zh-TW`）則直接沿用既有 `body[data-zhuyin="off"]` 規則，維持直書排版且不掛注音字型。
  - 所有新增語言／語音切換與提示元件一律使用 CSS logical properties（`margin-inline`、`padding-inline`、`text-align: start`），保留未來 RTL 排版相容性。
- **多語音桶路由（[`web/js/media_controller.js`](file:///home/oss-gp/happy-learning/web/js/media_controller.js)）**：
  - 抽離統一解析函式 `resolveAudioFile(assetId, targetAudioLocale, audioManifest)`：
    1. **未來多語音擴充後路**：先查 `audioManifest.locales?.[targetAudioLocale]?.[assetId]`。
    2. **相容現行 `audio_manifest.json`**：若 `targetAudioLocale === "en-US"` 查 `audioManifest.files[assetId]`；若 `targetAudioLocale === "cmn-TW"` 查 `audioManifest.zh_files[assetId]`。
    3. 缺檔時退回 `voiceMeta.fallback_audio_locale`（預設 `"en-US"`）。
  - 新增 `playCueForVoice(cue, voiceMeta, { interactionType, variantId, isEnglishTargetAudio = false, allowStoryZhAudio = true })`，明確定義跨軸路由矩陣（修正第 2 輪 #2）：

| 關卡類型 | `language` | `voice` | 進場主音／結尾證據音行為 |
|---|---|---|---|
| `english_quest_v1`（`prompt_cue` 即唯一英文目標單字音檔） | 任意 | `en-US` / `cmn-TW` | 主音**固定播 `en-US` `prompt_cue`**（絕不用中文取代英文發音）；`cmn-TW` 下不自動接播中文指令 |
| `english_quest_v1` | 任意 | `en-US+cmn-TW-tap` / `auto` | 主音先播 **`en-US` 目標音**，次音依 `on_tap`／`auto` 補播 `zh_files[prompt_cue.asset_id]`（中文短指令，如「聽英文找出正確圖卡！」） |
| `chinese_quest_v1` | `zh-TW-bpmf` / `zh-TW`（`allow_zh_story_audio = true`） | `cmn-TW` | 直接播放 **`zh_story_${variant_id}`**（完整故事＋問題）；結尾播放 `zh_evidence_${variant_id}` |
| `chinese_quest_v1` | `zh-TW-bpmf` / `zh-TW`（`allow_zh_story_audio = true`） | `en-US+cmn-TW-tap` / `auto` | 保留現行 `ui_workspace.js:1128` 行為：先播 `en-US` `prompt_cue`，再依 `on_tap`／`auto` 接播 **`zh_story_${variant_id}`**（結尾同理 `zh_evidence_${variant_id}`） |
| `chinese_quest_v1` | `en-US`（`allow_zh_story_audio = false`） | `cmn-TW` | **停用 `zh_story_${variant_id}` 與 `zh_evidence_${variant_id}`**（防中文故事朗讀蓋過英文閱讀本文）；改播不含故事本文的短指令 **`zh_files[prompt_cue.asset_id]`** |
| `chinese_quest_v1` | `en-US`（`allow_zh_story_audio = false`） | `en-US` / `tap` / `auto` | 只播 `en-US` `prompt_cue`／`closure_cue`（**不預載、不接播 `zh_story_*` 與 `zh_evidence_*`**） |
| 所有關卡 | 任意 | `off` | 靜音，不預載語音 `.m4a`（SFX 仍受家長獨立 `sfx_enabled` 控制） |

  - **安全護欄 1（英文目標音）**：`english_quest_v1` 的目標英文單字／自然發音音檔永遠先播 `en-US`。
  - **安全護欄 2（故事與證據音防誤播）**：`allow_zh_story_audio = false` 時同時封鎖 `zh_story_${variant_id}` 與 `zh_evidence_${variant_id}`。
  - 調整預載策略：`preloadStageAudio()` 依生效 `voiceMeta` 與 `langMeta.allow_zh_story_audio` 動態決定預載桶。
- **前端元件更新清單**：
  - [`story_panels.js`](file:///home/oss-gp/happy-learning/web/js/components/story_panels.js)、[`mission_dispatch.js`](file:///home/oss-gp/happy-learning/web/js/components/mission_dispatch.js)、[`eco_comic.js`](file:///home/oss-gp/happy-learning/web/js/components/eco_comic.js)：由 `show_en_subtitle` 能力旗標控制——`zh-TW-bpmf` 與 `zh-TW` 預設為 `false`（**純中文畫面，隱藏英文副標**；語音仍由 `voice` 軸獨立控制，且 `english_quest_v1` 仍保留英文學習目標單字與發音；若未來家長想恢復中英並陳只需在 manifest 設為 `true`），並改用 `pickLocalized()` 與 `t()`。
  - [`ui_workspace.js`](file:///home/oss-gp/happy-learning/web/js/ui_workspace.js)、[`gear_locker.js`](file:///home/oss-gp/happy-learning/web/js/components/gear_locker.js)、[`secret_base.js`](file:///home/oss-gp/happy-learning/web/js/components/secret_base.js)：改用 `pickLocalized()` 與 `t()`。
  - [`english_quest.js`](file:///home/oss-gp/happy-learning/web/js/components/english_quest.js#L58-L75)（**修正第 2 輪 #1 L0 防劇透**）：
    - 在 L0 **絕不渲染 `prompt_cue.transcript.en`**（實測含有目標答案，例如 `"Find the eagle!"`、`"Which letter starts eagle?"`、`"See the bright red apple."`）。
    - 當 `langMeta.hide_zh_hints === true`（如 `en-US`）時：L0 `eng-prompt-zh` 改顯示**語系字典中的非劇透通用英文提示**（依 mode 對應 `encounter.english_quest.prompt_listen_picture` / `prompt_phonics_letter` / `prompt_sentence_scene`，例如 `"Listen and pick the matching picture!"`），並隱藏 `hint_zh`、`phonics_letter` 維持遮罩 `_agle`，直到 L2／`CLOSURE_DEMO` 才揭曉完整單字與句子。
  - [`eco_comic.js`](file:///home/oss-gp/happy-learning/web/js/components/eco_comic.js#L116)：改用 `pickLocalized(payload, "theme_badge", ...)`（覆蓋 `ethics_quiet_01`、`ethics_safety_01`、`ethics_traffic_01`）。
  - [`rule_puzzle.js`](file:///home/oss-gp/happy-learning/web/js/components/rule_puzzle.js)：`math_path_v1` rule-check 選項標籤改用 `pickLocalized(opt, "label", ...)`。
  - [`chinese_quest.js`](file:///home/oss-gp/happy-learning/web/js/components/chinese_quest.js)：故事本文、問題、線索、證據、`anchor_blocks[].label`、`blocks[].label`、`action_options[].label` 皆改用 `pickLocalized()`。
  - [`parent_dashboard.js`](file:///home/oss-gp/happy-learning/web/js/parent_dashboard.js)：將原先分散的 `show_zhuyin` 與 `zh_speech_mode` 控制項整合為清楚獨立的兩組下拉選單——**顯示語言（`ui_language`）** 與 **語音語言（`voice_locale`）**（全域＋單一孩童 `inherit`／覆寫），選項全部由 `GET /api/v1/locales` 動態渲染；全站文字與 CSV 標頭走 `t()` 與 `formatNumber()`／`formatDate()`。

### 5.4 完整內容資料層雙語盤點表與 Pack 重建規範
| 檔案／來源 | 數量 | 新增欄位／變更 | 音檔策略 |
|---|---|---|---|
| `world_registry/avatar_parts.json` | 220 件 | `name_en` | 不需要（SFX 共用） |
| `world_registry/biomes.json` | 20 個 | `name_en` | 不需要 |
| `world_registry/bosses.json` | 20 個 | `name_en` | 不需要 |
| `world_registry/characters.json` | 7 個 | `display_name_en`（通用英文，不含私人貓名） | 不需要 |
| `world_registry/vehicles.json` | 4 個 | `name_en` | 不需要 |
| `world_registry/rewards_copy.json` | 3 大組 | `title_en`、`text_en`、`*_btn_en`、`heading_en`、`subtitle_en`、`collected_all_en` | 不需要（同時補由 `to_manifest_dict()` 輸出） |
| `world_registry/mission_dispatch.json` | 160 條 | 無須新增（cue 已有 `transcript.en`） | **直接重用現有 `en-US`／`cmn-TW` `.m4a`** |
| `content_src/curriculum_v1.json` | 20 章／160 關 | `title_en`（章節與關卡） | 不需要 |
| `content_src/templates/zh_*.json` | 40 檔／242 題（`block_build` 67、`condition_pick` 61、`order_blocks` 48、`body_action` 66） | `story_lines_en`、`question_en`、`clue_label_en`、`evidence_en`、**`anchor_blocks[].label_en`（65 個）**、`blocks[].label_en`、`action_options[].label_en` | `prompt_cue`／`closure_cue` **直接重用現有 `en-US`／`cmn-TW` `.m4a`**；故事本文英文版採默讀 |
| `content_src/templates/logic_*.json`（`math_path_v1`） | 6 池／36 題／**72 個選項** | `rule_check_templates[].options[].label_en` | cue 已有英文；**直接重用現有 `.m4a`** |
| `content_src/templates/ethics_*.json`（`micro_comic_v1`） | **3 題**（`ethics_quiet_01`、`ethics_safety_01`、`ethics_traffic_01`） | `payload.theme_badge_en` | cue 已有英文；**直接重用現有 `.m4a`** |
| 後端 `VisionActionResponse` | **13 句**回饋 | 新增 `feedback_code`；文案移至 `web/locales/` 的 `vision_feedback.*` | 不需要 |
| 其餘軌道（數學、邏輯、環保、英文） | 剩餘題池 | 無須新增文字（cue 皆已有 `transcript.en`） | **直接重用現有 `en-US`／`cmn-TW` `.m4a`**；`hide_zh_hints=true` 時隱藏 `hint_zh` |

> [!IMPORTANT]
> **Content Pack 重建必須保留 `--with-zh-audio`（修正審查發現 #4）**：
> 經檢查 [`tools/build_pack.py`](file:///home/oss-gp/happy-learning/tools/build_pack.py#L115-L170)，省略 `--with-zh-audio` 會讓 `include_zh_audio=False`，導致新 pack **遺失現有 3,087 個 `cmn-TW` `.m4a` 音檔**！
> 因此 `v0.23.0` 交付後家長執行重建時，**必須帶上 `--with-zh-audio`** 並指向既有 TTS cache（命中快取、零新增 API 費用），才能完整保留 2,603 個 `en-US` ＋ 3,087 個 `cmn-TW` 音檔：
> ```bash
> .venv/bin/python -m tools.build_pack --version <ver> --strict --with-zh-audio --tts-engine gcp-tts --tts-voice-map-file world_registry/local/voice_map.json
> ```

### 5.5 驗證工具與離線建置整合
- **`tools/expand_and_validate.py`**：
  - 驗證 `world_registry/`（220 `avatar_parts`、20 `biomes`、20 `bosses`、7 `characters`、4 `vehicles`、`rewards_copy`）每筆皆具非空 `*_en`。
  - 驗證 `curriculum_v1.json` 全部 20 章與 160 關皆具非空 `title_en`。
  - 驗證 40 個 `zh_*.json`／242 題皆具對齊行數／選項數的 `story_lines_en`、`question_en`、`clue_label_en`、`evidence_en`、`anchor_blocks[].label_en`、`blocks[].label_en`、`action_options[].label_en`。
  - 驗證 `math_path_v1` 72 個 rule-check `options[].label_en` 與 `micro_comic_v1` 3 題 `theme_badge_en` 皆非空。
  - 驗證 `web/locales/index.json`：`languages[]` 與 `voices[]` schema 正確、所有 `resource_file` 與非 `null` 的 `content_overlay_file` 檔案存在、`fallback_language` 鏈無循環、各字典 key 集合與 `{var}` 佔位符與預設字典 100% 一致（含 `*.one`／`*.other` 複數變體群組）。
  - 驗證所有 `*_en` 與語系檔不含禁止的中文殘留或私人家庭名稱。
- **`tools/build_offline.py`（接續 `v0.22.0`）**：
  - 動態讀取 `web/locales/index.json`，複製與 SW 預快取所有 `resource_file` 與非 `null` 的 `content_overlay_file`。
  - `OfflineApiClient` 完整鏡像 `GET /api/v1/locales`、`ui_language`／`voice_locale` 儲存與解析，並納入 `tests/unit/test_offline_parity.py`。
  - 依既有 `--mode demo` 規範排除 `world_registry/local/`；英文模式自動顯示通用 `display_name_en`／`role_callsign`。

### 5.6 驗證策略
1. **字典、資料與擴充後路測試（`tests/unit/test_bilingual_locales.py`）**：
   - 驗證 `web/locales/index.json` 動態探索、雙表完整性、`fallback_language` 循環偵測、key 與 `{var}` 對稱性。
   - 驗證全部 `world_registry/`、`curriculum_v1.json`、242 題 `zh_*.json`（含 `anchor_blocks`）、72 個 `math_path_v1` rule-check 選項與 3 個 `theme_badge_en` 齊備。
   - 以 mock 的第三語系（含 `content_overlay_file` 與 `dir: "rtl"`）驗證 `pickLocalized()` 覆寫層優先序與 `Intl.PluralRules` 複數解析。
   - 靜態掃描確認無硬編碼語系檔名與無 `startsWith("en")`／`data-locale^="en"` 判斷。
2. **後端雙軸偏好與遷移測試（`tests/unit/test_profile_ui_locale.py`）**：
   - 驗證 `006_learning_ui_locale.sql` 升級、`parent_settings`＋`profiles.ui_language`／`voice_locale` 繼承覆寫與舊欄位（`show_zhuyin`／`zh_speech_mode`）無痛映射。
   - 驗證兩軸獨立組合（例如 `en-US`＋`cmn-TW`、`zh-TW` 無注音＋`en-US`、`zh-TW-bpmf`＋`off`）互不覆寫。
   - 驗證 `local/names.json` 不覆寫通用 `display_name_en`、`rewards_copy` 輸出與 `daily_missions` 當日切換語言即時更新、以及 13 個 `VisionActionResponse.feedback_code` 映射齊備。
3. **跨語言一致性測試（擴充 `tests/unit/test_offline_parity.py`）**：確認 Python 與 JS `OfflineApiClient` 的 `ui_language`／`voice_locale` 解析與 `resolveAudioFile()` 行為 100% 一致。
4. **Playwright 雙軸 E2E（`tests/e2e/test_bilingual_locale_playwright.py`）**：
   - 實測 3 種 `language`（`zh-TW-bpmf`、`zh-TW`、`en-US`）切換驗證 `lang`、`dir`、`data-writing-mode`、`data-zhuyin` 與 `getComputedStyle(...).writingMode`，並驗證 `zh-TW-bpmf`／`zh-TW` 模式下 `story_panels.js`、`eco_comic.js`、`mission_dispatch.js` 皆隱藏英文副標（純中文畫面）。
   - 實測 `voice` 獨立切換（`en-US`、`cmn-TW`、`en-US+cmn-TW-tap`、`off`），確認 `english_quest_v1` 目標音維持 `en-US`、英文閱讀故事不誤播中文故事朗讀。
   - 檢查英文模式下 `chinese_quest_v1` 4 種互動（含 `anchor_blocks`）、`math_path_v1` rule-check 選項、`micro_comic_v1` `theme_badge`、`english_quest_v1` 隱藏 `hint_zh`、`parent.html` 與 `v0.22.0` Demo 頁首全英文且無文字溢位／console error。
   - 檢查雙孩童混用情境（A 孩童 `en-US`＋`en-US`、B 孩童 `zh-TW` 無注音＋`cmn-TW`）各自獨立運作。

---

## 6. 我們的設計決定（Calls We Made — 供家長確認）

1. **獨立雙軸 `language` × `voice`**：`language` 支援繁中（含注音）、繁中（無注音）、English；`voice` 獨立支援英文、中文、英文＋點擊中文、英文＋自動接播中文、靜音。兩軸各自繼承與覆寫、可自由混搭。
2. **內建 5 道輕量 i18n 擴充後路（零新增套件、零膨脹）**：
   - 能力宣告式 `web/locales/index.json`（含 `dir`、`writing_mode`、`show_zhuyin`、`hide_zh_hints`、`allow_zh_story_audio`、`fallback_language`）
   - 3 層 `pickLocalized()`（可選 `content_overlay_file` → 行內 `i18n` map → 共置欄位 → 回退鏈）
   - 原生 `Intl.PluralRules`／`NumberFormat`／`DateTimeFormat`
   - 屬性驅動 CSS（`data-writing-mode`／`dir`＋CSS logical properties）
   - 多語音桶路由 `resolveAudioFile()`（先查未來 `audioManifest.locales[lang]` 再相容現有 `files`/`zh_files`）
3. **2 輪共 10 項程式碼審查修正全部納入**：
   - **`local/names.json`**：擴充選填 `hq_name_en`/`display_name_en`/`i18n`，不覆蓋通用英文名稱，未設定則安全回退通用 `role_callsign`。
   - **未登入與 `parent.html` 語系來源＋靜態路由**：`GET /api/v1/locales` 開放未驗證讀取並附帶全域預設；新增 `GET /locales/{file_path:path}` 與離線版 `./locales/` 同構；快速切換鈕僅放在 Demo 頁首、`parent.html` 與未登入選角頁。
   - **補齊 5 處遺漏純中文來源**：`anchor_blocks`（65）、`math_path_v1` rule-check 選項（72）、`micro_comic_v1` `theme_badge`（3）、`VisionActionResponse.feedback_code`（13 句改字典翻譯），以及補輸出 `rewards_copy` 並讓 `daily_missions` 依 `kind` 動態渲染。
   - **Content pack 重建指令**：明確強制保留 `--with-zh-audio` 並重用既有 TTS cache，防止遺失現有 3,087 個 `cmn-TW` 音檔。
   - **`english_quest_v1` L0 防劇透**：`en-US` 模式下絕不顯示含答案的 `prompt_cue.transcript.en`，改顯示字典中的非劇透通用英文提示。
   - **跨軸音檔路由矩陣**：明確規範 `english_quest_v1` 主音固定 `en-US`、`chinese_quest_v1` 在 `allow_zh_story_audio=false` 時同時停用 `zh_story_*` 與 `zh_evidence_*`（`voice=cmn-TW` 時僅播短指令）。
   - **舊個人覆寫 backfill 與 API 寫入鏡像**：`006_learning_ui_locale.sql` 一次性回填非 `NULL` 的舊個人覆寫（`NULL` 維持繼承全域）；舊 API 欄位寫入同步轉寫新欄位，維持既有 4 個測試檔向下相容。
   - **`parent.html` 診斷／匯出全雙語**：對齊實際類別名 `ChapterSpec`／`StageSpec`，同步替 `ChapterDiagnostics`、`StageProgressSummary`、`StageExpressionHotspot`、`ParentDailyMissionItem` 補 `title_en` 並在 `ParentOverviewResponse` 附帶 `rewards_copy`。
   - **繁中模式改為純中文畫面（家長確認）**：`show_en_subtitle` 能力旗標於 `zh-TW-bpmf`／`zh-TW` 預設設為 `false`（隱藏故事卡片、環保漫畫與任務派遣的英文副標；語音仍由 `voice` 軸獨立控制，`english_quest_v1` 仍保留英文學習目標）。
4. **排程依序為 `v0.21.0` → `v0.22.0` → `v0.23.0`**：等前兩者驗收完畢後再一次落地雙軸多語架構，零重跑 TTS。

---

## 7. 交由實作決定（Left to the Builder）

- `web/locales/` 內字典檔的實際命名（須由 `web/locales/index.json` 宣告並動態讀取）與內部 JSON 巢狀鍵名階層。
- `web/js/i18n.js` 內部快取實作與缺鍵 warning 去重策略。
- 13 個 `VisionActionResponse.feedback_code` 的具體蛇形命名（snake_case）。
- `world_registry/`、`curriculum_v1.json`、`zh_*.json`、`math_path_v1` rule-check 與 `theme_badge_en` 英文翻譯文案的具體用詞（須經 `expand_and_validate.py` 與適齡／答案對齊檢查）。
