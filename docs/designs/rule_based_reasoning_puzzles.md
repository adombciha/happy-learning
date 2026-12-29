# Meow Quest V1.3：多步驟規則推理與邏輯挑戰關卡設計文件

*   **Author:** adombciha
*   **Status:** Approved for Implementation (Stage 5–9 Blockers Resolved)
*   **Date:** 2026-12-28

--------------------------------------------------------------------------------

## Overview

本設計文件定義 Meow Quest（Happy Learning）V1.3 新增之「多步驟規則推理關卡（`STATEFUL_PUZZLE_INTERACTION_TYPES = {"tower_hanoi_v1", "rule_grid_v1"}`）」架構與實作規格。系統運行於家庭區域網路之單機 FastAPI＋SQLite WAL 伺服器與零編譯原生 ES Modules／Inline SVG 前端，服務對象為兩位台灣國小二年級、發展遲緩且具專注力不足（ADHD）的異卵雙胞胎兄弟（無人陪同操作、單輪 10 分鐘護眼上限、每日 30 分鐘活躍配額、零倒數計時、零 Game Over、純點擊 `Tap-Source → Tap-Target` 與 `≥64×64px` 觸控目標）。

V1.3 在凍結既有 `S1–S50` 數學與品德主線（保留現有 `learning.db` `stage_progress`、關卡 ID 與解鎖鏈，僅為 `S1–S5` 補齊 `"chapter": 1`）的前提下，將章節結構升級為資料驅動單一事實來源（`chapters[]` SSOT），並在各章主線關卡下方以非阻斷平行分支（Model B-Branch）配置「邏輯挑戰帶（`logic_challenge`）」。Phase 1 交付兩套視覺化規則推理引擎：**河內塔（`tower_hanoi_v1`，2 盤 → 3 盤 → 4 盤中局過渡 → 完整 4 盤 3 階段里程碑）**與**規則圖示網格（`rule_grid_v1`，`3×3` → `4×4` 含 `2×2` 宮格與禁放障礙格）**，通關挑戰關可解鎖 11 件挑戰關限定裝備。所有違規操作均採「原地三段式視覺因果撤回」，並搭配連錯 2 次 2 選 1 視覺規則確認卡、BFS 最短路徑防繞圈羅盤與常駐 Undo／Reset／Hint 控制，協助兒童在無人陪同下依規則完成多步驟推導。

--------------------------------------------------------------------------------

## The Problem

現行 Meow Quest V1.2.0 已涵蓋 50 關（10 章）小二數學應用題（`two_lock_math_v1`、`clock_face_v1`、`fraction_v1`）與 10 個品德微漫畫（`micro_comic_v1`），但在多步驟規則抑制與邏輯推導面存在三項缺口：

1. **現有關卡僅涵蓋單題 1–2 步選擇，缺乏多步驟狀態規劃**：兩鎖數學題（`lock_step = 1` 題意關係鎖 → `lock_step = 2` 計算／盤面鎖）與品德微漫畫皆為單題獨立作答，無法訓練兒童在連續多步狀態轉移中記住規則邊界、抑制衝動點擊並規劃前置步驟（例如先移開障礙盤再搬目標盤）。
2. **一般市售益智機制與無成人 ADHD 居家環境衝突**：常見益智 App 多採精細拖曳（平板易誤觸）、違規瞬間彈回無因果標示、無防繞圈引導、或卡在合法死循環時整盤重來；若將高難度多步驟關卡硬插在線性解鎖主線中，一旦卡關便會阻斷後續數學與語文關卡。
3. **V1.2.0 狀態機、結算與 7 處「10 章 × 5 關」硬編碼無法直接承載多步驟挑戰關**：
    *   `EncounterService`（`app/services/encounter_service.py`）規定答錯觸發 2 秒 `ClosureSpec` 收束動畫並透過 Shuffle-Bag（固定循環抽題袋）換成不同題目（會清空進行中盤面），且在 90 秒 `grace` 寬限期內非兩鎖題型只要送出第 1 個 `is_correct=True` 即設 `question_finished = True` 並觸發結算鎖定。
    *   `web/js/state_machine.js` 全域施加 `1200ms` 點擊鎖定，並以 `recordAnswerTap()` 將 3 秒內 ≥4 次點擊記錄為 `rapid_tap_burst`、連 5 次同選項索引記錄為 `position_bias`，直接鎖住 15 步河內塔操作並產生錯誤的數學盲猜事件。
    *   程式碼在以下 **7 處**硬編碼「10 章／`S1–S50`」假設，須改為依 `chapters[]`（與 `stage_track`）動態驅動：
        1. `app/schemas.py`：`ChapterDiagnostics.chapter_index` 設定 `le=10`。
        2. `app/services/telemetry_service.py`：硬編碼 `CHAPTER_TITLES`（`1..10`）、`1 <= stage.chapter <= 10` 及 `(stage.order - 1) // 5 + 1` 回退公式（若挑戰關 `order: 101..110` 缺 `chapter` 會誤映射到錯誤章節）。
        3. `web/js/ui_workspace.js`：硬編碼 `CHAPTER_TITLES`、`[1..10]` 分頁迴圈、`nextCh <= 10` 守衛、`(order - 1) / 5` 回退公式與 `${clearedCount}/${chStages.length} 關` 統計（未區分 `stage_track` 會使主線 `0/5` 變成 `0/6`）。
        4. `web/js/parent_dashboard.js`：第 383 行點擊守衛寫死 `chIdx <= 10`、第 452–466 行硬編碼 `1..10` 章節陣列，以及第 488 行硬編碼標題 `分章節學習進度（S1–S50）`。
        5. `tests/unit/test_content_pipeline.py`：固定斷言 `50` 關、`116` 題池、`132` 槽位與 `beat_s1_01..beat_s50_01`。
        6. `tests/unit/test_openapi_contract.py` 與 `tests/unit/test_encounter_and_quota.py`：斷言 `chapter_progress` 必為 `range(1, 11)`（註：`tests/conftest.py` 使用 `v1.0.0` fixture 且 `chapters == []`，由 `telemetry_service.py` 保留 10 章相容回退，無須修改 `tests/conftest.py`）。
        7. `tests/e2e/test_s6_s20_playwright.py` 與 `tests/e2e/test_s21_s50_playwright.py`：斷言每章單列固定 5 卡，且 `_ensure_v120_pack()` 會直接將正式 `content_packs/active_pack.json` 覆寫回 `v1.2.0`。

**提案解法**：建立統一由 `app/services/puzzle_engine.py` 驅動的多步驟規則引擎，於單列 `active_encounter_checkpoint`（零 SQLite DDL 變更，維持 `user_version = 1`）即時寫入 `checkpoint_schema_version = 2` 與 `boss_frame_json.puzzle_state`；前端採 `Tap-Source → Tap-Target` 純點擊、三段式因果違規撤回、連錯 2 次 2 選 1 規則確認卡、BFS／無猜排除救援羅盤與 Undo／Reset／Hint；關卡拓樸採 Model B-Branch 將 10 關挑戰關配置於各章主線下方作為非阻斷平行分支。

--------------------------------------------------------------------------------

## Goals

*   **G1 — 交付 Phase 1 兩套視覺化規則推理引擎與零捲動觸控佈局**：完成 `tower_hanoi_v1`（2 盤 3 步 → 3 盤 7 步 → 4 盤中局過渡 5–7 步 → 完整 4 盤 15 步 3 里程碑）與 `rule_grid_v1`（`3×3` 2–4 空格 → `4×4` 含 `2×2` 宮格 4–6 空格，規則為每橫行／每直行／小宮格內圖示不重複，並可疊加禁放格）。統一採 `Tap-Source → Tap-Target` 純點擊，所有互動目標 `≥64×64px`（河內塔整柱熱區 `≥180×240px`），於 `1280×800` 與 `1024×768` 視口維持零垂直捲動（`scrollHeight <= innerHeight`）。
*   **G2 — 落實違規原地因果教學、防盲猜、防繞圈與零成人入門**：違規操作保留原盤面且不換題，就地以 `0.8–1.2s` 動畫高亮「嘗試物件 ↔ 衝突目標／同行／同宮格 ↔ 旁側常駐規則徽章」後撤回，套用 `1200ms` 違規冷卻並顯示 7 字口語 `BpmfIVS` 與預先合成 `0.85×` 短英文音檔；合法移動僅套用 `220ms` 防誤觸。同一步連錯 2 次原地彈出 2 選 1 視覺規則確認卡；繞圈（`visit_counts >= 3`、`oscillation_count >= 2` 或 `legal_moves_since_reset > 2 * optimal_steps`）或主動點擊 Hint 時啟動救援羅盤（`L2` → `guided_step`），並常駐 `≥64×64px` 的 Undo／Reset／Hint 按鈕。每種玩法首次遊玩內建「Show-One, Try-One」微教學（由前端 `localStorage`＋`onboarding_demo_id` 驅動）。
*   **G3 — 建立章節 SSOT 與 Model B-Branch 非阻斷挑戰帶**：於 `content_src/curriculum_v1.json` 頂層新增 `chapters[]` 並為 `S1–S5` 補齊 `"chapter": 1`，解除前述 7 處 10 章硬編碼與 `le=10` 上限；維持 `S1–S50` 原有 `stage_id`、`order`、`title_zh`、`title_ivs`、`unlock_after_stage_id` 與 `reward_part_ids` 不變。在每章 5 欄核心卡下方新增 `.mq-logic-stage-band` 平行挑戰關（Ch1–Ch10 共 10 關），以各章第 2 關為前置條件且卡關絕不阻斷主線。
*   **G4 — 達成 Server-Authoritative 步進續玩、正確 `grace` 結算與回滾相容**：單一純 Python 模組 `app/services/puzzle_engine.py` 權威驗證落子、Undo、Reset、Hint 與規則確認，強制檢核 `expected_step_seq` 防重試亂序，即時寫入 SQLite `active_encounter_checkpoint`（`checkpoint_schema_version = 2`，`learning.db` 維持 `user_version = 1`）。`grace` 期間僅於 `step_status in {"solved", "milestone_reached"}` 時設定 `question_finished = True`；以 scoped 至 `stage_track == "logic_challenge"` 的 4 階離散 `slot_score ∈ {1.0, 0.8, 0.5, 0.25}` 對應 `3★/2★/1★`（不更動 `S1–S50` `0.90/0.75` 門檻）。切換不同關卡前顯示覆寫警告；`sessions.py` 對暫存中的挑戰關回傳 `ui_phase = "STAGE_MAP"` 使 Q3 2 選 1 確認條可達；pack 回滾至 `v1.2.0` 時由 `load_checkpoint_with_fallback()` 依 `active_pack` 清除孤兒 checkpoint，並由 `update_equipment()`／`list_profiles()` 保留並過濾隱藏裝備層而不抹除 DB。
*   **G5 — 擴充離線 AOT 建置閘門與閉集規則語料預算**：`tools/expand_and_validate.py` 保留 `chapters[]` 並驗證 `tower_hanoi_v1` 6 組 `(start_peg, goal_peg)` 排列與 `rule_grid_v1` 唯一解／無猜基礎排除（naked-single）；以 8 句閉集無座標 `content_src/rule_feedback_catalog.json`（加上 10 關派遣／勝利與微教學短句，全案新增約 `30` 支 `0.85×` `.m4a` 音檔，單關音訊預載預算 `<2 MB` 解碼後 PCM）納入 `compile_bpmf_font.py --strict`（含 `行` `ㄏㄤˊ`／`重` `ㄔㄨㄥˊ` 之 `U+E01E1` 變體）、`build_audio_gemini.py`、`build_pack.py` 與 `/api/v1/parent/font-audit`。
*   **G6 — 隔離數學診斷指標並保有除錯可觀測性**：多步驟合法操作不呼叫 `recordAnswerTap()`、不寫入 `attempt_lock1`/`attempt_lock2` 或 `position_bias`；僅於 3 秒內 ≥4 次非法違規操作時以 `recordIllegalPuzzleTap()` 發出既有 `rapid_tap_burst`（`source: "illegal_puzzle_tap"`），並以結構化後端日誌與既有 `client_health` 事件記錄 `stale_seq_sync`、孤兒 checkpoint 清除與裝備過濾。

--------------------------------------------------------------------------------

## Non-Goals

*   **NG1 — Phase 1 不實作積木堆疊路徑、文字消除邏輯表、對弈棋類與 3 層算術路徑**：Phase 1 僅交付 `tower_hanoi_v1` 與 `rule_grid_v1` 兩套差異明確的純點擊引擎，不實作批次指令序列的積木路徑、需閱讀 24–40 字線索的 Zebra Logic 表、勝負導向的五子棋／跳棋，或高計算負荷的 3 層算術路徑比大小。
*   **NG2 — Phase 1 不實作 `5×5`／`6×6` 宮格聚焦高階網格**：`RuleGridPayload.grid_size` 在 Phase 1 嚴格限定為 `Literal[3, 4]`，`5×5`／`6×6` 與分區放大聚焦介面留待 Phase 2 擴充。
*   **NG3 — Phase 1 不更動 SQLite DDL 或新增家長專項推理圖表**：`learning.db` 維持 `user_version = 1`、不修改 `telemetry_events` 7 種 `event_type` CHECK 約束、不新增雙列 checkpoint 資料表，亦不在 `/parent/status` 新增獨立推理診斷圖表。
*   **NG4 — Phase 1 不將多步驟推理謎題納入 `boss_armor` 護甲或 `recharge_subround`**：現有 Boss 4 護甲與 `two_lock_math_v1` 充能子回合維持原設計。
*   **NG5 — 維持既有無障礙與離線紅線**：禁用 Drag-Only 拖曳、禁用執行期動態座標組句 TTS、禁用超過 6–10 字直式注音閱讀牆、不改名或重編既有 `S1–S50` 關卡。

--------------------------------------------------------------------------------

## Resolved Decisions

以下 3 項關鍵架構決策已收斂並定案於本規格與下方 Technical Plan：

*   **Q1 — 每章邏輯挑戰帶密度（定案：選項 A — 每章 1 關）**：Ch1–Ch10 每章在主線 5 欄卡下方配置 1 關全寬挑戰卡（共 10 關），交替推進 2→4 盤河內塔與 `3×3→4×4` 規則網格（見 Alternative J）。
*   **Q2 — 多步驟驗證 API 端點形狀（定案：選項 A — 複用 `POST /api/v1/encounters/attempt`）**：以選填欄位（`expected_step_seq`、`step_status`、`board_state` 等）擴充既有端點，沿用既有 session 鑑權、配額檢查與 `attempt_receipts` 冪等機制（見 Alternative K）。
*   **Q3 — 從地圖重進已有暫存 checkpoint 之挑戰關行為（定案：選項 B — 先顯示 2 選 1 確認條）**：登入若偵測到挑戰關 checkpoint，`app/routes/sessions.py` 回傳 `ui_phase = "STAGE_MAP"`，地圖高亮該暫存關卡並在點擊時彈出「繼續上次盤面（`resume: true`）」／「重新開始這盤（`resume: false`）」確認條；若切換點擊其他關卡，則先顯示覆寫確認警告（見 Alternative L 與 M）。

--------------------------------------------------------------------------------

## Critical User Journeys (CUJs)

### CUJ 1: 首次進入邏輯挑戰關 — 無成人微教學、純點擊推導與獲得挑戰限定裝備

*   **Given**: `twin_a` 已通關第 1 章第 2 關（`stg_math_add20_002`），使第 1 章主線 5 卡下方的平行挑戰關（`stg_logic_hanoi2_01`，2 盤河內塔）狀態為 `available`，而同章第 3 關（`stg_math_sub20_003`）同步保持 `available` 不受阻斷。
*   **When**: 孩子點擊挑戰關卡進入，若本機尚未完成 `demo_hanoi_v1` 微教學，畫面先自動執行 1 次「Show-One, Try-One」示範（貓爪示範 1 步合法搬移＋1 次大盤壓小盤被撤回，接著高亮目標柱引導完成第 1 步），再透過「點擊來源柱（整柱 `≥180×240px`）→ 點擊目標柱」依序完成 3 步搬移至掛有救援旗幟的目標柱。
*   **Then**:
    *   每步合法移動在 `220ms` 防誤觸後即可進行下一步、不觸發 `1200ms` 凍結、不呼叫 `recordAnswerTap()`。
    *   完成第 3 步後，後端確認 `step_status == "solved"`，計算 `slot_score = 1.0`（3★），原子更新 `stage_progress` 並解鎖 `badge_logic_bronze`，引導進入 `REWARD_EQUIP` 試穿。

### CUJ 2: 觸犯盤面規則 — 三段式視覺因果原地撤回與連錯 2 次規則確認卡

*   **Given**: 孩子正在進行 `rule_grid_v1`（`3×3` 或 `4×4`）或 `tower_hanoi_v1` 挑戰關，盤面已有數個已完成的合法步驟。
*   **When**: (a) 孩子在河內塔點擊大盤欲放入較小盤所在的柱子，或在規則網格將小魚乾放入同一橫行／直行／宮格已有小魚乾的空格；(b) 孩子在同一步驟（相同 `board_step_seq`）連續第 2 次做出規則違規（或 3 秒內連續觸發 4 次非法點擊）。
*   **Then**:
    *   情境 (a)：系統**保留原本已完成的所有合法步驟且不換題**；前端播映 `0.8–1.2s` 三段式因果動畫（嘗試物件微晃 ↔ 高亮 `conflict_targets` 衝突物件與整行／宮格 ↔ 旁側常駐規則徽章閃爍），同步顯示 7 字口語 `BpmfIVS`（如「大的不能壓小的」或「這橫行有重複了」）與 `0.85×` 短英文音檔，隨後平滑退回原位並套用 `1200ms` 違規冷卻。
    *   情境 (b)：後端設定 `pending_rule_check` 並回傳 `step_status = "rule_check_required"`，原地彈出 **2 選 1 視覺規則確認卡**（僅當 3 秒內 ≥4 次違規操作時以 `recordIllegalPuzzleTap()` 寫入 `rapid_tap_burst`）。選對後端驗證通過選項後關閉卡片並解鎖原盤面繼續推導，零重置、零 Game Over。

### CUJ 3: 4 盤河內塔繞圈脫困、90 秒護眼寬限與跨輪 Q3 續玩／切換警告

*   **Given**: 孩子正在挑戰 4 盤河內塔（最少 15 步，具 3 個盤面狀態里程碑），每步合法狀態與 `puzzle_state` 均持久化於單列 `active_encounter_checkpoint.boss_frame_json`（`checkpoint_schema_version = 2`）。
*   **When**: (a) 孩子零違規地在 A↔B 柱間往復搬移導致同一 `state_hash` 重訪 3 次（或 `legal_moves_since_reset > 2 * optimal_steps`）；(b) 孩子走到第 10 步時單輪 10 分鐘配額到期進入 90 秒 `grace` 寬限期，並在寬限期內走出合法第 11 步後倒數結束（或於地圖重新點擊該暫存關卡／改點其他關卡）。
*   **Then**:
    *   情境 (a)：後端 BFS 最短路徑求解器（`3^4 = 81` 態）偵測到繞圈，啟動救援羅盤（`L2` 柔光虛線標示來源柱與目標柱；若提示後仍停滯 `>= 2` 步則升級為 `guided_step` 金色亮框）；孩子亦可隨時點擊盤面常駐 `≥64×64px` 的「退一步（Undo）」、「重排本盤（Reset）」或「小幫手提示（Hint）」按鈕。
    *   情境 (b)：在 `grace` 期間送出一般合法第 11 步（`step_status == "applied"`）時，`question_finished` 為 `False`，系統**不會**誤鎖登出；90 秒寬限期結束後保留第 11 步盤面於單列 checkpoint。跨輪原盤續玩同一未完挑戰關時，登入後先進入 `STAGE_MAP` 並高亮該關（即使在 `twilight`/`grace` 下仍允許點擊該暫存關卡開啟 Q3 2 選 1 確認條並選「繼續上次盤面」`resume: true` 跳過 3.5 秒派遣動畫直接接續第 11 步，而「重新開始這盤」`resume: false` 在 `twilight`/`grace` 下禁用）；若孩子在活躍時段改點**其他**關卡，系統先顯示覆寫確認警告（「目前還有未完的挑戰盤面，開新關卡會蓋掉舊進度喔！」），確認後才覆寫單列 checkpoint。

### CUJ 4: 既有 V1.2.0 `learning.db` 升級與 Content Pack 回滾相容

*   **Given**: 家中筆電存在 V1.2.0 的 `data/learning.db`（`user_version = 1`，哥哥已通關 `S1–S20`，`S21` 為 `available`；弟弟在 `S3`）。
*   **When**: (a) 部署 V1.3.0 內容包後登入；(b) 若孩子停在挑戰關 checkpoint 且已裝備 `badge_logic_bronze`，隨後執行 `.venv/bin/python -m tools.build_pack --rollback v1.2.0` 切回舊包。
*   **Then**:
    *   情境 (a)：`learning.db` 維持 `user_version = 1` 無須 DDL 遷移；哥哥的 `S1–S20` 通關紀錄與 `S21` 解鎖狀態保留不變，地圖焦點維持於主線第 5 章（`S21`），同時第 1–4 章下方已達前置條件的邏輯挑戰關自動為 `available`。
    *   情境 (b)：由於 `rollback_active_pack()` 僅原子切換 `active_pack.json` 而保留磁碟上的 `v1.3.0/` 目錄，`load_checkpoint_with_fallback()` 檢查 `content_loader.active_pack` 後偵測 `cp["stage_id"]` 不存在於 `v1.2.0`，隨即在單一 transaction 刪除該孤兒 checkpoint 並回傳 `None` 使系統安全進入 `STAGE_MAP`；`list_profiles()` 與 `update_equipment()` 僅對目前 pack 可見裝備做過濾／驗證，並於寫回 SQLite 時保留原本資料庫內的隱藏層裝備記錄（升回 `v1.3.0` 後自動恢復可見）。

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. 系統資料流與元件邊界

```text
+-----------------------------------------------------------------------------+
|                         Build-Time AOT Pipeline                             |
|                                                                             |
|  content_src/curriculum_v1.json (chapters[] SSOT + S1-S50 + 10 challenge)   |
|  content_src/rule_feedback_catalog.json (8 closed coordinate-free cues)     |
|  content_src/templates/logic_*.json                                         |
|         |                                                                   |
|         v                                                                   |
|  tools/expand_and_validate.py  --(imports)--> app/services/puzzle_engine.py |
|    * Preserves top-level chapters[]             (single source of truth)    |
|    * Unique-solution / naked-single check                                   |
|    * 6 (start_peg, goal_peg) Hanoi permutations                             |
|         |                                                                   |
|         +--> tools/compile_bpmf_font.py --strict (incl. 行/重 U+E01E1)      |
|         +--> tools/build_audio_gemini.py (0.85x short EN cues, --mock-silence)|
|         +--> tools/build_pack.py -> content_packs/v1.3.x/ (+ files_sha256)  |
+-----------------------------------------------------------------------------+
                                      |
                                      v
+-----------------------------------------------------------------------------+
|                        Runtime (FastAPI + SQLite WAL)                       |
|                                                                             |
|  app/routes/sessions.py (start_session)                                     |
|    * build_stage_manifest() -> stage_manifest (chapters, stages, catalog)   |
|    * LoadedWorldRegistry.to_manifest_dict() -> world_manifest               |
|    * ui_phase = "STAGE_MAP" for parked STATEFUL_PUZZLE checkpoint           |
|                                                                             |
|  Client (ES Modules / Inline SVG, zero-build)                               |
|    ui_workspace.js (map + .mq-logic-stage-band + Q3 bar + overwrite modal)  |
|      -> state_machine.js (LOGIC_ONBOARDING / LOGIC_BOARD / LOGIC_RULE_CHECK |
|                           PUZZLE_STEP_DEBOUNCE_MS=220,                      |
|                           recordIllegalPuzzleTap())                         |
|      -> components/rule_puzzle.js (single-flight queue + 3-stage revert)    |
|           +-- hanoi_board_svg.js  (whole-peg >=180x240px tap targets)       |
|           +-- grid_board_svg.js   (3x3 / 4x4 icons + blocked cells)         |
|                   |                                                         |
|                   | POST /api/v1/encounters/start   { stage_id, resume }    |
|                   | POST /api/v1/encounters/attempt { attempt_id, turn_seq, |
|                   |        expected_step_seq, answer_payload: action }      |
|                   v                                                         |
|  app/routes/encounters.py -> app/services/encounter_service.py              |
|    * Server-authoritative validation via app/services/puzzle_engine.py      |
|    * _format_variant_response() strips rule_grid_v1.solution_grid           |
|    * expected_step_seq monotonicity + attempt_receipts idempotency          |
|    * question_finished = (step_status in {"solved", "milestone_reached"})   |
|    * Scoped 4-tier discrete slot_score in {1.0, 0.8, 0.5, 0.25}             |
|    * Orphan checkpoint cleanup via active_pack + equipment layer merge      |
|                   |                                                         |
|                   v                                                         |
|  data/learning.db (user_version = 1, ZERO DDL changes)                      |
|    * active_encounter_checkpoint (SQL checkpoint_schema_version = 2)        |
|    * attempt_receipts / stage_progress / profiles / telemetry_events        |
+-----------------------------------------------------------------------------+
```

### 2. 章節 SSOT 與平行挑戰帶關卡拓樸（Model B-Branch）

*   **核心主線凍結策略**：既有 `S1–S50` 的 `stage_id`、`order`（`1..50`）、`title_zh`、`title_ivs`、`biome_id`、`dispatch_beat_id`、`unlock_after_stage_id`、`boss_id`、`reward_part_ids` 與 `slots[]` 完全維持不變；僅為缺少顯式章節欄位的 `S1–S5` 補上 `"chapter": 1`，確保 `S1–S50` 皆有明確 `chapter` 值。
*   **新增頂層 `chapters[]` 陣列（SSOT）**：於 `content_src/curriculum_v1.json` 頂層新增 `chapters`（`list[ChapterSpec]`），Ch1–Ch10 對應 `CHAPTER_TITLES`（`telemetry_service.py:24–35`）與各自 `biome_id`：
    *   Ch1：`第 1 章・20以內加減`（`title_ivs`: `"20以內加減"`，`biome_id`: `"biome_sunny_park"`）
    *   Ch2：`第 2 章・100以內加減`（`title_ivs`: `"100以內加減"`，`biome_id`: `"biome_builder_yard"`）
    *   Ch3：`第 3 章・九九乘法`（`title_ivs`: `"九九乘法"`，`biome_id`: `"biome_sky_meadow"`）
    *   Ch4：`第 4 章・時鐘與平分`（`title_ivs`: `"時鐘與平分"`，`biome_id`: `"biome_clock_tower"`）
    *   Ch5：`第 5 章・千以內加減`（`title_ivs`: `"千以內加減"`，`biome_id`: `"biome_hydro_dam"`）
    *   Ch6：`第 6 章・錢幣與找零`（`title_ivs`: `"錢幣與找零"`，`biome_id`: `"biome_market_square"`）
    *   Ch7：`第 7 章・長度與公分`（`title_ivs`: `"長度與公分"`，`biome_id`: `"biome_measure_park"`）
    *   Ch8：`第 8 章・乘法兩步驟`（`title_ivs`: `"乘法兩步驟"`，`biome_id`: `"biome_breeze_valley"`）
    *   Ch9：`第 9 章・跨整點餘數`（`title_ivs`: `"跨整點餘數"`，`biome_id`: `"biome_cyber_lighthouse"`）
    *   Ch10：`第 10 章・分數與總挑戰`（`title_ivs`: `"分數與總挑戰"`，`biome_id`: `"biome_prism_garden"`）
    *   註：僅在載入無 `chapters[]` 的舊版 pack（如 `v1.0.0`–`v1.2.0`）時，`telemetry_service.py` 保留原本 10 章標題回退邏輯以維持舊版測試與回滾相容。
*   **平行分支解鎖與 `order: 101..110`**：跳過 `51..100` 預留給未來 `S51–S100` 擴充；挑戰關統一排於 `order: 101..110`、`stage_track: "logic_challenge"`、`slot_kind: "logic_challenge"`、`subject_id: "logic"`、`boss_damage_weight: 0`、`boss_id: null`。地圖介面改依 `stage_track` 分群（主線 `core` 維持 5 欄列、挑戰關放於各章下方全寬平行挑戰帶），不依 `order` 混排。`concepts` 為每個邏輯題池設定 `min_pool_k: 6`（河內塔恰好具備 6 組 `(start_peg, goal_peg)` 排列，滿足 Shuffle-Bag 最小循環不重複要求）。

| 章節 | 挑戰關 `stage_id` | `order` | `title_zh` / `title_ivs` | 前置關（各章第 2 關） | `biome_id` | `dispatch_beat_id` | 槽位與玩法（Phase 1） | 挑戰關限定裝備（`avatar_parts.json`） |
| :--- | :--- | :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| Ch1 | `stg_logic_hanoi2_01` | 101 | 疊塔初體驗 / 疊塔初體驗 | `stg_math_add20_002` | `biome_sunny_park` | `beat_logic_01` | `slot_logic_01_01` (`tower_hanoi_v1`, 2 盤 3 步, `demo_hanoi_v1`) | `badge_logic_bronze` (`chest_badge`) |
| Ch2 | `stg_logic_grid3_easy_02` | 102 | 圖示小方陣 / 圖示小方陣 | `stg_math_add2d_carry_007` | `biome_builder_yard` | `beat_logic_02` | `slot_logic_02_01` (`rule_grid_v1`, `3×3` 2–3 空格, `demo_grid_v1`) | `goggles_logic_lens` (`eyewear`) |
| Ch3 | `stg_logic_hanoi3_03` | 103 | 三層救援塔 / 三層救援塔 | `stg_math_mul_3_4_012` | `biome_sky_meadow` | `beat_logic_03` | `slot_logic_03_01` (`tower_hanoi_v1`, 3 盤 7 步) | `hat_logic_beret` (`headgear`) |
| Ch4 | `stg_logic_grid3_block_04` | 104 | 石頭障礙格 / 石頭障礙格 | `stg_clock_5min_elapsed_017` | `biome_clock_tower` | `beat_logic_04` | `slot_logic_04_01` (`rule_grid_v1`, `3×3` 4 空格＋禁放格) | `cape_logic_compass` (`cape_back`) |
| Ch5 | `stg_logic_grid4_easy_05` | 105 | 四宮初挑戰 / 四宮初挑戰 | `stg_math_add3d_carry_022` | `biome_hydro_dam` | `beat_logic_05` | `slot_logic_05_01` (`rule_grid_v1`, `4×4` 含 `2×2` 宮格 4 空格) | `vest_logic_grid` (`uniform_body`) |
| Ch6 | `stg_logic_hanoi4_mid_06` | 106 | 四盤中局站 / 四盤中局站 | `stg_math_coin_sum_027` | `biome_market_square` | `beat_logic_06` | `slot_logic_06_01` (`tower_hanoi_v1`, 4 盤中局 5–7 步) | `frame_logic_rover` (`vehicle_frame`) |
| Ch7 | `stg_logic_grid4_block_07` | 107 | 雙重繞道陣 / 雙重繞道陣 | `stg_math_len_non0_032` | `biome_measure_park` | `beat_logic_07` | `slot_logic_07_01` (`rule_grid_v1`, `4×4` 5 空格＋禁放格) | `badge_logic_silver` (`chest_badge`) |
| Ch8 | `stg_logic_hanoi4_full_08` | 108 | 四層大救援 / 四層大救援 | `stg_math_mul_missing_037` | `biome_breeze_valley` | `beat_logic_08` | `slot_logic_08_01` (`tower_hanoi_v1`, 完整 4 盤 15 步＋3 里程碑) | `hat_logic_crown` (`headgear`) |
| Ch9 | `stg_logic_grid4_hard_09` | 109 | 邏輯大師陣 / 邏輯大師陣 | `stg_clock_cross_hour_042` | `biome_cyber_lighthouse` | `beat_logic_09` | `slot_logic_09_01` (`rule_grid_v1`, `4×4` 6 空格進階無猜) | `cape_logic_aurora` (`cape_back`) |
| Ch10 | `stg_logic_master_10` | 110 | 雙重總試煉 / 雙重總試煉 | `stg_frac_compare_047` | `biome_prism_garden` | `beat_logic_10` | 雙槽：`slot_logic_10_01` (`rule_grid_v1` `4×4`) + `slot_logic_10_02` (`tower_hanoi_v1` 完整 4 盤) | `badge_logic_grandmaster` (`chest_badge`)、`frame_logic_airship` (`vehicle_frame`) |

### 3. 資料契約擴充與共用規則回饋目錄

#### `app/schemas.py` 擴充（維持純 stdlib + pydantic 零額外依賴）

*   `InteractionType`: `Literal["two_lock_math_v1", "micro_comic_v1", "clock_face_v1", "fraction_v1", "tower_hanoi_v1", "rule_grid_v1"]`
*   `STATEFUL_PUZZLE_INTERACTION_TYPES = frozenset({"tower_hanoi_v1", "rule_grid_v1"})`
*   `SlotKind`: `Literal["drill", "boss_armor", "story_beat", "diagnostic_recharge", "logic_challenge"]`
*   `StageTrack = Literal["core", "logic_challenge"]`
*   `PuzzleStepStatus = Literal["applied", "illegal_reverted", "rule_check_required", "milestone_reached", "solved", "stale_seq_sync"]`
*   新增 `ChapterSpec(BaseModel)`：`chapter_index: int = Field(..., ge=1)`、`title_zh: str`、`title_ivs: str`、`biome_id: str`。
*   `CurriculumGraph` 新增選填 `chapters: list[ChapterSpec] = Field(default_factory=list)`。
*   `StageSpec` 新增選填 `stage_track: StageTrack = "core"`、`onboarding_demo_id: str | None = None`（移除無消費者的 `display_badge_zh` 與 `layout_band`）。
*   `ChapterDiagnostics.chapter_index` 移除 `le=10` 上限（改為 `Field(..., ge=1)`）；`StageProgressSummary` 新增選填 `stage_track: StageTrack = "core"`。
*   新增題型與目錄模型：
    *   `RuleFeedbackCue(BaseModel)`：`rule_id: str`、`rule_badge_id: str`、`cue: LocalizedRichCue`（直接複用既有的 `LocalizedRichCue`）。
    *   `TowerHanoiPayload(BaseModel)`：`disk_count: Literal[2, 3, 4]`、`start_peg: Literal[0, 1, 2]`、`goal_peg: Literal[0, 1, 2]`、`initial_pegs: list[list[int]]`（`index 0` 為底盤、`index -1` 為頂盤）、`optimal_steps: int = Field(..., ge=1)`、`milestone_thresholds: list[dict[str, Any]] = Field(default_factory=list)`、`rule_badge_ids: list[str]`、`rule_check_templates: list[dict[str, Any]]`、`onboarding_cues: list[LocalizedRichCue] = Field(default_factory=list)`。
    *   `RuleGridPayload(BaseModel)`：`grid_size: Literal[3, 4]`、`subgrid_shape: tuple[int, int] | None = None`（`3×3` 為 `None`、`4×4` 為 `(2, 2)`）、`symbol_set: list[str]`（複用 `world_registry/assets/items/*.svg`）、`given_cells: list[dict[str, Any]]`（`{"row": int, "col": int, "symbol": str}`）、`blocked_cells: list[dict[str, int]]`（`{"row": int, "col": int}`）、`solution_grid: list[list[str | None]]`（僅存於後端與建置期驗證，經 `_format_variant_response()` 剝除後才回傳前端）、`optimal_steps: int = Field(..., ge=1)`、`rule_badge_ids: list[str]`、`rule_check_templates: list[dict[str, Any]]`、`onboarding_cues: list[LocalizedRichCue] = Field(default_factory=list)`。
*   端點契約擴充：
    *   `EncounterStartRequest`：新增 `resume: bool = True`。
    *   `EncounterAttemptRequest`：新增 `expected_step_seq: int | None = Field(None, ge=0)`。
    *   `EncounterAttemptResponse`：新增選填欄位（對既有題型維持預設 `None`/`[]`/`False`）：
        *   `step_status: PuzzleStepStatus | None = None`
        *   `board_state: dict[str, Any] | None = None`
        *   `board_step_seq: int | None = None`
        *   `client_sync_needed: bool = False`
        *   `violated_rule_id: str | None = None`
        *   `conflict_targets: list[dict[str, Any]] = Field(default_factory=list)`
        *   `rule_explanation_cue: dict[str, Any] | None = None`
        *   `rule_check_prompt: dict[str, Any] | None = None`
        *   `hint_spec: dict[str, Any] | None = None`
        *   `board_solvable: bool | None = None`

#### `content_src/rule_feedback_catalog.json`（閉集無座標規則回饋目錄）

本檔案與 `curriculum_v1.json` 並列為同級內容來源（Packed 至 `content_packs/vX.Y.Z/rule_feedback_catalog.json` 並納入 `files_sha256`），共 8 筆項目（key 為 `rule_id`），每筆皆包裝既有 `LocalizedRichCue`（`cue_role: "feedback"`、`zh_display_mode: "ivs_required"`、`audio.locale: "en-US"`）與 `rule_badge_id`。**所有 8 句中文皆嚴格通過 `6 <= count_visible_chars(ivs) <= 10`（本規格全數為 7 字），且「橫行／直行」（`行` `ㄏㄤˊ`）與「重複」（`重` `ㄔㄨㄥˊ`）均附加 `\udb40\udde1`（`U+E01E1`）**：

| `rule_id` | `rule_badge_id` | `zh_tw.plain`（7 字） | `zh_tw.ivs`（含破音字 `U+E01E1`） | `audio.asset_id` | `transcript.en`（`0.85×` 短句） |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `RULE_BIG_ON_SMALL` | `badge_big_on_small` | `大的不能壓小的` | `大的不能壓小的` | `aud_rule_big_on_small` | `"Smaller goes on top."` |
| `RULE_TOP_ONLY` | `badge_top_only` | `只能拿最上面的` | `只能拿最上面的` | `aud_rule_top_only` | `"Take the top ring."` |
| `RULE_ROW_DUP` | `badge_row_dup` | `這橫行有重複了` | `這橫行\udb40\udde1有重\udb40\udde1複了` | `aud_rule_row_dup` | `"Same item in this row."` |
| `RULE_COL_DUP` | `badge_col_dup` | `這直行有重複了` | `這直行\udb40\udde1有重\udb40\udde1複了` | `aud_rule_col_dup` | `"Same item in column."` |
| `RULE_BOX_DUP` | `badge_box_dup` | `小宮格有重複了` | `小宮格有重\udb40\udde1複了` | `aud_rule_box_dup` | `"Same item in box."` |
| `RULE_CELL_BLOCKED` | `badge_cell_blocked` | `石頭格不能放喔` | `石頭格不能放喔` | `aud_rule_cell_blocked` | `"Blocked rock cell."` |
| `RULE_GIVEN_LOCKED` | `badge_given_locked` | `這格鎖住不能改` | `這格鎖住不能改` | `aud_rule_given_locked` | `"Locked clue cell."` |
| `RULE_DEAD_END` | `badge_dead_end` | `卡住了退一步試` | `卡住了退一步試` | `aud_rule_dead_end` | `"Stuck, step back once."` |

#### `content_src/templates/logic_*.json` 模板結構

`tools/expand_and_validate.py` 沿用現有「每一個 `pool_id` 對應一個 `content_src/templates/<name>.json` 檔」慣例，依關卡難度拆分為 `content_src/templates/logic_*.json`：
*   **河內塔（`tower_hanoi_v1`）**：每個 `pool_id` 透過 `(start_peg, goal_peg)` 展開全部 6 組排列（滿足 `min_pool_k >= 6`）。4 盤完整關（`stg_logic_hanoi4_full_08` 與 `stg_logic_master_10` 第 2 槽）之 `milestone_thresholds` 固定為：
    ```json
    [
      { "id": 1, "kind": "goal_prefix", "disks": [4] },
      { "id": 2, "kind": "goal_prefix", "disks": [4, 3] },
      { "id": 3, "kind": "goal_prefix", "disks": [4, 3, 2] }
    ]
    ```
    其中 `kind: "goal_prefix"` 代表 `pegs[goal_peg][:len(disks)] == disks`（由柱底 `index 0` 向上比對）。
*   **規則網格（`rule_grid_v1`）**：每個 `pool_id` 包含至少 6 個不同佈局或圖示排列之變體（`min_pool_k >= 6`），`symbol_set` 選自既有 `world_registry/assets/items/*.svg`（例如 `["fish", "apple", "star"]` 或 `["fish", "apple", "star", "bell"]`）。
*   **`rule_check_templates` 與 `onboarding_cues` 契約**：
    *   `rule_check_templates` 每筆具 `{ "check_id": str, "rule_id": str, "prompt_cue": LocalizedRichCue, "options": [ { "option_id": str, "visual_kind": "hanoi_pair" | "grid_strip", "visual_payload": dict, "is_correct": bool } ] }`（共 2 個選項，且文字遵循 `6 <= visible_chars <= 10`）。
    *   `onboarding_cues` 為首登場關卡（`stg_logic_hanoi2_01`、`stg_logic_grid3_easy_02`）提供「Show-One, Try-One」示範與引導步驟的 `LocalizedRichCue` 清單（英文皆通過 Role-Callsign Linter、中文通過 `6–10` 字 BpmfIVS 檢核）。

### 4. 單一規則與求解引擎：`app/services/puzzle_engine.py`

`app/services/puzzle_engine.py` 為純 Python 模組（零 FastAPI／SQLite 匯入），同時供 `encounter_service.py` 與 `tools/expand_and_validate.py` 匯入。常數定義：`MAX_UNDO_STACK_LEN = 50`、`MAX_VISIT_COUNTS_KEYS = 100`。

*   **核心函式介面**：
    *   `initial_puzzle_state(variant: dict[str, Any]) -> dict[str, Any]`：建立 `board_step_seq = 0`、初始 `board_state`（河內塔為 `{"pegs": initial_pegs}`；規則網格為 `{"cells": [[str|None, ...], ...]}` 預先填入 `given_cells`）、空 `undo_stack`、`visit_counts = {initial_hash: 1}`、`move_history = []`、`oscillation_count = 0`、`legal_moves_since_reset = 0`、`consecutive_violations_on_step = 0`、`total_violations = 0`、`max_scaffold_used = "L0"`、`stagnation_steps_since_hint = 0`、`reached_milestones = []`、`pending_rule_check = None`。
    *   `sanitize_variant_for_client(variant: dict[str, Any]) -> dict[str, Any]`：深拷貝變體並從 `payload` 刪除 `"solution_grid"`（若存在），確保 API 序列化輸出永不出現答案。
    *   `canonical_state_hash(interaction_type: str, board_state: dict[str, Any]) -> str`：將 `pegs` 或 `cells` 轉為穩定字串鍵（例 `"4,3|2|1"` 或 `"fish,.,apple|..."`）。
    *   `apply_action(variant: dict[str, Any], puzzle_state: dict[str, Any], action_payload: dict[str, Any], rule_catalog: dict[str, Any]) -> PuzzleStepResult`：回傳資料類別 `PuzzleStepResult(step_status, is_correct, board_state, board_step_seq, puzzle_state, violated_rule_id, conflict_targets, rule_explanation_cue, rule_check_prompt, hint_spec, board_solvable, scaffold_level, slot_score)`。
    *   `solve_rule_grid_unique_naked_single(payload: dict[str, Any]) -> dict[str, Any]`：AOT 建置期與執行期共用求解驗證器，確認 `solution_count == 1`、每步可由單純排除（naked-single）推導、並於執行期對當前 `cells` 執行有界可解性與零候選檢測（不向外洩漏 `solution_grid`）。
    *   `compute_logic_slot_score(puzzle_state: dict[str, Any]) -> float`：依下列 4 階離散計分：
        1. `max_scaffold_used == "guided_step"` → `0.25`
        2. `max_scaffold_used == "L2"` → `0.5`
        3. `total_violations >= 2` → `0.8`
        4. 其餘（0–1 次違規且全程 `L0`）→ `1.0`
*   **`pending_rule_check != null` 守衛**：只要 `pending_rule_check` 非空，僅允許 `reset`（清除 `pending_rule_check` 與 `consecutive_violations_on_step`、保留 `total_violations` 與 `max_scaffold_used`）與 `rule_check_answer`；任何 `move`、`place`、`hint` 或 `undo` 皆不修改盤面並直接重發 `step_status = "rule_check_required"`、`is_correct = False` 與既有的 `rule_check_prompt`。
*   **6 種動作詳細語意**：
    1. **`move`（`tower_hanoi_v1`：`{action: "move", from_peg: int, to_peg: int, selected_disk?: int}`）**：
        *   同柱點擊由前端在未送出 `/attempt` 前就地取消選取（client-only deselect）；若後端仍收到 `from_peg == to_peg`、`pegs[from_peg]` 為空，或 `selected_disk is not None and selected_disk != pegs[from_peg][-1]`，皆判定為 `RULE_TOP_ONLY`（`illegal_reverted`）。
        *   若 `pegs[to_peg]` 非空且 `pegs[from_peg][-1] > pegs[to_peg][-1]`，判定為 `RULE_BIG_ON_SMALL`（`illegal_reverted`），`conflict_targets` 標記來源盤、目標柱頂盤與 `badge_big_on_small`。
        *   違規時 `consecutive_violations_on_step += 1`、`total_violations += 1`，`board_step_seq` 不變；若 `consecutive_violations_on_step >= 2`，從 `rule_check_templates` 抽題填入 `pending_rule_check` 並回傳 `step_status = "rule_check_required"`（`is_correct = False`）。
        *   合法搬移：將當前 `board_state` 壓入 `undo_stack`（超過 `MAX_UNDO_STACK_LEN = 50` 時淘汰最舊 1 筆）、更新 `pegs`、`board_step_seq += 1`、`consecutive_violations_on_step = 0`、`legal_moves_since_reset += 1`、更新 `visit_counts`（超過 `MAX_VISIT_COUNTS_KEYS = 100` 時刪除最早未重訪鍵）與 `move_history`（若本次 `[from_peg, to_peg]` 恰好為上一步 `[to_peg, from_peg]` 則 `oscillation_count += 1`，否則不歸零以捕捉反覆來回）。
        *   **判定優先序**：先檢查 `solved`（`pegs[goal_peg] == list(range(disk_count, 0, -1))`），若達成立即回傳 `step_status = "solved"`（`is_correct = True`），確保第 15 步必為 `"solved"` 而非 `"milestone_reached"`；否則依序檢查 `milestone_thresholds` 中尚未加入 `reached_milestones` 的 `goal_prefix` 條件（不鎖死任何盤片、`undo` 仍可自由移動，且已記錄之 milestone ID 不可重複觸發），符合則回傳 `step_status = "milestone_reached"`（`is_correct = True`）。其餘合法步回傳 `step_status = "applied"`（`is_correct = True`），並於 `visit_counts[h] >= 3`、`oscillation_count >= 2` 或 `legal_moves_since_reset > 2 * optimal_steps` 時（或在已進入 `L2` 後 `stagnation_steps_since_hint >= 2` 且 BFS 剩餘距離未縮短時升級為 `guided_step`）附上 BFS 最短路徑求解器（`<= 81` 態）給出的 `hint_spec`（更新 `max_scaffold_used`）。
    2. **`place`（`rule_grid_v1`：`{action: "place", row: int, col: int, symbol: str | None}`）**：
        *   先檢查 `(row, col)` 是否屬於 `given_cells` → `RULE_GIVEN_LOCKED`；是否屬於 `blocked_cells` → `RULE_CELL_BLOCKED`。
        *   若欲填入 `symbol`（非 `None`）時該橫行已有相同符號 → `RULE_ROW_DUP`（`conflict_targets` 含該格、衝突格與整行高亮）；直行重複 → `RULE_COL_DUP`；`4×4` 之 `2×2` 宮格重複 → `RULE_BOX_DUP`。
        *   若 `symbol` 與現有格完全相同（含對空格傳入 `symbol: null`），視為無操作（no-op）：回傳 `step_status = "applied"`、`is_correct = True`、`board_step_seq` 不遞增、不寫入 `undo_stack`。
        *   對真正改變盤面的合法填入／清除：推入 `undo_stack`（上限 50）、遞增 `board_step_seq`、歸零 `consecutive_violations_on_step`、若全部非障礙格已填滿且等於 `solution_grid` 則回傳 `step_status = "solved"`（`is_correct = True`）。若未完成，執行有界可解性檢查設定 `board_solvable`；當 `board_solvable == False`（雖符合當下行列宮規則，但因衝突唯一解造成某空白格候選為空或無解）時，**`step_status` 維持 `"applied"`（`is_correct = True`）**，同時於 `hint_spec` 附帶 `RULE_DEAD_END` 提示與建議退一步／清除該格（**不**曝露 `solution_grid`，且自動死局偵測**不**升級 `max_scaffold_used`）。
    3. **`undo`（`{action: "undo"}`）**：
        *   若 `undo_stack` 非空：彈出最後一筆盤面恢復 `board_state`、`board_step_seq += 1`、重置 `consecutive_violations_on_step = 0`；**不**遞增 `visit_counts`、**不**清除 `total_violations`／`max_scaffold_used`／`reached_milestones`，回傳 `step_status = "applied"`、`is_correct = True`（若為 `rule_grid_v1` 則一併重算 `board_solvable`）。
        *   若 `undo_stack` 為空：無操作回傳 `step_status = "applied"`、`is_correct = True`，`board_step_seq` 不變。
    4. **`reset`（`{action: "reset"}`）**：
        *   恢復關卡原始初態（`initial_pegs` 或只含 `given_cells` 之網格）、清空 `undo_stack`、`visit_counts`（重設為 `{initial_hash: 1}`）、`move_history`、`oscillation_count`、`legal_moves_since_reset`、`stagnation_steps_since_hint`、`consecutive_violations_on_step`、`pending_rule_check`；**遞增** `board_step_seq += 1`（防止舊請求封包碰撞）；**保留** `total_violations`、`max_scaffold_used` 與 `reached_milestones`（避免靠 Reset 重刷 3★），回傳 `step_status = "applied"`、`is_correct = True`。
    5. **`hint`（`{action: "hint"}`）**：
        *   由玩家主動點擊「小幫手提示」觸發：對河內塔回傳 BFS 最佳下一步，對 `rule_grid_v1` 由 naked-single 找出一個可唯一推導格或若處於死局則回傳 `RULE_DEAD_END` 與建議清除／Undo 格（不曝露整張 `solution_grid`）；若目前 `max_scaffold_used == "L0"` 則升為 `"L2"`，若已在 `"L2"` 且再次要求提示則升為 `"guided_step"`。`board_step_seq` 不變，回傳 `step_status = "applied"`、`is_correct = True`。
    6. **`rule_check_answer`（`{action: "rule_check_answer", check_id: str, selected_option_id: str}`）**：
        *   若 `pending_rule_check` 為空或 `check_id` 不符，或 `selected_option_id` 非正解：維持 `pending_rule_check` 並回傳 `step_status = "rule_check_required"`、`is_correct = False`（附正確規則高亮提示允許再試）。
        *   若選中正解：清空 `pending_rule_check`、歸零 `consecutive_violations_on_step`、遞增 `board_step_seq += 1`，回傳 `step_status = "applied"`、`is_correct = True`。
*   **`EncounterAttemptResponse.is_correct` 明確映射**：
    *   `"applied"`、`"milestone_reached"`、`"solved"` → `is_correct = True`
    *   `"illegal_reverted"`、`"rule_check_required"`、`"stale_seq_sync"` → `is_correct = False`

### 5. REST API 擴充、`boss_frame_json` v2、`grace` 結算與回滾相容

#### `app/routes/sessions.py`、`app/services/content_loader.py` 與 `stage_manifest` 權責

*   **Manifest 組裝職責分離**：
    *   `LoadedPack`（`app/services/content_loader.py`）無 `to_manifest_dict()`；新增 `rule_feedback_catalog: dict[str, Any] = field(default_factory=dict)` 欄位，於 `load_pack_version()` 讀取 `pack_dir / "rule_feedback_catalog.json"`（以 `RuleFeedbackCue` 驗證；舊版 `v1.0.0`–`v1.2.0` 無該檔時預設 `{}`）。
    *   `LoadedWorldRegistry.to_manifest_dict()`（`content_loader.py:121`）僅負責未版本化的 `world_manifest`（角色、裝備定義、基地等）。
    *   `build_stage_manifest(conn, pack, profile_id)`（`encounter_service.py:61`）為版本化 `stage_manifest` 的唯一組裝者，除 `pack_version`、`stages`、`audio_manifest` 外，新增 `"chapters": [c.model_dump() for c in pack.curriculum.chapters]` 與 `"rule_feedback_catalog": pack.rule_feedback_catalog`；不新增冗餘的 `active_checkpoint_stage_id`（前端直接使用既有的 `SessionStartResponse.checkpoint.stage_id`）。
*   **Q3 登入導向與配額守衛**：
    *   `app/routes/sessions.py`（`start_session`）：若 `checkpoint` 存在且該關卡任一槽位為 `STATEFUL_PUZZLE_INTERACTION_TYPES`，回傳 `ui_phase = "STAGE_MAP"`（既有 `core` 關卡 checkpoint 維持 `ui_phase = "ENCOUNTER"` 以保留 `S1–S50` 相容性）。
    *   `encounter_service.py`（`start_stage(..., resume: bool = True)`）：`turn_cooldown`、`single_rest`、`daily_locked` **一律**回傳 HTTP 409；僅 `twilight` 與 `grace` 在既有 `checkpoint` 存在且 `checkpoint["stage_id"] == stage_id` 且 `resume=True` 時放行續玩（直接回傳既有 `checkpoint` 與經 `_format_variant_response()` 處理的目前變體，不重置盤面）；若在 `twilight`/`grace` 下傳入 `resume=False` 或切換至不同 `stage_id`，仍回傳 HTTP 409。
    *   在正常時段呼叫 `start_stage(stage_id, resume=True)` 且已有同關挑戰關 checkpoint 時直接回傳該殘局；傳入 `resume=False` 或點擊不同 `stage_id` 則依 `ON CONFLICT(profile_id) DO UPDATE` 開啟新盤面並寫入 `checkpoint_schema_version = 2`（由前端在切換關卡前先行顯示覆寫警告）。

#### `POST /api/v1/encounters/attempt` 與 `solution_grid` 過濾

*   `encounter_service.py`（`submit_attempt`）於 `interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES` 分支執行：
    1. 強制檢核 `req.lock_step is None`（否則 HTTP 400）及 `req.expected_step_seq is not None`（若為 `None` 回傳 HTTP 400 `"expected_step_seq is required for stateful puzzle attempts."`）。
    2. 若 `req.expected_step_seq != puzzle_state["board_step_seq"]`：在進入 `puzzle_engine.apply_action()` 前立即回傳 HTTP 200（`step_status = "stale_seq_sync"`、`is_correct = False`、`client_sync_needed = True`、目前伺服器端 `board_state` 與 `board_step_seq`），記錄結構化 warning log，**且不寫入 `attempt_receipts`、不更新 `last_turn_seq`、不修改 `variant_exposure`**。
    3. 呼叫 `puzzle_engine.apply_action()`；僅於 `step_status in {"solved", "illegal_reverted"}` 時更新 `variant_exposure.last_outcome`（避免 `applied`/`undo`/`reset`/`hint` 污染題庫曝光統計）。
    4. **Ch10 雙槽切換與結算**：當某槽位 `step_status == "solved"` 時，將 `compute_logic_slot_score(puzzle_state)` 寫入 `boss_frame["slot_scores"][slot_id]`，並依 `slot_index + 1` 檢查是否還有下一槽（`stg_logic_master_10` 第 1 槽 `rule_grid_v1` 通關後切換至第 2 槽 `tower_hanoi_v1`，抽出第 2 槽變體並以 `initial_puzzle_state(drawn)` 重置 `boss_frame["puzzle_state"]`）；若全部槽位皆完成則 `stage_cleared = True`。
    5. **`solution_grid` 單一過濾邊界**：由 `_format_variant_response()`（`encounter_service.py:249`）統一呼叫 `puzzle_engine.sanitize_variant_for_client()` 剝除 `solution_grid`，覆蓋 `start_stage`、`load_checkpoint_with_fallback` 與 `submit_attempt` 所有出口（`content_loader.py` 保留完整 `solution_grid` 供後端驗證）。
    6. **Receipt 控制**：`attempt_receipts.response_json` 僅序列化 `EncounterAttemptResponse`（永遠不含 `undo_stack` 與 `solution_grid`），保留完整冪等重放相容性並維持 7 天 TTL 清理。

#### 零 SQLite DDL 變更：SQL `checkpoint_schema_version = 2` 與 `boss_frame_json` v2

沿用既有 `active_encounter_checkpoint.checkpoint_schema_version` 欄位（`001_learning_init.sql:63`：`core` 關卡寫 `1`，`STATEFUL_PUZZLE_INTERACTION_TYPES` 寫 `2`），`boss_frame_json` 不重複存放 `checkpoint_schema_version`，保留所有既有必填鍵並掛載 `slot_scores` 與 `puzzle_state`：

```json
{
  "slot_id": "slot_logic_10_01",
  "slot_index": 0,
  "completed_slot_ids": [],
  "independent_slot_ids": [],
  "assisted_slot_ids": [],
  "slot_scores": {},
  "active_variant_id": "v_logic_grid4_001",
  "current_lock_step": null,
  "lock1_passed": false,
  "last_served_variant_id": "v_logic_grid4_001",
  "last_failed_variant_id": null,
  "consecutive_misses": 0,
  "scaffold_level": "L0",
  "puzzle_state": {
    "board_step_seq": 0,
    "board_state": { "cells": [["fish", null, null, "star"], [null, null, null, null], [null, null, null, null], [null, null, null, null]] },
    "undo_stack": [],
    "visit_counts": { "fish,.,.,star|...|...": 1 },
    "move_history": [],
    "oscillation_count": 0,
    "legal_moves_since_reset": 0,
    "consecutive_violations_on_step": 0,
    "total_violations": 0,
    "max_scaffold_used": "L0",
    "stagnation_steps_since_hint": 0,
    "reached_milestones": [],
    "pending_rule_check": null
  }
}
```
（註：`tower_hanoi_v1` 之 `board_state` 為 `{"pegs": [[4, 3, 2, 1], [], []]}`；全欄位統一採 `total_violations`，消除舊草稿之 `attempts_violated_total` 拼寫漂移。）

#### `grace` 結算修正與 Scoped 4 階離散 `slot_score`

*   **`question_finished` 判定**：
    *   `interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES`：`question_finished = (step_status in {"solved", "milestone_reached"})`。一般合法落子（`applied`）在 `grace` 期間不會提早鎖屏。
    *   既有題型維持原邏輯：`is_correct and (interaction_type not in TWO_LOCK_INTERACTION_TYPES or req.lock_step == 2)`。
*   **星等與 `independent_rate`（嚴格限定於 `stage.stage_track == "logic_challenge"`）**：
    *   `indep_rate = sum(slot_scores.values()) / max(1, len(stage.slots))`（其中每個槽位 `slot_score ∈ {1.0, 0.8, 0.5, 0.25}`）。
    *   星等對照：`stars = 3 if indep_rate >= 0.85 else (2 if indep_rate >= 0.50 else 1)`。
    *   既有 `stage.stage_track == "core"`（`S1–S50`）完全維持既有二元計算與 `0.90`/`0.75` 星等門檻不變。

#### Missing-ID 回退、Content Pack 回滾與隱藏裝備保留

*   **`load_checkpoint_with_fallback()`（`encounter_service.py`）**：
    *   由於 `tools/build_pack.py:88` 的 `rollback_active_pack()` 僅覆寫 `active_pack.json` 而不刪除磁碟上的 `content_packs/v1.3.x/`，函式優先查驗 `active_pack = content_loader.active_pack`：若 `active_pack is None` 或 `active_pack.get_stage(str(cp["stage_id"])) is None`，表示該關卡不存在於目前啟用版本（例如回滾至 `v1.2.0`），隨即在 `transaction(conn)` 執行 `DELETE FROM active_encounter_checkpoint WHERE profile_id = ?;`、寫入結構化 warning log（`orphan_checkpoint_deleted`）並回傳 `None`。
    *   若關卡存在但 `found_variant is None`（Missing-ID 回退）且為 `STATEFUL_PUZZLE_INTERACTION_TYPES`，重抽替代變體後同時將 `boss_frame["puzzle_state"]` 重置為 `puzzle_engine.initial_puzzle_state(found_variant)`。
*   **裝備與檔案清單回滾容錯（未版本化 `world_registry/avatar_parts.json` 邊界）**：
    *   `world_registry/avatar_parts.json` 與 `world_registry/mission_dispatch.json` 屬於未隨 pack 版本分資料夾的 `world_registry/`。新增 helper `_visible_avatar_parts(content_loader)`，僅保留 `unlock_stage_id` 存在於 `content_loader.active_pack.curriculum.stages` 的裝備。
    *   `app/routes/profiles.py`（`list_profiles()`）注入 `ContentLoaderDep`，僅在回傳 `ProfileSummary` 時過濾 `unlocked_parts` 與 `equipped_parts` 至 `_visible_avatar_parts`（不更動 SQLite）。
    *   `update_equipment()`（`encounter_service.py:1264–1315`）先讀取 DB 原有的 `equipped_parts_json`，僅對可見裝備進行解鎖與圖層驗證；寫回 SQLite 前將「原本 DB 中屬於隱藏 `part_id` 的圖層」（未被本次新裝備之可見物件覆蓋者）合併保留，確保孩子在 `v1.2.0` 回滾期間換穿舊裝備時不會永久洗掉已儲存的 V1.3 裝備。

### 6. 前端狀態機、SVG 互動元件與版面配置

*   **`web/js/state_machine.js`**：
    *   新增子階段：`LOGIC_ONBOARDING`、`LOGIC_BOARD`、`LOGIC_RULE_CHECK`。
    *   新增 `PUZZLE_STEP_DEBOUNCE_MS = 220`（僅套用於合法動作防連點）；保留 `TAP_COOLDOWN_MS = 1200` 套用於 `illegal_reverted` 違規撤回動畫期間。
    *   更新 `canAcceptAnswerTap(nowMs)`（於 `LOGIC_BOARD`／`LOGIC_RULE_CHECK` 受 `guardUntilMs` 與 `cooldownUntilMs` 保護）與 `canReplayAudio()`（納入 `LOGIC_ONBOARDING`、`LOGIC_BOARD`、`LOGIC_RULE_CHECK` 支援空白鍵重播）。
    *   新增 `recordIllegalPuzzleTap(nowMs)`：合法多步驟操作絕不呼叫 `recordAnswerTap()`；僅於 3 秒內累積 `>= 4` 次非法違規點擊時回傳 `rapid_tap_burst`（附 `{ interaction_type, source: "illegal_puzzle_tap", taps_in_3s }`）並清空該 3 秒時間緩衝區；`position_bias` 不對邏輯謎題觸發。
*   **`web/js/api_client.js`**：
    *   `startEncounter(stageId, { resume = true } = {})` 傳遞 `{ stage_id: stageId, resume }`。
    *   `submitAttempt()` 支援 `expected_step_seq` 並原樣保留新回應欄位。
*   **`web/js/components/rule_puzzle.js`、`hanoi_board_svg.js`、`grid_board_svg.js`**：
    *   **單一序列請求佇列（Single-Flight Queue）**：同一時間最多僅 1 筆 `/encounters/attempt` 在途；若上一個回應為 `illegal_reverted`、`rule_check_required` 或 `stale_seq_sync`，立即清空後續未送出的排隊點擊並依伺服器權威 `board_state` 與 `board_step_seq` 重繪。
    *   **河內塔（`hanoi_board_svg.js`）**：3 根柱子整柱熱區 `≥180×240px`，圓盤依尺寸＋固定色階＋數字雙編碼；點擊已有選中標記的同一根柱子在前端就地取消選取（不發 `/attempt`）；目標柱掛救援旗幟；上方顯示 4 盤 3 里程碑進度條；`L2`／`guided_step` 顯示虛線／金色弧線提示。
    *   **規則網格（`grid_board_svg.js`）**：渲染 `3×3`／`4×4`（`2×2` 宮格粗框線），支援「先點下方救援圖示（`≥64×64px`）再點目標格」或點擊已填格旁／下方橡皮擦清除；`given_cells` 帶鎖紋、`blocked_cells` 顯示石頭障礙；`board_solvable == false` 時以柔和橘框標示死局提示與建議 Undo。
    *   **微教學與三段式撤回（`rule_puzzle.js`）**：依 `stage.onboarding_demo_id` 與 `localStorage.getItem("mq_onboarding_" + stage.onboarding_demo_id)` 決定於 `board_step_seq === 0` 時執行一次「Show-One, Try-One」（不送額外 `/attempt`）；違規時執行 `0.8–1.2s` 三段式因果微晃高亮並播放規則語音與 7 字 `BpmfIVS`；`rule_check_required` 彈出 2 選 1 視覺確認卡；常駐 `≥64×64px` 的「退一步（Undo）」、「重排本盤（Reset）」、「小幫手（Hint）」與音訊開關。
*   **`web/js/ui_workspace.js` 與 `web/styles/workspace.css`**：
    *   依 `this.stageManifest.chapters` 動態渲染章節分頁（解除 `CHAPTER_TITLES`、`[1..10]` 與 `nextCh <= 10` 硬編碼），依 `stage_track === "core"` 計算 `0/5` 主線關卡數。
    *   各章 5 欄主線下方渲染 `.mq-logic-stage-band`；點擊符合 `this.checkpoint?.stage_id` 的挑戰卡時開啟 Q3 2 選 1 確認條（在 `twilight`/`grace` 時該暫存挑戰卡保持可點選並僅允許 `「繼續上次盤面」` `resume: true`，禁用 `「重新開始這盤」` `resume: false`，其餘卡片維持禁用）。
    *   以 `resume: true` 續玩挑戰關時直接進入題目（跳過 3.5 秒 `_beginDispatchPhase()` 動畫）；若玩家在已有不同 `stage_id` checkpoint 時改點別關，先顯示覆寫確認警告 modal；過關（`stage_cleared`）時清空 `this.checkpoint = null`。
    *   擴充 `_collectStageAudioAssetIds()` 納入 `stageManifest.rule_feedback_catalog` 與 `variant.payload.onboarding_cues` 音檔 ID；確保 `1280×800` 與 `1024×768` 視口零垂直捲動。
*   **`web/js/parent_dashboard.js`、`web/styles/parent.css` 與 `web/font_audit.html`**：
    *   `parent_dashboard.js` 移除第 383 行 `chIdx <= 10` 守衛、動態映射 `twin.chapter_progress`、將第 488 行標題改為「分章節學習進度（主線與邏輯挑戰）」並為 `stage_track === "logic_challenge"` 列加上「邏輯挑戰」徽章。
    *   `web/font_audit.html` 更新第 83、101 行標題以涵蓋邏輯挑戰與規則回饋詞條，並在 `renderItemCard()` 顯示後端回傳的 `ivs_ok`（`通過`／`缺字`）檢核徽章。

### 7. 離線 AOT 建置閘門、字型稽核與可觀測性

*   **`tools/expand_and_validate.py`**：
    *   在 `_validate_with_pydantic()` 與 `expand_and_validate_all()` 回傳之 `curriculum_graph` dict 中明確保留頂層 `chapters[]`（支援舊版無 `chapters` 測試結構）。
    *   匯入 `app/services/puzzle_engine.py`，驗證：(a) 河內塔 6 組 `(start_peg, goal_peg)` 排列、`min_pool_k >= 6`、初態合法且 4 盤里程碑格式正確；(b) `rule_grid_v1` 唯一解（`solution_count == 1`）、純 naked-single 無猜可解、`given_cells`/`blocked_cells` 無衝突、`symbol_set` 對應 `world_registry/assets/items/*.svg` 存在；(c) `chapters[]` 涵蓋所有關卡的 `chapter`、平行分支無循環依賴、所有 `reward_part_ids` 與 `dispatch_beat_id` 存在；(d) 檢查 `S1–S50` 凍結欄位（比對 `S1–S50` 不變欄位清單與 `order 1..50`）；(e) 驗證 `content_src/rule_feedback_catalog.json` 含全部 8 個閉集 `rule_id`。
*   **`tools/compile_bpmf_font.py`、`tools/build_audio_gemini.py` 與 `tools/build_pack.py`**：
    *   `compile_bpmf_font.py` 掃描 `chapters[].title_ivs`（`enforce_len=False`，因第 3 章「九九乘法」4 字與第 5 章「千以內加減」5 字）、`rule_feedback_catalog.json`（`enforce_len=True`，`6–10` 字）及 `logic_*.json`（`onboarding_cues` 與 `rule_check_templates`），並將 `行` `ㄏㄤˊ`／`重` `ㄔㄨㄥˊ`（`U+E01E1`）納入字型子集驗證。
    *   `build_audio_gemini.py` 於 `collect_audio_cues()` 與 `_update_cue_durations()` 納入 `rule_feedback_catalog.json`（8 支）＋`logic_*.json`（`onboarding_cues`＋`rule_check_templates` 約 2 支）＋10 關 `mission_dispatch`（20 支），共約 30 支 `0.85×` `.m4a`；於無 Gemini TTS 憑證的離線／CI 環境支援 `--mock-silence`。
    *   `build_pack.py` 將 `rule_feedback_catalog.json` 寫入 `staging_dir / "rule_feedback_catalog.json"` 並納入 `files_sha256` 清單。
*   **`app/routes/parent.py`（`GET /api/v1/parent/font-audit`）**：
    *   嚴格從 `content_loader.active_pack`（而非 `content_src/`）讀取 `chapters[].title_ivs`、邏輯關卡題詞與 `pack.rule_feedback_catalog`，並以 `validate_ivs_text_against_manifest()` 為每筆詞條計算 `ivs_ok: bool` 回傳給 `font_audit.html`。
*   **可觀測性**：
    *   `telemetry_events.event_type` 維持既有 7 種 CHECK 值（`face_scan_audit`, `attempt_lock1`, `attempt_lock2`, `rapid_tap_burst`, `position_bias`, `attention_summary`, `client_health`）。`stale_seq_sync`、孤兒 checkpoint 清除與隱藏裝備保留均寫入結構化後端日誌，客戶端不同步異常同步上報 `client_health`。

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: 規則積木路徑／堆疊邏輯（Block Path / Stacking）

*   **Pros**: 視覺直覺，可練習指令排序與空間想像。
*   **Cons**: 堆疊機制與河內塔重疊、格點路徑與規則網格重疊；若採批次指令序列，在 `1280×800` 與 `1024×768` 視口難以在零捲動下同時容納盤面、指令池與指令列（皆 `≥64×64px`），且批次執行的延遲撞牆回饋與即時單步原地因果撤回需求衝突。
*   **Decision**: 不採用於 Phase 1，集中交付差異明確的 `tower_hanoi_v1` 與 `rule_grid_v1` 兩套即時單步引擎。

### Alternative B: 獨立多句文字線索消除邏輯表（Zebra Logic Grid）

*   **Pros**: 經典演繹推理題型，約束形式明確。
*   **Cons**: 需呈現 24–40 字多條條件文字，違反「禁止 6–10 字以上直式注音閱讀牆」無障礙約束；二維交叉排除表對小二發展遲緩兒童具二階抽象門檻，且易發生延遲矛盾。
*   **Decision**: 不採用獨立文字消除表，僅將純視覺的禁放格與行列宮約束併入 `rule_grid_v1`。

### Alternative C: 對弈棋類（五子棋／跳棋）與 3 層算術路徑比魔王數字大

*   **Pros**: 孩童對棋類具熟悉感，算術路徑可延伸四則運算練習。
*   **Cons**: 五子棋／跳棋屬勝負導向對弈，與「零 Game Over／零倒數／過程引導」原則衝突，且大棋盤格數在 `≥64×64px` 觸控目標下超出零捲動視口；3 層算術路徑同時疊加四則運算與多層規劃，認知負荷過高。
*   **Decision**: Phase 1 不納入對弈棋類；3 層算術路徑移至 `Future Improvements` 後續評估。

### Alternative D: 線性插隊並重編 `S1–S60+`（Model A）

*   **Pros**: 地圖保持單一線性序列，無須新增平行挑戰帶 UI。
*   **Cons**: 改變 `S1–S50` 順序與解鎖鏈會使既有 `learning.db` 已通關 `S20` 的孩子在升級後重新被鎖住 `S21`，且若卡在河內塔會永久阻斷後續數學主線。
*   **Decision**: 採用 Model B-Branch 平行分支，保留既有 `S1–S50` `stage_id`、`order` 與解鎖鏈。

### Alternative E: 全部追加至 `S51+` 尾端章節（Model C1）

*   **Pros**: 無須擴充地圖各章版面與動態分章邏輯。
*   **Cons**: 將入門的 2 盤河內塔與 `3×3` 網格鎖在 50 關之後，尚在 Ch1–Ch4 的孩子無法隨章節難度由淺入深接觸規則推理。
*   **Decision**: 改由 `order: 101..110` 掛載於 Ch1–Ch10 各章主線下方平行分支，依各章第 2 關同步漸進解鎖。

### Alternative F: 在既有關卡內插入邏輯槽位（不另開挑戰關）

*   **Pros**: 無須新增 `stage_id` 與地圖平行帶元件。
*   **Cons**: 若放在主線關卡內部，任一多步驟推理卡關就會阻斷該主線關通關與後續章節解鎖，且無法針對高階挑戰給予獨立的限定紙娃娃裝備獎勵。
*   **Decision**: 獨立為 `stage_track: "logic_challenge"` 平行挑戰關卡，兼顧非阻斷性與獎勵差異化。

### Alternative G: 無規則純視覺拼圖（Jigsaw Puzzle）

*   **Pros**: 幾何拼合門檻低，無須建置求解器。
*   **Cons**: 缺乏可形式化指出的邏輯規則，違規放置時系統無法向兒童解釋「觸犯哪條規則」。
*   **Decision**: 改採 `rule_grid_v1`，每條違規皆具唯一確定之 `violated_rule_id` 與空間衝突目標。

### Alternative H: Client 本地規則驗證＋過關時後端重播（雙端引擎）

*   **Pros**: 弱網路環境下前端可 0ms 響應。
*   **Cons**: 本專案無 JS 編譯打包鏈，維護 JS＋Python 兩套對稱規則、里程碑與求解邏輯易產生漂移；且 90 秒 `grace` 中斷時必須確保每步權威狀態已安全落盤。家庭 LAN RTT 僅 10–25ms，單步請求無感延遲。
*   **Decision**: 採單一 Python `puzzle_engine.py` 之 Server-Authoritative 驗證模式。

### Alternative I: 含座標變數的動態違規 TTS 語音

*   **Pros**: 可口頭唸出精確列號與欄號（如「第 2 排第 3 格重複」）。
*   **Cons**: 破壞靜態字型子集檢核、超出離線 AOT TTS 配額與單關音訊預算；小二兒童亦不易在挫折下快速將口頭座標對應到網格。
*   **Decision**: 改用 8 句閉集無座標 `rule_feedback_catalog.json` 搭配 SVG 空間高亮連線。

### Alternative J: 每章配置 2 關挑戰關（共 20 關）

*   **Pros**: 每章同時提供河內塔與規則網格。
*   **Cons**: 挑戰關、題庫模板、裝備 SVG 與字型／音訊審校量倍增，且雙欄挑戰卡會擠壓平板 `1024×768` 地圖縱向空間。
*   **Decision**: 定案 **Q1 = 選項 A**，每章配置 1 關全寬挑戰卡（共 10 關）。

### Alternative K: 新增獨立端點 `POST /api/v1/encounters/step`

*   **Pros**: 多步驟請求與傳統作答在路由層分離。
*   **Cons**: 需複製 session 鑑權、配額檢查、`attempt_receipts` 冪等重放與異常處理，增加路由與 OpenAPI 合約維護成本。
*   **Decision**: 定案 **Q2 = 選項 A**，複用既有 `POST /api/v1/encounters/attempt`。

### Alternative L: 點擊有暫存 checkpoint 的挑戰關時無提示直接續玩

*   **Pros**: 減少一次點擊即可回到原盤面。
*   **Cons**: 兒童若想重開新盤或忘記先前步驟，無法在進入前選擇重新開始。
*   **Decision**: 定案 **Q3 = 選項 B**，透過 `sessions.py` 導回 `STAGE_MAP` 並在點擊該關時彈出 2 選 1 確認條。

### Alternative M: 單列 `active_encounter_checkpoint`（零 DDL）vs 雙列／獨立表（`user_version = 2`）

*   **Pros（雙列/遷移）**: 可同時並存 1 筆 `core` checkpoint 與 1 筆 `logic_challenge` checkpoint，切換關卡不會覆寫另一軌道的殘局。
*   **Cons（雙列/遷移）**: 違反零 SQLite DDL 變更原則，須新增 `002_learning_*.sql` migration 修改 `PRIMARY KEY(profile_id, stage_track)`，並擴大舊版 `learning.db` 升級與雙重回滾測試風險面。
*   **Decision**: 維持單列 `active_encounter_checkpoint`（`user_version = 1`），改以客戶端切換關卡覆寫警告 + Q3 2 選 1 續玩條緩解誤覆寫風險。

### Alternative N: `grace` 寬限期於里程碑結算 vs 無條件 90 秒結算 vs 進入 `grace` 即退回地圖

*   **Pros（無條件 90 秒／立即退出）**: 不需在後端維護 `question_finished` 例外分支。
*   **Cons（無條件 90 秒／立即退出）**: 無條件立即退出會打斷正在進行的單步推理；若依舊邏輯在第 1 個 `is_correct=True` 就鎖屏，則走一步合法移盤就會立刻鎖定整個 4 盤挑戰。
*   **Decision**: 僅在 `step_status in {"solved", "milestone_reached"}` 時設 `question_finished = True`，兼顧不中斷單步思考與在安全語意邊界落盤收尾。

--------------------------------------------------------------------------------

## Risks & Mitigations

1. **單列 `active_encounter_checkpoint` 切換關卡覆寫風險**：因維持單列設計，若孩子在挑戰關第 10 步退出地圖並點選另一關卡，會觸發 `ON CONFLICT(profile_id) DO UPDATE` 覆寫舊殘局。
    *   *緩解*：於 `ui_workspace.js` 偵測 `this.checkpoint && this.checkpoint.stage_id !== targetStage.stage_id` 時強制彈出兩步覆寫確認 modal，避免誤觸遺失進度。
2. **`boss_frame_json` 與 `attempt_receipts` JSON 膨脹風險**：反覆循環或多次連點可能使 checkpoint JSON 體積膨脹並加重 SQLite WAL 寫入。
    *   *緩解*：`undo_stack` 硬上限 `50` 筆（淘汰最舊）、`visit_counts` 硬上限 `100` 鍵、`attempt_receipts` 不含 `undo_stack` 且保留 7 天 TTL 自動清理。
3. **家庭 Wi-Fi 瞬斷或重試導致的封包亂序風險**：平板休眠喚醒或快速點擊可能送出過期 `board_step_seq`。
    *   *緩解*：前端實作 Single-Flight Request Queue，後端強制檢核 `expected_step_seq`（不一致時回傳 `stale_seq_sync`＋`client_sync_needed = true` 強制以伺服器狀態重繪並清空排隊動作，且不寫入 `attempt_receipts`）。
4. **`4×4` 規則網格與禁放格可解性崩塌風險**：若建置期題庫允許需猜測分支的盤面，兒童易陷入無法靠基礎推理推導的僵局。
    *   *緩解*：AOT `expand_and_validate.py` 強制檢查唯一解與純 naked-single 可解；執行期每次 `place` 即時評估 `board_solvable`，進入無解死局立即觸發 `RULE_DEAD_END` 溫和提示建議按 Undo，不強制重來。
5. **10 分鐘回合內因 `rule_check_required` 或連錯造成挫折疲勞風險**：連續違規可能卡在確認卡無法繼續。
    *   *緩解*：確認卡僅設 2 個純視覺大選項且答錯不罰星等、不扣除已解步驟，並隨時允許使用 Reset 按鈕重整本盤（保留計分防護同時解除阻塞）。

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Security & Privacy**:
    *   不新增兒童個資、影像或生物特徵欄位；認證與裝置配對邊界維持不變。
    *   `rule_grid_v1.solution_grid` 僅於建置期驗證與後端判定存取，經 `_format_variant_response()` 嚴格過濾，不出現於任何 HTTP 回應（`sessions/start`、`encounters/start`、`encounters/attempt`、`parent/font-audit`）。
    *   沿用 `attempt_id` 冪等與 `expected_step_seq` 單調檢查防止重放錯亂。
*   **Performance & Latency (Design Targets & Budgets)**:
    *   家庭 LAN 環境下單步 `POST /api/v1/encounters/attempt` 目標 RTT 為 `10–25ms`；`puzzle_engine.py` 於 4 盤河內塔（`≤81` 態）BFS 與 `3×3`/`4×4` 有界可解性檢查設計目標為 `<1ms`（無阻塞外部呼叫）。
    *   離線資源預算：8 句規則回饋＋10 關派遣／勝利＋2 關微教學＋確認卡合計新增約 `30` 支 `0.85×` `.m4a` 短音檔；單關預載目標 `<2 MB` 解碼後 PCM 記憶體；SVG 元件零外部圖檔網路依賴。
    *   觸控與版面：所有互動按鈕與網格單元 `≥64×64px`（河內塔整柱熱區 `≥180×240px`），於 `1280×800` 與 `1024×768` 保持 `document.documentElement.scrollHeight <= window.innerHeight`。
*   **Rollout & Rollback**:
    *   `data/learning.db` 維持 `user_version = 1`；部署 V1.3.0 後既有 `S1–S50` `stage_progress`、裝置配對與裝備紀錄保持相容。
    *   回滾指令：`.venv/bin/python -m tools.build_pack --rollback v1.2.0`（驗證完畢後再切回 `v1.3.0`）。
    *   回滾安全機制：`load_checkpoint_with_fallback()` 依 `active_pack` 清除孤兒 checkpoint；`list_profiles()` 與 `update_equipment()` 對不可見 `part_id` 僅於 API 層過濾並保留 DB 原值。

--------------------------------------------------------------------------------

## Future Improvements

*   **Phase 2 `5×5`／`6×6` 高預填宮格放大聚焦網格**：於桌機採雙欄版面、於平板採 `2×3` 宮格兩段放大聚焦，並新增對應 `focus_mode` 擴充欄位。
*   **3 層式加減乘除路徑比魔王數字大**：待雙胞胎熟悉多步驟點擊與規則回饋且四則運算熟練度穩定後，評估以獨立算術路徑關卡設計。
*   **專屬推理診斷遙測遷移（`002_learning_reasoning_telemetry.sql`）與家長圖表**：若後續需統計違規熱點或繞圈次數，再新增 DDL migration 擴充 `telemetry_events.event_type` 與家長視覺化圖表。
*   **`S51–S100` 進階課綱擴充**：直接沿用 V1.3 建立的 `chapters[]` SSOT 擴充後續章節。
*   **外部示範唯讀／重置環境（Cloud Run `DEMO_MODE`）**：與本機家庭 `learning.db` 完全隔離之示範部署方案。

--------------------------------------------------------------------------------

## Detailed Implementation Plan (Phased Checkpoints M0–M5)

本計畫依「不相交檔案所有權」切分為 **M0 → M2 → (M1 || M3) → M4 → M5** 六個階段；任何兩個 Milestone 絕不修改同一檔案，不對 `app/db/migrations/` 做 DDL 變更，且嚴禁觸碰 `design_draft.md`、`data/learning.db`、`data/biometrics.db` 或污染正式 `content_packs/active_pack.json`。

### File Ownership Matrix

| Milestone | Scope | Owned Files (Create / Modify) | Depends On |
| :--- | :--- | :--- | :--- |
| **M0** | Design Doc Revision | `docs/designs/rule_based_reasoning_puzzles.md` | — |
| **M2** | Backend Schemas, Engine, Services & Routes | `app/schemas.py`, `app/services/puzzle_engine.py` (new), `app/services/content_loader.py`, `app/services/encounter_service.py`, `app/services/telemetry_service.py`, `app/routes/encounters.py`, `app/routes/sessions.py`, `app/routes/profiles.py`, `app/routes/parent.py` | M0 |
| **M1** | Content SSOT, Catalog, Templates, Dicts, World Registry & AOT Tools | `content_src/curriculum_v1.json`, `content_src/rule_feedback_catalog.json` (new), `content_src/templates/logic_*.json` (new), `content_src/dict/bpmfvs_map.json`, `content_src/dict/base_charset_tw_g2.txt`, `world_registry/avatar_parts.json`, `world_registry/mission_dispatch.json`, `world_registry/assets/parts/logic_*.svg` (new), `tools/expand_and_validate.py`, `tools/compile_bpmf_font.py`, `tools/build_audio_gemini.py`, `tools/build_pack.py`, `tools/generate_placeholder_assets.py` | M0, M2 (`puzzle_engine` import) |
| **M3** | Frontend State Machine, SVG Components, Workspace & Parent UI/CSS | `web/js/state_machine.js`, `web/js/api_client.js`, `web/js/components/rule_puzzle.js` (new), `web/js/components/hanoi_board_svg.js` (new), `web/js/components/grid_board_svg.js` (new), `web/js/ui_workspace.js`, `web/styles/workspace.css`, `web/js/parent_dashboard.js`, `web/styles/parent.css`, `web/font_audit.html` | M0, M2 (API contract) |
| **M4** | Docs Sync & Existing E2E Isolation | `README.md`, `README.zh-TW.md`, `CHANGELOG.md`, `tests/e2e/test_s6_s20_playwright.py`, `tests/e2e/test_s21_s50_playwright.py` | M1, M2, M3 |
| **M5** | Unit & Logic E2E Tests + Pack Build & Rollback Verification | `tests/unit/test_puzzle_engine.py` (new), `tests/unit/test_content_pipeline.py`, `tests/unit/test_encounter_and_quota.py`, `tests/unit/test_openapi_contract.py`, `tests/e2e/test_logic_challenges_playwright.py` (new) | M1, M2, M3, M4 |

---

### Phase M0: 設計文件修訂與 Blocker 消除
*   **Target**: `docs/designs/rule_based_reasoning_puzzles.md` (Modify)
*   **Checkpoint Gate**: 確認 5 組 Stage 5–9 Blocker 與所有既有程式碼邊界（`sessions.py`、`build_stage_manifest()`、`LoadedWorldRegistry.to_manifest_dict()`、`checkpoint_schema_version = 2`、`update_equipment()` 隱藏層保留、`list_profiles(ContentLoaderDep)`、`expand_and_validate.py` 保留 `chapters[]`、`font-audit` 讀取 `active_pack`、`tmp_path` E2E 測試隔離）完全對齊無矛盾。

---

### Phase M2: 後端資料契約、規則引擎、服務與路由

1.  **`app/schemas.py` (Modify)**:
    *   依 Technical Plan §3 擴充 `InteractionType`、`STATEFUL_PUZZLE_INTERACTION_TYPES`、`SlotKind`、`StageTrack`、`PuzzleStepStatus`、`ChapterSpec`、`CurriculumGraph.chapters`、`StageSpec.stage_track`/`onboarding_demo_id`、`StageProgressSummary.stage_track`、移除 `ChapterDiagnostics.chapter_index` `le=10`、新增 `RuleFeedbackCue`、`TowerHanoiPayload`、`RuleGridPayload`（`grid_size: Literal[3, 4]`）、`EncounterStartRequest.resume`、`EncounterAttemptRequest.expected_step_seq`、`EncounterAttemptResponse` 新欄位（含 `client_sync_needed` 與 `board_solvable`）。
2.  **`app/services/puzzle_engine.py` (Create)**:
    *   實作 `MAX_UNDO_STACK_LEN = 50`、`MAX_VISIT_COUNTS_KEYS = 100`、`PuzzleStepResult`、`initial_puzzle_state()`、`sanitize_variant_for_client()`、`canonical_state_hash()`、`apply_action()`（`move`、`place`、`undo`、`reset`、`hint`、`rule_check_answer`）、`solve_rule_grid_unique_naked_single()`、BFS（`<=81` 態）與 `compute_logic_slot_score()`（`{1.0, 0.8, 0.5, 0.25}`）。
3.  **`app/services/content_loader.py` (Modify)**:
    *   於 `LoadedPack` 新增 `rule_feedback_catalog: dict[str, Any] = field(default_factory=dict)`；`load_pack_version()` 載入並驗證 `rule_feedback_catalog.json`（舊包缺省時維持 `{}`），`curriculum_graph.json` 相容舊版無 `chapters[]`。
4.  **`app/services/encounter_service.py` (Modify)**:
    *   `build_stage_manifest()` 納入 `chapters` 與 `rule_feedback_catalog`。
    *   `start_stage(..., resume: bool = True)` 依 §5 配額與續玩矩陣處理 `twilight`/`grace` 續玩與 `checkpoint_schema_version = 2`。
    *   `_format_variant_response()` 呼叫 `puzzle_engine.sanitize_variant_for_client()` 剝除 `solution_grid`。
    *   `submit_attempt()` 檢核 `expected_step_seq`（缺值 HTTP 400、不符 `stale_seq_sync`）、`lock_step is None`（HTTP 400）、呼叫 `apply_action()`、限定 `variant_exposure` 更新時機、處理 Ch10 雙槽推進與 `slot_scores`、設定 `question_finished = (step_status in {"solved", "milestone_reached"})`、以 scoped 4 階 `slot_score` 算星等。
    *   `load_checkpoint_with_fallback()` 檢查 `content_loader.active_pack` 以清除孤兒 checkpoint；Missing-ID 重抽時重設 `puzzle_state`。
    *   `update_equipment()` 透過 `_visible_avatar_parts()` 驗證可見裝備並保留 DB 原有隱藏圖層記錄。
5.  **`app/services/telemetry_service.py` (Modify)**:
    *   `compute_chapter_progress(conn, pack, profile_id)` 優先依 `pack.curriculum.chapters` 動態建立章節（若 `chapters == []` 則維持 10 章 `CHAPTER_TITLES` 回退以相容 `v1.0.0–v1.2.0` 與 `tests/conftest.py`）；依 `stage.chapter` 歸類（僅缺 `chapter` 之核心關卡才回退 `(order - 1) // 5 + 1`）；於 `StageProgressSummary` 填入 `stage_track`。
6.  **`app/routes/encounters.py`、`app/routes/sessions.py`、`app/routes/profiles.py`、`app/routes/parent.py` (Modify)**:
    *   `encounters.py`：傳遞 `body.resume` 給 `start_stage()`。
    *   `sessions.py`：若 `checkpoint` 屬於 `STATEFUL_PUZZLE_INTERACTION_TYPES`，回傳 `ui_phase = "STAGE_MAP"`。
    *   `profiles.py`：`list_profiles()` 注入 `ContentLoaderDep` 並透過 `_visible_avatar_parts()` 過濾回傳之 `unlocked_parts` 與 `equipped_parts`。
    *   `parent.py`：`get_font_audit_data()` 從 `content_loader.active_pack` 讀取 `chapters[].title_ivs`、`rule_feedback_catalog` 與邏輯題詞，回傳每筆 `ivs_ok: bool`。
*   **M2 Checkpoint Gate**: `.venv/bin/ruff check app` 通過，且後端純單元／匯入檢核無誤。

---

### Phase M1: 內容、BpmfIVS 字典、World Registry 與離線 AOT 工具

1.  **`content_src/curriculum_v1.json` (Modify)**:
    *   新增頂層 `chapters[]`（Ch1–Ch10）、為 `S1–S5` 補 `"chapter": 1`（凍結其餘所有欄位）、新增 10 關邏輯挑戰關（`stg_logic_hanoi2_01`..`stg_logic_master_10`，`order: 101..110`）與對應 `concepts`（`min_pool_k: 6`）。
2.  **`content_src/rule_feedback_catalog.json` (Create)**:
    *   寫入 §3 所列全部 8 筆無座標規則回饋詞條（`6 <= visible_chars <= 10`，`ivs_required`，含 `行` `ㄏㄤˊ`／`重` `ㄔㄨㄥˊ` `U+E01E1`）。
3.  **`content_src/templates/logic_*.json` (Create)**:
    *   依池建立 `logic_hanoi2_01.json`、`logic_hanoi3_03.json`、`logic_hanoi4_mid_06.json`、`logic_hanoi4_full_08.json`、`logic_grid3_easy_02.json`、`logic_grid3_block_04.json`、`logic_grid4_easy_05.json`、`logic_grid4_block_07.json`、`logic_grid4_hard_09.json`（Ch10 共用 `4×4` 與完整 4 盤池或專用池），每池 `>= 6` 變體、具 `onboarding_cues` 與 `rule_check_templates`。
4.  **`content_src/dict/bpmfvs_map.json` 與 `content_src/dict/base_charset_tw_g2.txt` (Modify if missing entries)**:
    *   補齊新增漢字之字元與字碼點（`polyphone_watchlist.json` 已具備 `行`/`重` 規則無須更動）。
5.  **`world_registry/avatar_parts.json`、`world_registry/mission_dispatch.json` 與 `world_registry/assets/parts/logic_*.svg` (Modify / Create)**:
    *   登錄 11 件挑戰關限定裝備（`asset_path: "parts/logic_*.svg"`）與 `beat_logic_01`..`beat_logic_10`；於 `tools/generate_placeholder_assets.py` 新增對應向量圖示定義並產生 `world_registry/assets/parts/logic_*.svg`。
6.  **`tools/expand_and_validate.py`、`tools/compile_bpmf_font.py`、`tools/build_audio_gemini.py`、`tools/build_pack.py`、`tools/generate_placeholder_assets.py` (Modify)**:
    *   實作 §7 所列保留 `chapters[]`、匯入 `puzzle_engine.py` 驗證、BpmfIVS 掃描、音訊收集與 `rule_feedback_catalog.json` 打包檢核。
*   **M1 Checkpoint Gate**:
    *   `.venv/bin/python -m tools.generate_placeholder_assets`
    *   `.venv/bin/python -m tools.expand_and_validate`
    *   `.venv/bin/python -m tools.compile_bpmf_font --strict`
    *   `.venv/bin/python -m tools.build_pack --version v1.3.0 --mock-silence`
    *   `.venv/bin/python -m tools.build_pack --rollback v1.2.0`
    *   `.venv/bin/python -m tools.build_pack --rollback v1.3.0`

---

### Phase M3: 前端狀態機、SVG 元件、主介面與家長端 UI/CSS

1.  **`web/js/state_machine.js` (Modify)**:
    *   實作 `LOGIC_ONBOARDING`、`LOGIC_BOARD`、`LOGIC_RULE_CHECK`、`PUZZLE_STEP_DEBOUNCE_MS = 220`、`recordIllegalPuzzleTap()`、更新 `canAcceptAnswerTap()` 與 `canReplayAudio()`。
2.  **`web/js/api_client.js` (Modify)**:
    *   擴充 `startEncounter(stageId, { resume = true } = {})` 與 `submitAttempt()`。
3.  **`web/js/components/rule_puzzle.js`、`hanoi_board_svg.js`、`grid_board_svg.js` (Create)**:
    *   實作純點擊 SVG 盤面、Single-Flight Queue、同柱就地取消選取、三段式因果違規撤回動畫、2 選 1 規則確認卡、BFS／無猜 Hint 視覺導引、Undo／Reset／Hint 按鈕（`≥64×64px`）與 `Show-One, Try-One` 微教學。
4.  **`web/js/ui_workspace.js` 與 `web/styles/workspace.css` (Modify)**:
    *   動態 `chapters[]` 分頁、`.mq-logic-stage-band`、主線 `0/5` 計數分離、Q3 2 選 1 確認條（含 `twilight`/`grace` 續玩放行與 `resume: false` 禁用）、切換關卡覆寫確認 modal、續玩跳過派遣動畫、`stage_cleared` 清空 `this.checkpoint`、`rule_feedback_catalog` 音檔預載與零垂直捲動樣式。
5.  **`web/js/parent_dashboard.js`、`web/styles/parent.css` 與 `web/font_audit.html` (Modify)**:
    *   解除 `chIdx <= 10` 與 `S1–S50` 標題限制、標示邏輯挑戰徽章，並在 `font_audit.html` 更新標題與每筆 `ivs_ok` 檢核結果呈現。
*   **M3 Checkpoint Gate**: 語法與樣式靜態檢查通過，與 M2 REST API 契約及 DOM `data-testid` 完全對齊。

---

### Phase M4: 文件同步與既有 E2E 測試隔離

1.  **`README.md`、`README.zh-TW.md`、`CHANGELOG.md` (Modify)**:
    *   同步記錄 V1.3 平行邏輯挑戰帶、`chapters[]` SSOT、`rule_feedback_catalog.json`、`build_pack --rollback` 行為與測試指令。
2.  **`tests/e2e/test_s6_s20_playwright.py` 與 `tests/e2e/test_s21_s50_playwright.py` (Modify)**:
    *   **測試隔離修復**：修正 `_ensure_v120_pack()`，當 `content_packs/v1.2.0/` 已存在時嚴禁執行 `build_pack` 或覆寫正式 `content_packs/active_pack.json`；改以 pytest `tmp_path` 建立暫存資料夾（符號連結至唯讀 `content_packs/v1.2.0/` 與測試用 `active_pack.json`），並透過環境變數 `ACTIVE_PACK_PATH` 注入 Uvicorn 測試伺服器。
    *   更新章節渲染斷言以相容各章下方 `.mq-logic-stage-band`（主線仍嚴格維持 5 欄單列不溢位）。
*   **M4 Checkpoint Gate**: `.venv/bin/pytest tests/e2e/test_s6_s20_playwright.py tests/e2e/test_s21_s50_playwright.py` 通過，且正式 `content_packs/active_pack.json` 仍指向 `v1.3.0`。

---

### Phase M5: 單元與邏輯挑戰 E2E 測試及完整驗收

1.  **`tests/unit/test_puzzle_engine.py` (Create)**:
    *   涵蓋 `tower_hanoi_v1`（2/3/4 盤、6 組排列、`RULE_TOP_ONLY`、`RULE_BIG_ON_SMALL`、BFS 最短路徑與防繞圈、4 盤 3 階段里程碑且第 15 步必為 `solved`、無鎖定自由 Undo）、`rule_grid_v1`（`3×3`/`4×4`、唯一解、禁放格／鎖定格／行列宮重複、no-op、死局 `board_solvable == False`＋`RULE_DEAD_END` 不升級 `max_scaffold_used`）、`pending_rule_check` 阻擋 `move`/`place`/`hint`/`undo` 且放行 `reset`、Reset 保留 `total_violations`/`max_scaffold_used`、4 階離散 `slot_score`。
2.  **`tests/unit/test_content_pipeline.py` (Modify)**:
    *   更新為動態驗證 `chapters[]` SSOT、`S1–S50` 凍結欄位不變、60 關（50 主線＋10 挑戰）與所有新增題池／槽位／派遣節點／8 筆規則回饋與 `行`/`重` IVS 檢核。
3.  **`tests/unit/test_encounter_and_quota.py` (Modify)**:
    *   驗證 `expected_step_seq`（缺值 400、`stale_seq_sync` 不寫入 `attempt_receipts`/`last_turn_seq`/`variant_exposure`）、`grace` 寬限期中單步不鎖屏、里程碑與通關結算、Scoped `0.85/0.50` 星等與 Ch10 雙槽平均、Missing-ID 重設 `puzzle_state`、`twilight`/`grace` 僅放行同關 `resume=True`、回滾 `v1.2.0` 刪除孤兒 checkpoint 與 `update_equipment()`/`list_profiles()` 保留隱藏圖層；同時驗證既有 `S1–S50` 進度無迴歸。
4.  **`tests/unit/test_openapi_contract.py` (Modify)**:
    *   驗證擴充後 schema 與動態 `chapter_progress`，並斷言 `solution_grid` 永不出現在 `sessions/start`、`encounters/start`、`encounters/attempt` 與 `parent/font-audit` 回應。
5.  **`tests/e2e/test_logic_challenges_playwright.py` (Create)**:
    *   涵蓋 Chromium／WebKit 於 `1280×800` 與 `1024×768` 零垂直捲動、互動鍵 `≥64×64px`（整柱 `≥180×240px`）、首次微教學、2 盤通關與裝備解鎖、三段式違規撤回＋2 選 1 確認卡、繞圈觸發 `L2`、Undo／Reset／Hint、切換關卡覆寫警告、跨輪登入停留地圖並觸發 Q3 2 選 1 確認條（包含 `grace` 續玩與確認 `active_pack.json`／`learning.db` 未被污染）。

### Canonical Verification Commands

1.  **Lint**:
    `.venv/bin/ruff check app tools tests scripts`
2.  **Content & Strict Font Gate**:
    `.venv/bin/python -m tools.expand_and_validate`
    `.venv/bin/python -m tools.compile_bpmf_font --strict`
3.  **Pack Build, Rollback Drill & Font Audit**:
    `.venv/bin/python -m tools.generate_placeholder_assets`
    `.venv/bin/python -m tools.build_pack --version v1.3.0 --mock-silence`
    `.venv/bin/python -m tools.build_pack --rollback v1.2.0`
    `.venv/bin/python -m tools.build_pack --rollback v1.3.0`
    並確認 `GET /api/v1/parent/font-audit` 所有詞條 `ivs_ok == True`。
4.  **Unit Tests**:
    `.venv/bin/pytest tests/unit/test_puzzle_engine.py tests/unit/test_content_pipeline.py tests/unit/test_encounter_and_quota.py tests/unit/test_openapi_contract.py`
    `.venv/bin/pytest tests/unit/`
5.  **Playwright E2E Tests**:
    `.venv/bin/pytest tests/e2e/test_logic_challenges_playwright.py tests/e2e/test_s21_s50_playwright.py tests/e2e/test_s6_s20_playwright.py`
    並確認 `content_packs/active_pack.json` 指向 `v1.3.0`，且 `data/learning.db`、`data/biometrics.db` 與 `design_draft.md` 未被修改或損毀。

--------------------------------------------------------------------------------

<!-- Provenance: Revised to resolve all Stage 5-9 blockers and align with SPEC.md v1.3 contracts. -->

*Drafted & Revised with EGM*
