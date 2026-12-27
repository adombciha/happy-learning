# Meow Quest：貓貓救援大冒險（Happy Learning）

*   **Author:** adombciha
*   **Status:** Proposed
*   **Date:** 2026-12-27
*   **Repository:** [https://github.com/adombciha/happy-learning](https://github.com/adombciha/happy-learning)

--------------------------------------------------------------------------------

## Overview

本設計文件定義「Meow Quest：貓貓救援大冒險（Happy Learning）」第一版（V1）的完整架構與實作規格。系統運行於家庭區域網路（不對外公開），專為兩位台灣國小二年級、發展遲緩且具注意力不足過動症（ADHD）的異卵雙胞胎兄弟設計。**V1 首發於單台共用遊玩筆電採「10 分鐘一輪護眼輪流制」啟動**（外接滑鼠＋隔離全螢幕瀏覽器設定檔），同時維持跨平台瀏覽器架構以支援 Android 平板 Chrome 與 iPadOS 標準 Safari。

系統以原創貓貓救援隊（喵喵樹屋基地 `Cat Tree HQ` 指揮官「米樂隊長」派任務過場、5 隻職能救援貓「波波／赤丸／橘寶／桃桃／芽芽」、載具與任務徽章）包裝成類勇者鬥惡龍（Dragon Quest）的關卡式 RPG，並包含「真人頭像紙娃娃裝備獎勵系統」。V1 交付範圍涵蓋：5 關小二加減應用題理解與十格框流暢度、1 個環保品德微漫畫節點、喵喵樹屋基地派任務過場、S1–S5 分層 SVG 裝備解鎖、伺服器權威活躍計時（單輪 10 分鐘軟上限、雙人換手冷卻或單人短休、每人每日 30 分鐘活躍配額）、本機 HTTPS 刷臉輔助登入，以及雙端非對稱即時專注力評鑑。底層預留 100 關、五大數學主線（**加法、減法、乘法與九九乘法表、除法、時鐘**）及四科（數學、英文、品德、國文）結構，並透過 `VISION_ENABLED` 將核心數學 RPG（M1）與本機 HTTPS 視覺模組（M2）隔離。

### 與上游 RFC 的關鍵差異（Delta from Upstream RFC）

上游腦力激盪文件 [happy_learning_rpg.md](./happy_learning_rpg.md) 與 [concepts_brief.md](../../concepts_brief.md) 已標記為歷史參考，現行 V1 以下表決策為準：

| 面向 | 上游 RFC（歷史紀錄） | 現行 V1 設計（本文件） |
| --- | --- | --- |
| 主題與角色 | 狗狗題材／瞭望塔 | 原創貓貓救援隊／喵喵樹屋基地（降低商標與視覺特徵重疊） |
| 首發硬體與限時 | 雙 iPad＋固定 30 分鐘牆上鎖定 | 單台共用遊玩筆電首發（保留跨平台平板支援）＋活躍計時＋10 分鐘單輪輪流（可調 30 分鐘）＋單人短休 |
| 建置期 TTS | 本地離線神經 TTS | 建置期 Gemini API `1.0×` 預生成＋`ffmpeg atempo=0.85` 後處理（支援 `--mock-silence` 離線開發） |
| 兒童獎勵與影像邊界 | 僅靜態徽章、全部影像零落盤 | 課中與登入掃描影格仍僅於記憶體處理；新增選配之每童至多 1 張靜態紙娃娃頭像（`data/avatars/`，獨立於 `learning.db` 備份，支援獨立刪除與一鍵全清） |
| 生物特徵儲存 | 單一 SQLite 檔案 | 拆分 `data/learning.db`（每日備份）與 `data/biometrics.db`（排除於 14 份備份外，避免刪除後殘留） |
| 視覺子行程 | 泛用執行緒池逾時呼叫 | 單一長駐 `multiprocessing.Process(spawn)` Watchdog Supervisor＋主行程優先權覆寫信箱 |

### 術語定義（Glossary）

| 術語 | 定義 |
| --- | --- |
| **M1** | 核心數學 RPG 模組；在 `VISION_ENABLED=false` 且未安裝 OpenCV／MediaPipe 依賴時可獨立運行與驗證 |
| **M2** | 本機 HTTPS 與視覺模組（`YuNet`＋`SFace` 刷臉登入、`MediaPipe FaceLandmarker` 專注力評鑑） |
| **AOT** | Ahead-of-Time；指於離線建置期預先生成與驗證所有英文音檔及字型子集，執行期不呼叫外部 LLM 或瀏覽器 TTS |
| **BpmfIVS** | 台灣教育部直式注音 Unicode 變體選擇子（IVS）字型技術；同一漢字不加 IVS 顯示預設讀音，加 `U+E01E0` 隱藏注音，加 `U+E01E1`–`U+E01E5` 切換第 2–6 破音讀音 |
| **L0 / L2** | 教學鷹架等級：`L0` 為無額外提示的獨立作答；`L2` 為連錯 2 次後於新同構題啟用的高視覺鷹架（標記輔助通過並累計充能）；`L1` 預留給後續擴充 |
| **Calm-Solve → Exciting-Payoff** | 解題期間採低彩度靜態畫面且 Boss 收合於頂部，僅於作答正確後展開 2–3 秒動態獎勵回饋 |
| **EMA** | Exponential Moving Average（指數移動平均），用於平滑短時間專注狀態切換，避免單幀雜訊觸發喚回 |
| **SAN** | Subject Alternative Name，TLS 葉憑證列舉之有效 IP／`.local` 主機名清單 |
| **FR_COSINE** | OpenCV SFace 人臉 128 維特徵向量餘弦相似度（數值越高越相似） |
| **OOM** | Out of Memory，瀏覽器分頁或裝置因解碼過大音檔／圖片遭系統強制重載 |

--------------------------------------------------------------------------------

## The Problem

兩位雙胞胎兄弟面臨四項交錯的學習與家庭實務問題：

1. **應用題無法轉譯語意關係而隨機猜測**：兩位孩子已會基本加減運算，也能自行閱讀附直式注音的 6–10 字短句，但面對台灣小二常見的 25–40 字應用題難以分辨「相加」、「相減」或「比較落差」，容易直接抓取題中數字作答。
2. **加減計算速度慢且錯誤率高，但不宜施壓倒數**：目前仍仰賴逐一數手指，缺少「湊十／拆十」的視覺數感組塊；加入單題倒數計時容易加劇 ADHD 焦慮與衝動連點。
3. **每日練習需在無大人全程陪伴下維持穩定**：家長無法全程坐在兩位孩子旁讀題與安撫；純刷題介面難以維持注意力，而高文字量、走迷宮或「Game Over 整關重打」容易造成中斷放棄。
4. **雙語輸入、品德融入與課後診斷缺口**：家長希望在數學練習時以英文短語音建立聽力輸入、並融入環保／公共輕聲／自我保護等生活觀念；同時在未介入陪伴的情況下，事後需要區分「看不懂題意」、「算錯或算慢」、「連點盲猜」與「離席分心」。

**提案解法**：以 3–5 秒喵喵樹屋基地「米樂隊長」派任務過場開場，將應用題拆為 2–3 格救援貓動態分鏡（每格 6–10 字直式注音＋1–4 詞英文語音），導入「第一鎖：語意關係卡（先隱藏數字）→ 第二鎖：十格框／條狀圖推算（無單題倒數）」與離散護甲 Boss 戰（無整關重打、重試必換新同構變體）。通關即時解鎖分層 SVG 裝備穿戴於靜態紙娃娃頭像上；家長伺服器則提供零卡死保底之刷臉輔助登入、觸控優先的雙端非對稱專注力評鑑，以及雙軌學習診斷儀表板。

--------------------------------------------------------------------------------

## Goals

*   **G1 — V1 垂直切片交付（M1＋M2 隔離）**：交付 5 關小二加減應用題（S1 10 以內兩鎖暖身、S2 10–20「一共有」十格框湊十、S3 10–20「還剩下」十格框拆十、S4 10–20「比誰多／比誰少」條狀圖＋環保綠貓「芽芽」回收微漫畫、S5 三類綜合 4 塊護甲 Boss 戰）、喵喵樹屋基地派任務過場，以及 S1–S5 紙娃娃分層 SVG 裝備解鎖迴圈。當 `VISION_ENABLED=false` 且無視覺套件與 TLS 憑證時，M1 核心 5 關與紙娃娃流程須可通過 Playwright 端對端驗證。
*   **G2 — 強化題意理解並降低盲猜**：所有數學應用題強制採兩鎖作答（通過第一鎖前隱藏數字選項），搭配十格框／對齊條狀圖推算與 `1.2s` 連點冷卻；任何答錯重試先播放 `2.0s` 原題非懲罰視覺收束，再由 Shuffle-Bag 切換同概念新變體（保證同一 `pool_cycle` 內不重複，且相鄰重試 `!= last_failed_variant_id`）。
*   **G3 — 時間分離雙語呈現**：所有題目與轉場使用建置期 Gemini API 預製之 `en-US` `.m4a` 音檔（1–4 具象詞、經 `ffmpeg atempo=0.85` 保音高調慢），搭配常駐 6–10 字台灣直式注音 `BpmfIVS` 字幕（動作框架不劇透英文目標詞）與自適應手部示範；以 `AudioBufferSourceNode.onended` 驅動字幕亮起，且音量為 0 時數學題仍可僅靠視覺完成作答。
*   **G4 — 刷臉預選輔助登入與非對稱專注力評鑑**：在區網 HTTPS（`mkcert` CA＋`openssl` 365 天葉憑證）或同機 `localhost` 下，由單一長駐 `spawn` 子行程執行免訓練 OpenCV（`YuNet`＋`SFace`）刷臉預選，逾 3.5 秒未命中、環境過暗、雙人入鏡或 Worker 異常時自動浮現大頭貼單鍵保底按鈕，不阻斷回合進入；並以 `MediaPipe FaceLandmarker`＋動態基準 `(yaw_0, pitch_0)`＋離散互動覆寫模型，在家長獨立分頁顯示 `0–100` 專注分數，在兒童端維持無即時數字、無鏡頭預覽與不顯示紅字警示。
*   **G5 — 跨平台瀏覽器與彈性限時控管**：以零 Node 建置之原生 ES Modules＋HTML/CSS＋SVG 與統一 `Pointer Events` 支援共用遊玩筆電、Android Chrome 與 iPadOS 標準 Safari；伺服器權威追蹤活躍計時（連續 `>60s` 無互動且未在席暫停扣秒），預設單輪 `600s`（10 分鐘，可調至 `1800s`）、雙人輪流冷卻 `600s`／單人獨玩護眼短休 `180s`、每人每日活躍配額 `1800s`（30 分鐘）與累計連線牆上硬上限 `2700s`（45 分鐘）。
*   **G6 — 保留 100 關五大數學主線與四科擴充架構**：採用不可變語意 ID 三層內容結構（`curriculum_graph` → `challenge_slot` → `variant_pool`）、外部可替換 `world_registry`（`world_registry/local/` 支援本機圖檔與 `names.json` 覆寫，所有英文語音僅使用職能代號以避免改名重錄）與 `LocalizedRichCue`，並於 Schema 預留 `clock_face_v1`。
*   **G7 — 家長可行動診斷與控制**：PIN 保護的 `/parent/status` 與 `/parent/enroll` 提供雙胞胎獨立分頁（不並排比較）、第一鎖首次正確率 vs 第二鎖平均／中位作答秒數（30s 異常值夾限）、專注狀態占比、連點／位置偏好警示、刷臉相似度稽核、憑證／音訊／相機健康燈號、單張紙娃娃頭像建檔（含 SVG 對位框、原臉／卡通化切換與微調預覽）、獨立刪除生物特徵與獨立刪除頭像按鈕，以及脫敏報表匯出。

### V1 試行量化成功指標（1–2 週觀察目標）

*   **無大人介入完成率**：單輪 10 分鐘內（扣除技術異常）無需家長協助排除卡關的比例 `≥ 80%`。
*   **第一鎖題意理解趨勢**：對比第 1–3 天與第 10–14 天，每位孩子在 S1–S4 的第一鎖首次正確率提升或穩定達 `≥ 75%`。
*   **第二鎖計算流暢度**：每位孩子於 10–20 加減題的第二鎖平均作答秒數（排除示範與音窗）呈下降趨勢且計算正確率 `≥ 80%`。
*   **登入與視覺穩定度**：正常室內光源下，刷臉 fallback 比例（非硬體停用）維持 `≤ 25%`；ML 斷路器觸發後主遊戲回合遺失率為 `0`。

--------------------------------------------------------------------------------

## Non-Goals

*   **NG1 — 不於 V1 交付第 6–100 關、國文科、公共輕聲或自我保護劇情**：V1 僅聚焦 5 關加減應用題＋1 個環保微漫畫。
*   **NG2 — 不列入錢幣、長度等未要求單元，亦不加入單題倒數計時器**。
*   **NG3 — 不於執行期呼叫 LLM 或於 V1 導入 `multi-agent-orch`**：V1 採 12 份確定性參數化模板建置期展開；第 6–20 關維持手工模板，`multi-agent-orch` 延至第 21 關起離線擴充。
*   **NG4 — 不自訓人臉 CNN、不使用 Haar/LBPH，亦不在客戶端瀏覽器執行 WASM/WebGL ML 或 WebRTC 串流**。
*   **NG5 — 不在兒童答題期間顯示即時鏡頭預覽、AR 戴帽、換裝入口、即時專注分數條、紅字警示或兄弟排名**：兒童僅於派任務、過關領獎與受限裝備櫃中檢視靜態紙娃娃頭像與已解鎖裝備；家長頁亦不並排比較兄弟數值。
*   **NG6 — 不打包原生 iOS/Android App、不採 iPadOS Standalone PWA 執行相機（避免 WebKit Bug `#215884` 冷啟動重問權限）、不啟用 HSTS**。
*   **NG7 — 不於公開倉庫寫入受版權保護之商業卡通名稱、角色、基地造型或官方圖片**：公開倉庫採原創貓貓救援隊（喵喵樹屋基地：米樂隊長＋波波／赤丸／橘寶／桃桃／芽芽）。
*   **NG8 — 不支援對外網公開存取、Node/Vite/TypeScript 前端建置鏈、麥克風口說辨識、Drag-Only 拖曳、Web Speech API、`.ogg` 音檔或 `<canvas>` 遊戲引擎**。

--------------------------------------------------------------------------------

## Open Questions

以下為尚待於**實機驗收與 1–2 週雙胞胎試玩**中量測校準之經驗假設（已配置於 `parent_settings` 可調參數，不阻斷實作）：

1. **異卵雙胞胎 `SFace` 實測分布**：現行預設 `SFACE_TOP1 = 0.43`、`SFACE_MARGIN = 0.10`（取註冊向量 Top-3 平均）屬經驗初值，需於兩位孩子日常／偏暗光源下實測分布並視誤認率調整。
2. **共用筆電螢幕開合角度對 `pitch_0` 的影響**：筆電螢幕每次調整仰角會改變前鏡頭俯仰基準，需確認「每次登入重取 `(yaw_0, pitch_0)`」是否足夠抵銷，或需加入中途重新校正提醒。
3. **ADHD 兒童對「音窗結束才亮注音」的耐心門檻**：需觀察英文語音播放完畢前注音維持暗態是否引發提前亂點；必要時調低 `atempo` 目標時長或縮短英文詞數。
4. **`BpmfGenSenRounded` 子集字型跨引擎渲染**：需於目標 Linux Chrome、Android Chrome 與 iPadOS Safari 透過 `/dev/font-audit` 實機確認直式注音破音字與行高無錯位。

--------------------------------------------------------------------------------

## Critical User Journeys (CUJs)

### CUJ 1: 跨平台裝置無人陪同刷臉登入、單機輪流與保底按鈕

*   **Given**: 伺服器已啟動並通過 `core_ready` 自檢；遊玩裝置已完成一次性家長配對（取得 `device_token` `HttpOnly` Cookie）。若開啟 M2，裝置已信任本機 Root CA（同機 `localhost` 免憑證）、預先允許站點相機權限，並依平台啟用防跳出鎖定（筆電隔離全螢幕 Profile／iPadOS 引導使用模式／Android 螢幕固定）；雙胞胎已完成 5–10 張註冊照向量建檔。
*   **When**: 孩子點擊全螢幕「開始救援任務」，依序執行 `await getUserMedia(..., audio: false)` → `AudioContext.resume()` → `if (navigator.audioSession) navigator.audioSession.type = 'playback'`（靜音 `<audio>` fallback），並面向喵喵救援隊掃描框 1–3 秒；同時前端以 `device_token` Cookie 預拉 `GET /api/v1/profiles` 備用清單。
*   **Then**:
    *   **刷臉命中**：2 秒內達 2/3 幀投票一致且通過 `SFACE_TOP1` 與 `SFACE_MARGIN` 雙重門檻、單人入鏡（`faces == 1`）時，隱藏相機預覽，檢查該 `profile_id` 未處於冷卻／日鎖且無其他裝置活躍租約後，透過 `device_token` 認證載入 `GET /api/v1/profiles/{profile_id}/avatar`，於確認卡顯示其靜態紙娃娃頭像與裝備（「歡迎〇〇隊長！點一下出發」），點擊呼叫 `POST /api/v1/sessions/start` 接續上次斷點。
    *   **逾時／異常保底**：超過 `3.5s` 未命中、暗光（`luma < 35`）、雙人入鏡（提示一次掃一人）、相機拒絕或 ML 斷路器開啟時，不顯示紅叉錯誤彈窗，自動浮現雙胞胎大頭貼單鍵按鈕（處於冷卻／單人短休／日鎖之頭像反灰標示「休息中」不可點，未鎖定者可直接點入輪流接手），記錄 `login_method = 'fallback_tap'`。登入掃描影像僅於記憶體推論後立即釋放。

### CUJ 2: 派任務過場、兩鎖推算、重試換新題與紙娃娃裝備解鎖

*   **Given**: 孩子已登入並載入關卡 `.m4a` 音檔（`AudioBuffer`）與 `BpmfSubset` 字型。
*   **When**: 進入關卡（例如 S2 10–20「一共有」湊十題或 S5 綜合 Boss 戰）→ 播放喵喵樹屋基地「米樂隊長」派任務過場 → 2–3 格救援貓分鏡（自適應節奏）→ 作答第一鎖（`+`／`-` 關係卡）與第二鎖（十格框／條狀圖數字卡）→ 答錯重試／充能支線／通關領獎。
*   **Then**:
    *   **自適應節奏**：該關卡當日首次進入播放完整 `3–5s` 派任務過場與 `4–6s` 手部示範（連錯 2 次後亦重播示範）；後續同構重試壓縮為 `1.0s` 提示動畫（旁置重播按鈕）。
    *   **事件驅動音畫分離**：播放英文短語音期間注音維持暗態，收到 `AudioBufferSourceNode.onended` 事件（或保底逾時 `max(1200ms, duration + 300ms)`）後靜音亮起 6–10 字直式注音動作框架字幕。
    *   **兩鎖與重試**：第一鎖未通過前隱藏數字選項；答對後展開視覺推算並記錄 `lock1_passed = true`（斷線重整不重做第一鎖）。答錯時鎖定輸入 `2.0s` 播放原題非懲罰 `closure_spec`（如正確分組柔和發亮與示範合併／劃除），再翻牌切換同概念新變體 `v2`（`v2 != v1`）。連錯 2 次於新同構題啟用 `L2` 視覺鷹架（直接標示湊十框虛線群組與關係提示）；`L2` 通過 `+1 recharge_charges`（滿 2 格觸發夥伴合力 `-1` 護甲、`assisted` 標記並**歸零** `recharge_charges`）。若進入 S5 診斷充電支線（`RECHARGE_SUBROUND`），獨立維護 `recharge_frame` 不覆寫外層 `boss_frame` 斷點。
    *   **通關與裝備櫃**：過關顯示米樂隊長任務完成回報，冪等寫入該關 `reward_part_ids` 至 `profiles.unlocked_parts_json`，切入 `REWARD_EQUIP` 提供 1 鍵穿戴（不消耗裝備櫃額度）。選關地圖之 `GEAR_LOCKER` 入口限制每輪限進 **1 次、單次 `≤ 60s`**（伺服器權威檢核 `locker_opened_at_ts`），到期自動返回地圖。

### CUJ 3: 非對稱專注力評鑑、活躍計時與雙人輪流／單人短休

*   **Given**: 裝置以 0.5 FPS 上傳低解析原始二進位 JPEG 至伺服器隔離視覺行程；活躍秒數與連線牆上秒數由後端 SQLite 權威追蹤。
*   **When**: (a) 孩子低頭看手指計算或近 `20s` 內有離散操作（`pointerup`／`keydown`，不含滑鼠被動移動 `mousemove`）；(b) 連續離席／偏離軸線達 `22s`（且距上次喚回 `≥ 105s`）；(c) 達單輪 `600s` 軟上限、每日活躍 `1800s` 配額或累計連線牆上 `2700s` 硬上限。
*   **Then**:
    *   情境 (a)：判定為 `ENGAGED` 或 `THINKING_DOWN`，不扣內部專注分；兒童端不顯示任何數字或警告。
    *   情境 (b)：經 `12s` EMA 平滑確認後，由下一次 `heartbeat` 唯一權威下發 `nudge_ready = true`，觸發救援貓一次故事化喚回（`"Ready, Captain?"`／`「隊長，再聽一次題目嗎？」`）。連續 `> 60s` 無離散互動且非專注狀態時暫停扣除 `active_seconds_used` 與 `turn_active_seconds`（仍累加 `wall_seconds_used`）。
    *   情境 (c)：單輪剩 `120s` 或當日剩 `300s` 切入 `TWILIGHT`（樹屋基地黃昏、禁開新關）；到點進入 `GRACE`（上限 `90s` 完成最後一題並原子保存）。結算後若僅達單輪上限且當日仍有餘額：若**另一位兄弟尚有當日餘額**，該童進入 `TURN_COOLDOWN`（`600s`），退回登入介面供兄弟接手；若**僅單人可玩（另一兄弟請假或已滿日限）**，該童改入 `SINGLE_REST`（`180s` 短暫伸展護眼休息）避免無大人介入死鎖。滿日限則鎖定至設定時區（預設 `Asia/Taipei`）隔日 `00:00`。

### CUJ 4: 首次部署建檔、家長前置設定與 `/parent/status` 雙軌診斷

*   **Given**: 首次啟動透過 `app/db/seed.py` 建立兩位兄弟預設 `profiles` 與 `parent_settings` 初始值；家長透過 `PARENT_PIN_INITIAL`（或首次設定頁）完成慢雜湊 PIN 建置（忘記時可於本機執行 `python -m app.cli reset-pin`）。
*   **When**: 家長於瀏覽器開啟 `/parent/enroll`（輸入 PIN 取得 15 分鐘 `HttpOnly` Cookie），為新裝置產生一次性配對碼並完成裝置綁定；逐張拍攝 5–10 張註冊照（前端自動縮放為 `≤ 480×480`、`≤ 100 KB` JPEG 逐次 POST）；並於紙娃娃頭像區對齊 SVG 頭盔／護目鏡輪廓框拍取 1 張正面頭像（可切換 `cartoon`／`original` 與微調錨點）。課後於 `/parent/status` 獨立分頁檢視報告。
*   **Then**:
    *   `/parent/status` 分頁獨立顯示各童的「第一鎖首次正確率」、「第二鎖平均／中位作答秒數（30s 夾限）」、「0–100 專注分數與狀態占比」、「連點／位置偏好警示」、刷臉 `top1_cosine`/`margin` 分布，以及憑證剩餘天數（`< 30` 天黃／紅燈）、相機／音訊／Worker 狀態。
    *   家長可分別執行：**一鍵刪除生物特徵**（清空 `biometrics.db`、`wal_checkpoint(TRUNCATE)`、`VACUUM`、清除校準圖與遙測臉部欄位，保留紙娃娃頭像）、**一鍵刪除單童頭像**（刪除 `data/avatars/<profile_id>.webp` 並重設 `default_partner`，退回預設救援貓），或**一鍵全部清除**；亦可一鍵切換 `VISION_ENABLED` 與匯出脫敏報表（預設排除 PIN 雜湊、`device_token_hash` 與生物特徵）。

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. 系統整體拓撲與資料流

```mermaid
flowchart TB
  subgraph Build["離線建置期 CLI（不進入執行期）"]
    TPL["content_src/ (curriculum_v1 + 12 Math + 1 Eco JSON)"] --> BP["tools/build_pack.py"]
    WRSRC["world_registry/ (7 JSON + SVG/WebP/SFX)"] --> BP
    BP --> VAL["expand_and_validate.py (4-Way + Callsign Linter)"]
    BP --> FONT["compile_bpmf_font.py (BpmfGenSenRounded + IVS)"]
    BP --> TTS["build_audio_gemini.py (1.0x -> ffmpeg atempo=0.85)"]
    TTS --> AM["audio_manifest.json + build_cache/tts/"]
    VAL --> PACK["content_packs/vX.Y.Z/ (manifest.json + hashed assets)"]
    FONT --> PACK
    AM --> PACK
  end

  subgraph Client["跨平台區網瀏覽器（零 Node 編譯鏈）"]
    UI["Native ES Modules + HTML/CSS + SVG (ui_workspace.js)"]
    FSM["Two-Layer FSM + Pointer Events + Web Audio AudioBuffer"]
    CAM["1px <video muted playsinline> -> reused <canvas> (0.5 FPS <=100KB)"]
    UI --- FSM
    UI --- CAM
  end

  subgraph Server["家長 Linux 筆電單機 FastAPI（Uvicorn TLS 或 localhost）"]
    M1["M1 Core Routes & Services\n(auth / quota / encounter / avatar / telemetry / preflight)"]
    M2["M2 Vision Supervisor\n(priority maxlen=1 mailbox + Watchdog + AttentionEngine)"]
    M1 --- M2
  end

  subgraph Storage["本機持久化（chmod 600, .gitignore 排除）"]
    LDB[("data/learning.db (WAL, 10 tables)\nDaily Online Backup (14 snapshots)")]
    BDB[("data/biometrics.db (WAL, 1 table)\nExcluded from backups")]
    AV[("data/avatars/<id>.webp\n<=1 static portrait/twin, excluded from backups")]
    WLOC["world_registry/local/ (optional override)\nServed at /world-assets/?v=<sha8>"]
  end

  subgraph Workers["隔離子行程（spawn, 單核執行緒鎖定）"]
    WK["Single Resident ML Worker (max_workers=1)\nYuNet + SFace + MediaPipe FaceLandmarker (RAM-only)"]
    EH["One-Time Enroll / Portrait Helper\n(short-lived, never blocks 0.5 FPS worker)"]
  end

  PACK -->|"/assets/<ver>/ (immutable)"| UI
  WLOC -->|"/world-assets/?v=<sha8>"| UI
  UI -->|"HTTPS REST JSON + HttpOnly Cookies"| M1
  CAM -->|"Raw application/octet-stream <=100KB"| M2
  M1 --> LDB
  M1 --> AV
  M2 <-->|"Pipe + 1.0s timeout + terminate/respawn"| WK
  M1 -.->|"enroll / avatar upload only"| EH
  EH --> BDB
  EH --> AV
```

### 2. 核心子系統設計

#### 2.1 三層內容包與 `world_registry` 邊界分離
- **不可變教學內容包（`/assets/<pack_version>/<file>`）**：`content_packs/vX.Y.Z/` 內含 `manifest.json`（記錄 `content_schema_version`、`pack_version` 與全部檔案 SHA-256）、`curriculum_graph.json`、`slots/`、`pools/`、`audio_manifest.json` 與雜湊音檔／字型檔。更新與回滾透過原子切換 `content_packs/active_pack.json` 完成；進行中 Session 鎖定其 `content_pack_version` 直到該關結束或新開 Session。
- **三層契約**：
  1. `curriculum_graph`：以不可變語意 `stage_id`（如 `stg_math_add20_002`）定義拓撲與關卡解鎖條件。
  2. `challenge_slot`：`{ slot_id, stage_id, slot_kind ("drill"|"boss_armor"|"story_beat"|"diagnostic_recharge"), subject_id, concept_id, interaction_type ("two_lock_math_v1"|"micro_comic_v1"|"clock_face_v1"), pool_ref, recharge_pool_ref?, boss_damage_weight }`（`clock_face_v1` 僅保留於 Schema 型別定義，V1 不啟用）。
  3. `variant_pool`：每數學槽位 `K >= 4` 題（受限數域依 `ConceptContract.min_pool_k` 定義）。單一 `two_lock_math_v1` 變體 JSON 核心範例：
     ```json
     {
       "variant_id": "v_add20_001",
       "pool_id": "pool_math_add20_altogether",
       "active": true,
       "canonical_signature": ["add", [7, 8]],
       "layout_frame": "ten_frame_merge_v1",
       "story_panels": [
         {
           "partner_id": "patrol_blue",
           "item_id": "treat",
           "count": 8,
           "cue": {
             "cue_role": "narration",
             "audio": { "asset_id": "aud_a1b2c3", "locale": "en-US" },
             "transcript": {
               "en": "Eight treats here.",
               "zh_tw": { "plain": "這裡有8個餅乾", "ivs": "這...8個餅乾" }
             },
             "zh_display_mode": "ivs_required"
           }
         }
       ],
       "payload": {
         "op": "add", "operands": [8, 7], "answer": 15,
         "lock1_options": ["add", "sub"], "lock1_answer": "add",
         "lock2_options": [13, 14, 15, 16], "lock2_answer": 15,
         "visual_groups": [8, 7],
         "en_text": "8 treats and 7 treats altogether.",
         "zh_tw": "一共有幾個餅乾？"
       }
     }
     ```
     - **`canonical_signature` 規則**：加法（`add`）operands 排序正規化（`[7,8]` 與 `[8,7]` 視為同簽章）；減法與比較（`sub`, `cmp_diff`）保留順序。
     - **`layout_frame` 枚舉**：`ten_frame_single_v1`、`ten_frame_merge_v1`、`ten_frame_take_v1`、`bar_compare_v1`。
- **世界皮膚路由（`/world-assets/<file>?v=<startup_sha8>`）**：與 `content_packs/` SHA-256 校驗分離。伺服器啟動時讀取 `world_registry/` 並疊加 `.gitignore` 排除之 `world_registry/local/`（圖檔與 `names.json`），計算整合雜湊作為 query `?v=`，家長本機替換角色圖檔或中文名稱**無需重跑 `build_pack.py`**。
  - **6 位原創角色**（`characters.json`）：米樂隊長 `captain_milo`（總部指揮官）、波波 `patrol_blue`（偵探藍貓／巡邏／S2 `hat_patrol_blue`）、赤丸 `fire_red`（消防紅貓／救援／S3 `goggles_fire_red`）、橘寶 `builder_yellow`（建築黃貓／S1 與 S5 客串應援，S6+ 主場）、桃桃 `sky_pink`（氣象粉貓／S1 與 S5 客串應援，S6+ 主場）、芽芽 `eco_green`（環保綠貓／S4 回收微漫畫與 `vest_eco_green`+`cape_eco_green`）。S5 獎勵為 `hat_gold_captain`+`frame_rescue_cruiser`，S1 獎勵為 `badge_rookie`。
  - **`LocalNameOverrides`（`names.json`）**：`{ "characters": { "patrol_blue": { "display_name": "...", "zh_ivs": "..." } }, "hq_name": "..." }`。啟動時逐字驗證覆寫字元皆存在於目前 `BpmfSubset` cmap；若缺字則記錄警告並退回預設原創名稱，避免方框缺字（tofu）。
  - **紙娃娃 `avatar_anchor_json` 座標格式**：統一使用正規化區間 `[0, 1]`：`{ "cx": 0.50, "cy": 0.48, "scale": 1.0, "rot_deg": 0.0 }`（`cx`/`cy` 為雙眼中心相對裁切方形邊長比例、`scale` 介於 `[0.6, 1.5]`、`rot_deg` 介於 `[-20, 20]`）。
  - **`LocalizedRichCue`**：支援未來國文科 `zh-TW` 語音擴充；V1 數學與品德強制 `en-US` 語音＋`ivs_required` 字幕。

#### 2.2 離線建置管線（四向驗證、`BpmfIVS`、Gemini AOT TTS）
- **四向一致性驗證閘門（`tools/expand_and_validate.py`）**：
  1. **明確算術與邊界檢查**（禁用 `eval`）：重算解答、驗證無意外進退位（依模板 `allow_carry`/`allow_borrow`）、誘答項非負且唯一。
  2. **池內唯一性與英文文法檢查**：`canonical_signature` 池內唯一；驗證單複數（例如 `"1 treat"` vs `"2 treats"`）；**Role-Callsign Linter** 斷言所有模板（`math_s1_01`–`math_s5_02` 與 `mission_dispatch.json`）之 `en_text` 皆不含可覆寫角色專有名詞（僅使用 `"Captain calling!"`、`"Patrol Cat, go!"`、`"Fire Cat, go!"`、`"Eco Cat, go!"` 等職能代號）。
  3. **四向數值一致斷言**：交叉解析 **(a) `payload` 運算數與結果、(b) `en_text` 英文數字詞、(c) `zh_tw` 數字、(d) `visual_groups` 物件總數**，確認四者一致。
  4. **Boss 護甲收斂檢查**：以有限狀態測試驗證 `boss_hp_max = 4` 在純獨立與純 `L2` 輔助兩種極端路徑下皆能收斂至 `hp = 0`，無不可達狀態。
- **`BpmfIVS` 編譯與字型子集（`tools/compile_bpmf_font.py`）**：
  - V1 鎖定單一底字型 **`BpmfGenSenRounded-Regular.ttf`**（CSS `font-family: "BpmfSubset"`），存放於 `content_src/fonts/`（由 `scripts/fetch_assets.py` 下載並校驗 SHA-256）。
  - **正確 IVS 碼點對映規則**：使用由 `ButTaiwan/bpmfvs` 釋出之讀音索引產生的 `content_src/dict/bpmfvs_map.json`（格式：`{ "<char>": { "<bpmf>": "<ivs_hex_or_null>" } }`）：
    - 預設第 1 讀音：**不加任何 IVS**（驗證存在於 `cmap` Format 4／Format 12）。
    - `U+E01E0`：**專用於隱藏注音**，嚴禁指派給第 1 讀音。
    - 第 2–6 破音讀音：**`U+E01E1`–`U+E01E5`**（驗證 `(base_cp, ivs_cp)` 存在於 `cmap` Format 14 `uvsDict`）。
  - 破音檢查採 **國小二年級易混破音字監視表**（`content_src/dict/polyphone_watchlist.json`，例如 `數`、`還`、`重`、`長`、`看`、`分`、`少`、`好`、`地`、`行`），未標註即回報錯誤並中止編譯，避免對 `一`、`不`、`的`、`了` 等常規字產生誤報。
  - 可見字數 `[6, 10]` 僅計算漢字與阿拉伯數字（排除 IVS 碼點、標點符號與空白）。子集化呼叫 Python `subprocess` 陣列傳入 `pyftsubset`（`--retain-all-variation-sequences`、`--unicodes=...`、`--layout-features=*`、`--flavor=woff2`），基礎字表置於 `content_src/dict/base_charset_tw_g2.txt`。
- **Gemini API 離線 AOT TTS（`tools/build_audio_gemini.py`）**：
  - 動態自環境變數讀取 `GEMINI_API_KEY_FILE`（指向 `~/keys/` 內檔案）、`GEMINI_TTS_MODEL`、`GEMINI_TTS_VOICE` 與 `PROMPT_TEMPLATE_VERSION`；支援 `--mock-silence` 離線模式產出等長靜音 `.m4a` 供無金鑰開發與 CI 測試。
  - 呼叫 `google-genai` `generate_content`（設定 `response_modalities=["AUDIO"]` 與 `speech_config`），以自然 **`1.0×` 語速**生成（不使用不存在之數值 `speed` API 參數）；讀取 `inline_data.data`（24 kHz mono 16-bit WAV／PCM），遇 HTTP 429／5xx 執行指數退避重試（最多 4 次）。
  - 快取目錄固定於 `build_cache/tts/`（列於 `.gitignore`），快取鍵為 `sha256(normalized_en_text + "|" + GEMINI_TTS_MODEL + "|" + GEMINI_TTS_VOICE + "|" + PROMPT_TEMPLATE_VERSION + "|atempo=0.85")`。
  - 經 `ffmpeg` 確定性後處理為單聲道 AAC-LC `.m4a`：`atempo=0.85`、`silenceremove`、`loudnorm=I=-16:TP=-1.5:LRA=11`、`-ar 48000 -ac 1 -c:a aac -profile:a aac_low -b:a 64k -movflags +faststart`。
  - 以 `ffprobe` 驗證每檔非空且時長落於 `[0.4s, 6.0s]`，寫入 `audio_manifest.json`（含 `duration_ms` 與 `human_verified`）；`--strict` 發布旗標下若 `human_verified == false` 則警告或依參數阻斷，CI/`--mock-silence` 下僅驗證檔案結構。

#### 2.3 後端資料模型（拆分雙 SQLite WAL）與核心規則
- **雙資料庫隔離策略**（皆 `PRAGMA journal_mode=WAL; synchronous=NORMAL; foreign_keys=ON; busy_timeout=5000; chmod 600`）：
  - **`data/learning.db`（10 張表，納入每日 Online Backup 14 份快照）**：
    1. `profiles(profile_id PK, display_name, theme_color, partner_id, avatar_photo_path NULL, avatar_style TEXT CHECK(avatar_style IN ('cartoon','original','default_partner')), avatar_anchor_json NULL, equipped_parts_json, unlocked_parts_json, created_at)`
    2. `devices(device_id PK, device_token_hash, preferred_profile_id NULL, ua_family, last_seen_at, created_at)`
    3. `sessions(session_id PK, session_token_hash, profile_id FK, device_id FK, content_pack_version, status TEXT CHECK(status IN ('active','ended','expired')), baseline_yaw NULL, baseline_pitch NULL, last_heartbeat_ts, lease_expires_at, created_at)`（單帳號單活躍 Session 租約 TTL = `45s`，到期自動釋放崩潰分頁；並於開啟時鎖定 `content_pack_version`）
    4. `attempt_receipts(attempt_id PK, session_id FK, profile_id FK, turn_seq, response_json, created_at)`（保留最近 7 天，支援網路重送同 `attempt_id` 精確重放原始回應）
    5. `daily_usage_ledger(profile_id, local_date, turn_index INT DEFAULT 0, active_seconds_used INT DEFAULT 0, wall_seconds_used INT DEFAULT 0, turn_active_seconds INT DEFAULT 0, locker_visits_this_turn INT DEFAULT 0, locker_opened_at_ts NULL, turn_cooldown_until_ts NULL, daily_locked_until_ts NULL, status TEXT CHECK(status IN ('active','twilight','grace','turn_cooldown','single_rest','daily_locked')), PRIMARY KEY(profile_id, local_date))`
    6. `active_encounter_checkpoint(profile_id PK, checkpoint_schema_version, content_pack_version, stage_id, phase, boss_hp_current, boss_hp_max, recharge_charges, boss_frame_json, recharge_frame_json NULL, last_turn_seq, updated_at)`
       - `boss_frame_json`：`{ slot_id, active_variant_id, current_lock_step (1|2), lock1_passed, last_served_variant_id, last_failed_variant_id, consecutive_misses }`
    7. `variant_exposure(profile_id, pool_id, variant_id, seen_count, pool_cycle, last_seen_seq, last_outcome, PRIMARY KEY(profile_id, pool_id, variant_id))`（單調遞增 `last_seen_seq` 避免同毫秒排序平手）
    8. `stage_progress(profile_id, stage_id, status TEXT CHECK(status IN ('locked','available','in_progress','cleared')), stars INT CHECK(stars BETWEEN 0 AND 3), independent_rate REAL, cleared_at NULL, updated_at, PRIMARY KEY(profile_id, stage_id))`（給星規則：通關 1★、獨立率 `>= 0.75` 為 2★、`>= 0.90` 為 3★）
    9. `telemetry_events(event_uuid PK, ts_ms, profile_id NULL, device_id, session_id NULL, content_version, stage_id NULL, slot_id NULL, variant_id NULL, event_type, payload_json)`（預設 TTL `60` 天；`event_type` 明確枚舉：`face_scan_audit`, `attempt_lock1`, `attempt_lock2`, `rapid_tap_burst`, `position_bias`, `attention_summary`, `client_health`）
    10. `parent_settings(key PK, value_json)`（內含 `pin_hash_scrypt`、`pin_failed_attempts`、`pin_locked_until_ts`、`vision_enabled`、`calibration_mode_until_ts`、`timezone` 預設 `"Asia/Taipei"`、`turn_soft_cap_seconds=600`、`turn_cooldown_seconds=600`、`single_child_rest_seconds=180`、`daily_active_quota_seconds=1800`、`daily_wall_cap_seconds=2700`、`sface_top1_threshold=0.43`、`sface_margin_threshold=0.10`、`telemetry_ttl_days=60`）
  - **`data/biometrics.db`（1 張表，明確排除於 14 份備份外）**：
    11. `face_embeddings(embedding_id PK, profile_id, vector_blob_512b, lighting_tag, created_at)`
  - 備份與清理觸發點：**伺服器啟動檢查當日尚未備份時**、**兩位孩子當日皆達 `daily_locked` 時**與 **graceful shutdown 時**執行 `learning.db` Online Backup API 與 `wal_checkpoint(TRUNCATE)`，並清理超過 `telemetry_ttl_days` 的舊遙測與過期 `attempt_receipts`。
- **Shuffle-Bag 與避碰演算法**：依 `SHA-256(profile_id | stage_id | slot_id | pool_cycle)` 洗牌 `active=true` 題池；`pool_cycle == 0` 時，**後開始者（依 `variant_exposure` 紀錄判斷）若首題與另一位兄弟首題相同，確定性交換 index 0 與 index 1**；跨輪耗盡遞增 `pool_cycle` 並排除 `last_served_variant_id`。選項依 `attempt_id` 獨立洗牌。升／降版若找不到舊 `active_variant_id`，觸發 Missing-ID Fallback 保留 `boss_hp_current` 重抽有效變體。
- **`L0` / `L2` 視覺鷹架、`closure_spec` 與 `RECHARGE_SUBROUND` 規則**：
  - **`L0`**：僅顯示題幹分鏡、關係卡與標準十格框／條狀圖。
  - **`L2`**（於同一槽位連錯 2 次後在下一個新同構變體啟用）：Lock 1 以柔和外框提示動詞物件動畫（合併 vs 劃除），Lock 2 預先標記十格框湊十／拆十虛線分組並保留關係提示，協助理解而不直接給答案。若於 `L2` 再連錯 3 次，觸發一次分步高亮引導（引導點擊完成並記 `guided_completion`，不卡關）。
  - **`closure_spec`**（答錯後 `2.0s` 非懲罰收束）：`{ mode: "merge_demo"|"take_demo"|"compare_demo", highlight_groups, duration_ms: 2000 }`。
  - **`RECHARGE_SUBROUND`**（僅於 S5 `boss_armor` 槽位啟用）：當累積 `L2` 通過取得 `recharge_charges == 1` 或連續錯過 2 次時，切換 1–2 題較低階 `recharge_pool_ref`（例如 10 以內同結構暖身題），支線答錯同樣換同構題不影響 `boss_frame`；完成支線後攜帶 `recharge_charges` 返回原 `boss_frame`。**滿 2 格 `recharge_charges` 自動觸發夥伴合力 `-1` 護甲（標記 `assisted`）並將 `recharge_charges` 歸零。**
- **活躍計時與跨日規則**：
  - 心跳間隔 `15s`，後端計費增量嚴格以伺服器時鐘夾限：`delta = clamp(now - session.last_heartbeat_ts, 0, 30)`。
  - 當「`last_touch_age_sec <= 20`（僅 `pointerup`／`keydown`，不含滑鼠 `mousemove`）或 `attention_engine` 狀態為 `ENGAGED | THINKING_DOWN`」時累加 `active_seconds_used`、`turn_active_seconds` 與 `wall_seconds_used`；連續 `> 60s` 無互動且非專注則僅累加 `wall_seconds_used`（定義為活躍 Session 開啟期間累計連線牆上時間）。
  - 進入新輪次時（`turn_cooldown`／`single_rest` 屆滿並新開 Session），`turn_index += 1`、`turn_active_seconds = 0`、`locker_visits_this_turn = 0`、`locker_opened_at_ts = NULL`。跨午夜（依 `parent_settings.timezone` 換算 `local_date`）立即結算舊日帳本並開立新日帳本，舊輪次冷卻不跨日阻擋。
- **學習診斷與盲猜指標口徑**：
  - 第一鎖首次正確率：僅計 `is_first_attempt = true` 之 `attempt_lock1`。
  - 第二鎖平均／中位作答秒數：僅計 `attempt_lock2` 扣除示範／音窗／`SIGNAL_LOST` 後的耗時，單題上限夾限 `30s`。
  - `rapid_tap_burst`：3 秒內連續觸發 `≥ 4` 次點擊；`position_bias`：連續 5 題第一次點擊同一選項索引。

#### 2.4 跨平台零編譯前端架構（兩層 FSM＋`ui_workspace.js`）
- **雙層狀態機（`web/js/state_machine.js`）**：
  - **頂層 6 狀態**（由伺服器回應 `ui_phase` 驅動）：`LOGIN` / `STAGE_MAP` / `GEAR_LOCKER` / `ENCOUNTER` / `REWARD_EQUIP` / `LOCKED`。
  - **局部子相位**：
    - `LOGIN`：`SCAN` → `CONFIRM` / `FALLBACK_TAP`
    - `ENCOUNTER`：`DISPATCH` → `HAND_DEMO` → `EN_AUDIO_WIN` → `SUBTITLE_REVEAL` → `LOCK1_RELATION` → `LOCK2_TENFRAME`（或 `ECO_COMIC` 對應 `micro_comic_v1`）→ `CLOSURE_DEMO` → `CARD_FLIP_SWAP` → `BOSS_PAYOFF`（含 `RECHARGE_SUBROUND` 徽章）
    - `LOCKED`：明確依後端狀態區分 `TWILIGHT_BANNER`、`GRACE_FINAL_ITEM`、`TURN_COOLDOWN`（返回 `LOGIN` 供兄弟接手）、`SINGLE_REST`（`180s` 倒數提示後可續玩）、`DAILY_LOCKED`（顯示晚安畫面至隔日）。
- **入口模組與防護（`web/js/ui_workspace.js`）**：統一掛載 `state_machine.js`、`media_controller.js`、`api_client.js` 與 11 個 UI 元件；管理 `Pointer Events`（目標 `≥ 64×64px`、間距 `≥ 16px`、`touch-action: manipulation`、`-webkit-user-select: none`、換題 `400ms` 防誤觸、`1.2s` 連點冷卻）、鍵盤快捷鍵（`1`–`4` 僅於作答階段、`Space` 僅於可重播語音階段）、`ENCOUNTER` 期間 `beforeunload` 防誤關保護，以及 `await document.fonts.load('1em BpmfSubset')`。
- **零建置防快取漂移**：FastAPI 回傳 `web/index.html` 時替換 `{{BPMF_FONT_HREF}}`（指向目前雜湊 `.woff2` 檔供 `<link rel="preload">`）與 `?v={{APP_VERSION}}`（掛載於所有 ES Modules／CSS），所有 `.html/.js/.css` 回傳 `Cache-Control: no-cache`（不破壞靜態音檔 `206 Partial Content` 與 `Content-Range`）。
- **媒體與紙娃娃（`media_controller.js` & `paper_doll_svg.js`）**：
  - 嚴格初始化順序：`getUserMedia({ video: { facingMode: 'user', width: { ideal: 480, max: 640 }, height: { ideal: 360, max: 480 }, frameRate: { ideal: 10, max: 15 } }, audio: false })` → `AudioContext.resume()` → `if (navigator.audioSession) navigator.audioSession.type = 'playback'`。單檔 `decodeAudioData` 失敗靜默退化為純視覺解題並上報 `client_health`。
  - 紙娃娃 `<svg>` 固定 **7 層 Z-order**：`vehicle_frame` → `cape_back` → `uniform_body` → **`face_portrait`（`<image clip-path>`，經 `avatar_anchor_json` 定位）** → `eyewear` → `headgear` → `chest_badge`。頭像 404 時退回預設救援貓 SVG。

#### 2.5 隔離視覺子行程與獨立建檔輔助（`app/vision/`）
- **單一長駐 Supervisor（`app/vision/manager.py` & `worker.py`，`max_workers = 1`）**：
  - 僅在 `VISION_ENABLED=true` 啟動 **1 個 `multiprocessing.Process(mp_context=get_context("spawn"))`**，透過 `Pipe` 通訊，import OpenCV／MediaPipe 前鎖定 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`、`MKL_NUM_THREADS=1`、`cv2.setNumThreads(1)`。
  - 主行程持有 **雙優先權覆寫信箱**（`face_scan` 優先 > `attention_frame`，每 `device_id` `maxlen=1` drop-oldest）與 **Watchdog**：單次推論逾時 `1.0s`，連續 3 次逾時或 BrokenPipe 時執行 `terminate()` → `join(2.0)` → `kill()` 強制中斷卡死 C++ 呼叫，開啟斷路器 `retry_after_sec = 30`；冷卻期後採 `Half-Open` 單幀探測並重新暖機模型。
  - **狀態全部駐留主行程（`attention_engine.py`）**：2 秒 2/3 幀登入投票、12 秒 EMA、離席計時、`nudge_cooldown` 以及僅在家長開啟校準模式（`calibration_mode_until_ts > now`，TTL `≤ 60s`）時產出的單幀標註圖（`render_overlay: bool = False` 預設關閉，省下日常 IPC 編碼成本）。
- **鎖定常數與 `0–100` 專注分數公式**：
  - 刷臉：`SFACE_TOP1 = 0.43`（計算目標與該童 5–10 筆註冊向量之 **Top-3 余弦平均值**）、`SFACE_MARGIN = 0.10`、`faces == 1`。
  - 專注：`TOUCH_OVERRIDE_SEC = 20`（僅離散 `pointerup`/`keydown`）、`LUMA_MIN = 35`、`YAW_OFF_AXIS_DEG = 42.0`、`Δpitch < -12.0°`（MediaPipe 4×4 矩陣依標準 Y-up 右手座標系提取 pitch，負值為低頭俯視）判 `THINKING_DOWN`、`NUDGE_AWAY_SEC = 22`、`NUDGE_COOLDOWN_SEC = 105`。
  - `ATTENTION_STATES`：`ENGAGED (100)`、`THINKING_DOWN (100)`、`OFF_AXIS (30)`、`AWAY (0)`、`SIGNAL_LOST`（不更新分數亦不計入分母）。
  - EMA 公式：`score_t = round(0.25 * state_score + 0.75 * score_{t-1})`（起始值 `100`）。`nudge_ready` **僅由 `POST /api/v1/sessions/{id}/heartbeat` 統一權威下發**（`vision/frame` 只更新主行程狀態，不直接回傳喚回觸發）。
- **建檔期一次性輔助（`app/vision/enroll_helper.py` — 與 0.5 FPS 即時 Worker 完全分離）**：
  - 不佔用即時 `0.5 FPS` Worker 槽位，避免建檔 CPU 競爭擊穿課中 `1.0s` 逾時。
  - 前端 `/parent/enroll` 提供 **SVG 頭盔／護目鏡半透明輪廓對位框**（M1／M2 體驗一致），先縮放為 `≤ 480×480` JPEG（`≤ 100 KB`）再逐張上傳。
  - 上傳流程嚴格順序：串流位元組上限計數（`<= 100 KB`，防 chunked 繞過）→ JPEG/PNG/WebP magic bytes 驗證 → 像素上限 `4 MP`（防 decompression bomb）→ **`PIL.ImageOps.exif_transpose()` 先轉正** → 若 `VISION_ENABLED=true` 選配套用 OpenCV `bilateralFilter(d=7, sigmaColor=50, sigmaSpace=50)` 卡通化（否則 M1 使用 Pillow 居中裁切＋前端輕量 SVG/CSS 濾鏡）→ 剝除 EXIF 寫入 `data/avatars/<profile_id>.webp`（`chmod 600`）。

### 3. 頁面路由與 API 介面合約

#### 3.1 頁面路由表（History API Fallback 排除 `/api/*`）

| 路徑 | 認證 | 對應靜態檔案 |
| --- | --- | --- |
| `/`、`/stage/*` | 公開（載入後由 JS 檢驗 `device_token` Cookie） | `web/index.html`（動態注入 `{{BPMF_FONT_HREF}}` 與 `?v={{APP_VERSION}}`） |
| `/parent/*`（`/parent/status`、`/parent/enroll`） | 公開 HTML 殼（API 層強制 PIN Cookie） | `web/parent.html` |
| `/dev/font-audit` | Parent PIN Cookie | `web/font_audit.html` |
| `/api/*`（未匹配） | — | `404 JSON`（絕不回傳 `index.html`） |

#### 3.2 REST API 介面合約（`HttpOnly; SameSite=Lax` Cookie 傳遞；HTTPS 下加 `Secure`）

| 端點 | 認證 | 負載與回應摘要 |
| --- | --- | --- |
| `GET /healthz` | 公開（LAN） | `{ core_ready, vision_ready, active_pack_version, tls_cert_days_remaining (int \| null) }`（`localhost` 無 TLS 時回 `null` 不告警） |
| `POST /api/v1/auth/pair-device` | 一次性配對碼 | `{ pair_code, ua_family }` → 核發 `device_token` `HttpOnly` Cookie 並寫入 `devices` |
| `GET /api/v1/profiles` | Device Cookie | 回傳兩兄弟 `{ profile_id, display_name, theme_color, partner_id, avatar_style, avatar_url, status, rest_remaining_sec }`（保底按鈕資料） |
| `GET /api/v1/profiles/{profile_id}/avatar` | Device / PIN Cookie | 串流 `data/avatars/<profile_id>.webp`（`Cache-Control: private, no-store`）；未建檔回 `404` 退回預設救援貓 SVG |
| `POST /api/v1/auth/face-scan` | Device Cookie | Raw `application/octet-stream`（`<= 100 KB` 串流檢查）→ `{ decision ("match"\|"ambiguous"\|"no_face"\|"multi_face"\|"dark"\|"unavailable"), matched_profile_id?, top1_cosine, margin, faces_count, baseline_yaw?, baseline_pitch?, luma }` |
| `POST /api/v1/sessions/start` | Device Cookie | `{ profile_id, login_method, baseline_yaw?, baseline_pitch? }` → `{ session_id, ui_phase, checkpoint, stage_manifest, quota }`（設定 `session_token` Cookie，驗證單一活躍租約） |
| `POST /api/v1/sessions/{id}/end` | Session Cookie | 主動結束當前 Session 並釋放租約 |
| `POST /api/v1/sessions/{id}/heartbeat` | Session Cookie | `{ last_touch_age_sec, client_state }` → `{ active_remaining_sec, turn_remaining_sec, wall_remaining_sec, ui_phase, ledger_status, nudge_ready }`（`nudge_ready` 唯一權威） |
| `POST /api/v1/sessions/{id}/locker/{enter\|exit}` | Session Cookie | 檢核／記錄每輪 1 次、單次 `<= 60s` 裝備櫃狀態 |
| `POST /api/v1/encounters/attempt` | Session Cookie | `{ attempt_id, turn_seq, stage_id, slot_id, variant_id, lock_step (1\|2\|null), answer_payload, latency_ms }`（`micro_comic_v1` `lock_step=null`）→ `{ is_correct, boss_hp_current, recharge_charges, closure_spec?, next_variant?, stage_cleared, newly_unlocked_parts?, ui_phase }`（查 `attempt_receipts` 冪等重放） |
| `PUT /api/v1/profiles/{profile_id}/equipment` | Session Cookie | `{ equipped_parts, source ("reward_equip"\|"gear_locker") }` → 強制驗證 `session.profile_id == path.profile_id`、裝備已解鎖且 `gear_locker` 處於有效時窗 |
| `POST /api/v1/vision/frame` | Session Cookie | Raw `application/octet-stream`（`<= 100 KB`）+ query `game_phase`, `last_touch_age_sec` → `{ ml_available, attention_state, retry_after_sec? }` |
| `POST /api/v1/telemetry/batch` | Session Cookie | 批次寫入 `client_health`／`rapid_tap_burst`／`position_bias` |
| `POST /api/v1/parent/login` | 公開（PIN 節流） | `{ pin }` → 驗證 `scrypt` 雜湊（連錯 5 次鎖 60s），核發 15 分鐘 `parent_session` `HttpOnly` Cookie |
| `POST /api/v1/parent/logout` | Parent Cookie | 清除家長 Session Cookie |
| `POST /api/v1/parent/devices/pair-code` | Parent Cookie | 產生 5 分鐘有效之 6 位數裝置配對碼 |
| `GET /api/v1/parent/settings` | Parent Cookie | 回傳目前可調設定（不含 PIN 雜湊） |
| `POST /api/v1/parent/settings` | Parent Cookie | 切換 `vision_enabled`、調整單輪上限、開啟／關閉校準模式（TTL `<= 60s`）、解鎖加時、更新 `timezone` 與 `SFace` 門檻 |
| `GET /api/v1/parent/overview` | Parent Cookie | 雙胞胎獨立分頁診斷資料、刷臉 `top1`/`margin` 分布、硬體／憑證健康燈號 |
| `POST /api/v1/parent/enroll/{profile_id}` | Parent Cookie | **單張** raw `application/octet-stream`（`<= 100 KB`）+ query `lighting_tag`, `reset=true\|false`；前端連續呼叫 5–10 次，寫入 `biometrics.db` |
| `POST /api/v1/parent/avatar/{profile_id}` | Parent Cookie | **單張** raw `application/octet-stream`（`<= 100 KB`）+ query `style=cartoon\|original`, `cx`, `cy`, `scale`, `rot_deg` → 轉正、裁切、剝 EXIF 存為 `data/avatars/<profile_id>.webp` |
| `DELETE /api/v1/parent/avatar/{profile_id}` | Parent Cookie | 獨立刪除單童頭像檔並重設 `avatar_style = 'default_partner'`、`avatar_photo_path = NULL`、`avatar_anchor_json = NULL` |
| `DELETE /api/v1/parent/biometrics` | Parent Cookie | 清空 `biometrics.db` 並執行 `wal_checkpoint(TRUNCATE)`＋`VACUUM`、清空記憶體校準幀、清除 `telemetry_events` 臉部相似度欄位（可由 UI 複合按鈕同時呼叫 `DELETE avatar`） |
| `GET /api/v1/parent/calibration-frame/{device_id}` | Parent Cookie | 僅於 `calibration_mode_until_ts > now` 時回傳記憶體最新 1 幀標註圖 |
| `GET /api/v1/parent/export` | Parent Cookie | 預設下載脫敏 CSV／JSON 學習報表（排除 PIN 雜湊、`device_token_hash` 與生物特徵） |

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: 在 Linux 開發免付費 Apple Developer 的原生 iPadOS App
*   **Pros**: 原生相機與音訊整合。
*   **Cons**: 無法於 Linux 本機編譯 Xcode；免費 Apple ID 側載每 7 天過期。
*   **Reason for Rejection**: 與跨平台零訂閱費且需於 Linux 單機維運之前提衝突。

### Alternative B: 維持純 HTTP 區網與 iPadOS Standalone PWA
*   **Pros**: 免管理本機 TLS 憑證。
*   **Cons**: 區網 HTTP 下 `navigator.mediaDevices` 為 `undefined`；iPadOS Standalone PWA 受 WebKit Bug `#215884` 影響每次冷啟動重問相機權限。
*   **Reason for Rejection**: 導致平板端無法穩定使用刷臉與相機功能。

### Alternative C: 傳統 OpenCV Haar／LBPH 或從頭訓練自訂 CNN
*   **Pros**: 模型體積較小或可離線微調。
*   **Cons**: Haar/LBPH 在低頭、晃動與室内背光變化下誤識率高且易過擬合衣著背景；自訓 CNN 需大量標註資料與 GPU 訓練時間。
*   **Reason for Rejection**: 預訓練 `YuNet`＋`SFace` 僅需每童 5–10 張日常照即可運作，免訓練且維護成本低。

### Alternative D: 在平板瀏覽器跑 MediaPipe WASM／WebGL 或 WebRTC 串流
*   **Pros**: 降低伺服器 CPU 負擔。
*   **Cons**: 入門 Android 平板與舊款 iPad 執行持續 WebGL 推論易發熱閃退；WebRTC 建置與 NAT/ICE 除錯複雜度高。
*   **Reason for Rejection**: 改由家長筆電集中推論 `0.5 FPS` 低解析單幀 JPEG，相容性與穩定度較高。

### Alternative E: 在兒童答題畫面顯示即時專注分數條或鏡頭預覽
*   **Pros**: 視覺回饋直接。
*   **Cons**: 易誘發 ADHD 孩子盯著鏡頭扮鬼臉或因分數跳動產生焦慮。
*   **Reason for Rejection**: 採雙端非對稱輸出，分數僅呈現於家長分頁。

### Alternative F: 前端採用 React／Svelte＋Vite＋TypeScript 建置鏈
*   **Pros**: 靜態型別檢查與成熟生態系。
*   **Cons**: 增加 Node.js、`npm` 鎖定與打包工具鏈，提高未來家庭長期維護與修改靜態檔門檻。
*   **Reason for Rejection**: 採零 Node 建置之原生 ES Modules＋HTML/CSS＋SVG，並以 `pytest` OpenAPI 合約驗證與 Playwright 雙引擎 E2E 補足介面回歸檢查。

### Alternative G: 建置期改採本地離線 TTS（Kokoro／Piper）或 Google Cloud TTS
*   **Pros**: 本地 TTS 免金鑰且零費用。
*   **Cons**: 本地小模型在短句幼兒語氣自然度與部署依賴（ONNX/espeak）較弱。
*   **Reason for Rejection**: V1 約 120–180 段短句（每句 1–4 詞），透過 Gemini API 批次 `sha256` 快取生成預估費用低且僅於離線建置期執行一次；並提供 `--mock-silence` 旗標讓外部開源使用者無金鑰即可通過建置與測試。

### Alternative H: 固定 30 分鐘牆上計時且不可調整單輪長度
*   **Pros**: 計時邏輯較少。
*   **Cons**: 孩子若在單台共用筆電連續看螢幕 30 分鐘較傷眼，且發呆離席仍耗盡當日配額。
*   **Reason for Rejection**: 改採活躍計時（`>60s` 暫停扣秒）＋預設 10 分鐘單輪護眼軟上限（可調 30 分鐘）＋雙人換手冷卻與單人短休。

### Alternative I: 執行期 `multi-agent-orch` 動態出題
*   **Pros**: 可即時生成多變題目。
*   **Cons**: 執行期 LLM 延遲與幻覺風險不適合即時幼童練習與離線家庭環境。
*   **Reason for Rejection**: V1 以 12 份確定性模板建置期展開並通過四向驗證；`multi-agent-orch` 延至第 21 關起離線擴充。

### Alternative J: 僅採用純原創貓貓 SVG 頭像穿戴裝備（不存任何靜態臉部照片）
*   **Pros**: 可維持全系統零臉部影像檔案落盤，無須管理 `data/avatars/` 與 EXIF/裁切邏輯。
*   **Cons**: 較難滿足「把獎勵裝備戴在兄弟倆自己臉上」的核心動機設計。
*   **Reason for Rejection**: 採折衷隔離方案——僅允許家長主動確認之每童至多 1 張靜態頭像，排除於 14 份資料庫備份之外，並提供獨立刪除按鈕與 `default_partner` SVG 退回機制。

--------------------------------------------------------------------------------

## Non-Functional Requirements

### Security & Privacy
*   **家庭內網隔離與 TLS**：跨裝置區網連線時 Uvicorn 僅綁定區域網介面，由 `scripts/setup_local_https.sh` 使用 `mkcert -CAROOT` 的本機 CA 搭配 `openssl x509 -req -days 365` 簽發 SAN 葉憑證（靜態 DHCP IP＋Avahi `.local`），簽發後移出 `rootCA-key.pem` 離線保存，葉私鑰與資料庫皆 `chmod 600`，禁用 `HSTS`。
*   **Parent PIN 與共用筆電隔離**：PIN 以 `hashlib.scrypt` 慢雜湊儲存（附隨機 salt）；連續錯誤 5 次鎖定 60 秒；`parent_session` `HttpOnly` Cookie 效期 15 分鐘。共用筆電強制透過 `--user-data-dir` 獨立瀏覽器 Profile＋`--app`／`--kiosk` 啟動。
*   **上傳防護與雙資料庫隔離**：原始影像上傳端點僅收 `application/octet-stream`，並以**串流位元組計數器硬性中止 `> 100 KB` 請求**（防 `Transfer-Encoding: chunked` 繞過），禁用 `UploadFile` 與 Base64 JSON；解碼前驗證 magic bytes 與 `<= 4 MP` 像素上限（防 decompression bomb）；靜態頭像依 `exif_transpose()` 轉正後再剝除 EXIF；行程入口設定 `RLIMIT_CORE = 0`。課中與登入影格僅於記憶體處理；`data/biometrics.db` 與 `data/avatars/` 皆明確排除於 `learning.db` 14 份自動備份之外。
*   **匯出與校準保護**：`GET /api/v1/parent/export` 預設輸出脫敏 CSV/JSON；`calibration-frame` 僅於顯式開啟且 `TTL <= 60s` 內駐留記憶體，到期或關閉立即釋放。

### Performance & Latency（Target Budgets，待目標硬體實測校準）
*   *估算前提*：近 5 年內 4 核以上 Linux 筆電、8–16 GB RAM、家用 5 GHz Wi-Fi。
*   **單台筆電輪流模式**：遊戲 API `< 1 QPS`；`0.5 FPS` 上傳僅 `~10–18 KB/s`；單一長駐 `spawn` 子行程（`max_workers=1`）目標常駐記憶體 `~350–500 MB`、穩態單核 CPU `~5–10%`。
*   **雙平板併發模式**：常態遊戲 API `< 1 QPS`（突發 5–10 QPS）、`1.0 QPS` 快照合計 `~25–40 KB/s`。
*   **客戶端資源預算**：單關資產傳輸上限 `≤ 10 MB`；48 kHz mono float32 解碼後 `AudioBuffer` 每秒約 `192 KB` PCM，切換關卡釋放舊快取避免舊平板 OOM。目標點擊音畫回饋 `< 100 ms`，`core_ready` 自檢 `< 500 ms`（`vision_ready` 模型暖機另計 1–3s）。

### Rollout, Migration & Rollback
*   **M1 → M2 隔離部署**：同機執行時可用 `http://localhost:<port>`（瀏覽器原生視為 Secure Context，免 TLS 憑證即可開相機）；跨裝置區網則啟用 `openssl` 葉憑證。`VISION_ENABLED=false` 或 ML 異常時，靜默切換為大頭貼登入與離散互動模式，不中斷回合。
*   **不可變內容包與資料庫回滾**：切換 `content_packs/active_pack.json` 即可回滾；靜態雜湊資產下發 `Cache-Control: public, max-age=31536000, immutable`；HTML/JS/CSS 下發 `no-cache` 搭配 `?v={{APP_VERSION}}`；`learning.db` 與 `biometrics.db` 各自追蹤 `PRAGMA user_version`，遷移前備份 `learning.db`。

--------------------------------------------------------------------------------

## Risks & Mitigations

| 風險項目 | 影響 | 緩解措施 |
| --- | --- | --- |
| 單台 Linux 筆電單點故障（電池／休眠／損毀） | 當日無法練習或遺失進度 | 啟動腳本內建 `systemd-inhibit`（無 systemd 環境降級警告啟動）；`learning.db` 每日 Online Backup 保留 14 份快照 |
| 系統時鐘偏移 | 跨日重置或憑證剩餘天數誤判 | 重置時區可於 `parent_settings.timezone` 配置；Preflight 於 `< 30` 天跳黃／紅燈；家長頁可手動解鎖／重設當日帳本 |
| 雙胞胎外貌成長、剪髮或配戴眼鏡 | `SFace` 誤認或拒識率升高 | 支援於 `/parent/status` 檢視 `top1`/`margin` 分布並動態調整門檻；3.5s 逾時自動保底大頭貼單鍵登入；可隨時重錄 5–10 張註冊照 |
| 葉憑證年度過期 | 平板瀏覽器阻擋連線與相機 | `openssl x509 -days 365` 搭配 `/healthz` 與家長頁 `< 30` 天告警與 `setup_local_https.sh` 續簽腳本 |
| Gemini API 限流／模型停用／批次間聲線漂移 | 離線建置中斷或新舊關卡音色不一 | `sha256` 快取（含 `GEMINI_TTS_MODEL`）防重算；429/5xx 指數退避重試；`--mock-silence` 支援無金鑰建置與測試 |
| 共用筆電干擾（兄弟同座、螢幕仰角改變、誤按 `Esc`） | 誤觸 `multi_face`／`pitch_0` 偏移／跳出全螢幕 | 每次登入重取基準 `(yaw_0, pitch_0)`；獨立瀏覽器 Profile＋`beforeunload` 防誤關；鍵盤僅開放 `1–4`、`Space` |
| 原創美術資產產製瓶頸 | 阻塞 M1 功能開發與測試 | Phase 2 內建 `tools/generate_placeholder_assets.py` 產出統一尺寸佔位 SVG，功能完成後再以維護者私有 Stitch 視覺基準替換正式圖檔 |
| 超過 2 台裝置擴充瓶頸 | 單核 ML Worker 推論排隊逾時 | 本系統限定家用 2 童設計；超過 2 裝置時停用 `VISION_ENABLED` 或獨立擴展推論節點 |

--------------------------------------------------------------------------------

## Additional Resources

*   歷史 RFC（已被本文件取代，僅供脈絡查閱）：[happy_learning_rpg.md](./happy_learning_rpg.md)
*   歷史腦力激盪概念摘要（已被本文件取代）：[concepts_brief.md](../../concepts_brief.md)
*   雙語專案說明：[README.md](../../README.md) 與 [README.zh-TW.md](../../README.zh-TW.md)
*   開源字型與台灣詞庫依賴：[ButTaiwan/bpmfvs](https://github.com/ButTaiwan/bpmfvs)（`BpmfGenSenRounded-Regular.ttf`，OFL 1.1）、[g0v/moedict-data](https://github.com/g0v/moedict-data)（台灣教育部破音字對照）
*   開源視覺模型：[opencv/opencv_zoo](https://github.com/opencv/opencv_zoo)（`face_detection_yunet_2023mar.onnx`、`face_recognition_sface_2021dec.onnx`）與 Google MediaPipe `face_landmarker.task`
*   視覺與介面設計工作區：於維護者私有 Stitch 專案建立畫面版型、配色與 Design System 基準（私有專案 ID 不寫入公開倉庫，僅由本機維護者端管理）；實際遊戲內獨立角色／裝備／物件圖層則依該視覺風格以 SVG 與離線圖檔產出至 `world_registry/assets/`。

--------------------------------------------------------------------------------

## Future Improvements

*   **第 6–20 關擴張**：沿用手動參數化模板啟用 `clock_face_v1`（雙色指針時鐘）、二位數加減、九九乘法表（2–9）與除法，並讓「橘寶」與「桃桃」擔任主場角色。
*   **第 21–100 關與 `multi-agent-orch`**：將維護者自建之離線多代理編排工具 `multi-agent-orch` 接入 `tools/build_pack.py` 四向確定性驗證閘門，批量擴充英文、公共輕聲、多節點自我保護品德與國文科。
*   **多平板擴充**：依 `README.md` 完成一次性 `rootCA.pem` 匯入與系統鎖定（Android 螢幕固定／iPadOS 引導使用模式），即可從共用筆電擴充至多台平板。

--------------------------------------------------------------------------------

## Detailed Implementation Plan

依序透過 **6 個可建置、可測試的階段（Phase 1–6）** 推進，每個 Phase 結尾皆附明確 Checkpoint 指令，確保 M1（`VISION_ENABLED=false`）在無視覺套件與無 Gemini 金鑰下皆可完整通過驗證。

### Phase 1: 專案骨架、設定、共用 Schema 與雙資料庫

#### `.gitignore` (Modify)
*   補齊忽略規則：`content_packs/`、`build_cache/`、確認涵蓋 `data/`、`backups/`、`certs/`、`.env`、`models/`、`*.onnx`、`*.task`、`world_registry/local/`；移除已棄用之 `assets/local_override/`。

#### `pyproject.toml` (Create)
*   宣告 `requires-python = ">=3.11"`、`[tool.ruff]`、`[tool.mypy]`、`[tool.pytest.ini_options]`（`asyncio_mode = "auto"`，含 `vision` marker）。
*   核心依賴：`fastapi`、`starlette>=0.41`、`uvicorn[standard]`、`pydantic>=2.7`、`pydantic-settings>=2.2`、`pillow>=10.0`、`cryptography>=42.0`、`tzdata`。
*   `[vision]`：`opencv-python-headless>=4.8.0`、`mediapipe>=0.10.14`、`numpy>=1.26`。
*   `[build]`：`fonttools[woff]`、`brotli`、`google-genai`。
*   `[dev]`：`pytest`、`pytest-asyncio`、`pytest-cov`、`httpx`、`jsonschema`、`playwright`、`pytest-playwright`、`ruff`、`mypy`。

#### `.env.example` (Create)
*   列出 `APP_HOST`、`APP_PORT`、`TLS_CERT_FILE`、`TLS_KEY_FILE`、`TLS_SAN_IPS`、`VISION_ENABLED`、`LEARNING_DB_PATH`、`BIOMETRICS_DB_PATH`、`BACKUP_DIR`、`AVATAR_DIR`、`MODELS_DIR`、`ACTIVE_PACK_PATH`、`WORLD_REGISTRY_LOCAL_DIR`、`PARENT_PIN_INITIAL`、`GEMINI_API_KEY_FILE`、`GEMINI_TTS_MODEL`、`GEMINI_TTS_VOICE`、`PROMPT_TEMPLATE_VERSION`。

#### `app/__init__.py`、`app/config.py`、`app/schemas.py` (Create)
*   `app/config.py`：使用 `pydantic_settings.BaseSettings` 並設定 `model_config = SettingsConfigDict(env_file=".env", extra="ignore")`（避免讀取 `.env` 內建置期變數拋錯）；集中定義所有預設常數（`SFACE_TOP1=0.43`, `SFACE_MARGIN=0.10`, `TOUCH_OVERRIDE_SEC=20`, `LUMA_MIN=35`, `YAW_OFF_AXIS_DEG=42.0`, `NUDGE_AWAY_SEC=22`, `NUDGE_COOLDOWN_SEC=105`, `TURN_SOFT_CAP_SEC=600`, `TURN_COOLDOWN_SEC=600`, `SINGLE_REST_SEC=180`, `DAILY_ACTIVE_QUOTA_SEC=1800`, `DAILY_WALL_CAP_SEC=2700`, `TELEMETRY_TTL_DAYS=60`, `SESSION_LEASE_SEC=45`）。
*   `app/schemas.py`：建置期與執行期共用之 Pydantic v2 Schema（**僅允許 import stdlib 與 `pydantic`**，禁止依賴 `[build]` 或 `[vision]`），涵蓋 `ContentPackManifest`、`CurriculumGraph`、`ChallengeSlot`、`VariantPool`、`LocalizedRichCue`、`ConceptContract`、`WorldRegistry`、`MissionDispatchBeat`、`AvatarPartSpec`、`LocalNameOverrides`、`AvatarAnchor`。

#### `app/db/__init__.py`、`app/db/connection.py`、`app/db/migrations/001_learning_init.sql`、`app/db/migrations/001_biometrics_init.sql`、`app/db/seed.py`、`app/cli.py` (Create)
*   實作雙 SQLite WAL 連線（`chmod 600`、`PRAGMA user_version`、`BEGIN IMMEDIATE` 交易、僅針對 `learning.db` 的 Online Backup API 14 份輪替與 `wal_checkpoint(TRUNCATE)`）。
*   `001_learning_init.sql` 建立 §2.3 所列 10 張表（完整型別、`CHECK` 條件、`FOREIGN KEY` 與索引）；`001_biometrics_init.sql` 建立 `face_embeddings`。
*   `app/db/seed.py` 冪等建立雙胞胎預設 `profiles` 與初始 `parent_settings`（若設 `PARENT_PIN_INITIAL` 則以 `hashlib.scrypt` 寫入）。
*   `app/cli.py` 提供本機維護命令（含 `reset-pin` 與 `backup-now`）。

#### `tests/unit/test_db_and_config.py` (Create)
*   驗證 `Settings(extra="ignore")` 容忍建置變數、雙 DB 遷移與隔離備份（確認 `biometrics.db` 不在備份內）、`seed.py` 冪等性與 `scrypt` PIN 雜湊／重設。

*   **Phase 1 Checkpoint**: `pytest tests/unit/test_db_and_config.py`

---

### Phase 2: 離線內容管線、外部資產與無金鑰離線建置

#### `scripts/fetch_assets.py` (Create)
*   下載並以鎖定 SHA-256 校驗 `BpmfGenSenRounded-Regular.ttf`、`g0v/moedict-data` 轉出之 `bpmfvs_map.json`，以及（選配 `--with-vision`）3 個視覺模型至 `models/`。

#### `tools/__init__.py`、`tools/generate_placeholder_assets.py` (Create)
*   產生統一規格（角色 SVG 512×512、裝備 SVG 分層、物件 WebP 128×128、佔位短音效）供 `world_registry/assets/` 立即跑通功能與 E2E 測試，後續再替換正式原創美術。

#### `content_src/curriculum_v1.json` 與 `content_src/dict/{polyphone_watchlist.json,base_charset_tw_g2.txt}` (Create)
*   宣告 S1–S5 `stage_id`、`slot_id`、`pool_ref`、`dispatch_beat_id`、通關 `reward_part_ids` 與 S4/S5 明確通關規則（S4 需完成數學條狀圖＋環保微漫畫才解鎖綠裝；S5 為 4 個 `boss_armor` 混合槽）。

#### `content_src/templates/`（明確列出全部 13 份模板檔） (Create)
*   `math_s1_01.json`、`math_s1_02.json`（10 以內加／減暖身）
*   `math_s2_01.json`、`math_s2_02.json`、`math_s2_03.json`（10–20 一共有／湊十）
*   `math_s3_01.json`、`math_s3_02.json`、`math_s3_03.json`（10–20 還剩下／拆十）
*   `math_s4_01.json`、`math_s4_02.json`（10–20 比誰多／比誰少條狀圖）
*   `math_s5_01.json`、`math_s5_02.json`（綜合 Boss 槽模板）
*   `ethics_eco_01.json`（芽芽環保回收微漫畫 3–5 格，豁免數學重試池）

#### `world_registry/{characters,vehicles,bosses,biomes,sfx,mission_dispatch,avatar_parts}.json` 與 `world_registry/assets/` (Create)
*   依 §2.1 列出原創 6 位角色、載具、喵喵樹屋基地、Boss 4 階護甲、派任務與過關回報節拍（僅使用職能英文代號）、7 層紙娃娃 SVG 部位與錨點、物件圖示（小魚乾、貓餅乾、毛線球、回收瓶）與 CC0 音效。

#### `tools/expand_and_validate.py`、`tools/compile_bpmf_font.py`、`tools/build_audio_gemini.py`、`tools/build_pack.py` (Create)
*   `expand_and_validate.py`：執行 §2.2 四向一致性、Role-Callsign Linter、單複數文法與 Boss 護甲收斂檢查。
*   `compile_bpmf_font.py`：依 `bpmfvs_map.json` 與 `polyphone_watchlist.json` 正確映射（預設讀音無 IVS、`U+E01E0` 隱藏注音、第 2–6 讀音 `U+E01E1`–`U+E01E5`）；檢查可見字數 `[6, 10]`（排除 IVS／標點／空白）；以 Python `subprocess` 陣列呼叫 `pyftsubset` 並分別驗證 Format 4/12 與 Format 14 `uvsDict`。
*   `build_audio_gemini.py`：實作 §2.2 `google-genai` `1.0×` → `ffmpeg atempo=0.85` 轉碼、含 `GEMINI_TTS_MODEL` 快取鍵、`build_cache/tts/`、429/5xx 退避重試、`ffprobe` `[0.4s, 6.0s]` 檢查，以及 `--mock-silence` 離線模式。
*   `build_pack.py`：支援 `--version vX.Y.Z`、`--mock-silence` 與 `--rollback vX.Y.Z`，組裝不可變 `content_packs/vX.Y.Z/` 並原子切換 `active_pack.json`。

#### `tests/unit/test_content_pipeline.py` (Create)
*   驗證 13 份模板展開、四向一致、Role-Callsign Linter、破音字未標註與 `cmap` Format 14 缺字負向案例、`U+E01E0` 不誤用於預設讀音、以及 `--mock-silence` 建置成功。

*   **Phase 2 Checkpoint**: `python -m tools.generate_placeholder_assets && python -m tools.build_pack --version v1.0.0 --mock-silence && pytest tests/unit/test_content_pipeline.py`

---

### Phase 3: M1 核心後端服務與路由（`VISION_ENABLED=false` 獨立運行）

#### `app/services/__init__.py`、`content_loader.py`、`auth_service.py`、`quota_service.py`、`encounter_service.py`、`avatar_service.py`、`telemetry_service.py`、`preflight.py` (Create)
*   `content_loader.py`：唯讀載入 `content_packs/vX.Y.Z/`（SHA-256 驗證）與合併 `world_registry/`＋`world_registry/local/`（`names.json` 經 `BpmfSubset` cmap 驗證，計算 `/world-assets/` 整合雜湊）。
*   `auth_service.py`：管理 `device_token` 配對、`session_token` 與 45s 租約 TTL、Parent PIN `scrypt` 雜湊／5 次失敗鎖 60s／15 分鐘 Cookie TTL。
*   `quota_service.py`：實作伺服器時鐘 `delta` 夾限 `[0, 30]`、離散互動優先與讀取 `attention_engine` 狀態、`TURN_COOLDOWN (600s)` vs 單人 `SINGLE_REST (180s)`、`turn_index` 歸零重置、跨午夜結算與 `GEAR_LOCKER` 1 次／60s 檢核。
*   `encounter_service.py`：確定性 Shuffle-Bag（含 `pool_cycle==0` 雙胞胎首題交換避碰、單調 `last_seen_seq`）、Missing-ID Fallback、`L0`/`L2`/`closure_spec`/`RECHARGE_SUBROUND`、`attempt_receipts` 冪等重放、通關裝備解鎖與 `profile_id` 越權校驗。
*   `avatar_service.py`：實作串流 `<= 100 KB`、magic bytes、`4 MP` 像素上限、`PIL.ImageOps.exif_transpose()` 轉正、居中裁切（或委派 `enroll_helper` 執行卡通化）、剝 EXIF 寫入 `data/avatars/<profile_id>.webp`（`chmod 600`）與獨立刪除。
*   `telemetry_service.py`：寫入 `telemetry_events`（含 60 天 TTL 清理），計算 §2.3 所列診斷指標、盲猜警示與脫敏 CSV/JSON 匯出。
*   `preflight.py`：CLI 與 Lifespan 共用 `core_ready` 與 `vision_ready` 檢查（`APP_HOST` 為 loopback 時免 TLS 告警；區網 TLS 用 `cryptography` 檢查憑證剩餘天數與 SAN）。

#### `app/routes/__init__.py`、`health.py`、`auth.py`、`profiles.py`、`sessions.py`、`encounters.py`、`telemetry.py`、`parent.py`、`assets.py` (Create)
*   完整實作 §3.2 所列 M1 全部端點（`/api/v1/vision/*` 留於 Phase 5 `app/routes/vision.py`）。
*   `assets.py` 提供 `/assets/<ver>/`（`immutable`，保留 `206 Partial Content`／`Content-Range`）與 `/world-assets/`。
*   串流讀取位元組上限中介軟體於達 `100 * 1024 + 1` bytes 時立即回 `413 Payload Too Large`（涵蓋 chunked）。

#### `app/main.py` (Create)
*   於入口設定 `RLIMIT_CORE = 0`；掛載路由、§3.1 頁面路由表（`/api/*` 未命中回 `404 JSON`）與 `web/index.html` 輕量佔位替換（`{{BPMF_FONT_HREF}}`、`?v={{APP_VERSION}}`）；Lifespan 管理啟動自檢、每日／關機 `learning.db` 備份與 `wal_checkpoint(TRUNCATE)`。

#### `tests/conftest.py`、`tests/unit/test_encounter_and_quota.py`、`tests/unit/test_openapi_contract.py` (Create)
*   覆蓋兩鎖順序、Shuffle-Bag 避碰與跨輪不重複、`lock1_passed` 斷點、`boss_frame`/`recharge_frame` 隔離、`attempt_receipts` 冪等重放、Missing-ID Fallback、`equipment` IDOR 攔截、`GEAR_LOCKER` 1 次／60s 限制、`delta` 夾限、單人 `SINGLE_REST`、跨午夜重置、chunked `> 100 KB` 413、PIN 鎖定、以及 `names.json` 缺字退回；`test_openapi_contract.py` 匯出並以 `jsonschema` 驗證核心回應符合 `/openapi.json`。

*   **Phase 3 Checkpoint**: `pytest tests/unit -m "not vision" --cov=app --cov=tools --cov-fail-under=80`

---

### Phase 4: M1 零編譯前端與 M1 Playwright E2E

#### `web/index.html`、`web/parent.html`、`web/font_audit.html`、`web/styles/{base,workspace,parent}.css` (Create)
*   `web/index.html`：不含 `apple-mobile-web-app-capable`，使用 `{{BPMF_FONT_HREF}}` preload 與 `?v={{APP_VERSION}}` 引入模組。
*   樣式定義 `touch-action: manipulation`、`-webkit-user-select: none`、`100dvh`＋safe-area、`Calm-Solve → Exciting-Payoff` 分層與 `≥ 64×64px` 目標規範。

#### `web/js/{state_machine,media_controller,api_client,ui_workspace,parent_dashboard}.js` (Create)
*   `state_machine.js`：實作 §2.4 雙層 FSM（6 頂層狀態＋局部子相位）、自適應示範節奏、`400ms` 防誤觸與 `1.2s` 連點冷卻。
*   `media_controller.js`：嚴格 `getUserMedia` → `AudioContext.resume()` → `navigator.audioSession.type = 'playback'` 順序；`AudioBuffer` 關卡級預解碼與釋放（解碼失敗靜默退化純視覺）；`1px` `<video>` 輸出未鏡像 JPEG（`in_flight` 互斥鎖）；`onended` 驅動字幕切換（含逾時保底）。
*   `api_client.js`：REST／raw binary 封裝、Cookie 憑證、短暫斷線退避重試與 `client_health` 上報。
*   `ui_workspace.js`：主入口掛載、`Pointer Events`、快捷鍵（`1`–`4`, `Space` 僅在有效相位啟用）、`beforeunload` 防誤關、`document.fonts.load('1em BpmfSubset')`。
*   `parent_dashboard.js`：依 History API 分派 `/parent/status` 與 `/parent/enroll`，提供獨立分頁診斷、SVG 頭盔／護目鏡對位框與微調預覽、獨立刪特徵／刪頭像與複合全清按鈕、以及脫敏匯出。

#### `web/js/components/{login_scanner,mission_dispatch,paper_doll_svg,gear_locker,story_panels,two_lock_math,ten_frame_svg,bar_compare_svg,boss_arena,eco_comic,twilight_overlay}.js` (Create)
*   `login_scanner.js`（涵蓋 `SCAN`、`CONFIRM`、`FALLBACK_TAP`）、`mission_dispatch.js`（樹屋派任務與過關回報）、`paper_doll_svg.js`（完整 7 層 Z-order 含 `face_portrait`、404 退回預設救援貓）、`gear_locker.js`（涵蓋 `REWARD_EQUIP` 與 `GEAR_LOCKER` 60s 倒數）、`story_panels.js`、`two_lock_math.js`（涵蓋 `CLOSURE_DEMO` 與 `CARD_FLIP_SWAP`）、`ten_frame_svg.js`、`bar_compare_svg.js`、`boss_arena.js`（含 `RECHARGE_SUBROUND` 徽章）、`eco_comic.js`、`twilight_overlay.js`（涵蓋 `TWILIGHT_BANNER`、`GRACE_FINAL_ITEM`、溫和喚回氣泡、`TURN_COOLDOWN`、`SINGLE_REST`、`DAILY_LOCKED`）。

#### `tests/e2e/test_gameplay_playwright.py` (Create)
*   自動啟動隔離 Uvicorn 測試伺服器（暫存 `learning.db`/`biometrics.db`/`avatars`、隨機 port、`--mock-silence` 內容包）；驗證 M1 完整流程（派任務 → 兩鎖作答 → 重試換題 → `REWARD_EQUIP` → `GEAR_LOCKER` 限次 → 輪流切換 → `/parent/status`）、零 JS Console 錯誤、`document.fonts` 載入、`206 Partial Content`、紙娃娃 Z-order 與 404 退回，並以 `jsonschema` 斷言攔截之 API 回應符合 `/openapi.json`。

*   **Phase 4 Checkpoint**: `pytest tests/e2e -k "not vision"`

---

### Phase 5: M2 本機 HTTPS、隔離視覺 Supervisor 與 M2 測試

#### `scripts/setup_local_https.sh`、`scripts/run_server.sh`、`scripts/launch_kiosk_client.sh` (Create)
*   `setup_local_https.sh`：取得 `mkcert -CAROOT` 之 `rootCA.pem`/`rootCA-key.pem`，改以 `openssl x509 -req -days 365` 搭配 SAN extension（靜態 IP＋`.local`）簽發至 `certs/`（`chmod 600`），印出 `rootCA-key.pem` 離線移出提示。
*   `run_server.sh`：讀取 `.env`，偵測 `systemd-inhibit` 可用性（失敗降級警告啟動），執行 `python -m app.services.preflight` 輸出狀態橫幅後啟動 `uvicorn`。
*   `launch_kiosk_client.sh`：依序偵測 `chromium`／`google-chrome`／`microsoft-edge`，明確傳入 `--user-data-dir=<isolated_dir>` 與 `--app`／`--kiosk` 全螢幕參數（防附著既有瀏覽器行程）。

#### `app/vision/__init__.py`、`worker.py`、`enroll_helper.py`、`attention_engine.py`、`manager.py` 與 `app/routes/vision.py` (Create)
*   實作 §2.5 之單長駐 `multiprocessing.Process(spawn)` Supervisor（Watchdog `terminate/join/kill`＋`Half-Open` 恢復＋雙優先權覆寫信箱）、主行程 `attention_engine.py`（投票、12s EMA、`0–100` 公式、60s-TTL 校準圖）、獨立 `enroll_helper.py`（不與 0.5 FPS Worker 搶槽位，含 `bilateralFilter` 卡通化與魔術位元組／EXIF 轉正），以及 `app/routes/vision.py` 掛載 `POST /api/v1/vision/frame`。

#### `tests/unit/test_vision_and_attention.py` 與 `tests/e2e/test_gameplay_playwright.py`（M2 案例） (Create / Modify)
*   單元測試覆蓋 `SFACE_TOP1=0.43` Top-3 平均與 `MARGIN=0.10` 門檻、`faces!=1` 拒識、離散互動覆寫、`THINKING_DOWN` 零扣分、`LUMA_MIN=35` `SIGNAL_LOST`、EMA `0–100` 公式、單一 `nudge_ready` 權威、Watchdog 逾時重建、EXIF 轉正後剝除、`4 MP` 攔截、`DELETE /biometrics` 清除 `biometrics.db`＋`wal_checkpoint`＋`VACUUM`＋校準圖與遙測臉部欄位。
*   Playwright WebKit 透過 `page.addInitScript` stub `navigator.mediaDevices.getUserMedia`（驗證呼叫順序 `getUserMedia -> AudioContext -> audioSession` 與斷線退化保底）；Chromium 併用 `--use-fake-device-for-media-stream`。

*   **Phase 5 Checkpoint**: `pytest tests/unit --cov=app --cov=tools --cov-fail-under=80 && pytest tests/e2e`

---

### Phase 6: 雙語文件同步與實機驗收

#### `README.md`、`README.zh-TW.md` (Modify) 與 `CHANGELOG.md` (Create)
*   更新啟動與部署指引（含 Windows／macOS Kiosk 對應指令與 Linux WebKit GStreamer 說明），維持中英雙語文件同步；建立 Keep a Changelog 格式之 `CHANGELOG.md`。

---

### Verification Plan

*   **Content Build & Deterministic Gate**: 執行 `python -m tools.generate_placeholder_assets && python -m tools.build_pack --version v1.0.0 --mock-silence`（或正式金鑰模式）確認四向一致、Role-Callsign Linter、`BpmfIVS` `cmap` Format 4/12＋14 驗證、Boss 可收斂性與 `.m4a` 時長檢查皆通過且無錯誤。
*   **Unit Tests**: 於專案 `.venv` 執行 `pytest tests/unit --cov=app --cov=tools --cov-fail-under=80`（M1 無視覺套件環境可執行 `pytest tests/unit -m "not vision"`）。
*   **Static Analysis & Zero-Node Contract Gate**: 執行 `ruff check app tools tests`、`mypy app tools` 與 `pytest tests/unit/test_openapi_contract.py`（驗證 `/openapi.json` schema 與回應 fixture）。
*   **Cross-Browser E2E (Playwright)**: 先執行 `playwright install chromium webkit` 與 `playwright install-deps webkit`（Linux 需確認安裝 `gstreamer1.0-plugins-bad` 與 `gstreamer1.0-libav` 以支援 AAC-LC `.m4a` 解碼），再執行 `pytest tests/e2e` 驗證 Chromium 與 WebKit（`VISION_ENABLED=false` 與模擬 `VISION_ENABLED=true`）。
*   **Real-Hardware Sign-Off（上線給雙胞胎前實機驗收）**:
    1. 於共用遊玩筆電啟動隔離全螢幕設定檔與外接滑鼠，開啟 `/dev/font-audit` 確認全部直式注音破音字與 `names.json` 覆寫版面無錯位、無缺字。
    2. 以兩位雙胞胎於居家日常／偏暗光源完成 5–10 張註冊並檢視 `/parent/status` 刷臉 `top1_cosine`（目標 `>= 0.43`）與 `margin`（目標 `>= 0.10`）分布；確認 10 分鐘單輪結束後雙人可無介入換手、單人模式走 `180s` 短休；檢查 `data/`（不含 `avatars/`）與 `/tmp` 無任何原始影格殘留。
    3. 試玩 1–2 週後檢視 `/parent/status` 核對 §Goals V1 量化成功指標（完成率、第一鎖首次正確率趨勢、第二鎖平均作答秒數）。

--------------------------------------------------------------------------------

<!-- Provenance: Remediated after EGM Stage 5-9 full review (full V1 scope retained). -->

*Drafted & Remediated with EGM*
