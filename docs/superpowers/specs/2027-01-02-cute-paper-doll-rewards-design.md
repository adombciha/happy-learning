# 萌系繪本向量紙娃娃 × 每日驚喜禮盒 × 秘密基地 設計文件

- **日期**：2027-01-02
- **狀態**：定稿（待家長審閱核准）
- **視覺權威與對齊**：[`PRODUCT.md`](file:///home/oss-gp/happy-learning/PRODUCT.md)、[`DESIGN.md`](file:///home/oss-gp/happy-learning/DESIGN.md)（"The Sunny Treehouse Picture Book"）、[`.impeccable/surfaces/web-js-components-gear-locker-js.md`](file:///home/oss-gp/happy-learning/.impeccable/surfaces/web-js-components-gear-locker-js.md)，以及既有 Stitch 專案 `17203202320348185104`（Design System `assets/e45ed821a40b4034a7bedae906637df6`）。
- **選定方案**：方案 C（萌系繪本向量＆插畫混合重製 ＋ 每日 3 任務悄悄補弱項拿驚喜禮盒 ＋ 秘密基地合照牆＆最愛穿搭）
- **規模評估**：中大型專案，拆成 **2 個可獨立給孩子玩的新里程碑**（Milestone 1 `V2.0.0`、Milestone 2 `V2.1.0`），共用同一套資料表與素材架構。

---

## 1. 專案意圖與核心背景（Intent & Why）

### 父母明確的產品權重
> **孩子每天主動想開來玩 ＞ 精準補救學科弱項**（兩者都要，由吸引力帶著複習走）

而家長觀察最能點亮孩子眼睛的切入點是：**「紙娃娃系統（要真的可愛）＋ 新增獎勵」**。

### 現況實測根因（Read-only Codebase Recon）
1. **紙娃娃缺乏可愛的 Q 版身體與動態**：[`web/js/components/paper_doll_svg.js`](file:///home/oss-gp/happy-learning/web/js/components/paper_doll_svg.js) 在頭像底下只畫了一個 20% 透明度的橢圓當身體（`cx="256" cy="368"`），沒有圓滾滾小身體、小手小腳、尾巴或待機微動，且總共只有 7 個圖層（6 個裝備槽＋頭像）。
2. **超過 120 件裝備套用同一個硬幾何模板**：[`tools/generate_placeholder_assets.py`](file:///home/oss-gp/happy-learning/tools/generate_placeholder_assets.py#L970-L1035) 讓後面 120 多件裝備全靠 SHA-256 雜湊對單一尖皇冠／方眼鏡／直梯形背心換色，導致穿起來像幾何積木而不是可愛貼紙。
3. **孩子許願的 7 隻小動物進不了紙娃娃**：`world_registry/assets/items/` 已有 7 隻許願動物（`eagle` 老鷹、`panda` 熊貓、`sheep` 笑笑羊、`polar_bear` 北極熊、`penguin` 企鵝、`taiwan_black_bear` 台灣黑熊、`reindeer` 馴鹿），但目前只能當題目小圖，無法陪在紙娃娃身邊或戴在頭上。
4. **裝備櫃沒有期待感也沒有分類**：[`web/js/components/gear_locker.js`](file:///home/oss-gp/happy-learning/web/js/components/gear_locker.js) 只渲染已解鎖的裝備，把未解鎖項目完全隱藏（看不到剪影與解鎖提示），並將最多 182 件裝備平鋪在同一個大網格中，沒有部位分頁。
5. **獎勵與換裝完全無聲**：[`world_registry/sfx.json`](file:///home/oss-gp/happy-learning/world_registry/sfx.json) 已備有 6 個 `.wav` 音效檔（`sfx_click`、`sfx_correct`、`sfx_wrong_soft`、`sfx_boss_hit`、`sfx_stage_clear`、`sfx_nudge`），但前端 `web/js/` 完全未接上播放邏輯。
6. **獎勵取得管道單一**：[`world_registry/avatar_parts.json`](file:///home/oss-gp/happy-learning/world_registry/avatar_parts.json) 內 182 件裝備全部透過 `app/services/encounter_service.py:visible_avatar_parts()` 1:1 綁死在指定 `unlock_stage_id`，沒有每日回訪驚喜、累積星星里程碑，也沒有「溫柔複習弱項」的獎勵閉環。

---

## 2. 目標、非目標與反目標（Goals, Non-Goals & Anti-Goals）

### 目標（Goals）
- **G1 萌系繪本 Q 版紙娃娃重製**：將紙娃娃改造為圓潤繪本貼紙風（暖棕 `#5C4033` 描邊、軟萌小身體、奶油色肚皮、揮手小手、可愛小鞋、物種尾巴），加入待機微呼吸／搖擺與換裝彈跳／星光特效，並 100% 相容既有的 Option A1 羽化真人臉部融合（`cartoon` / `original` / `default_partner`）。
- **G2 擴充至 9 個可裝備槽位（10 個 SVG 圖層）**：新增 `scene_bg`（夢幻背景）、`hand_prop`（手持可愛小物）、`pet_companion`（隨行小動物夥伴），將全部 **7 隻許願小動物** 做成可收集的隨行夥伴 **以及** 對應的萌系動物連帽頭套（`headgear`）。
- **G3 182 件舊裝備全面萌化 ＋ 新增 ~36–40 件新可愛獎勵**：在 `tools/generate_placeholder_assets.py` 為每個圖層建立 8–10 種風格豐富的繪本 SVG 原型，重繪全部 182 件既有裝備（讓孩子已經解鎖的舊裝備也立刻變可愛、畫風一致），並新增約 36–40 件新獎勵（7 隻許願動物夥伴、7 頂動物連帽頭套、可愛手持小物、夢幻背景與特別徽章）。
- **G4 每日 3 任務 ＋ 不重複驚喜禮盒 ＋ 累積星星里程碑**：打造一個把「悄悄補弱項」包進「小動物需要幫忙」的溫柔每日任務板。完成 3 個任務就獲得 **不重複驚喜禮盒**，且累積星星自動解鎖特別獎勵（星星永不扣除）。
- **G5 裝備櫃分頁、剪影圖鑑、開箱儀式與音效**：升級 `gear_locker.js`，提供部位分頁、未解鎖柔和剪影與清楚的解鎖提示、無計時開箱儀式，並在 `media_controller.js` 正式接上 Web Audio SFX（含新增 2 個純 stdlib 合成可愛音效）。
- **G6（Milestone 2）3 組最愛穿搭 ＆ 我的秘密基地**：孩子可儲存 3 組「最愛穿搭」一鍵換裝，並把解鎖的隨行動物與小物擺進「我的秘密基地」合照場景（固定吸附槽位，並隨累積完成天數單調增加裝飾物）；全程守住既有的 60 秒 ADHD 裝備櫃上限。

### 非目標（Non-Goals）
- 不引入任何執行期雲端 API 或 AI 即時生圖（100% 本機離線）。
- 不做重複抽卡（gacha）、碎片垃圾或會扣款的代幣經濟。
- 不更動 `world_registry/characters.json` 的 7 位配音角色名單與 `mission_dispatch.json` 的 TTS 綁定。
- 不做自由物理拖拉畫布（避免小手誤觸與觸控挫折），秘密基地採 5 個固定吸附槽位。
- 不做跨帳號社群動態、貼文分享或雲端同步。

### 反目標（Anti-Goals — 即使技術上能跑也算失敗）
- **絕不**在孩子端加入兄弟姐妹排行、進度條對比或任何跨兒童比較。
- **絕不**懲罰沒玩的那一天（零斷簽歸零、零裝飾枯萎、零物品消失）。
- **絕不**對孩子顯示負面或臨床標籤（禁止出現「錯題」、「弱項」、「補救」、「表情分析」、「困惑」等字樣）。
- **絕不**繞過或放寬既有的 `GEAR_LOCKER` 每輪 1 次、60 秒防沉迷上限，也不侵蝕主動學習配額。
- **絕不**破壞既有 `profiles.unlocked_parts_json` / `equipped_parts_json` 的相容性，也不得讓 `tools/compile_bpmf_font.py` 的嚴格 IVS 驗證失敗。

---

## 3. 限制與不變條件（Constraints）

- **零外部相依＆零建置**：維持純原生 ES Modules（`web/js/`）、內嵌 SVG/CSS（`web/styles/`）與 Python stdlib 工具；未經核准不新增套件。
- **降低動態偏好**：所有待機呼吸、搖尾巴、彈跳、彩帶動畫必須遵守 `@media (prefers-reduced-motion: reduce)`。
- **資料庫相容與多孩童架構**：採用增量 SQLite WAL migration（`app/db/migrations/005_learning_cute_rewards.sql`），支援動態新增孩童（`V1.7.0`，絕不寫死 `twin_a` / `twin_b`）。
- **注音與 IVS 規範**：所有新增中文顯示字串（`avatar_parts.json` 的 `name_ivs`，以及每日任務標題、解鎖提示等 UI 文案）皆須集中存放於 `world_registry/` 的 JSON 檔案（例如新增 `world_registry/rewards_copy.json`），納入 `tools/compile_bpmf_font.py` 掃描範圍以確保 `BpmfGenSenRounded-Regular.ttf` 子集涵蓋所有新增漢字（如 `泡`、`仙`、`女`、`淇`、`驚`、`秘`、`密`、`寵`、`累` 等），同時支援 `body[data-zhuyin="off"]` 切換。`name_ivs` 必須是純漢字（不含英數、符號、注音符號）並通過嚴格 IVS 驗證。
- **權限防護（IDOR）**：所有裝備、領禮盒、最愛穿搭、秘密基地寫入端點，皆須嚴格驗證 `session.profile_id == target_profile_id`。
- **語音不中斷**：SFX 播放必須走獨立 Web Audio `GainNode`，**絕不可**中斷或停用 `MediaController._activeSource`（英文或 `cmn-TW` 語音提示）。
- **環境與資料隔離**：實作期間與單元測試絕不更動既有真實資料與本機秘密檔（`data/`、`world_registry/local/`、`content_packs/active_pack.json`）；發布新內容包時由家長手動執行 `tools.build_pack --version v2.0.0` 並驗證後切換。

---

## 4. 方案比較與選擇（Approaches）

| 方案 | 核心作法 | 優點 | 取捨／缺點 |
|---|---|---|---|
| **方案 A**：萌系繪本向量全面重製 ＋ 每日驚喜禮盒 | 圓潤 Q 版向量紙娃娃、182+ 件萌化重繪、3 新圖層、每日 3 任務悄悄補弱項拿禮盒、剪影圖鑑與音效 | SVG 縮放銳利、疊層精準對齊、全部 182+ 件畫風 100% 統一、易擴充、工期較短 | 線條偏日系貼紙簡潔萌，缺少水彩手繪筆觸層次 |
| **方案 B**：離線 AI 手繪水彩插畫套組 ＋ 每日驚喜禮盒 | 離線預產 30–40 件奶油水彩透明插畫，舊 182 件退居「經典裝備」分頁，搭配同樣獎勵閉環 | 第一眼視覺驚豔度最高，最像精品繪本遊戲 | 去背與帽鏡對齊成本高；新舊素材畫風落差大；日後加單件須重新出圖修邊 |
| **方案 C（已選定）**：方案 A ＋「秘密基地合照牆＆3 組最愛穿搭」 | 包含方案 A 全部內容，再加上 3 組最愛穿搭一鍵換裝與「我的秘密基地」合照場景（固定槽位＋隨完成天數增加裝飾） | 同時打中「紙娃娃好可愛」與「明天還想打開看基地多了誰」的長期回訪動力，且畫風完全一致 | 工期比方案 A 多一層基地與穿搭狀態，因此拆成 `V2.0.0` 與 `V2.1.0` 兩個里程碑交付 |

家長已明確選擇 **方案 C**。

---

## 5. 兩個里程碑交付規劃（Two-Milestone Plan）

- **Milestone 1（`V2.0.0` — 可愛紙娃娃與每日驚喜禮盒）**：
  - 10 圖層 Q 版萌系紙娃娃 SVG 骨架、待機微動、換裝彈跳與星光特效
  - 182 件既有裝備萌化重繪（每層 8–10 種原型）＋ ~38 件新可愛獎勵（7 隻許願動物夥伴、7 頂動物連帽頭套、手持小物、夢幻背景、特別徽章）
  - 裝備櫃部位分頁＋未解鎖柔和剪影圖鑑＋解鎖提示
  - Web Audio 獨立 SFX 通道接線（既有 6 檔 ＋ 新增 `sfx_equip_pop.wav`、`sfx_gift_open.wav`）＋ 家長端 `sfx_enabled` 開關
  - 每日 3 任務（含溫柔弱項選題瀑布流）＋ 不重複驚喜禮盒開箱儀式（含跨日未領持久化）＋ 累積星星里程碑
  - 家長主控台顯示當日 3 任務進度與 `reason_code` 說明（僅家長可見）
- **Milestone 2（`V2.1.0` — 最愛穿搭與我的秘密基地）**：
  - 3 組「最愛穿搭」一鍵儲存／套用
  - 「我的秘密基地」固定 5 槽位合照場景（作為 `GEAR_LOCKER` 內的第二分頁，共用 60 秒計時）
  - `STAGE_MAP` 上的唯讀「我的秘密基地」迷你預覽卡
  - 隨 `reward_days_completed` 單調增加的基地小裝飾（氣球、花圃、小旗子等，絕不倒退消失）
  - 本機合照卡預覽／下載（零聯網）

---

## 6. 詳細架構與介面契約（Detailed Architecture & Contracts）

### 6.1 紙娃娃 10 圖層 Z-order（`web/js/components/paper_doll_svg.js`）
由底至頂嚴格順序：
1. `scene_bg`（**新增**：圓角粉彩夢幻背景，襯於角色後方）
2. `vehicle_frame`（載具框）
3. `cape_back`（披風／小翅膀）
4. `uniform_body`（底層繪製軟萌 Q 版小身體、奶油色肚皮、揮手小手、圓圓小鞋與物種尾巴，再疊上已裝備的隊服 SVG）
5. `face_portrait`（維持既有 `default_partner` 與 Option A1 羽化融合／圓形相框，臉部中心維持 `(256, 226)`）
6. `eyewear`（護目鏡／可愛眼鏡）
7. `headgear`（頭盔帽／動物連帽頭套）
8. `chest_badge`（任務徽章／愛心胸針）
9. `hand_prop`（**新增**：固定對齊右手揮手位置的手持可愛小物，例如泡泡棒、星星仙女棒、竹子、冰淇淋）
10. `pet_companion`（**新增**：站在紙娃娃左下方／右下方前景的隨行小動物夥伴，帶輕微上下浮動動畫）

### 6.2 混合素材架構與 Stitch 視覺對齊
- **Stitch 參考畫面（Project `17203202320348185104`，Design System `assets/e45ed821a40b4034a7bedae906637df6`）**：
  - 可愛紙娃娃裝備櫃與收藏圖鑑（Gear Locker V2）：Screen ID `0d1196900fc047938ef640794e5f07b8`
  - 關卡地圖與今日驚喜禮盒（Stage Map + Daily 3 Missions + Gift Box）：Screen ID `d1a860bddc0a493db5b3c5b3febae1a7`
  - 我的秘密基地合照牆（My Secret Base Photo Scene）：Screen ID `1a63823c02af44edb67b09f16543c223`
- **混合素材策略（Hybrid Asset Architecture）**：
  - **高質感手繪繪本插畫 WebP-in-SVG**：用於 `red_panda` 與 7 隻許願動物 `pet_companion` 隨行夥伴（去背乾淨、與既有角色插畫統一採溫暖深棕／深炭圓潤描邊 `#4A3528` 與柔和粉彩暈染）；個人化角色肖像覆蓋檔一律存放於 gitignore 的 `world_registry/local/assets/characters/`。
  - **統一風格繪本向量 SVG 原型**：用於 182+ 件穿戴式裝備圖層（`headgear`、`eyewear`、`uniform_body`、`cape_back`、`vehicle_frame`、`hand_prop`、`scene_bg`、`chest_badge`），採暖棕色 `#4A3528` / `#5C4033` 描邊與粉彩漸層，確保在 `512×512` 畫布上像素級精準對齊、縮放銳利。

### 6.3 World Registry 與 Schema 擴充
- **`app/schemas.py`**：
  - `LayerName` Literal 新增 `"scene_bg"`、`"hand_prop"`、`"pet_companion"`（共 9 個可裝備槽位）。
  - `AvatarPartSpec` 擴充（保留向下相容預設值）：
    - `unlock_stage_id: str | None = None`
    - `unlock_source: Literal["stage", "daily_gift", "star_milestone"] = "stage"`
    - `star_cost: int | None = None`（累積星星門檻，**永不扣除**）
    - `rarity: Literal["common", "cute", "special"] = "common"`
- **`app/services/encounter_service.py` 與 `app/routes/sessions.py`**：
  - 更新 `visible_avatar_parts(content_loader)`：`unlock_source in {"daily_gift", "star_milestone"}` 的裝備**永遠可見**（不受目前啟用的內容包章節數限制）；`unlock_source == "stage"` 維持檢查 `unlock_stage_id in valid_stage_ids`。
  - `app/routes/sessions.py` 回傳的 `world_manifest.avatar_parts` 須先經 `visible_avatar_parts()` 過濾，避免未上架的裝備提前洩露於前端圖鑑。
  - 既有 182 件未標註 `unlock_source` 的裝備自動視為 `"stage"`，完全相容舊檔。
  - 在關卡過關交易內同步呼叫 `reward_service`：更新 `daily_missions` 進度、計算累積星星並自動解鎖符合門檻的 `star_milestone` 裝備，將新獲得項目併入回傳欄位。
- **`tools/expand_and_validate.py` 與 `tools/compile_bpmf_font.py`**：
  - 更新 `validate_world_asset_references()` 支援 `unlock_source` 欄位（`stage` 時須驗證 `unlock_stage_id`；`star_milestone` 時須驗證 `star_cost >= 1`；`daily_gift` 時 `unlock_stage_id` 可為 `None`），並驗證每件裝備的 `asset_path` SVG 檔案存在於磁碟。
  - 新增 `world_registry/rewards_copy.json`（集中存放任務標題、任務說明、解鎖提示等純漢字＋IVS 文案），並在 `tools/compile_bpmf_font.py` 納入掃描，確保重建字型子集時不漏字。
- **新可愛獎勵項目配置（約 38 件，精確數量於實作時微調）**：
  - `pet_companion`（7 隻許願小動物夥伴 ＋ 額外 2 隻獎勵小夥伴，主要放入 `daily_gift` 與 `star_milestone`）
  - `headgear`（7 頂對應許願動物的萌系連帽頭套）
  - `hand_prop`（約 10–12 件可愛手持小物）
  - `scene_bg`（約 8–10 張夢幻粉彩背景，含竹林、雪地、極光、樹屋野餐、彩虹雲端等）
  - `chest_badge` / `cape_back`（少量星星里程碑特別款）
- **測試同步備註**：既有 `tests/e2e/test_m1_gameplay_playwright.py` 內對紙娃娃 7 圖層的斷言須同步更新為 10 圖層。

### 6.4 資料庫遷移（`app/db/migrations/005_learning_cute_rewards.sql`）
純新增表結構，不動既有欄位：

```sql
CREATE TABLE daily_missions (
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    local_date TEXT NOT NULL,
    missions_json TEXT NOT NULL,
    completed_count INTEGER NOT NULL DEFAULT 0,
    gift_earned INTEGER NOT NULL DEFAULT 0,
    gift_claimed_at INTEGER NULL,
    gift_part_id TEXT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY(profile_id, local_date)
);

CREATE TABLE profile_reward_meta (
    profile_id TEXT PRIMARY KEY REFERENCES profiles(profile_id),
    reward_days_completed INTEGER NOT NULL DEFAULT 0,
    last_reward_date TEXT NULL,
    unclaimed_gift_dates_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE profile_outfits (
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    slot_index INTEGER NOT NULL CHECK(slot_index BETWEEN 1 AND 3),
    label TEXT NOT NULL,
    partner_id TEXT NOT NULL,
    equipped_parts_json TEXT NOT NULL DEFAULT '{}',
    updated_at INTEGER NOT NULL,
    PRIMARY KEY(profile_id, slot_index)
);

CREATE TABLE profile_secret_base (
    profile_id TEXT PRIMARY KEY REFERENCES profiles(profile_id),
    scene_bg_part_id TEXT NULL,
    placed_items_json TEXT NOT NULL DEFAULT '[]',
    updated_at INTEGER NOT NULL
);
```

- `unclaimed_gift_dates_json` 用於保存已達成但尚未打開的禮盒日期：若孩子在 `grace` 結束後直接進入 `LOCKED` 休息，隔天登入依然可以打開那份禮盒，**保證零獎勵遺失**。
- `reward_days_completed` 只會單調遞增（同一 `local_date` 最多加 1 次），永不因沒登入而歸零。

### 6.5 每日 3 任務決定性產生與溫柔弱項瀑布流（`app/services/reward_service.py`）
每天每個孩子（`profile_id`, `local_date`，沿用 `quota_service` 本地時區）只會延遲產生一次，內容完全決定性：

1. **任務 1（`explore_new`）**：今天通關任意 1 關（目標 = 1）。
2. **任務 2（`animal_helper_review`）**：系統悄悄選 1 個目標關卡，優先順序如下：
   1. 近 14 天內在 `telemetry_events` 有 `expression_reaction` 為 `PUZZLED` 或 `DISCOURAGED`（DB 實存大寫常數）次數 `> 0` 的關卡（平手時依較低 `independent_rate` → 較舊 `updated_at` 排序）。
   2. 否則選已通關或進行中且 `independent_rate < 0.75` 或 `stars <= 1` 的關卡。
   3. 否則選已通關且 `updated_at` 超過 5 天的關卡（間隔複習）。
   4. 否則選與孩子最近一關不同學習軌道（`english_quest` / `chinese_quest` / `logic_challenge` / `core`）的可用關卡（全新帳號則選第一個可用關卡）。
   - **孩子端文案**：溫暖的小動物求助口吻（例如「小動物需要你幫忙再巡邏一次！」），**絕不提及答錯、困惑或弱項**。
   - **家長端 metadata**：在 `missions_json` 內記錄 `reason_code`（`expression_puzzled` | `low_mastery` | `spaced_review` | `track_variety`），僅於 `/api/v1/parent/overview` 顯示給家長看。
3. **任務 3（`earn_stars`）**：今天通關獲得累積 3 顆星星（或今天通關 2 關，先達成者即算完成，對小二孩子友善不挫敗）。
   - **計算口徑（獨立於歷史最佳星數）**：在 `daily_missions.missions_json` 內維護 `stars_earned_today`，每次過關直接累加「**本次通關獲得的星星數**」（而非 `best_stars - prev_stars` 差額），確保孩子重玩任務 2 指定的已滿星關卡時，依然能順利推動任務 3 進度。

> 若某一關同時滿足多個任務（例如孩子過了任務 2 指定關卡並拿到 3 顆星），允許同步計入進度，避免無意義的重複刷關。

達成 3/3 任務時，於同一 DB 交易內設定 `gift_earned = 1`、將 `local_date` 加入 `unclaimed_gift_dates_json`（去重），若 `last_reward_date != local_date` 則 `reward_days_completed += 1` 並更新 `last_reward_date`。

### 6.6 公平不重複驚喜禮盒池
- 從所有尚未解鎖且 `unlock_source == "daily_gift"` 的裝備中，以 `(profile_id, local_date)` 決定性選出 1 件。
- **早期驚喜保證**：在第 1、3、5、… 次領取禮盒時（直到集齊全部 7 隻許願小動物 `pet_companion` 為止），優先從未擁有的 7 隻許願小動物夥伴中抽出，讓孩子一開始就能快速遇見許願動物。
- **全收集退場**：若所有 `daily_gift` 皆已擁有，依序退回抽尚未擁有的 `star_milestone` 裝備；若連那也全收集完了，回傳慶祝貼紙加成（`already_collected_all: true`，絕不報錯）。

### 6.7 累積星星里程碑（含登入溯及解鎖）
- 星星總數計算口徑：`SELECT COALESCE(SUM(stars), 0) FROM stage_progress WHERE profile_id = ?;`（獨立於每日任務 3 的 `stars_earned_today`）。
- 抽出冪等函式 `sync_star_milestones(conn, profile_id)`，於兩個時機呼叫：
  1. **每次關卡結算寫入 `stage_progress` 後**（同一 DB 交易內），回傳於 `EncounterAttemptResponse.newly_unlocked_star_parts`（並併入 `newly_unlocked_parts`）。
  2. **`POST /api/v1/sessions/start` 登入時**，回傳於 `SessionStartResponse.retroactive_star_unlocks`，確保原本已累積高星數的老帳號一升級就能立即解鎖應得獎勵，不會出現「已有 60 星但 15 星裝備仍顯示上鎖」的矛盾畫面。

### 6.8 REST API 變更契約
- **`SessionStartResponse`（`app/routes/sessions.py`）擴充**：
  - `daily_missions`（當日 3 任務快照，不含給孩子看的 `reason_code`）
  - `unclaimed_gift_count: int`
  - `total_stars: int`
  - `retroactive_star_unlocks: list[str]`
  - `reward_days_completed: int`
  - `sfx_enabled: bool`
  - `outfits: list[OutfitSlot]`（Milestone 2）
  - `secret_base: SecretBaseState | None`（Milestone 2）
- **`EncounterAttemptResponse`（`app/services/encounter_service.py`）擴充**：
  - `daily_missions`（結算後最新進度）
  - `newly_unlocked_star_parts: list[str]`
  - `daily_gift_ready: bool`
- **`PUT /api/v1/profiles/{profile_id}/equipment`（`EquipmentUpdateRequest.source`）**：
  - 新增允許值 `"daily_gift"`（開箱後立即一鍵試穿，不計入裝備櫃次數、不受 60 秒計時限制），與既有的 `"reward_equip"`、`"gear_locker"` 並列。
- **新增 `POST /api/v1/sessions/{session_id}/daily-gift/claim`**：
  - 依 `session.profile_id` 冪等領取最舊一個待領禮盒日期（`unclaimed_gift_dates_json[0]`）。
  - 解鎖 1 件不重複裝備並回傳 `{claimed_part_id, claimed_date, already_claimed, already_collected_all, remaining_unclaimed_gifts, unlocked_parts, reward_days_completed}`。
- **Milestone 2 新增端點**：
  - `PUT /api/v1/profiles/{profile_id}/outfits/{slot_index}`（`slot_index` 1–3）：驗證 IDOR、`gear_locker` 有效視窗或 `reward_equip`、裝備已解鎖、圖層相符。
  - `PUT /api/v1/profiles/{profile_id}/secret-base`：驗證 IDOR、`gear_locker` 有效視窗、`scene_bg_part_id` 已解鎖且圖層為 `scene_bg`、`placed_items` 最多 5 個不重複已解鎖項目、槽位編號為 `0..4`，且圖層**嚴格限制於 `{"pet_companion", "hand_prop", "chest_badge"}`**（確保 5 個圓形吸附槽位比例一致不穿模）。
- **家長設定與報表（`parent_settings` / `app/routes/parent.py`）**：
  - 新增 `sfx_enabled`（布林，預設 `true`），透過既有 `/api/v1/parent/settings` 讀寫並呈現於 `/parent/status` 前端頁面。
  - `/api/v1/parent/overview` 內每位孩童的診斷物件附上今日 3 任務狀態與 `reason_code`。

### 6.9 UX、合照卡與防沉迷護欄整合
- **`STAGE_MAP`**：上方或側邊加入精簡可愛的「今日 3 任務」進度條；當 `unclaimed_gift_count > 0` 時出現輕微彈跳的「打開可愛禮盒！」按鈕。（Milestone 2 加上「我的秘密基地」唯讀迷你預覽卡。）
- **`GEAR_LOCKER`**：保留每輪 1 次、60 秒倒數限制。內部新增部位分頁（全部／夥伴／背景／頭飾／護目鏡／隊服／披風／載具／小物／徽章），未解鎖裝備顯示粉彩柔和剪影與簡短解鎖提示（如「累積 15 顆星」或「完成今日驚喜禮盒」）。（Milestone 2 改為「換裝穿搭（含 3 組最愛）」與「我的秘密基地」兩個分頁，共用同一個 60 秒計時器。）
- **秘密基地合照卡（Milestone 2）**：基地場景中央繪製孩子**目前即時穿搭的完整紙娃娃本人**（周圍環繞 5 個吸附槽位的已解鎖動物夥伴與小物），本機下載 PNG 合照卡時由前端 `<canvas>` 合成同源 `/api/v1/profiles/{pid}/avatar` WebP 與各圖層素材，零雲端上傳。
- **`REWARD_EQUIP` 與 `DAILY_GIFT_UNBOX`**：皆為無計時、1 下立刻試穿的慶祝儀式，播放彩帶動畫與 SFX，點完成即可回到 `STAGE_MAP`。

### 6.10 音效架構（`web/js/media_controller.js` ＋ `world_registry/sfx.json`）
- 預載 `worldManifest.sfx` 內全部 `.wav` 至獨立的 `_sfxBuffers` `Map`。
- 新增 `playSfx(sfxId, { enabled = true })`：每次建立獨立的 `AudioBufferSourceNode -> GainNode -> audioCtx.destination`，並套用 `sfx.json` 的 `volume`，**絕不觸碰 `_activeSource`**，確保換裝音效或按鈕聲不會截斷英文／中文語音。
- 在 `tools/generate_placeholder_assets.py` 與 `world_registry/sfx.json` 新增 2 個純 stdlib 合成可愛音效：
  - `sfx_equip_pop.wav`：輕快上揚泡泡聲（換裝／點擊裝備）
  - `sfx_gift_open.wav`：閃亮上升琶音鈴聲（開啟驚喜禮盒／星星里程碑解鎖）

---

## 7. 我們的設計決定（Calls We Made — 供家長確認）

1. **7 隻許願動物的呈現方式**：保留 `characters.json` 原本的 7 位有聲救援隊長不動，將 7 隻許願動物全部做成可收集的 **`pet_companion` 隨行小夥伴 ＋ 對應的動物連帽頭套**。這樣既不破壞既有 TTS 語音表，孩子又能同時「帶在身邊」跟「戴在頭上」。
2. **星星為「累積里程碑」制**：星星永不花掉或扣除，避免孩子產生「買錯後悔」或數字變少的失落感。
3. **跨日禮盒持久化**：若今天拿到禮盒卻剛好進入休息鎖定，禮盒會安穩留在 `unclaimed_gift_dates_json`，下次登入照樣能開，不會消失。
4. **秘密基地共用 60 秒裝備櫃上限**：Milestone 2 的秘密基地作為 `GEAR_LOCKER` 內的第二分頁共用計時，`STAGE_MAP` 只放唯讀迷你預覽，避免出現另一個沒有防沉迷護欄的無限停留畫面。
5. **分兩階段上線**：先以 `V2.0.0` 上線最直接有感的可愛紙娃娃＋新獎勵＋每日禮盒＋音效，再以 `V2.1.0` 補上 3 組最愛穿搭與秘密基地合照牆。
6. **注音字型子集與 `v2.0.0` 內容包（審查決議 #1）**：所有新增 UI／任務／解鎖提示中文文案集中放入 `world_registry/rewards_copy.json` 並納入 `tools/compile_bpmf_font.py` 掃描；實作測試絕不改動既有 `content_packs/active_pack.json`，待交付時提供完整 `tools.build_pack --version v2.0.0` 指令由家長切換啟用。
7. **任務 3 每日星星計算口徑（審查決議 #2）**：採「**本次通關獲得的星星數**」獨立累加於 `daily_missions.missions_json`（`stars_earned_today`），讓孩子重玩任務 2 的已滿星關卡一樣能順利完成任務 3；里程碑總星數則獨立加總 `stage_progress.stars`。
8. **既有高星帳號登入溯及解鎖（審查決議 #3）**：於 `POST /api/v1/sessions/start` 執行冪等的 `sync_star_milestones()`，回傳 `retroactive_star_unlocks`，避免老帳號出現「星星夠卻還鎖著」的落差。
9. **秘密基地槽位圖層與合照卡（審查決議 #4）**：5 個吸附槽位嚴格限定 `pet_companion`、`hand_prop`、`chest_badge`；基地場景與本機可下載 PNG 合照卡皆將孩子即時穿搭的紙娃娃本人繪於中央（同源前端 Canvas 合成，零聯網）。
10. **混合繪本素材架構**：7 隻許願動物夥伴與 `red_panda` 採柔和繪本插畫 WebP-in-SVG（與既有 Stitch 角色畫風一致），182+ 件穿戴裝備維持銳利精準對齊的升級版暖棕繪本 SVG 原型。

---

## 8. 交由實作決定（Left to the Builder）

- 繪本 Q 版角色身體與各圖層 SVG 原型的具體貝茲曲線路徑、暖棕色 `#5C4033` 階層與粉彩配色表。
- CSS 關鍵影格的精確秒數、緩動曲線與平板／手機響應式斷點細節。
- 每日 3 任務與剪影解鎖提示的具體正向繁中文案（須符合 IVS 純漢字規範與零負面用詞原則）。
- 單元測試與 Playwright E2E 測試檔案的拆分組織方式。
