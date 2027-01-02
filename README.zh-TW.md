# Meow Quest：貓貓救援大冒險（Happy Learning）

**語言：** [English](README.md) | 繁體中文

> **專案狀態：** **V0.23.0 已實作完成（獨立雙軸 i18n：`language` 顯示語言 × `voice` 語音語言、繁中純中文畫面與 5 層擴充架構 ＋ V0.22.0 零伺服器離線 Standalone PWA ＋ V0.21.0 Q 版 10 層紙娃娃、每日任務與秘密基地）** —— 新增彼此獨立的 `ui_language`（`zh-TW-bpmf` 繁中含注音／`zh-TW` 繁中無注音／`en-US` English；繁中模式預設 `show_en_subtitle: false` 純中文畫面）與 `voice_locale`（`en-US`／`cmn-TW`／`en-US+cmn-TW-tap`／`en-US+cmn-TW-auto`／`off`）設定，同步支援區網 FastAPI Server 與 `v0.22.0` 離線單機版。透過能力宣告式 `web/locales/index.json`、可選 `content_overlay_file`／行內 `i18n`、瀏覽器原生 `Intl` API、屬性驅動 CSS（`data-writing-mode`／`dir`）與多語音桶路由 `resolveAudioFile()` 預留零重工新增第三語系之擴充介面；直接重用既有 2,603 個 `en-US` ＋ 3,087 個 `cmn-TW` `.m4a` 音檔、**零新增 TTS 費用**（重建內容包時務必保留 `--with-zh-audio`）。先前 V0.22.0 提供純靜態離線 PWA 建置（`--mode demo`／`--mode full`）與強制隱私稽核閘門；先前 V0.21.0 提供 10 層 Q 版紙娃娃、每日 3 任務、驚喜禮盒、3 組最愛穿搭與「我的秘密基地」。建置伺服器內容包請執行 `.venv/bin/python -m tools.build_pack --version v0.23.0 --strict --with-zh-audio ...`，匯出純靜態離線版請執行 `.venv/bin/python -m tools.build_offline ...`（詳見下方說明）。完整設計規格請見 [docs/designs/meow_quest_v1_design.md](docs/designs/meow_quest_v1_design.md) 與 [docs/designs/rule_based_reasoning_puzzles.md](docs/designs/rule_based_reasoning_puzzles.md)，版本異動紀錄請見 [CHANGELOG.md](CHANGELOG.md)。

這是一套由家長自建、運行於家庭區域網路的互動學習 RPG 軟體，專為台灣國小二年級、發展遲緩且專注力不足（ADHD）的異卵雙胞胎兄弟設計，並將設計與原始碼公開，希望能幫助其他面臨相似學習與教養情境的家長。

---

## 第一部分：背景與起心動念

*（作者註：本節先列出目前的核心背景與痛點脈絡；後續會再補充更多家庭故事與設計初衷細節，讓同樣境遇的家長更清楚每項取捨背後的考量。）*

### 為什麼要做這個專案

市面上的紙本評量與兒童學習 App，往往難以同時照顧到「發展遲緩」與「專注力不足（ADHD）」的學童。以我們家小二的雙胞胎兄弟為例，日常練習遇到四個交織的真實問題：

1. **應用題看不懂題意，直接亂猜答案**：兄弟倆其實已經會基本加減法，也能自行讀懂 6–10 字附直式注音的短句；但台灣小二數學應用題動輒 25–40 字，他們難以把長文字轉譯成加減或比較關係，最後就隨便抓兩個數字亂回答。
2. **計算常出錯且速度慢，但不能用計時器硬逼**：目前仍習慣逐一數手指，缺少「湊十／拆十」的視覺數感組塊；若為了提速加上倒數計時，反而會引發 ADHD 焦慮與更嚴重的衝動亂點。
3. **每日 30 分鐘需要無人介入也能穩定練習**：家長無法每天全程坐在兩台平板旁讀題與安撫情緒。太單調的練習幾分鐘就會分心；而傳統 RPG 大量文字對話、走迷宮或「Game Over 重打」機制，在沒有大人陪伴時極易引發挫敗拒玩。
4. **動機、語言沉浸與品德習慣**：改採原創貓貓救援隊題材（喵喵樹屋基地：米樂隊長＋5 隻色系職能救援貓「波波／赤丸／橘寶／桃桃／芽芽」）與勇者鬥惡龍式的冒險闖關，降低既有商業卡通商標與視覺混淆風險；除了數學，也希望順便建立日常英文聽力輸入，並把環保、公共場合輕聲細語、自我保護與排隊過馬路等品德觀念自然放進故事裡。

### 給其他家長的核心設計原則

- **訓練推算分析，不獎勵亂猜**：每道數學應用題、時鐘題與分數題都採「強制兩鎖作答」——先選出故事對應的算式關係卡（`+` / `-` / `×` / `÷` / `m→cm` / `?×` / `×,+` / `×,−` / `÷…`）、付錢或找零意圖、短針「幾點」或「平分成幾等份」，過關後才顯示第二鎖數字／分鐘／分數選項，並在十格框、對齊條狀圖、位值積木、錢幣包、直尺、分組點陣／餘數分籃、互動類比時鐘或分數圓餅／長條圖上視覺化推算。V1.3 新增的平行邏輯挑戰關卡（`tower_hanoi_v1`、`rule_grid_v1`）進一步透過純點擊（`Tap-Source → Tap-Target`）、三段式原地因果動畫撤回、連錯 2 次 2 選 1 視覺規則確認卡與 BFS／無猜排除救援羅盤，訓練多步驟規則抑制與推導。
- **無 Game Over、無倒數計時、無兄弟排名**：主線關卡答錯時先用 2.0 秒溫和動畫示範正確推算，接著換出一道「同概念方向、不同數值」的新同構題重試（防背答案）；多步驟邏輯挑戰關違規時保留原盤面不換題，就地以 `0.8–1.2s` 標示衝突目標與規則徽章並顯示 7 字直式注音短句，且常駐退一步／重排本盤／提示按鈕。Boss 戰保留殘血與破甲進度，永不清空整關重打。
- **ADHD 低干擾章節分頁與非阻斷平行分支**：關卡地圖改依 `chapters[]` 單一事實來源動態收納章節分頁（桌機採 5×2 整齊格線排列），每頁嚴格只呈現當章的 5 張主線卡片（桌機單列 5 欄對齊），並將各章 1 關非阻斷「邏輯挑戰帶（`.mq-logic-stage-band`）」配置於主線下方。
- **純家庭區網、零雲端費用、重視兒童隱私**：伺服器跑在家長筆電上且不對外網開放，零外部訂閱費。課中 0.5 FPS 專注影格與登入掃描快照僅在記憶體即時推論後丟棄（0 原始影格落盤）；唯一選配落地影像為家長主動確認之每童至多 1 張靜態紙娃娃頭像，僅存於 `.gitignore` 排除之 `data/avatars/`（`chmod 600`）並支援一鍵同步刪除。

### 學習藍圖（V1.5.0：第 1–100 關 20 章主線 ＋ 20 關邏輯挑戰 ＋ 20 關英文冒險）

- **第 1 章（S1–S5）—— 20 以內加減比較暖身 ＋ 環保行動**：
  - 10–20 以內加減與十格框（`ten_frame_svg.js`）、誰比誰多／少條狀圖（`bar_compare_svg.js`）、「芽芽」資源回收微漫畫（`ethics_eco_01`，S4），以及第 1 章 4 面護甲魔王戰（`boss_litter_mech`，S5）。
- **第 2 章（S6–S10）—— 100 以內二位數加減 ＋ 公共場合輕聲細語**：
  - 位值積木視覺推算（`place_value_blocks_svg.js`：十條＋個塊），涵蓋整十與不進位加法、進位合成（10 個方塊合成 1 條十條）、不退位與退位拆十減法（拆 1 條十條變成 10 個方塊）、生活加減應用與「橘寶」圖書館／餐廳輕聲細語微漫畫（`ethics_quiet_01`，S9），以及第 2 章 4 面護甲魔王戰（`boss_noise_bot`，S10）。
- **第 3 章（S11–S15）—— 九九乘法（5 組拆解） ＋ 自我保護**：
  - 分組點陣視覺推算（`group_array_svg.js`），第一鎖辨別「每組一樣多（乘法 ×）」與「合起來（加法 ＋）」，循序涵蓋 ×2、×5（S11）、×3、×4（S12）與 ×6–×9（S13 內建「拆成 5 組＋剩餘組」虛線輔助提示），搭配「桃桃」不跟陌生人走／迷路找制服大人自我保護微漫畫（`ethics_safety_01`，S14），以及第 3 章 4 面護甲魔王戰（`boss_maze_drone`，S15）。
- **第 4 章（S16–S20）—— 類比時鐘、平分除法 ＋ 第 4 章總決戰**：
  - 互動類比時鐘（`clock_svg.js`）兩鎖判讀整點／半點、5 分鐘跳格與經過時間（S16–S17）；`group_array_svg.js` 擴充分籃平分除法（`group_basket_div_v1`），第一鎖辨別「平分給大家（除法 ÷）」與「每組一樣多（乘法 ×）」（S18）；日常作息＋平分＋「波波」輪流排隊與過馬路停看聽微漫畫（`ethics_traffic_01`，S19）；以及第 20 關 4 面護甲魔王戰（`boss_time_dragon_mech`），通關解鎖終極貓貓救援隊裝備（`hat_ultimate_hero`、`frame_ultimate_skyship`）。
- **第 5 章（S21–S25）—— 千以內三位數加減 ＋ 節約用水與省電**：
  - 擴充 `place_value_blocks_svg.js` 加入 `10×10` 百格板（百格板＋十條＋個塊），循序練習整百加減、三位數不進位／進位加法（10 條十條進位成 1 片百格板）、不退位／退位減法（拆 1 片百格板為 10 條十條）與生活應用題，搭配節約用水／隨手關燈省電微漫畫（`ethics_water_01`，S24）及第 5 章 4 面護甲魔王戰（`boss_leak_bot`，S25）。
- **第 6 章（S26–S30）—— 台灣錢幣（1/5/10/50/100 元）與找零 ＋ 誠實拾金不昧**：
  - 新增互動錢幣包（`coin_purse_svg.js`），支援 `1/5/10/50/100` 元硬幣／紙鈔，第一鎖區分「合計要付多少元（＋）」與「付錢要找回多少元（−）」，第二鎖提供錢幣湊十與付款減價找零視覺輔助（涵蓋幣值換算、購物總價、付款找零與雜貨店應用題），搭配拾金不昧／誠實歸還遺失物微漫畫（`ethics_honesty_01`，S29）及第 6 章 4 面護甲魔王戰（`boss_coin_greed_mech`，S30）。
- **第 7 章（S31–S35）—— 長度（公分／公尺）與直尺測量 ＋ 助人與團隊合作**：
  - 新增互動直尺測量元件（`ruler_measure_svg.js`），涵蓋對齊 0 刻度拼接（`add`）、非 0 起點減法測量（`sub`）、兩條色帶長短比較求差（`cmp_diff`）與公尺換公分（`m_to_cm`，`1 公尺＝100 公分`），搭配幫助同學／團隊合作微漫畫（`ethics_teamwork_01`，S34）及第 7 章 4 面護甲魔王戰（`boss_stretch_mech`，S35）。
- **第 8 章（S36–S40）—— 進階乘法與兩步驟生活應用題 ＋ 情緒調節／深呼吸**：
  - 擴充 `group_array_svg.js` 支援乘法交換律、已知總數找幾組的缺因數題（`missing_mul`：`? × b = c`、`group_array_missing_v1`），以及精簡不超載的「先乘再加／先乘再減」兩步驟題（`mul_add`、`mul_sub`、`group_array_2step_v1`，維持兩鎖作答無多餘干擾），搭配生氣或緊張時深呼吸冷靜的情緒調節微漫畫（`ethics_emotion_01`，S39）及第 8 章 4 面護甲魔王戰（`boss_spiral_storm_mech`，S40）。
- **第 9 章（S41–S45）—— 刻鐘／跨整點時鐘、餘數概念 ＋ 螢幕時間與網路安全**：
  - 擴充 `clock_svg.js` 支援 `15/30/45` 分鐘刻鐘與跨整點經過時間（顯示目標整點虛線短針提示），並擴充 `group_array_svg.js` 呈現平分後仍有剩餘的餘數分籃與餘數托盤（`div_rem`、`group_basket_rem_v1`），搭配螢幕時間管理／網路安全自我保護微漫畫（`ethics_cybersafety_01`，S44）及第 9 章 4 面護甲魔王戰（`boss_screen_static_mech`，S45）。
- **第 10 章（S46–S50）—— 等分與基礎分數（1/2、1/3、1/4）、尊重包容 ＋ 半程綜合總決戰**：
  - 新增互動分數圖卡（`fraction_pie_svg.js`：圓形披薩／蛋糕 `fraction_pie_v1` 與長條圖 `fraction_bar_v1`），第一鎖辨識等分與分母（「平分成 2/3/4 等份」或「沒有平分」），第二鎖數出塗色份數或進行同分母比大小與平分應用題，搭配尊重差異與包容微漫畫（`ethics_respect_01`，S49），以及涵蓋三位數加減／錢幣、直尺／兩步驟／餘數、跨整點時鐘與分數的第 50 關 4 面護甲半程綜合魔王戰（`boss_prism_guardian_mech`），通關解鎖 **S50 傳奇 6 件套紙娃娃裝備**（`hat_legend_prism`、`goggles_legend_prism`、`vest_legend_prism`、`cape_legend_prism`、`badge_legend_prism`、`frame_legend_prism`）。
- **平行邏輯挑戰帶（V1.3.0 —— 第 1–10 章 Model B-Branch 非阻斷分支）**：
  - 第 1–10 章各於主線 5 欄卡片下方配置 1 關全寬 `logic_challenge` 挑戰關（`order: 101..110`、`stg_logic_hanoi2_01`–`stg_logic_master_10`），以各章第 2 關為前置條件（`unlock_after_stage_id`），呈現於 `.mq-logic-stage-band`，即使挑戰關暫未通過也絕不阻斷 `S1–S50` 主線推進。
  - **河內塔（`tower_hanoi_v1`，純點擊柱塔）**：Ch1 2 盤 3 步入門搭配「Show-One, Try-One」微教學（`stg_logic_hanoi2_01`、`demo_hanoi_v1`）→ Ch3 3 盤 7 步（`stg_logic_hanoi3_03`）→ Ch6 4 盤中局過渡（`stg_logic_hanoi4_mid_06`）→ Ch8 完整 4 盤 15 步含 3 個 `goal_prefix` 盤面里程碑（`stg_logic_hanoi4_full_08`）→ Ch10 總試煉第 2 槽（`stg_logic_master_10`），整柱觸控熱區 `≥180×240px`，並涵蓋全部 6 組 `(start_peg, goal_peg)` 排列。
  - **規則圖示網格（`rule_grid_v1`，純點擊方陣）**：Ch2 `3×3` 入門搭配微教學（`stg_logic_grid3_easy_02`、`demo_grid_v1`）→ Ch4 `3×3` 含石頭禁放格（`stg_logic_grid3_block_04`）→ Ch5 `4×4` 含 `2×2` 小宮格（`stg_logic_grid4_easy_05`）→ Ch7 `4×4` 含禁放格（`stg_logic_grid4_block_07`）→ Ch9 `4×4` 進階無猜排除（`stg_logic_grid4_hard_09`）→ Ch10 雙槽總試煉第 1 槽（`stg_logic_master_10`：`4×4` 規則網格 ＋ 完整 4 盤河內塔）。
  - **11 件挑戰關限定紙娃娃裝備**：`badge_logic_bronze`、`goggles_logic_lens`、`hat_logic_beret`、`cape_logic_compass`、`vest_logic_grid`、`frame_logic_rover`、`badge_logic_silver`、`hat_logic_crown`、`cape_logic_aurora`、`badge_logic_grandmaster`、`frame_logic_airship`。
- **第 11–20 章（`S51–S100`，V1.4.0 三年級銜接課程）**：保留凍結 `S1–S50` 並擴充 50 關主線（三位數連續進位加、連續退位減與比較、高階 `6–9` 乘法與未知數、兩步驟 `mul_add`/`mul_sub`、整除與餘數除法、百元錢幣與找零、公尺公分換算與長尺加減、`45–120` 分鐘跨整點時鐘、分數辨識與比較綜合、10 篇品德微漫畫，以及 `S100` 極光總決戰魔王解鎖極光傳奇 6 件套）。關卡地圖透過冊數分頁器（`.mq-chapter-pager`：`第 1–10 章`／`第 11–20 章`）維持 `1280×800` 與 `1024×768` 零垂直捲動。
- **Phase 2 平行邏輯挑戰帶（`order: 111..120`，V1.4.0）**：於第 11–20 章各新增 1 關非阻斷挑戰關，交替 **`math_path_v1`**（2–3 層加減乘平分算式路線對決魔王目標，零 Game Over 可 Undo/Reset 重試）與 **`rule_grid_v1` `5×5`/`6×6` `focus_mode: "zone_zoom"`**（桌機雙欄＋平板兩段式分區放大與縮略定位格），並於第 20 章以雙槽 `stg_logic_master_20` 收尾。
- **英文科平行冒險（`order: 201..220`，V1.5.0 — `english_quest_v1`）**：於第 1–20 章各新增 1 關非阻斷英文關卡（`stg_eng_01` 第 1 天即解鎖，桌機版於 `.mq-logic-stage-band.has-dual-tracks` 與邏輯挑戰雙欄並列，維持 `1280×800` 與 `1024×768` 零垂直捲動）。支援 3 種純點擊模式（`listen_picture` 聽音辨圖、`phonics_letter` 首字母遮罩自然發音防劇透、`sentence_scene` 生活短句），共 40 題庫 / 244 變體；於 `stg_eng_01` 與 `stg_eng_07` 特別收錄孩子許願的 **7 種小動物**（老鷹、熊貓、笑笑羊、北極熊、企鵝、台灣黑熊、馴鹿），並新增 51 個生活單字 SVG 圖示、21 件英文探險紙娃娃裝備（`badge_eng_01`–`frame_eng_master_20`）以及 `/parent/status` 青綠色 `英文冒險` 標籤。

---

## 第二部分：技術細節與架構設計

### 系統整體架構

- **單機區域網部署**：家長 Linux 筆電執行單一 Python **FastAPI** 程序＋**SQLite（WAL 模式）**，啟動腳本內建 `systemd-inhibit` 防休眠與每日 `learning.db` SQLite Online Backup 自動熱備份（保留 14 份快照）。
- **跨平台零編譯網頁前端（V1 筆電優先首發）**：採用原生 **ES Modules + HTML/CSS + SVG**，由 FastAPI 同源託管靜態檔，免 Node 編譯鏈。V1 首發以單台共用筆電（外接滑鼠＋獨立全螢幕設定檔）採 10 分鐘一輪護眼輪流制實測，同時以統一 `Pointer Events` 保留平板（Android Chrome、iPadOS 標準 Safari）跨平台支援（按鈕 ≥ 64×64px，以點擊取代精細拖曳）。
- **V1 內部硬隔離（`M1 核心 → M2 視覺模組`）**：透過 `VISION_ENABLED` Feature Flag 隔離，確保核心 5 關數學 RPG（M1）在未安裝 `[vision]` 套件或視覺模組停用／異常時仍 100% 獨立運作。

### 雙語感官與台灣直式注音管線

- **純英文預製語音＋常駐直式注音字幕**：
  - **語音**：離線預製單聲道 `en-US` `.m4a`（AAC-LC、48 kHz、64 kbps、`-16 LUFS`，禁用 `.ogg` 與 Web Speech API），建置期透過 Gemini API 以自然 `1.0×` 生成再經 `ffmpeg atempo=0.85` 保音高調慢，以 `sha256`（含模型名、聲線、Prompt 版號與語速）快取並支援 `--mock-silence` 離線無金鑰開發；前端按關卡預解碼至 `AudioBuffer`。
  - **台灣直式注音**：常駐 6–10 字繁體中文動作框架字幕，採用開源 **Bopomofo IVS（`BpmfIVS`、`BpmfGenSenRounded-Regular.ttf`）** 子集 WOFF2 字型（預設第 1 讀音不加 IVS、`U+E01E0` 隱藏注音、第 2–6 讀音為 `U+E01E1`–`U+E01E5`，並分別驗證 `cmap` Format 4/12 與 Format 14 `uvsDict`）。題目上方故事面板右側直式注音（`.mq-story-zh`）與關卡地圖卡片直式注音副標（`.mq-stage-zh`）皆已修正為 `padding >= border-radius`、`line-height: 1.9`、`.zh-tcu` 兩位數合排與 `overflow: visible`，確保 Chromium 與 WebKit 上下左右皆零裁切。離線開發環境若尚未下載外部 TTF，`compile_bpmf_font.py` 會產生經 `cmap` 驗證的 `fallback_stub` WOFF2，確保 `<link rel="preload">` 與前端載字不發生 404。
  - **時間相位分離**：短手部示範 → 1–4 詞短英文語音優先窗（0.85× 語速，注音暗態不跳動）→ 語音結束後靜音亮起常駐注音 → 卡片操作區（0 音量下仍 100% 可靠視覺解題）。

### 多步驟規則推理引擎、單列續玩與回滾相容（V1.3.0）

- **伺服器權威純 Python 規則引擎（`app/services/puzzle_engine.py`）**：統一供執行期遭遇戰與建置期驗證（`tools/expand_and_validate.py`）共用，並由 `sanitize_variant_for_client()` 確保 `rule_grid_v1.solution_grid` 永不出現在任何 API 回應中。支援 `move`、`place`、`undo`、`reset`、`hint` 與 `rule_check_answer`，具 `expected_step_seq` 單調序號檢查（過期請求回傳 `stale_seq_sync` 同步盤面且不寫入 `attempt_receipts`）、上限保護（`MAX_UNDO_STACK_LEN = 50`、`MAX_VISIT_COUNTS_KEYS = 100`）、河內塔 `<= 81` 態 BFS 防繞圈偵測、規則網格唯一解／無猜排除與死局偵測（`board_solvable`／`RULE_DEAD_END`），以及僅限 `logic_challenge` 的 4 階離散 `slot_score ∈ {1.0, 0.8, 0.5, 0.25}` 計分。
- **閉集無座標規則回饋目錄（`content_src/rule_feedback_catalog.json`）**：封裝 8 條規則回饋（`RULE_BIG_ON_SMALL`、`RULE_TOP_ONLY`、`RULE_ROW_DUP`、`RULE_COL_DUP`、`RULE_BOX_DUP`、`RULE_CELL_BLOCKED`、`RULE_GIVEN_LOCKED`、`RULE_DEAD_END`），每句皆嚴格符合 7 字口語 `BpmfIVS`（含 `橫行／直行` 與 `重複` 之 `U+E01E1` 破音字變體）並附預製 `0.85×` `.m4a` 英文語音，納入 `files_sha256` 打包驗證。
- **純點擊前端元件、去抖動與指標隔離（`web/js/`）**：`rule_puzzle.js`、`hanoi_board_svg.js` 與 `grid_board_svg.js` 實作 `Tap-Source → Tap-Target` 操作（`≥64×64px` 按鈕與格子、`≥180×240px` 河內塔整柱熱區、於 `1280×800` 與 `1024×768` 維持零垂直捲動）、`0.8–1.2s` 三段式原地因果撤回、連錯 2 次 2 選 1 視覺規則確認卡與常駐 Undo／Reset／Hint 控制。`state_machine.js` 對合法步採用 `PUZZLE_STEP_DEBOUNCE_MS = 220`（違規維持 `1200ms`），並隔離多步驟點擊不呼叫 `recordAnswerTap()`，僅於 3 秒內 ≥4 次非法操作時以 `recordIllegalPuzzleTap()` 記錄 `rapid_tap_burst`（`source: "illegal_puzzle_tap"`），不寫入 `attempt_lock1`／`attempt_lock2` 或 `position_bias`。
- **單列 `checkpoint_schema_version = 2`、Q3 續玩與 `grace` 結算**：於既有 `active_encounter_checkpoint.boss_frame_json` 寫入 `puzzle_state`（零 SQLite DDL 變更，維持 `PRAGMA user_version = 1`）。登入若偵測到暫存中的挑戰關，`POST /api/v1/sessions/start` 回傳 `ui_phase = "STAGE_MAP"`，點擊高亮關卡開啟 Q3 2 選 1 續玩確認條（「繼續上次盤面」`resume: true`／「重新開始這盤」`resume: false`）；切換其他關卡前先彈出覆寫確認警告。`grace` 寬限期間僅於 `step_status in {"solved", "milestone_reached"}` 才設 `question_finished = True`，挑戰關星等採 `3★ >= 0.85`、`2★ >= 0.50`、`1★ < 0.50`（不更動 `S1–S50` 門檻）。
- **內容包回滾相容（`v1.3.0 <-> v1.2.0`）**：`load_checkpoint_with_fallback()` 依 `content_loader.active_pack` 檢查 `stage_id`，當回滾至 `v1.2.0` 而遇挑戰關孤兒 checkpoint 時在交易內安全刪除並回傳 `None`；`list_profiles()` 與 `update_equipment()` 依作用中內容包過濾可見裝備並保留資料庫內暫隱層的裝備記錄。

### 題庫結構、重試換題與存檔一致性

- **三層正規化 Schema 與本機世界覆寫**：拆分 `curriculum_graph`（`chapters[]` SSOT ＋ `stages[]`）→ `challenge_slot` → `variant_pool`（保留 S1–S50 不可變語意 ID 確保既有 `learning.db` 無縫升級，為 `S1–S5` 補齊 `"chapter": 1`，並預留 `51..100` 給未來主線後於 `order: 101..110` 配置平行挑戰關、`active: false` 軟下架），搭配外部宣告式 `world_registry`（原創喵喵樹屋基地 6 位角色：米樂隊長＋波波／赤丸／橘寶／桃桃／芽芽、S1–S50 派任務過場節拍 `beat_s1_01`–`beat_s50_01` 與 `beat_logic_01`–`beat_logic_10`、10 位章節魔王、10 個新場景與含 11 件挑戰限定裝備在內之分層 SVG 裝備；家長可於 `.gitignore` 排除之 `world_registry/local/` 零改碼覆寫圖檔與 `names.json` 顯示名稱，英文音檔採職能代號不需重錄）與語系資料化 `LocalizedRichCue`。
- **真人頭像紙娃娃穿戴系統（方案 A1 本機羽化五官融合＋小貓熊）**：家長可於 `/parent/enroll` 主動建檔每童至多 1 張靜態正面頭像（附 SVG 頭盔／護目鏡對位框與**本機 YuNet 自動五官對位** `POST /api/v1/parent/avatar/auto-anchor`，可選本機 OpenCV 柔化＋SVG `<radialGradient>`／`<mask>` 羽化五官融合進動物頭套，或保留動物頭耳之圓框原圖，轉正並剝除 EXIF 存於 `data/avatars/`、`chmod 600`、排除於 DB 備份、`Cache-Control: private, no-store`，支援獨立刪除與一鍵全清）。雙寶與家長皆可於裝備櫃／過關試穿或 `/parent/enroll` 動態切換 7 位救援夥伴頭套——包含新加入的**小貓熊（`red_panda` / Red Panda）**（API：`PUT /api/v1/profiles/{profile_id}/partner` 含 IDOR 防護、`PUT /api/v1/parent/profiles/{profile_id}/partner`）。通關 S1–S100、20 關邏輯挑戰與 20 關英文冒險可依序解鎖純點擊分層 SVG 裝備（`vehicle_frame`、`cape_back`、`uniform_body`、`eyewear`、`headgear`、`chest_badge`），包含 S20 終極裝備、S50 傳奇 6 件套、S100 極光 6 件套、邏輯挑戰裝備與 21 件英文探險裝備；過關當下提供單鍵立即穿戴，地圖上的裝備櫃則受「每輪 10 分鐘內限進 1 次、單次 ≤ 60 秒」護欄約束（解題期間零換裝）。
- **10 層 Q 版紙娃娃、每日 3 任務、驚喜禮盒、最愛穿搭與我的秘密基地（`v0.21.0`）**：
  - **資料庫遷移與純漢字文案目錄**：透過 `app/db/migrations/005_learning_cute_rewards.sql`（`PRAGMA user_version = 5`）新增 `daily_missions`、`profile_reward_meta`、`profile_outfits` 與 `profile_secret_base` 資料表，支援動態多童角色。`world_registry/rewards_copy.json` 提供純漢字直式注音文案字典，並由 `tools/compile_bpmf_font.py`（`validate_pure_hanzi_ivs()`）與 `tools/expand_and_validate.py`（`validate_world_asset_references()`）強制驗證。
  - **10 層 Q 版紙娃娃與 38 件可愛新配件**：`web/js/components/paper_doll_svg.js` 升級為 10 層 Q 版骨架（`scene_bg` → `vehicle_frame` → `cape_back` → `uniform_body` → `face_portrait` → `eyewear` → `headgear` → `chest_badge` → `hand_prop` → `pet_companion`），搭配精緻化 `world_registry/assets/characters/red_panda.svg`、7 隻去背許願小動物夥伴（`pet_*.svg`）與對應動物連帽帽（`hood_*`），共新增 38 件可愛獎勵（總計 220 件配件：182 件過關裝備、23 件 `daily_gift`、15 件 `star_milestone`），並於 `tools/generate_placeholder_assets.py` 升級每層 8–10 種暖棕色繪本原型。
  - **每日 3 任務、不重複驚喜禮盒與累積星星里程碑（`app/services/reward_service.py`）**：
    - 每日 3 任務（`explore_new`、`animal_helper_review`、`earn_stars` 含重玩加星）採用靜默 4 層弱點瀑布流（14 天內 `expression_puzzled` → `low_mastery` → `spaced_review` ≥ 5 天 → `track_variety`），兒童端僅以正向「小動物需要你幫忙再巡邏一次」呈現，零負面／臨床字眼。
    - 達成 3 項任務獲得不重複驚喜禮盒（`POST /api/v1/sessions/{session_id}/daily-gift/claim`），未領取日期永久保存於 `unclaimed_gift_dates_json`（跨 `grace`／鎖定日不歸零）；奇數次開啟（1、3、5…）優先抽取尚未擁有之許願小動物夥伴，抽完後依序補齊其餘 `daily_gift` 與 `star_milestone` 獎勵池，全部收齊時回傳 `already_collected_all=True`。
    - 累積星星里程碑（5–60 星）永不扣星，除了通關即時檢查外，於 `POST /api/v1/sessions/start` 登入時亦會自動回溯補發解鎖。
  - **裝備櫃 V2、3 組最愛穿搭與我的秘密基地（`web/js/components/gear_locker.js`、`secret_base.js`）**：提供部位篩選分頁、含解鎖提示的粉彩未解鎖剪影、3 格「最愛穿搭」一鍵儲存套用列（`PUT /api/v1/profiles/{profile_id}/outfits/{slot_index}`），以及 5 格純點擊「我的秘密基地」拍照場景（`PUT /api/v1/profiles/{profile_id}/secret-base`，開放 `pet_companion`/`hand_prop`/`chest_badge` 與 `scene_bg`），附單調遞增 `reward_days_completed` 樹屋裝飾、關卡地圖迷你預覽與離線 1280×800 `<canvas>` PNG 紀念圖卡下載。「換裝穿搭」與「我的秘密基地」共用同一組每輪 1 次、單次 60 秒之 ADHD 護欄計時器；「打開今日可愛禮盒」的「馬上帶在身邊」一鍵穿戴（`source="daily_gift"`）則不計入裝備櫃次數限制。
  - **獨立不中斷音效通道（`web/js/media_controller.js`）**：於 `world_registry/sfx.json` 新增 `sfx_equip_pop.wav` 與 `sfx_gift_open.wav`（連同既有 6 個音效），透過獨立 `AudioBufferSourceNode -> GainNode -> audioCtx.destination` 播放，絕不打斷英文或中文語音，並支援家長端 `sfx_enabled` 開關控制。
- **參數化模板自動展開**：家長僅需維護 290 份參數化模板（`content_src/templates/` 涵蓋 S1–S100、20 篇品德微漫畫、22 份邏輯謎題池與 40 份英文冒險題庫，展開為 324 個格位與 1,648 個不重複變體），建置腳本（`tools/expand_and_validate.py`）於完全不使用 `eval()` 下確定性展開同構變體池並執行二／三位數進退位邊界、`mul`/`div`/`div_rem`/`missing_mul`/`mul_add`/`mul_sub`/`m_to_cm` 算術邊界、12 小時制 `clock_read` 跨整點經過時間算術與**反劇透檢查**、中文「X分之Y」與英文「Y/X」分數四向與反劇透驗證、`english_quest_v1` 自然發音反劇透與唯一圖示驗證、河內塔 6 組排列與規則網格唯一解／無猜排除、`math_path_v1` 可達性、`chapters[]` 涵蓋率、S1–S50 凍結檢查、`rule_feedback_catalog.json` 規則語料檢查、單複數文法、職能代號檢查（Role-Callsign Linter）、世界資產引用交叉檢查，以及 S5–S100 全 20 位魔王戰收斂性驗證。
- **伺服器權威狀態、活躍計時與 10 分鐘護眼輪流制**：
  - SQLite WAL 依 `profile_id` 隔離三表（`variant_exposure`、具 `boss_frame`＋`recharge_frame` 雙框架之 `active_encounter_checkpoint`、`daily_usage_ledger`）。
  - 後端確定性 Shuffle-Bag（依雙胞胎帳號 `SHA-256` 種子錯開首題與選項順序）防互抄並確保重試永不重複上一題。
  - 採活躍計時（連續 `>60s` 無離散互動且未在席暫停扣秒），預設單輪 10 分鐘護眼軟上限＋10 分鐘換手冷卻（僅單人遊玩時自動改為 3 分鐘護眼短休；可於 `/parent/status` 調整至 30 分鐘）、每人每日 30 分鐘活躍配額與 45 分鐘累計連線牆上硬上限，並具黃昏預告、90 秒收尾寬限、步驟級自動存檔與 `scrypt` 雜湊家長 PIN 解鎖。

### 本機 HTTPS、OpenCV 刷臉預選與雙端專注力評鑑（M2）

- **本機 HTTPS（`mkcert`）與標準瀏覽器模式**：
  - 區網純 HTTP 會被瀏覽器停用相機 API（`navigator.mediaDevices`）。跨裝置執行時以 `mkcert` 本機 Root CA 搭配 `openssl x509 -req -days 365` 簽發 SAN 葉憑證（涵蓋靜態 DHCP IP 與 Avahi `.local`，簽完將 `rootCA-key.pem` 移出筆電保存，禁用 HSTS）；同機以 `http://127.0.0.1`／`http://localhost` 運行則免憑證。
  - 因應 iPadOS「加入主畫面」Standalone PWA 存在冷啟動重問相機權限缺陷（WebKit Bug `#215884`），平板採標準瀏覽器開啟並持久化站點相機授權，輔以系統鎖定機制（iPadOS 引導使用模式遮擋網址列／Android 螢幕固定）。
- **免訓練異卵雙胞胎刷臉登入**：
  - 視覺推論隔離於 Linux 筆電**單一長駐 `multiprocessing`（`spawn`）子行程（`max_workers=1`）**，由主行程 Watchdog Supervisor 管理（雙優先權 `maxlen=1` drop-oldest 信箱、`timeout=1.0s` 強制 `terminate()`/`kill()` 重建與 30 秒 Circuit Breaker）；建檔與頭像處理採獨立輔助行程（`app/vision/enroll_helper.py`），絕不阻塞 `0.5 FPS` 即時推論。
  - 採用 `opencv-python-headless >= 4.8.0` 預訓練 ONNX 模型（**`YuNet` 偵測＋`SFace` 128 維向量**），檔名由 `content_src/assets_manifest.json` 或 `.env` 動態解析。向量獨立存於 `data/biometrics.db`（排除於 `learning.db` 14 份自動備份之外，註冊照原圖不落盤）。
  - 採異卵雙胞胎雙重門檻（`S_top1 >= 0.43`、雙胞胎差距 `margin >= 0.10`、2/3 幀投票、`faces == 1`），並設 3.5 秒逾時或異常自動切換大頭貼單鍵保底，達成 0% 登入卡死。
- **多模態即時專注力評鑑（隱私與 ADHD 護欄）**：
  - 用戶端以 0.5 FPS 傳送低解析原始二進位 JPEG（`application/octet-stream`、`<= 100 KB`，禁用 `UploadFile` 與 Base64 JSON），記憶體推論完即丟（0 串流／登入影格落盤；唯一選配落地檔為家長確認之每童 1 張靜態紙娃娃頭像 `data/avatars/`）。
  - 筆電端以無狀態 **MediaPipe `FaceLandmarker`（`RunningMode.IMAGE`）** 搭配刷臉登入瞬間校正基準 `(yaw_0, pitch_0)`，自動抵銷側邊鏡頭位置偏移。
  - **觸控優先覆寫鏡頭**：過去 20 秒內有離散操作（`pointerup`／`keydown`）即判專注；低頭數手指（`THINKING_DOWN`）100% 不扣分。
  - **雙端非對稱呈現**：家長端 `/parent/status`（PIN 保護）以雙胞胎獨立分頁顯示題意判斷率 vs 計算速度、0–100 EMA 專注分數、狀態占比、憑證剩餘天數與一鍵刪除生物特徵；兒童端登入後隱藏鏡頭預覽、答題期間零即時數字與零負面警示，僅於過關點亮正向徽章並在確認離席 ≥22 秒（冷卻 105 秒）時由救援貓溫和喚回。

### 零伺服器純前端離線 Standalone PWA 與展示模式（V0.22.0）

- **相容子路徑之純靜態架構與前後端深層模組切分（`web/js/asset_urls.js`、`web/js/offline/`、`web/js/workspace_coordinator.js`、`web/sw.js`）**：所有前端資源路徑（`worldAssetUrl()`、`packAssetUrl()`、`poolJsonUrl()`、`resolveAvatarUrl()`、`parentPageUrl()`、`childPageUrl()`）皆改依 `#mq-offline-config` 相對解析（預設 `./`，亦可自訂 `--base-path`），同一份靜態產物可無縫部署於根目錄 `/` 或子路徑（如 GitHub Pages `/happy-learning/`）。`ApiClient`（`web/js/api_client.js`）與 `OfflineApiClient`（`web/js/offline/offline_api_client.js`，內部委派 `offline_auth.js`、`offline_profiles.js`、`offline_telemetry.js` 與共用 `telemetry_queue.js`）提供一致的 `getCapabilities()` 與 `downloadReport()` 介面，使 `ui_workspace.js`、無頭狀態協調器 `WorkspaceCoordinator`（`web/js/workspace_coordinator.js` ＋ 無狀態視圖 `web/js/views/*.js`）及 `parent_dashboard.js` 零線上／離線分支，並共用 `locale_prefs.js`、`chapter_defaults.js` 與 `capture_jpeg.js`。後端亦由 `locale_service.py`、`settings_service.py`、`parent_service.py`、`pack_walker.py`、`content_loader.py` 與 `VisionPort` 統一收斂雙軸語系優先序／鏡射、`parent_settings` SQL／脫敏、內容包走訪及視覺工作階段介面。
- **IndexedDB 持久化與純 JS 同構引擎**：本機資料持久化於瀏覽器 IndexedDB（`meow_quest_offline_v1`，共 11 個 Object Stores，`web/js/offline/storage_idb.js`），搭配純 JS 確定性引擎（`puzzle_engine.js`、`encounter_engine.js`、`reward_engine.js`、`quota_engine.js`、`pack_store.js`），完整支援全部 9 種題型、鷹架提示、每日 3 任務、驚喜禮盒、穿搭與我的秘密基地。
- **離線無相機能力與家長工具**：
  - `chinese_quest_v1` 的 `body_action` 題型於離線模式直接顯示純點擊動作選項卡，無需攝影機或 8 秒等待。
  - 家長後台於離線模式改採 Hash 路由（`#/status`、`#/enroll`），使用 `<canvas>` 將頭像本機裁切為 512×512 去 EXIF 的 WebP `data:` URL，支援 JSON 備份匯出／還原（`mq_offline_backup_v1`）及透過 `Blob` 下載脫敏 JSON／CSV 報表；`tools/build_offline.py` 結尾強制執行隱私稽核閘門，絕不包含 `world_registry/local/`、`data/`、`models/`、`certs/`、`.env`、`backups/`、`build_cache/` 或 `font_audit.html`。
- **`--mode demo` 與 `--mode full` 差異**：
  - **展示體驗版（`--mode demo`）**：精選涵蓋全 4 大主題軌道與全 9 種互動題型的 15 關（約 15–25 MB），自動植入 `demo_hero` 與 `demo_rookie` 示範角色，顯示 Demo 橫幅與一鍵 **「重置體驗」** 按鈕，放寬換手／每日冷卻限制（`demoRelaxedQuota`），並預設家長 PIN 為 **`1234`**。
  - **完整離線版（`--mode full`）**：打包完整 160 關／330 題庫池，空資料庫啟動顯示新手歡迎卡（`前往家長後台建立角色`／`一鍵建立預設新手角色`），首次進入家長後台引導設定自訂 PIN 碼並產出一次性復原碼（`XXXX-XXXX`，採 Web Crypto SHA-256 雜湊），維持標準護眼配額護欄，並於家長後台提供針對 iOS Safari 容量限制設計的章節／語系（`en-US`／`cmn-TW`）**「離線語音預先快取」** 選擇性下載介面。

---

## 第三部分：安裝、部署與驗證指南

### 專案目錄結構

```text
happy-learning/
├── app/                         # FastAPI 後端（M1 核心＋隔離式 M2 視覺模組）
│   ├── cli.py                   # 管理 CLI：init-db, reset-pin, backup-now, preflight
│   ├── config.py                # Pydantic Settings（.env）與鎖定常數
│   ├── main.py                  # FastAPI 工廠、RLIMIT_CORE=0、HTML 殼層與 /api 404 防護
│   ├── schemas.py               # 共用 Pydantic v2 Schema（僅依賴 stdlib + pydantic）
│   ├── db/                      # 雙 SQLite WAL（learning.db 001..006 遷移與 biometrics.db）及種子資料
│   ├── routes/                  # 精簡 REST API 路由（auth, profiles, sessions, encounters, vision, telemetry, parent, assets, health）
│   ├── services/                # 核心領域服務（locale_service, settings_service, parent_service, pack_walker, content_loader, puzzle_engine, reward_service, VisionPort）
│   └── vision/                  # 僅 M2 載入之隔離監督器、spawn worker、enroll_helper、AttentionEngine
├── content_src/                 # 題庫源檔、課程圖、規則回饋目錄、BpmfIVS 字典與資產清單
│   ├── assets_manifest.json     # 外部字型、字典與視覺模型之宣告式 URL 與校驗碼
│   ├── curriculum_v1.json       # chapters[] SSOT、S1–S100 主線＋20 關邏輯＋20 關英文拓樸、格位與獎勵 ID
│   ├── rule_feedback_catalog.json # 8 句閉集無座標規則回饋 BpmfIVS＋0.85× 英文語音目錄
│   ├── dict/                    # base_charset_tw_g2.txt, bpmfvs_map.json, polyphone_watchlist.json
│   └── templates/               # 參數化數學／時鐘／分數、20 篇品德漫畫、22 份邏輯與 40 份英文模板（共 290 份）
├── world_registry/              # 原創喵喵樹屋角色、派任務過場、裝備、rewards_copy.json 與 SVG/WAV 資產
│   └── assets/                  # 統一規格 SVG（512x512/128x128 道具、WebP-in-SVG 寵物與小貓熊）及 WAV 音效
├── tools/                       # 離線內容建置管線
│   ├── generate_placeholder_assets.py
│   ├── expand_and_validate.py
│   ├── compile_bpmf_font.py
│   ├── build_audio_gemini.py
│   ├── build_pack.py
│   └── build_offline.py         # 零伺服器靜態 PWA 匯出工具（--mode demo|full ＋隱私稽核閘門）
├── scripts/                     # 外部資產下載、LAN HTTPS 簽署、伺服器啟動與 Kiosk 腳本
│   ├── fetch_assets.py
│   ├── setup_local_https.sh
│   ├── run_server.sh
│   └── launch_kiosk_client.sh
├── web/                         # 零編譯前端（index.html, parent.html, sw.js, js/workspace_coordinator.js, js/views/, js/locale_prefs.js, js/chapter_defaults.js, js/capture_jpeg.js, js/telemetry_queue.js, js/asset_urls.js, js/offline/offline_{auth,profiles,telemetry}.js）
├── tests/                       # 單元測試與 Playwright E2E 測試（M1 與 `vision` 標記）
│   ├── conftest.py
│   ├── unit/
│   └── e2e/
├── docs/designs/                # V1 正式設計文件
├── .env.example                 # 環境變數範本
├── pyproject.toml               # Python >=3.11 套件設定、選配群組、ruff、mypy 與 pytest 設定
└── CHANGELOG.md                 # Keep a Changelog 版本紀錄

# Git 忽略之本機運行與建置目錄：
# data/ (learning.db, biometrics.db, avatars/), backups/, certs/, content_packs/, build_cache/, models/, world_registry/local/, dist/
```

### 環境與 `.venv` 建置

1. **建立並啟用專案虛擬環境（Python ≥ 3.11）：**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   ```

2. **依需求安裝 `pyproject.toml` 核心套件與選配群組：**

   - **M1 核心＋離線建置工具＋開發測試（無需安裝視覺套件）：**
     ```bash
     pip install -e ".[build,dev]"
     ```
   - **完整 M1＋M2 視覺辨識堆疊（加入 `[vision]`：`opencv-python-headless`、`mediapipe`、`numpy`）：**
     ```bash
     pip install -e ".[build,vision,dev]"
     ```
   - **純執行環境：** `pip install -e .`（M1）或 `pip install -e ".[vision]"`（M2）。

3. **系統層音效與 Linux WebKit E2E 相依套件：**

   - 建置 `.m4a` 語音資產需安裝 `ffmpeg` 與 `ffprobe`（`tools/build_audio_gemini.py`）。
   - 在 **Linux** 上執行 Playwright WebKit E2E 測試時，WebKit 解碼 AAC-LC `.m4a` 需安裝 GStreamer 解碼外掛：
     ```bash
     sudo apt-get update && sudo apt-get install -y ffmpeg gstreamer1.0-plugins-bad gstreamer1.0-libav
     playwright install chromium webkit
     ```

4. **從 `.env.example` 建立 `.env`：**

   ```bash
   cp .env.example .env
   ```
   主要設定項（切勿將 `.env` 或金鑰檔提交至 Git）：
   - `APP_HOST` / `APP_PORT`：M1 本機開發預設為 `127.0.0.1` / `8000`。
   - `VISION_ENABLED`：`false` 為 M1 純觸控／滑鼠模式；`true` 為 M2 相機與專注力監督模式。
   - `PARENT_PIN_INITIAL`：選填初始家長 PIN（4–32 字元，執行 `init-db` 時以 `scrypt` 雜湊寫入）。
   - `TTS_ENGINE`（預設 `gemini`，或 `gcp-tts` 使用 Google Cloud Text-to-Speech Neural2／Chirp 3 HD）、`GCP_TTS_CREDENTIALS_FILE`（repo 外部服務帳號 JSON 或 ADC，可用 `--credentials-file` / `--tts-credentials-file` 覆寫）、`TTS_VOICE_MAP_FILE`（選填角色配音對照 JSON，可用 `--voice-map-file` / `--tts-voice-map-file` 覆寫）、`GEMINI_API_KEY_FILE`、`GEMINI_TTS_MODEL`、`GEMINI_TTS_VOICE`、`GEMINI_TTS_API_VERSION`（預設 `v1beta`，可用 `--api-version` / `--tts-api-version` 覆寫）、`GEMINI_TTS_DELAY_SEC`（請求間隔秒數，可用 `--delay-sec` / `--tts-delay-sec` 覆寫）、`PROMPT_TEMPLATE_VERSION`：僅供離線建置時呼叫 TTS 使用（`MAX_AUDIO_SEC = 8.0`、含 `retry-after` 退避與 `--max-new` 分批快取續跑；憑證與金鑰存於 repo 外部檔案，例如 `~/keys/...`）。
   - `YUNET_MODEL_FILE`、`SFACE_MODEL_FILE`、`LANDMARKER_MODEL_FILE`：選填覆寫 `MODELS_DIR` 內的模型檔名（留空時自動從 `content_src/assets_manifest.json` 動態解析）。

### 下載資產與建置內容包

1. **產生繪本佔位 SVG 與音效（已附於 repo，可隨時重產）：**

   ```bash
   python -m tools.generate_placeholder_assets
   ```

2. **下載外部直式注音字型（以及選配的 M2 視覺模型）：**

   ```bash
   # 下載核心 BpmfIVS 字型（content_src/fonts/BpmfGenSenRounded-Regular.ttf）
   python -m scripts.fetch_assets

   # 同時下載 M2 視覺模型至 models/
   python -m scripts.fetch_assets --with-vision
   ```
   *（支援 `--dry-run` 預覽下載清單或 `--force` 強制重新下載。）*

3. **建置並切換不可變內容包（`content_packs/v0.21.0/` 與 `content_packs/active_pack.json`，涵蓋 20 章 × 160 關 `chinese_quest_v1` ＋ `v0.21.0` 220 件可愛獎勵與 `rewards_copy.json`）：**

   - **離線／無金鑰開發建置（`--mock-silence`）：**
     ```bash
     .venv/bin/python -m tools.build_pack --version v0.21.0 --mock-silence
     ```
     確定性展開並驗證 S1–S100 主線、邏輯挑戰、英文冒險與國語理解關卡模板（含 `puzzle_engine.py`、`chapters[]` SSOT、`rule_feedback_catalog.json`、`world_registry/rewards_copy.json` 純漢字 IVS 與時鐘／分數／自然發音反劇透規則）、編譯與校驗 WOFF2 字型（若本機已有 `content_src/fonts/BpmfGenSenRounded-Regular.ttf` 則產出 `font_source: "BpmfGenSenRounded-Regular"` 且 `ivs_verified: true`，否則產生經 `cmap` 驗證的 `fallback_stub` WOFF2）、透過 `ffmpeg` 合成規格一致的靜音 AAC-LC `.m4a` 音檔，並原子切換 `content_packs/active_pack.json`。
   - **嚴格直式注音字型驗證（搭配本機 `BpmfGenSenRounded-Regular.ttf`）：**
     ```bash
     .venv/bin/python -m tools.compile_bpmf_font --strict
     ```
   - **嚴格正式建置（須已下載真實 `BpmfGenSenRounded-Regular.ttf` 並設定 TTS 環境變數；加上 `--with-zh-audio` 可同步產出 AOT 中文語音）：**
     ```bash
     .venv/bin/python -m tools.build_pack --version v0.21.0 --strict --with-zh-audio --tts-engine gcp-tts --tts-voice-map-file world_registry/local/voice_map.json
     ```
   - **秒級回滾至既有已驗證版本（例如切回 `v1.5.0` 與切回 `v0.21.0`）：**
     ```bash
     .venv/bin/python -m tools.build_pack --rollback v1.5.0
     .venv/bin/python -m tools.build_pack --rollback v0.21.0
     ```

### 建置與部署零伺服器離線 Standalone PWA（`tools.build_offline`）

從已建置的內容包（`content_packs/v1.9.0/` 或更新版本）匯出純靜態、免 Python 後端的 PWA 離線版，可直接放上任何靜態網頁伺服器、本機預覽或 GitHub Pages 子路徑（`/happy-learning/`）：

- **展示體驗版（精選 15 關涵蓋全 4 軌道與 9 種題型，約 15–25 MB，預設 PIN `1234`）：**
  ```bash
  .venv/bin/python -m tools.build_offline --pack-version v1.9.0 --mode demo --out dist/offline
  ```
- **完整離線版（完整 160 關／330 題庫池，首次自訂家長 PIN ＋ `XXXX-XXXX` 復原碼，支援章節／語系選擇性 PWA 語音快取）：**
  ```bash
  .venv/bin/python -m tools.build_offline --pack-version v1.9.0 --mode full --out dist/offline_full
  ```
- **子路徑部署與 `--base-path` 說明：**
  `--base-path` 預設為 `.`，產出 `./...` 相對路徑，無論部署於網站根目錄 `/` 或子路徑 `/happy-learning/` 皆可直接運作；若需明確寫入絕對子路徑前綴，可傳入 `--base-path /happy-learning`。
- **內建強制隱私稽核閘門：**
  `tools.build_offline` 嚴格以唯讀方式讀取 `content_packs/` 與公開 `world_registry/`，自動略過 `font_audit.html`，並在輸出結束前掃描 `--out` 目錄，若偵測到任何私人路徑或檔案（`world_registry/local/`、`data/`、`models/`、`certs/`、`.env`、`backups/`、`build_cache/`、`biometrics`）或本機覆寫資料，立即以非零狀態碼中止建置。

### 資料庫初始化與管理 CLI（`app.cli`）

所有管理指令透過 `python -m app.cli`（或安裝後之 `meow-quest-cli`）執行：

```bash
# 1. 初始化並植入 data/learning.db 與 data/biometrics.db（權限自動設為 chmod 600）
python -m app.cli init-db

# 2. 設定或重設 scrypt 雜湊的家長控制台 PIN 碼（支援互動輸入或 --pin）
python -m app.cli reset-pin

# 3. 立即執行 learning.db WAL 線上熱備份（14 份輪替）與過期紀錄清理
python -m app.cli backup-now

# 4. 執行 M1/M2 啟動前自我檢查（DB、內容包、非本機 TLS 憑證、視覺套件與模型）
python -m app.cli preflight
```

### 啟動應用程式

#### 模式 A：M1 本機 HTTP（`VISION_ENABLED=false`）

適合開發、CI 與單台筆電純滑鼠／觸控遊玩（`127.0.0.1`／`localhost` 屬於瀏覽器安全內容脈絡 Secure Context）：

```bash
# 確認 .env 設定為 APP_HOST=127.0.0.1、VISION_ENABLED=false，且 TLS_* 留空
./scripts/run_server.sh
```

啟動後可直接在瀏覽器開啟 `http://127.0.0.1:8000/`，或使用獨立 Kiosk 設定檔開啟：

```bash
./scripts/launch_kiosk_client.sh http://127.0.0.1:8000/
```

#### 模式 B：M2 家庭區網 HTTPS ＋ 視覺監督行程（`VISION_ENABLED=true`）

1. **安裝 `mkcert` 並簽發 365 天 SAN 葉憑證（已停用 HSTS）：**

   先安裝 `mkcert` 與 `openssl` 並執行一次 `mkcert -install`，於 `.env` 的 `TLS_SAN_IPS` 填入筆電的靜態區網 IP，接著執行：

   ```bash
   ./scripts/setup_local_https.sh
   ```
   > **安全提醒：** 簽出 `certs/server.crt` 與 `certs/server.key` 後，請務必將 `$(mkcert -CAROOT)` 內的 `rootCA-key.pem` 移離筆電離線保管，僅將 `rootCA.pem` 匯入平板以建立本地信任。

2. **於 `.env` 啟用 M2 並啟動伺服器：**

   設定 `VISION_ENABLED=true`、`APP_HOST=0.0.0.0`（或指定區網 IP）、`TLS_CERT_FILE=certs/server.crt` 與 `TLS_KEY_FILE=certs/server.key`，確認已下載模型（`python -m scripts.fetch_assets --with-vision`）並通過 `python -m app.cli preflight`，再啟動：

   ```bash
   ./scripts/run_server.sh
   ```

#### 共用筆電獨立全螢幕 Kiosk 瀏覽器設定檔

- **Linux（`./scripts/launch_kiosk_client.sh`）：** 自動偵測 `chromium`、`chromium-browser`、`google-chrome` 或 `microsoft-edge`，以獨立使用者目錄（`~/.local/share/meow-quest-kiosk-profile`）、`--app=<URL>`、`--kiosk` 與停用復原氣泡／滑動上一頁參數啟動。
- **Windows 對照指令（PowerShell / 捷徑）：**
  ```powershell
  & "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" `
    --user-data-dir="$env:LOCALAPPDATA\MeowQuestKiosk" `
    --app="https://<SERVER_HOST>:8000/" `
    --kiosk --no-first-run --no-default-browser-check `
    --disable-session-crashed-bubble --overscroll-history-navigation=0
  ```
- **macOS 對照指令（Terminal）：**
  ```bash
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
    --user-data-dir="$HOME/Library/Application Support/MeowQuestKiosk" \
    --app="https://<SERVER_HOST>:8000/" \
    --kiosk --no-first-run --no-default-browser-check \
    --disable-session-crashed-bubble --overscroll-history-navigation=0
  ```

### 家長與開發者管理路由

- **`/parent/status`**（PIN 保護，15 分鐘 `parent_session` Cookie）：各孩子獨立診斷分頁（第一鎖首次正確率、第二鎖計算秒數、0–100 EMA 專注分數、僅家長可見之見題表情反應摘要、僅家長可見之**每日任務 `reason_code` 診斷**、盲猜統計、刷臉稽核分數，以及**動態分章節學習進度**——依 `chapters[]` 切換各章查看主線與標註 `邏輯挑戰`／`英文冒險`／`國語理解` 徽章之關卡狀態、星等與平均獨立解題率）、系統健康燈號（TLS 憑證剩餘天數、字型來源與 IVS 驗證、英／中文音檔數量、備份數量）、`VISION_ENABLED` 與 `sfx_enabled` 開關、全域與個別孩子注音／中文語音切換、動態角色新增編輯停用、單輪護眼上限（10 分鐘／30 分鐘）、今日加時解鎖（`unlock_today`）、5 分鐘有效 6 位數裝置配對碼，以及脫敏 JSON／CSV 匯出。
- **`/parent/enroll`**（PIN 保護）：60 秒相機校準預覽（`calibration_mode`）、SVG 頭盔／護目鏡對位框、每童 5–10 張刷臉特徵註冊至 `data/biometrics.db`、每童至多 1 張靜態紙娃娃頭像上傳（`cartoon`／`original`＋`cx`/`cy`/`scale`/`rot_deg` 微調滑桿）存於 `data/avatars/`，以及獨立 `DELETE` 生物特徵、`DELETE` 紙娃娃頭像與一鍵全部清除按鈕。
- **`/dev/font-audit`**（PIN 保護）：檢視 S1–S50 主線題目（`two_lock_math_v1`、`clock_face_v1`、`fraction_v1`、`micro_comic_v1`）、邏輯挑戰關卡、`rule_feedback_catalog.json` 規則提示、破音字觀察清單與 `world_registry/local/names.json` 本機覆寫字元之實際字型渲染與逐筆 `ivs_ok` 驗證狀態。

### 驗證、程式碼檢查、型別檢查與測試

於 `/home/oss-gp/happy-learning` 的 `.venv` 內執行：

```bash
# 靜態檢查與型別檢查
ruff check app tools tests scripts
mypy app tools scripts/fetch_assets.py

# 僅 M1 單元測試（完全不需安裝 [vision] 套件或 TLS 憑證）
pytest tests/unit -m "not vision" --cov=app --cov=tools --cov-fail-under=80

# 完整單元測試（M1 + M2 視覺與專注力引擎）
pytest tests/unit --cov=app --cov=tools --cov-fail-under=80

# M1 Playwright E2E 測試（Chromium 與 WebKit，VISION_ENABLED=false；含可愛獎勵與秘密基地測試）
pytest tests/e2e -m "not vision"
pytest tests/e2e/test_cute_rewards_playwright.py tests/e2e/test_secret_base_playwright.py -v

# 零伺服器離線版、無頭 Node ESM 協調器單元測試與子路徑 Playwright E2E 測試（無 FastAPI 伺服器）
.venv/bin/pytest tests/unit/test_offline_asset_urls.py tests/unit/test_offline_storage_and_quota.py tests/unit/test_offline_parity.py tests/unit/test_offline_api_client.py tests/unit/test_build_offline.py tests/unit/test_ui_stage_clear_state_persistence.py -v
.venv/bin/pytest tests/e2e/test_offline_standalone_playwright.py -v

# 完整 Playwright E2E 測試（M1 + M2 模擬相機與專注力流程）
pytest tests/e2e
```

---

## 專案文件

- [V1 正式設計文件（繁體中文）](docs/designs/meow_quest_v1_design.md)
- [V1.3 多步驟規則推理與邏輯挑戰設計文件（繁體中文）](docs/designs/rule_based_reasoning_puzzles.md)
- [版本變更紀錄（CHANGELOG）](CHANGELOG.md)
- [授權條款（Apache-2.0）](LICENSE)

---

## 授權條款

本專案程式碼與原創素材採用 [Apache License 2.0](LICENSE) 授權。透過 `scripts/fetch_assets.py` 下載之第三方外部字型、字典與選配視覺模型，依 [content_src/assets_manifest.json](content_src/assets_manifest.json) 所列之各自上游授權條款規範（例如 `BpmfGenSenRounded-Regular.ttf` 為 `OFL-1.1`、`bpmfvs_map.json` 為 `CC0-1.0 / CC-BY-4.0`）。
