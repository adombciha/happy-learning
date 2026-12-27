# Pup Quest：狗狗救援大冒險（Happy Learning）

*   **Author:** adombciha
*   **Status:** Proposed
*   **Date:** 2026-12-27
*   **Repository:** https://github.com/adombciha/happy-learning

--------------------------------------------------------------------------------

## Overview

本設計文件定義「Pup Quest：狗狗救援大冒險（Happy Learning）」第一版（V1）的端對端架構與實作規格。本系統是一套運行於家庭區域網路（不對外公開）的跨平台網頁學習軟體，專為兩位台灣國小二年級、發展遲緩且專注力不足（ADHD）的異卵雙胞胎兄弟設計。**V1 首發實測鎖定以單台共用筆電（媽媽的筆電）採「10 分鐘一輪護眼輪流制」啟動**（外接滑鼠＋全螢幕獨立瀏覽器設定檔），同時維持跨平台架構以隨時擴充至 Android 平板 Chrome 與 iPadOS 標準 Safari。

系統以汪汪隊風格的狗狗救援隊（瞭望塔總部指揮官派任務過場、多色系職能救援犬、專屬載具與任務徽章）包裝成類勇者鬥惡龍（Dragon Quest）的關卡式 RPG，並納入「真人頭像紙娃娃裝備獎勵系統」（家長建檔每童至多 1 張靜態正面頭像、可選本機輕量卡通化濾鏡，過關解鎖分層 SVG 裝備直接穿戴在自己臉孔頭像上）。系統支援雙機並行或單機輪流自主操作、家長全程不介入、伺服器權威之活躍計時與可調單輪 10 分鐘軟上限（每人每日 30 分鐘活躍配額）、網頁刷臉輔助登入，以及雙端即時專注力評鑑。整體底層預留 100 關與五大數學主線（加減乘除、九九乘法表、時鐘）及四科（數學、英文、品德、國文）演進結構；V1 聚焦交付「5 關小二加減應用題理解與十格框流暢度＋1 個環保品德微漫畫節點＋瞭望塔派任務與 S1–S5 紙娃娃裝備解鎖」，並在內部將核心數學 RPG（M1）與本機 HTTPS 視覺模組（M2）硬隔離。

## The Problem

兩位雙胞胎兄弟目前面臨四個交錯的學習與家庭實務痛點，現有紙本練習或市面兒童 App 均無法同時解決：

1. **應用題看不懂而直接亂回答**：兩位孩子已會基本加減運算，也能自行閱讀附直式注音的 6–10 字短句，但面對台灣小二動輒 25–40 字的文字應用題無法轉譯語意關係（分不清何時該加、何時該減或比較落差），常直接抓題目數字亂猜。
2. **加減計算常出錯且速度太慢**：仍高度仰賴逐一數手指，缺少「湊十／拆十」的視覺數感組塊；若以倒數計時器強迫提速，反而會誘發 ADHD 焦慮與更頻繁的衝動亂按。
3. **注意力不足且需要無人監督的日常練習機制**：家長在練習時段無法全程陪同講解或排錯，且家中裝置可能是兩台平價 Android 平板、或一台 iPad 配一台筆電（亦可能單機輪流）。現有工具若設計單調，孩子 3 分鐘即分心棄玩；若出現閱讀牆、戰敗重打（Game Over）、突然斷線鎖屏或相機／登入卡關，孩子在無大人安撫下會直接受挫放棄。
4. **缺乏跨科沉浸與家長事後診斷依據**：家長希望在練數學的同時以純英文語音強制建立英語聽覺輸入、並融入日常品德（環保、公共場合輕聲、自我保護）；但家長不介入過程時，事後無法分辨孩子是「看不懂題意」、「算錯太慢」、「亂點猜對」，還是「中途離席分心」。

**提案解法**：每關開場以 3–5 秒瞭望塔指揮官派任務過場召喚「孩子本人頭像紙娃娃＋當關職能救援犬」，將長文字應用題拆解為 2–3 格汪汪隊風格動態分鏡（每格限 6–10 字台灣直式注音＋1–4 字預製英文語音），導入「第一鎖：題意關係卡（先隱藏數字防亂猜）→ 第二鎖：十格框視覺推算（無倒數計時提速降錯）」與正向破防 Boss 戰（無 Game Over、重試必換同概念新同構題），通關即時解鎖分層 SVG 裝備穿戴在孩子頭像上；同時於家長 Linux 筆電建立單機伺服器與隔離視覺推論子行程，提供零卡死刷臉預選登入、觸控優先的雙端非對稱專注力評鑑，以及具兩軌診斷指標的家長本地儀表板。

## Goals

*   **G1 — 交付 V1 垂直切片（M1 核心＋M2 視覺硬隔離）**：完成 5 關小二加減應用題（S1 10 以內兩鎖暖身、S2 10–20「一共有」十格框湊十、S3 10–20「還剩下」十格框拆十、S4「比誰多／比誰少」條狀圖比較＋環保綠救援犬資源回收微漫畫、S5 三類綜合正向破防 Boss 戰），搭配每關 3–5 秒瞭望塔派任務過場與 S1–S5 紙娃娃分層 SVG 裝備解鎖迴圈（未建檔頭像時自動退回預設救援犬頭像）。在 `VISION_ENABLED=false` 時，M1 核心 5 關與紙娃娃系統須 100% 獨立可玩。
*   **G2 — 根治看不懂題意亂答與算錯太慢**：每道數學應用題皆採強制兩鎖作答（未通過語意關係卡前不顯示數字答案），搭配十格框／條狀圖視覺化推算與 1–1.5 秒防狂點冷卻；任何答錯重試或錯題充能皆先播放 1.5–3 秒原題無懲罰視覺收束，再切換同框架、不同數值之新同構變體（0% 原題重複率）。
*   **G3 — 零閱讀障礙之時間分離雙語呈現**：100% 題目與轉場採用建置期 Gemini API 預製之 `en-US` `.m4a` 語音（1–4 具象詞、0.8–0.85× 語速）搭配常駐 6–10 字台灣直式注音字幕（`BpmfIVS` 動作框架、不劇透目標詞）與 4–6 秒無文字手部示範；嚴格錯開聽英文與讀注音時間相位，且 0 音量下數學題仍 100% 可靠視覺操作完成。
*   **G4 — 零卡死異卵雙胞胎刷臉登入與雙端即時專注力評鑑**：透過本機 HTTPS（`mkcert`）與標準瀏覽器站點永久授權，在 Linux 筆電隔離 `spawn` 子行程執行免訓練 OpenCV（`YuNet`＋`SFace`）異卵雙胞胎刷臉預選（3–4 秒逾時或異常自動切換大頭貼按鈕，0% 登入卡死率）；並以 MediaPipe `FaceLandmarker`＋登入動態基準校正（通用於各機型鏡頭位置）＋觸控優先覆寫模型（容忍低頭數手指）於家長 `/parent/status` 獨立分頁提供 0–100 專注分數，於兒童端維持無數字、無預覽、純正向過關徽章與長時間離席（≥20–25 秒）溫和喚回。
*   **G5 — 跨平台瀏覽器穩定營運與彈性限時控管**：以零編譯原生 ES Modules + HTML/CSS + SVG 與統一 `Pointer Events` 支援 Android Chrome、iPadOS 標準 Safari 與筆電桌面瀏覽器；Linux 筆電單機 FastAPI＋SQLite WAL 支援雙機並行或單機輪流（活躍計時：無互動且未在席 >60 秒暫停扣秒；預設單輪 10 分鐘軟上限＋冷卻換手、每人每日 30 分鐘活躍配額與 45 分鐘牆上硬上限，可於家長頁調整為單輪 30 分鐘）。課中 0.5 FPS 專注影格與登入掃描照維持 100% 記憶體處理（0 原始影格落盤）；唯一受控落地影像為家長於 `/parent/enroll` 主動確認之每童至多 1 張靜態紙娃娃頭像（置於 `.gitignore` 排除之 `data/avatars/`、`chmod 600`、支援一鍵刪除）。
*   **G6 — 保留 100 關五大數學主線與四科演進架構**：從 V1 起採用不可變語意 ID 三層內容結構（`curriculum_graph` → `challenge_slot` → `variant_pool`）、外部可替換 `world_registry`（`world_registry/local/` 同步支援本機圖檔與 `names.json` 角色顯示名稱覆寫，預製英文語音採職能代號以避免改名重錄）與語系資料化 `LocalizedRichCue`，預留雙色時鐘原語（`clock_face_v1`）以利後續擴展時鐘、二位數加減、九九乘法表、除法及英文／品德／國文，不需重寫核心引擎或破壞舊存檔。
*   **G7 — 家長可行動診斷能力**：PIN 保護的 `/parent/status` 與 `/parent/enroll` 提供兩兄弟獨立分頁之「題意關係判斷正確率」vs「計算正確率與無壓力平均作答秒數」、專注狀態占比、盲猜／連點警示、刷臉相似度稽核、鏡頭／音訊／TLS 憑證到期前 30 天健康燈號、單張紙娃娃頭像建檔（含原臉裁切／本機輕量卡通化濾鏡切換與帽子錨點預覽微調），以及一鍵停用鏡頭與一鍵同時刪除生物特徵向量及本機頭像檔。

## Non-Goals

*   **NG1 — 不於 V1 交付完整 20／100 關、國文科或「自我保護」品德劇情**：V1 專注驗證 5 關加減應用題＋1 個環保品德節點之無人留存與學習成效；時鐘、九九乘法表、除法、英文專科、公共輕聲、多節點自我保護與國文留待後續關卡包擴充。
*   **NG2 — 不列入未要求之數學單元與單題倒數計時器**：不納入錢幣換算、長度測量等單元，且嚴禁於答題畫面加入單題倒數計時器。
*   **NG3 — 不於執行期呼叫 LLM 或於 V1 導入 `multi-agent-orch`**：V1 5 關由 10–15 份參數化模板於建置期確定性展開與驗證；`multi-agent-orch` 延至 21 關以上批量擴張期導入。
*   **NG4 — 不自訓臉部辨識模型、不使用 Haar/LBPH，亦不於平板瀏覽器跑視覺 ML**：禁止在客戶端瀏覽器載入 WASM/WebGL 模型或建立 WebRTC 連續視訊串流，避免低價 Android 平板或 iPad 發熱閃退。
*   **NG5 — 不在兒童答題畫面顯示即時鏡頭預覽、AR 追蹤、即時專注分數條或兄弟排名**：登入後立即隱藏鏡頭畫面；答題期間（`LOCK1_RELATION`／`LOCK2_TENFRAME`）不顯示任何即時鏡頭／AR 戴帽、換裝入口、數字分數、紅字分心警示或懲罰扣血；兒童僅於派任務過場、過關領獎與受限整備櫃中看到靜態紙娃娃頭像與已解鎖 SVG 裝備；家長頁不並排比較兄弟分數。
*   **NG6 — 不採原生 App（iOS/Android）打包、不採 iPadOS Standalone PWA 跑相機、不啟用 HSTS**：維持單一跨平台網頁；iPadOS Standalone PWA 受 WebKit Bug `#215884` 影響每次冷啟動重問相機權限；LAN 禁用 HSTS 避免憑證異常時鎖死瀏覽器。
*   **NG7 — 不於公開專案內硬寫入受版權保護之《汪汪隊》官方名稱或抓圖素材**：公開倉庫採原創角色名稱（總部指揮官＋5 隻色系職能救援犬）與畫風統一之原創素材，經由外部 `world_registry` 載入，僅保留家長於本機 `world_registry/local/`（列於 `.gitignore`）自行覆寫圖檔與 `names.json` 顯示名稱之架構彈性。
*   **NG8 — 不支援對外網公開存取、前端 Node/Vite 編譯鏈、麥克風口說辨識、Drag-Only 拖曳操作、Web Speech API、`.ogg` 音檔或 `<canvas>` 遊戲引擎**。

## Open Questions

目前 Step 2 列出之 3 項架構問題與終端範圍均已由作者拍板定案並併入下方 Technical Plan（前端：原生 ES Modules 零編譯；建置期 TTS：Gemini API 預編譯；計時：活躍計時＋可調單輪 10 分鐘軟上限輪流機制；終端：跨平台區網瀏覽器）。若後續審閱發現新缺口再補列於此。

## Critical User Journeys (CUJs)

### CUJ 1: 跨平台裝置無人陪同刷臉登入、單機輪流與零卡死保底

*   **Given**: 家長 Linux 筆電已啟動 FastAPI + TLS（`mkcert`）並通過 `core_ready` 與 `vision_ready` 檢查；終端裝置（Android 平板 Chrome、iPadOS 標準 Safari 或筆電瀏覽器）已信任本機 Root CA、預先允許該站點相機權限，並依平台啟用防跳出鎖定（iPadOS 引導使用模式遮擋網址列／Android 螢幕固定／筆電全螢幕）；雙胞胎各已完成 5–10 張註冊照向量建檔。
*   **When**: 哥哥（或弟弟）點擊全螢幕「開始救援任務」按鈕，同步觸發 `getUserMedia(..., audio: false)` 後接續解鎖 `AudioContext`（若瀏覽器支援則設 `navigator.audioSession.type = 'playback'`），並看著汪汪隊掃描框 1–3 秒；或處於背光／晃動／低價鏡頭雜訊／雙人同框／相機失敗情境；或在單機輪流模式下由另一位未處於冷卻期的兄弟接手。
*   **Then**:
    *   若單張人臉於 2 秒內達 2/3 幀投票一致、通過 `S_top1 >= 0.42–0.45` 與雙胞胎差距 `margin >= 0.08–0.12`，系統記錄本次基準 `(yaw_0, pitch_0)`，隱藏相機預覽，檢查該 `profile_id` 未處於單輪冷卻或當日鎖定且無其他裝置活躍連線後，於單鍵確認畫面呈現該童已建檔之真人頭像紙娃娃與目前穿戴裝備（「歡迎〇〇隊長！點一下出發」；未建檔頭像則顯示預設救援犬），點擊即接續 SQLite 上次步驟斷點。
    *   若超過 3–4 秒未命中、環境過暗、雙人入鏡（提示一次掃一人）或相機權限／ML 異常，系統不顯示紅叉或錯誤彈窗，自動浮現雙胞胎大頭貼單鍵按鈕（顯示紙娃娃頭像或預設救援犬；已處於 10 分鐘冷卻或當日鎖定之兄弟頭像顯示為「休息中」不可點，未鎖定者可直接點入輪流接手）並記錄 `login_method = 'fallback_tap'`，確保 0% 登入卡死；所有登入掃描快照於記憶體比對後即刻丟棄。

### CUJ 2: 小二加減應用題兩鎖推算、重試換同構新題與無 Game Over Boss 戰

*   **Given**: 雙胞胎其中一人已登入並進入 V1 數學關卡（例如 S2 10–20「一共有」湊十應用題或 S5 綜合 Boss 戰），該關卡 `.m4a` 音檔已預解碼為 `AudioBuffer` 且 `BpmfIVS` 字型子集已載入完成。
*   **When**: 關卡開場先播放 3–5 秒瞭望塔派任務過場（`MISSION_DISPATCH`：警鈴 → 總部指揮官點名「戴著自己臉孔與已裝備道具的〇〇隊長」＋當關職能救援犬與載具出動），隨後播放 2–3 格汪汪隊動態任務分鏡（先 4–6 秒手部示範 → 0–1.2 秒短英文語音優先窗 → 靜音亮起常駐 6–10 字直式注音動作框架字幕）；孩子透過手指觸控或滑鼠（統一 `Pointer Events`）於第一鎖選擇語意關係卡（`+`／`-`），解鎖第二鎖後於十格框視覺推算並點選數字卡；若孩子答錯、進入 Boss 破甲回合或通關獲得裝備獎勵。
*   **Then**:
    *   第一鎖未通過前畫面不顯示數字選項；選對後物件動畫合併／劃掉並顯示十格框／對齊條狀圖。
    *   解題期間 Boss 靜止收合於頂部（Calm-Solve），獨立答對展開 2–3 秒破甲動畫並扣 Boss 1 塊護甲（共 4 塊），同時將步驟結果原子寫入 SQLite WAL。
    *   若任一鎖答錯，系統先鎖定輸入 1.5–3 秒播放原題無懲罰視覺收束動畫，隨後翻牌（`「換一題再試試！」`）由後端 Shuffle-Bag 換出同框架、相同角色物件、同等或更低數值之全新同構題 `v2`（保證 `v2 != v1`）；連續答錯 2 次於新題啟用 L2 視覺鷹架，靠 L2 通過累積充能格（2 格觸發夥伴合力破甲並標記 `assisted`），進入 1–2 題充電支線時保留 Boss 殘血與雙框架檢查點（`boss_frame`＋`recharge_frame`），絕不發生 Game Over 整關重打。
    *   通關時系統播放指揮官任務完成回報，冪等寫入該關解鎖裝備至 `profiles.unlocked_parts_json`，並切入 `REWARD_EQUIP` 畫面讓孩子單鍵點選立即穿戴至自己的紙娃娃頭像上；選關地圖亦提供 `GEAR_LOCKER` 裝備櫃入口，受「每輪 10 分鐘內限進 1 次、單次 ≤ 60 秒」護欄限制，避免孩童整輪只換裝不解題。

### CUJ 3: 雙端非對稱即時專注力評鑑、活躍計時與 10 分鐘輪流軟上限／30 分鐘日鎖

*   **Given**: 1–2 台客戶端裝置正在進行無人監督遊玩，前端每 2 秒（0.5 FPS）透過原始二進位上傳 1 張低解析 JPEG 至筆電隔離 `spawn` 推論子行程；當日活躍秒數、單輪活躍秒數與牆上硬上限由筆電 SQLite WAL 依 `profile_id` 權威追蹤。
*   **When**: (a) 孩子低頭看手指心算或過去 15–20 秒內有主動操作；(b) 孩子無操作且持續離席 ≥20–25 秒（超過 60 秒自動暫停活躍計時）；(c) 達單輪 10 分鐘軟上限（預設 `600s`，可調至 `1800s`）或達當日 30 分鐘活躍配額／45 分鐘牆上硬上限。
*   **Then**:
    *   情境 (a)：系統因「觸控優先覆寫」與 `THINKING_DOWN` 寬容規則判定為專注／思考中，不扣專注分，兒童畫面零跳動與零干擾。
    *   情境 (b)：經 10–15 秒 EMA 確認離席且符合 ≥90–120 秒冷卻後，救援狗狗輕聲發動一次故事化喚回（`"Ready, Captain?"`／`「隊長，再聽一次題目嗎？」`）；持續無操作且非專注超過 60 秒時暫停扣除活躍秒數（仍累計 45 分鐘牆上硬上限）。
    *   情境 (c)：單輪剩 2 分鐘（或當日剩 5 分鐘）瞭望塔轉黃昏並語音預告禁開新關；到達上限時給予 90–120 秒寬限完成當前最後一題並落地原子快照。若為單輪 10 分鐘軟上限結束，播放「狗狗充電休息，換另一位隊長上場囉！」並使該兄弟進入可設定之冷卻期（預設 10 分鐘）同時退回登入掃描器供另一位兄弟接手；若已滿當日 30 分鐘活躍配額或 45 分鐘牆上上限，鎖定至隔日 `Asia/Taipei 00:00`（重整頁面無法繞過，僅家長 PIN 可延長／解鎖）。

### CUJ 4: 家長前置維運與課後 `/parent/status` 雙軌診斷

*   **Given**: 家長在 Linux 筆電一鍵啟動服務（內建 `systemd-inhibit` 防休眠與分級 Preflight 自檢），並於瀏覽器進入 PIN 保護之 `/parent/status` 與 `/parent/enroll`。
*   **When**: 開課前家長完成雙胞胎各 5–10 張人臉辨識註冊照向量建檔、並於紙娃娃頭像區拍取／上傳每童至多 1 張正面頭像（可切換「本機輕量卡通化濾鏡」或「原臉裁切」，並以即時 SVG 頭盔預覽微調錨點）、設定單輪軟上限（10 分鐘輪流或 30 分鐘連續），並開啟按需校準預覽確認鏡頭角度與光線；課後家長檢視兄弟各自學習與專注報告。
*   **Then**:
    *   `/parent/status` 以**獨立分頁（不並排比較）**清楚區分每位孩子的「題意關係判斷正確率」與「計算正確率＋平均無壓力作答秒數」、0–100 專注分數與狀態占比（專注／低頭算數／離席次數）、盲猜連點警示，以及 `camera_state`、`audio_ctx_state`、推論延遲與 `tls_cert_days_remaining`（<30 天顯示續期告警）。
    *   家長可隨時一鍵匯出學習報表／SQLite 快照、一鍵刪除全部雙胞胎生物特徵向量與本機紙娃娃頭像檔（`DELETE` + 移除 `data/avatars/*.webp` + `VACUUM`，兒童端自動退回預設救援犬頭像），或一鍵切換 `VISION_ENABLED` 停用鏡頭模式退回純觸控體驗。

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. 系統整體拓撲與資料流

系統由兩條實體隔離的流程組成：**離線建置管線（Build-Time Content Pipeline）**與**本機區域網執行期（LAN Runtime Server）**。執行期採單一 Linux 筆電託管 FastAPI（Uvicorn TLS），前端完全無 Node/Vite 編譯鏈，視覺推論隔離在單獨 `spawn` 子行程中。

```text
====================================================================================
[離線建置期 CLI — 不進入執行期]
  Parametric Templates (10–15 Math JSON + 1 Eco Micro-Comic + world_registry)
      │
      ├─► Expander & 4-Way Validator (arithmetic / no-carry-borrow / grammar / unique sig)
      ├─► BpmfIVS Compiler (數[ㄕㄨˇ] -> IVS) + pyftsubset + TTFont cmap Format 14 Gate
      └─► Gemini API AOT TTS (token from ~/keys/, env model/voice, sha256 cache)
              └─► ffmpeg (-16 LUFS, mono AAC-LC .m4a) + duration & human_verified check
                      │
                      ▼
        Immutable Content Pack: content_packs/vX.Y.Z/ (manifest.json + hashed assets)
====================================================================================

====================================================================================
[本機家庭區域網執行期 — Linux 筆電 (systemd-inhibit + Uvicorn TLS / mkcert)]

  ┌──────────────────────────────────────────────────────────────────┐
  │ Cross-Platform LAN Browsers                                      │
  │ (Android Chrome / iPadOS Standard Safari / Laptop Chromium)      │
  │  • Zero-build Native ES Modules + HTML/CSS + SVG                 │
  │  • Pure-JS Reducer FSM (state_machine.js) + Pointer Events       │
  │  • Web Audio AudioBuffer (per-stage preload & evict)             │
  │  • [M2] 1px <video muted playsinline> -> reused <canvas>         │
  │         0.5 FPS raw binary JPEG (application/octet-stream)       │
  └───────────────┬────────────────────────────────┬─────────────────┘
                  │ HTTPS (REST JSON + Static)     │ HTTPS (Raw Binary <=100KB)
                  ▼                                ▼
  ┌──────────────────────────────────────────────────────────────────┐
  │ Single-Process Python FastAPI (Starlette >= 0.41+, Uvicorn TLS)  │
  │                                                                  │
  │  [M1 Core Domain — VISION_ENABLED=false 時仍 100% 獨立運作]        │
  │   • Session & Active-Time Quota Engine (10m turn / 30m daily)    │
  │   • Stage & Two-Lock / Boss Combat Engine + Shuffle-Bag Selector │
  │   • Static Content Pack & world_registry Server (immutable cache)│
  │   • Parent PIN Auth & /parent/status Diagnostics                 │
  │                                                                  │
  │  [M2 Vision Facade — Circuit Breaker + Per-Device maxlen=1 Slot] │
  └───────────────┬────────────────────────────────┬─────────────────┘
                  │ BEGIN IMMEDIATE (WAL)          │ multiprocessing (spawn)
                  ▼                                │ timeout=1.0s, drop-oldest
  ┌──────────────────────────────┐     ┌─────────────────────────────┐
  │ SQLite WAL + data/avatars/   │     │ Isolated ML Worker Process  │
  │  • profiles (gear/avatar)    │     │  OMP/cv2 threads = 1        │
  │  • face_embeddings (128-D)   │     │  • OpenCV YuNet + SFace     │
  │  • daily_usage_ledger        │     │    (login & enroll helper)  │
  │  • active_encounter_ckpt     │     │  • MediaPipe FaceLandmarker │
  │  • variant_exposure          │     │    (RunningMode.IMAGE)      │
  │  • stage_progress            │     │  • Optional enroll-only     │
  │  • telemetry_events (TTL)    │     │    cartoonize + 5-pt anchor │
  │  • Daily Online Backup API   │     │  • RAM-only, 0 stream/login │
  │  • <=1 portrait/twin (600)   │     │    frames written to disk   │
  └──────────────────────────────┘     └─────────────────────────────┘
```

### 2. 核心子系統設計

#### 2.1 三層正規化內容包與世界登錄（Content Pack & `world_registry`）
- **不可變內容包目錄**：`content_packs/vX.Y.Z/` 內含 `manifest.json`（記錄 `content_schema_version`、`pack_version` 與所有 JSON／圖片／音檔／字型 SHA-256 雜湊）、`curriculum_graph.json`、`slots/`、`pools/` 與內容雜湊資產（`/assets/<pack_version>/<id>.<sha8>.m4a`）。更新與回滾僅切換單一原子指標（`active_pack.json`）。
- **三層解耦契約**：
  1. `curriculum_graph`：定義關卡順序與章節解鎖拓撲，一律引用不可變語意 `stage_id`（如 `stg_math_add20_002`），絕不以整數順序索引作為存檔鍵。
  2. `challenge_slot`：定義教學契約 `{ slot_id, stage_id, slot_kind ("drill" | "boss_armor" | "story_beat" | "diagnostic_recharge"), subject_id, concept_id, interaction_type, pool_ref, recharge_pool_ref?, boss_damage_weight }`。`interaction_type` 採有界鑑別聯集：`two_lock_math_v1`、`micro_comic_v1`，並於 Schema 預留 `clock_face_v1`（雙色時針／分針 SVG 時鐘）。
  3. `variant_pool`：獨立於關卡外之同構題池，每題皆含 `{ variant_id, pool_id, active (soft-retire), canonical_signature, story_panels[], payload }`。數學每池至少 `K >= 4`（受域大小限制者依 `ConceptContract.min_pool_k` 校驗），每個變體內含該題獨立之英文音檔參照、動作框架注音字幕與動畫參數。
- **語系資料化 `LocalizedRichCue`**：`{ cue_id?, cue_role ("instruction_subtitle" | "narration" | "assessment_stimulus"), audio: { asset_id, locale }, transcript: { en?, zh_tw?: { plain, ivs } }, zh_display_mode ("ivs_required" | "plain_only") }`。V1 建置驗證器強制數學／品德走 `en-US` 語音與必顯 `BpmfIVS` 字幕；未來國文科只需調整科目驗證規則，零 Schema 破壞。
- **外部可替換 `world_registry`**：`characters.json`（總部指揮官＋警犬藍／消防紅／工程黃／飛行粉／環保綠立繪與表情）、`vehicles.json`、`bosses.json`、`biomes.json`、`sfx.json`、`mission_dispatch.json`（每關 3–5 秒瞭望塔派任務簡報與過關回報節拍，英文預製音檔固定使用職能代號如 `"Captain calling!"`、`"Police Pup, go!"`、`"New gear unlocked!"` 以免本機改名需重錄音檔），以及 `avatar_parts.json`（紙娃娃分層 SVG 裝備目錄，固定 Z 層順序為 `vehicle_frame` → `cape_back` → `uniform_body` → `face_portrait` → `eyewear` → `headgear` → `chest_badge`，並綁定 V1 S1–S5 關卡解鎖獎勵：`badge_rookie`、`hat_police_blue`、`goggles_fire_red`、`vest_eco_green`+`cape_eco_green`、`hat_gold_captain`+`frame_rescue_cruiser`）。若本機存在 `world_registry/local/`（列於 `.gitignore`），伺服器啟動時以同名資源與選配之 `names.json` 覆寫預設原創圖檔與角色顯示名稱／注音，達成家長零改碼本機自訂。

#### 2.2 建置期參數化展開、注音編譯與 Gemini AOT 音訊管線
- **參數化應用題展開器**：家長於 `content_src/` 撰寫 10–15 份參數化數學模板（定義 `{actor, vehicle, item, a_range, b_range, op, allow_carry, allow_borrow, layout_frame}` 與 1 條含可讀破音字標註的動作框架字幕如 `數[ㄕㄨˇ]一數[ㄕㄨˇ]，選數字！`）及 1 份環保微漫畫 JSON。展開腳本確定性產出所有同構變體並通過四向驗證閘門：
  1. 明確運算子重算答案（禁用 `eval`），逐位驗證無意外進退位、誘答項不重複且非負。
  2. 驗證 `canonical_signature`（如 `(op, sorted_or_ordered_operands)`）池內唯一且單複數英文文法正確（`"1 bone"` vs `"2 bones"`）。
  3. 確定性解析 `en_text` 數字詞、`zh_tw` 數字與 `visual_groups` 總數，斷言 4 者完全一致。
- **`BpmfIVS` 編譯與字型子集驗證**：
  - 建置器對照台灣教育部破音字表將可讀標註編譯為 `U+E01E0–U+E01E5`；遇未標註破音字直接失敗中斷。剝離 IVS 碼點後驗證每句可見字數嚴格落在 `[6, 10]`。
  - 聯集所有內容包字元、HUD 字串與常用基礎字表（含數字、標點與小一小二常用字），執行 `pyftsubset --retain-all-variation-sequences --unicodes=... --layout-features=* --flavor=woff2`，再由 `fontTools.ttLib.TTFont` 驗證每個 `(base_cp, ivs_cp)` 皆存在於 `cmap` Format 14 `uvsDict`。
- **Gemini API 離線 AOT TTS**：
  - 建置腳本從環境變數讀取金鑰檔案路徑（預設位於 `~/keys/`，絕不寫入設定檔或 Git）、動態模型名稱與聲線參數（無硬編碼模型名）。
  - 以 `sha256(normalized_en_text + voice_profile + speed)` 做內容定址快取，僅針對未快取句呼叫 Gemini API，輸出音訊經 `ffmpeg` 轉碼為單聲道 AAC-LC `.m4a`（`mp4a.40.2`, 44.1/48kHz, 64–96kbps, `-movflags +faststart`, 去前後靜音, `-16 LUFS`）。
  - 驗證每段 `.m4a` 時長落在合理區間（防生成式模型多唸贅字或空音）並於 `audio_manifest.json` 記錄 `human_verified` 抽驗旗標。

#### 2.3 後端資料模型（SQLite WAL）與核心狀態機
- **SQLite 初始化與維護**：啟動強制執行 `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;`；所有狀態異動包裝於 `BEGIN IMMEDIATE` 短交易並檢查 `attempt_id`/`turn_seq` 冪等鍵；版本升級採 `PRAGMA user_version`，任何遷移前及每日結束皆呼叫 SQLite Online Backup API 產出時間戳熱備份（保留最近 14 份），並於鎖定／閒置時執行 `PRAGMA wal_checkpoint(TRUNCATE)`。
- **核心資料表（均以 `profile_id` 隔離）**：
  - `profiles(profile_id PK, display_name, theme_color, pup_id, audio_lead_ms, avatar_photo_path, avatar_style, avatar_anchor_json, equipped_parts_json, unlocked_parts_json, created_at)`（`avatar_style` 值域為 `cartoon | original | default_pup`）
  - `devices(device_id PK, device_token_hash, preferred_profile_id, ua_family, last_seen_at)`
  - `face_embeddings(embedding_id PK, profile_id FK, vector_blob_512b, lighting_tag, created_at)`（每童 5–10 筆 128-D float32 向量，註冊照原圖零落盤）
  - `daily_usage_ledger(profile_id, local_date, active_seconds_used, wall_seconds_used, turn_active_seconds, locker_visits_this_turn, turn_cooldown_until_ts, daily_locked_until_ts, status, PK(profile_id, local_date))`
  - `active_encounter_checkpoint(profile_id PK, checkpoint_schema_version, content_pack_version, stage_id, phase, boss_hp_current, boss_hp_max, recharge_charges, boss_frame_json, recharge_frame_json, baseline_yaw, baseline_pitch, last_turn_seq, updated_at)`
  - `variant_exposure(profile_id, pool_id, variant_id, seen_count, pool_cycle, last_seen_at, last_outcome, PK(profile_id, pool_id, variant_id))`
  - `stage_progress(profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at, PK(profile_id, stage_id))`
  - `telemetry_events(event_uuid PK, ts_ms, profile_id, device_id, session_id, content_version, stage_id, slot_id, variant_id, event_type, payload_json)`（Append-only，含 30–90 天自動清理 TTL）
  - `parent_settings(key PK, value_json)`（含雜湊家長 PIN、`vision_enabled`、`turn_soft_cap_seconds` 預設 `600`、`turn_cooldown_seconds` 預設 `600`、`daily_active_quota_seconds` 預設 `1800`、`daily_wall_cap_seconds` 預設 `2700`）
- **Shuffle-Bag 與重試硬不變量演算法**：
  - 每次抽題依 `SHA-256(profile_id | stage_id | slot_id | pool_cycle)` 確定性洗牌 `active=true` 變體池（`pool_cycle=0` 時強制讓 Twin B 首題不同於 Twin A），過濾已看過與 `last_failed_variant_id`；池耗盡時遞增 `pool_cycle` 並保證新輪首題 `!= last_served_variant_id`。選項排列依 `attempt_id` 獨立洗牌。
  - **雙框架檢查點與 Boss 公式**：`boss_frame = { slot_id, active_variant_id, last_failed_variant_id, consecutive_misses }` 與可選 `recharge_frame` 嚴格分離，確保進入 1–2 題充電支線不覆寫外層 Boss 的 `last_failed_variant_id`。Boss 預設 `boss_hp_max = 4`（離散護甲塊）：獨立通過（L0／換題後獨立通過）`-1` 護甲；連續錯 2 次於新同構題啟用 L2 視覺鷹架，靠 L2 通過 `+1 recharge_charges`（滿 2 格觸發夥伴合力 `-1` 護甲並標記 `assisted`）。內容包升／降版若找不到舊 `active_variant_id`，觸發 Missing-ID Fallback 保留 `boss_hp_current` 重抽有效變體。
- **活躍計時與單輪 10 分鐘軟上限狀態機**：
  - 每 15 秒心跳累加時間：當「最近觸控 ≤ 60 秒 **或** 視覺狀態為 `ENGAGED / THINKING_DOWN`」時，累加 `active_seconds_used`、`turn_active_seconds` 與 `wall_seconds_used`；若超過 60 秒無互動且非專注，暫停累加活躍秒數（僅累加 `wall_seconds_used`）。
  - 單輪剩 120 秒（或當日剩 300 秒）切入 `TWILIGHT`（瞭望塔黃昏、禁止開新關）；到點進入 `GRACE`（上限 90–120 秒完成當前最後一題）；結算後若達 `turn_soft_cap_seconds`（預設 10 分鐘）且尚有當日餘額，切入 `TURN_COOLDOWN`（預設冷卻 10 分鐘，退回登入掃描器讓另一位兄弟直接輪流接手）；若達 30 分鐘活躍配額或 45 分鐘牆上硬上限，切入 `DAILY_LOCKED` 至隔日 `Asia/Taipei 00:00`。

#### 2.4 跨平台零編譯前端架構（Native ES Modules + Pure-JS Reducer FSM）
- **目錄與模組分層（由 FastAPI 同源靜態提供，零 Node 建置）**：
  - `state_machine.js`：純函式 Reducer FSM，明確定義狀態集合 `BOOT -> LOGIN_SCAN -> LOGIN_CONFIRM -> STAGE_MAP -> GEAR_LOCKER -> MISSION_DISPATCH -> HAND_DEMO -> EN_AUDIO_WIN -> SUBTITLE_REVEAL -> LOCK1_RELATION -> LOCK2_TENFRAME -> CLOSURE_DEMO -> CARD_FLIP_SWAP -> BOSS_PAYOFF -> RECHARGE_SUBROUND -> REWARD_EQUIP -> TWILIGHT_WRAP -> REST_LOCKED`。所有 UI 元件皆為該狀態的純渲染函數，嚴禁零散 boolean 旗標。`GEAR_LOCKER` 強制執行「每輪限進 1 次、單次停留 ≤ 60 秒」自動導回地圖護欄；`LOCK1_RELATION`／`LOCK2_TENFRAME` 期間零換裝入口與零鏡頭預覽。
  - `paper_doll_svg.js`（組件層）：以分層 `<svg>` 依 `avatar_anchor_json` 定位 `<image clip-path>` 靜態臉孔頭像，並依固定 Z 層順序疊合 `vehicle_frame`、`cape_back`、`uniform_body`、`eyewear`、`headgear`、`chest_badge`。全程純點擊大按鈕（≥ 64×64px）、零拖曳、零 `<canvas>`；頭像未建檔或被家長刪除時自動退回預設救援犬 SVG 頭像。
  - `media_controller.js`：統一封裝跨平台音訊與相機順序。點下開局大按鈕時：(1) 若 `VISION_ENABLED`，先 `await getUserMedia({ video: { facingMode: 'user', width: { ideal: 480, max: 640 }, height: { ideal: 360, max: 480 }, frameRate: { ideal: 10, max: 15 } }, audio: false })`；(2) 再解鎖單一 `AudioContext` 並以特徵偵測設定 `if (navigator.audioSession) navigator.audioSession.type = 'playback'`（加上靜音 `<audio>` fallback）；(3) 預解碼當前關卡 `.m4a` 至 `Map<audioId, AudioBuffer>`，切換關卡釋放舊快取。`<video autoplay playsinline muted>` 採 `position: absolute; width: 1px; height: 1px; opacity: 0.01` 掛載（禁用 `display: none`），複用單一離屏 `<canvas>` 等比縮放輸出未鏡像 JPEG，具 `in_flight` 互斥鎖防止堆積。
  - `ui_workspace.js`：統一採用 `Pointer Events`（`pointerup`）同時相容筆電外接滑鼠、Android 觸控與 iPad 觸控；針對 V1 首發共用筆電（避免筆電觸控板對發展遲緩孩童過於困難）額外支援鍵盤快捷鍵（`1`–`4` 選卡、`Space` 重聽英文語音）與 `beforeunload` 防誤關保護；目標尺寸 ≥ 64×64px、間距 ≥ 16px、`touch-action: manipulation`、`-webkit-user-select: none`、換題後 400ms 防誤觸保護與 1–1.5 秒連點冷卻；啟動前以 `await document.fonts.load('1em BpmfSubset')` 阻擋注音字型閃跳。
  - **跨平台與無編譯防漂移**：以 FastAPI 產出之 OpenAPI Schema 搭配 Playwright（Chromium + WebKit 雙引擎）端對端測試驗證前後端 JSON 欄位合約與狀態轉換，補足零 TypeScript 編譯的回歸防護。

#### 2.5 隔離視覺子行程（M2 Vision Sidecar）
- **程序與執行緒隔離**：FastAPI 啟動時（僅在 `VISION_ENABLED=true`）以 `ProcessPoolExecutor(max_workers=1..2, mp_context=multiprocessing.get_context("spawn"), initializer=init_vision_worker)` 建立隔離子行程；主行程禁止預先 import OpenCV／MediaPipe。Worker 啟動即設 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`、`MKL_NUM_THREADS=1`、`cv2.setNumThreads(1)`，載入並以 SHA-256 校驗＋dummy frame 暖機三個模型：`face_detection_yunet_2023mar.onnx`（~230 KB）、`face_recognition_sface_2021dec.onnx`（~38 MB）、`face_landmarker.task`（MediaPipe `RunningMode.IMAGE`）。
- **背壓與斷路器**：每個 `device_id` 僅配置 1 個記憶體覆寫槽位（`maxlen=1`，Latest-Frame-Wins），呼叫逾時硬上限 `1.0s`；連續 3 次逾時或捕捉 `BrokenProcessPool` 即開啟 Circuit Breaker，回覆 `{ ml_available: false, retry_after_sec: 30 }` 讓前端降頻探測並自動退化為純觸控專注模式，主遊戲零中斷。
- **刷臉預選與雙端專注力融合**：
  - 刷臉登入：要求 `faces == 1`、`S_top1 >= 0.42–0.45`（`FR_COSINE` 相似度 `>=`）、`S_top1 - S_top2 >= 0.08–0.12`、2 秒內 2/3 幀一致，並同步提取該次 session 基準 `(yaw_0, pitch_0)`。
  - 課中專注力（0.5 FPS）：`MediaPipe FaceLandmarker` 輸出 4×4 `facial_transformation_matrixes` 與 `face_blendshapes`，計算相對偏移 `Δyaw / Δpitch` 與影格亮度均值 `luma`。結合前端傳入的 `last_touch_age_sec` 與 `game_phase` 執行多模態融合：
    1. `last_touch_age_sec <= 20` → `ENGAGED`（觸控優先覆寫）。
    2. `luma < 35` 或相機中斷 → `SIGNAL_LOST`（不計入分母，絕不記 0 分）。
    3. 臉部在框且 `Δpitch` 向下 → `THINKING_DOWN`（100% 計為專注／思考中）。
    4. 無觸控且連續離席 `AWAY` ≥ 15–20s 或 `|Δyaw| > 40°–45°` ≥ 20–25s → 經 10–15s EMA 滑動視窗平滑下調內部 0–100 分數；達 ≥ 20–25s 且冷卻 ≥ 90–120s 時下發 `nudge_ready = true` 觸發兒童端一次溫和故事喚回。
    5. 課中與登入原始影格推論完即 `del` 釋放（0 串流／登入影格落盤；僅在記憶體保留 1 幀覆寫式除錯標註圖供家長按需校準拉取）；每 15–30 秒將平滑數值摘要批次寫入 SQLite `telemetry_events`。
    6. **建檔期一次性紙娃娃頭像輔助（與即時串流分離）**：家長於 `/parent/enroll` 主動拍攝或上傳每童至多 1 張正面頭像時，若 `VISION_ENABLED=true`，可於隔離 Worker 呼叫一次 `YuNet` 5 點臉部關鍵點計算 `avatar_anchor_json`（雙眼與頭頂縮放／旋轉基準）並依家長勾選套用本機 OpenCV 輕量卡通化濾鏡（`bilateralFilter` 平滑色塊＋柔邊輪廓線）或原臉裁切，剝除 EXIF 後原子寫入 `data/avatars/<profile_id>.webp`（`chmod 600`）；若 `VISION_ENABLED=false`，M1 仍可獨立執行居中原臉裁切或維持預設救援犬頭像，零 CV 依賴耦合。

### 3. API 介面合約摘要

| 端點 | 認證 | 負載與回應摘要 |
| --- | --- | --- |
| `GET /healthz` | 公開（LAN） | `{ core_ready, vision_ready, active_pack_version, tls_cert_days_remaining }` |
| `POST /api/v1/auth/face-scan` | Device Token | Raw `application/octet-stream` (≤100KB) → `{ decision, matched_profile_id?, top1_cosine, margin, faces_count, baseline_yaw?, baseline_pitch?, luma }` |
| `POST /api/v1/sessions/start` | Device Token | `{ profile_id, login_method, baseline_yaw?, baseline_pitch? }` → `{ session_id, checkpoint, stage_manifest, quota }`（驗證單一活躍連線與冷卻鎖定） |
| `POST /api/v1/sessions/{id}/heartbeat` | Session Token | `{ last_touch_age_sec, client_state }` → `{ active_remaining_sec, turn_remaining_sec, wall_remaining_sec, phase, nudge_ready }` |
| `POST /api/v1/encounters/attempt` | Session Token | `{ attempt_id, turn_seq, stage_id, slot_id, variant_id, lock_step (1\|2), answer_payload, latency_ms }` → `{ is_correct, boss_hp_current, recharge_charges, closure_spec?, next_variant?, stage_cleared, newly_unlocked_parts? }` |
| `PUT /api/v1/profiles/{profile_id}/equipment` | Session Token | `{ equipped_parts }` → 驗證所有裝備 ID 皆存在於 `unlocked_parts_json` 並原子寫入（並記錄 `GEAR_LOCKER` 每輪 1 次／60s 狀態） |
| `GET /api/v1/profiles/{profile_id}/avatar` | Session / PIN | 串流受控之 `data/avatars/<profile_id>.webp`（`Cache-Control: private, no-store`）；未建檔時回傳 404 由前端退回預設救援犬 SVG |
| `POST /api/v1/vision/frame` | Session Token | Raw `application/octet-stream` (≤100KB) + query `game_phase`, `last_touch_age_sec` → `{ ml_available, attention_state, nudge_ready, retry_after_sec? }` |
| `POST /api/v1/telemetry/batch` | Session Token | 批次上報 `audio_ctx_state`, `camera_state`, `font_loaded`, `rapid_tap_burst`, `js_error` |
| `GET /api/v1/parent/overview` | Parent PIN | 雙胞胎獨立分頁資料（題意率 vs 計算率/秒數、0–100 專注分數與占比、刷臉 margin 稽核、硬體與憑證健檢） |
| `POST /api/v1/parent/enroll/{profile_id}` | Parent PIN | Raw binary 5–10 張註冊照於 RAM 提取 embedding 存入 SQLite（註冊原照 0 落盤） |
| `POST /api/v1/parent/avatar/{profile_id}` | Parent PIN | Raw binary ≤100KB 單張正面頭像 + query `style=cartoon\|original` 與選配手動錨點微調 → 剝除 EXIF 後儲存至 `data/avatars/<profile_id>.webp`（`chmod 600`），回傳 `{ avatar_url, avatar_style, anchor }` |
| `DELETE /api/v1/parent/biometrics` | Parent PIN | 清除全數 `face_embeddings`、刪除 `data/avatars/*.webp`、重設 `profiles.avatar_style = 'default_pup'` 並執行 `VACUUM` |
| `POST /api/v1/parent/settings` | Parent PIN | 切換 `vision_enabled`、調整單輪軟上限（10m/30m）、解鎖或加時、重設裝置偏好 |
| `GET /api/v1/parent/calibration-frame/{device_id}` | Parent PIN | 按需拉取記憶體最新 1 張標註 5 點／角度校準圖（預設關閉） |
| `GET /api/v1/parent/export` | Parent PIN | 下載 CSV/JSON 學習報表或 SQLite 熱備份快照 |
| `GET /dev/font-audit` | Parent PIN | 單頁渲染全部 V1 唯一 `BpmfIVS` 字幕供實機跨瀏覽器驗收 |

## Alternatives Considered

### Alternative A: 在 Linux 筆電開發免 Apple Developer 帳號的原生 iPadOS App（Swift／Flutter／React Native）

*   **Pros**: 原生相機與音訊 API 控制力較強，無瀏覽器權限彈窗限制，也能獨立離線執行。
*   **Cons**: iOS／iPadOS 原生編譯簽章強依賴 macOS 與 Xcode；不付費（$99/年）的免費 Apple ID 側載每 7 天強制過期鎖死，且無法在未來改買 Android 平板或混用筆電時共用同一套程式碼。
*   **Reason for Rejection**: 技術與維護條件限制，改採單一跨平台區域網網頁（相容 Android Chrome、iPadOS 標準 Safari 與筆電瀏覽器）。

### Alternative B: 維持純 HTTP 區網與 iPadOS Standalone PWA（「加入主畫面」獨立模式）

*   **Pros**: 免去 `mkcert` 本機根憑證簽發與兩台平板信任安裝步驟，且全螢幕無網址列。
*   **Cons**: 純 HTTP 區域網下瀏覽器停用 `navigator.mediaDevices`，完全無法開啟相機；iPadOS Standalone PWA 受 WebKit Bug `#215884` 影響每次冷啟動重彈相機授權視窗，無人陪同孩童誤點拒絕會直接鎖死在引導使用模式中。
*   **Reason for Rejection**: 無法滿足 V1 刷臉登入與專注力評鑑需求；改採 `mkcert` 本機 HTTPS（`rootCA-key.pem` 移出離線保存、禁用 HSTS）＋標準瀏覽器站點永久授權＋系統端螢幕鎖定（iPadOS 引導使用模式遮擋網址列／Android 螢幕固定）。

### Alternative C: 採用傳統 OpenCV Haar／LBPH 或從頭訓練自訂 CNN 人臉模型

*   **Pros**: Haar／LBPH 檔案極小且概念傳統；自訓 CNN 可針對特定家庭環境微調。
*   **Cons**: Haar／LBPH 對兒童晃動、低頭與室內背光極度脆弱，無法穩定區分同齡異卵雙胞胎；自訓模型對 2 人封閉集合屬過度設計，且極易過擬合衣物與房間背景。
*   **Reason for Rejection**: 改用 `opencv-python-headless >= 4.8.0` 內建預訓練 ONNX（`YuNet` + `SFace`），每人拍 5–10 張日常照只存 128 維向量，搭配雙重門檻與 3–4 秒大頭貼保底。

### Alternative D: 在平板瀏覽器執行 MediaPipe WASM／WebGL 或建立 WebRTC 連續視訊串流

*   **Pros**: 省去筆電端推論子行程與快照上傳 API。
*   **Cons**: 在 iPad 或低價 Android 平板瀏覽器連續 30 分鐘執行視覺 ML 易引發發熱降頻、動畫卡頓與 WebKit Jetsam 分頁閃退；WebRTC NAT／ICE 狀態機在區域網除錯成本遠高於無狀態 HTTP POST。
*   **Reason for Rejection**: 改採平板 0.5 FPS 低解析原始二進位 JPEG（≤100KB）上傳至 Linux 筆電隔離 `spawn` 子行程推論，記憶體即算即丟。

### Alternative E: 在兒童遊戲畫面即時顯示 0–100 專注分數條或鏡頭預覽小窗

*   **Pros**: 實作簡單，與家長頁共用同一套數值呈現。
*   **Cons**: ADHD 兒童會立刻把鏡頭當鏡子做鬼臉測試分數條，且低頭數手指被誤判扣分將引發焦慮與兄弟比較。
*   **Reason for Rejection**: 改採雙端非對稱投影——家長 `/parent/status` 獨立分頁看 0–100 量化分數；兒童端登入後隱藏預覽、答題期間零即時數字，僅於過關點亮正向徽章並在確認離席 ≥20–25 秒時溫和喚回。

### Alternative F: 前端採用 React／Svelte + Vite + TypeScript 建置鏈

*   **Pros**: 編譯期靜態型別與元件化狀態管理成熟，長期擴充至 100 關時型別檢查較完整。
*   **Cons**: 需要額外安裝與維護 Node／npm／Vite 建置管線，每次修改前端須重跑 build。
*   **Reason for Rejection**: Rejected by author: V1 優先採用零前端編譯工具鏈（原生 ES Modules + HTML/CSS + SVG），並以純函式 Reducer FSM（`state_machine.js`）與 Playwright 雙引擎測試補齊狀態穩定性。

### Alternative G: 建置期採用本地離線 TTS（Kokoro ONNX／Piper）或 Google Cloud TTS API

*   **Pros**: Kokoro／Piper 完全無外網與金鑰依賴；Google Cloud TTS 支援 SSML 固定語速與跨句音色一致。
*   **Cons**: 本地模型需額外下載 60–350 MB 權重且 Piper 語調偏平；Cloud TTS 需確認 GCP 專案與 API 權限。
*   **Reason for Rejection**: Rejected by author: 優先沿用既有 Google API Token 於建置期呼叫 Gemini API 批次生成 `en-US` 音檔（`sha256` 快取＋`ffmpeg` `-16 LUFS`＋時長與人工抽聽把關），執行期仍維持 100% 純本機 `.m4a`。

### Alternative H: 固定牆上 30 分鐘計時（Wall Clock）與不可調整之單次鎖定

*   **Pros**: 計時狀態機最單純，完全不受離席暫停邊界影響。
*   **Cons**: 孩子如廁、喝水或短暫發呆時間也會被扣掉，且不利於單台平板輪流遊玩時交接換手。
*   **Reason for Rejection**: Rejected by author: 改採活躍計時（離席且無操作 >60 秒暫停扣秒，並設 45 分鐘牆上硬上限），預設搭配可調式「單輪 10 分鐘軟上限＋冷卻換手」與每人每日 30 分鐘活躍配額。

### Alternative I: 執行期 `multi-agent-orch` 動態出題、Web Speech API 與直接顯示長文字應用題

*   **Pros**: 執行期 LLM 可動態編題；瀏覽器內建 `speechSynthesis` 免預生成音檔；長文字應用題省去分鏡編排。
*   **Cons**: 執行期多代理延遲（數秒至十數秒）打斷 ADHD 注意力且幻覺無法即時攔截；`speechSynthesis` 在 iPadOS WebKit 易於非同步後靜默丟棄或卡死；25–40 字長文字應用題直接超出孩子閱讀負荷導致亂答。
*   **Reason for Rejection**: V1 採 10–15 份參數化應用題模板（建置期展開驗證、`multi-agent-orch` 延至 21 關以上）、預製 `.m4a` 音檔與 2–3 格救援分鏡＋強制兩鎖推算卡；傳統 DQ 自由走地圖、Drag-Only 拖曳、`<canvas>` 遊戲引擎、專案內硬寫入受版權保護之《汪汪隊》抓圖，以及純前端無後端 PWA（無法防繞過與集中診斷）亦基於相同理由捨棄。

--------------------------------------------------------------------------------

## Non-Functional Requirements

### Security & Privacy
*   **家庭內網隔離、TLS 衛生與共用筆電防護**：當伺服器跑在爸爸 Linux 筆電、由媽媽筆電或平板透過區網連線時，Uvicorn 僅綁定區域網介面並以 `mkcert` 簽發 SAN 葉憑證（靜態 DHCP IP＋Avahi `.local`，效期 ≤ 365 天，簽完移出 `rootCA-key.pem` 離線保存，葉私鑰與 SQLite `chmod 600`，嚴禁 `HSTS`）；若臨時改於遊玩筆電同機以 `http://localhost` 運行，因 `localhost` 本身即為 Secure Context，免憑證即可開啟相機。於媽媽筆電遊玩時，強制以獨立 Chrome／Edge Profile 搭配 `--app`／`--kiosk` 全螢幕模式開啟（隔離媽媽日常工作分頁與書籤）。
*   **兒童生物特徵與影像邊界**：所有相機上傳強制走 `application/octet-stream` 搭配中介軟體 `Content-Length <= 100 KB` 硬性攔截（禁用 FastAPI `UploadFile` 防 `/tmp` 暫存、禁用 Base64 JSON 防錯誤日誌洩漏影像）；行程強制設定 `RLIMIT_CORE = 0`。課中 0.5 FPS 專注影格與登入掃描照維持 **100% 記憶體處理（0 原始影格落盤）**；唯一受控落地之兒童影像為家長於 `/parent/enroll` 主動確認之「每童至多 1 張靜態紙娃娃頭像」，一律剝除 EXIF 存於 `.gitignore` 排除之 `data/avatars/<profile_id>.webp`（`chmod 600`），僅限授權 LAN Session／Parent PIN 讀取並加 `Cache-Control: private, no-store`。家長頁提供一鍵同時清除 `face_embeddings` 與 `data/avatars/*.webp`（`DELETE + VACUUM`），搭配 30–90 天遙測 TTL。
*   **金鑰與權限邊界**：建置期 Gemini API Token 僅存於 `~/keys/` 並於離線建置進程載入，與執行期服務完全隔離；所有視覺端點需驗裝置／工作階段 Token，`/parent/*` 強制雜湊 PIN 驗證。

### Performance & Latency
*   **雙機併發預算**：常態遊戲 API < 1 QPS（突發 5–10 QPS）；雙機 0.5 FPS 快照合計 1.0 QPS、區域網路頻寬 ~25–40 KB/s；Linux 筆電單一隔離 ML 子行程穩態單核 CPU 佔比 ~5–12%（登入瞬間偶發 SFace ~30–50ms），總常駐記憶體 ~350–500 MB。
*   **客戶端流暢度與記憶體衛生**：單關傳輸上限 ≤ 10 MB，圖片統一 WebP 縮放，音檔按關卡預解碼至 `AudioBuffer`（確保點擊回饋延遲 < 100ms）並於切換關卡顯式釋放，防止低價 Android 平板或 iPad 觸發 OOM 重載；SQLite 專注遙測改採每 15–30 秒記憶體彙總批次寫入，不與答題交易搶鎖。

### Rollout, Migration & Rollback
*   **M1 → M2 硬隔離與降級**：透過 `VISION_ENABLED` Feature Flag 確保 M1（純 5 關數學 RPG）可獨立部署驗證；M2 任一故障（無權限、憑證過期、暗光、ML Worker 崩潰）於 0ms 靜默退化至純觸控與大頭貼模式，不中斷課程與存檔。
*   **內容包與資料庫安全回滾**：不可變目錄 `content_packs/vX.Y.Z/` 透過原子指標切換，內容雜湊檔名搭配 `Cache-Control: public, max-age=31536000, immutable`（`manifest.json` 採 `no-cache`）杜絕跨版本音畫殘留快取；SQLite 遷移前自動執行 Online Backup API 建立快照，搭配 Missing-ID Fallback 確保程式與內容回滾零進度遺失。
*   **啟動自檢與憑證預警**：伺服器啟動執行 <500ms 分級 Preflight（`core_ready` 失敗拒絕啟動；`vision_ready` 失敗軟降級並於 `/parent/status` 亮紅燈），憑證剩餘 `< 30` 天自動顯示續期告警。

--------------------------------------------------------------------------------

### Additional Resources

*   [RFC 與腦力激盪規格](./happy_learning_rpg.md)
*   [原始概念摘要](../../concepts_brief.md)
*   [專案 README（English）](../../README.md) 與 [專案 README（繁體中文）](../../README.zh-TW.md)
*   開源字型與台灣詞庫依賴：`ButTaiwan/bpmfvs`（`BpmfGenSenRounded`／`BpmfIansui`，OFL 1.1）、`g0v/moedict-data`（台灣教育部破音字對照表）
*   開源視覺模型：`opencv/opencv_zoo`（`face_detection_yunet_2023mar.onnx`、`face_recognition_sface_2021dec.onnx`）與 Google MediaPipe `face_landmarker.task`

### Future Improvements

*   **階段 6–100 關擴張與 `multi-agent-orch` 離線內容工廠**：在 V1 前 5 關驗證無人留存與學習成效後，啟用預留之 `clock_face_v1`（雙色指針時鐘）、擴充二位數加減、九九乘法表（2–9）與除法，並於 21 關起將 `multi-agent-orch` 接入既有 `tools/build_pack.py` 四向確定性驗證閘門，批量擴充英文、公共輕聲／多節點自我保護品德與國文科。
*   **多裝置擴充**：直接沿用既有跨平台前端與 `mkcert` 流程，無需改碼即可擴展至平價 Android 平板（螢幕固定）或 iPad（標準 Safari + 引導使用模式）。

--------------------------------------------------------------------------------

## Detailed Implementation Plan

實作嚴格遵守 **M1 核心數學 RPG（`VISION_ENABLED=false` 即可完整驗證遊玩）→ M2 本機 HTTPS 視覺模組（隔離 `spawn` 子行程）** 的分層建置順序。以下列出所有需新增或修改之檔案及其職責（本節不含實作程式碼）。

### Target Files to Create/Modify

#### 一、專案設定、文件與維運腳本

#### 1. `pyproject.toml` (Create)
*   **Type / Scope**: Python 專案與依賴宣告（使用專案 `.venv`）。
*   **Proposed Changes**: 宣告執行期核心依賴（`fastapi`, `starlette>=0.41`, `uvicorn[standard]`, `pydantic>=2.7`）、選配視覺群組 `[vision]`（`opencv-python-headless>=4.8.0`, `mediapipe`, `numpy`）、建置管線群組 `[build]`（`fonttools[woff]`, `brotli`, `google-genai`）與測試群組 `[dev]`（`pytest`, `pytest-asyncio`, `httpx`, `playwright`, `ruff`, `mypy`），確保 M1 可不裝視覺依賴獨立運行。

#### 2. `.env.example` (Create)
*   **Type / Scope**: 環境變數範本（不含任何機密或硬編碼模型名稱）。
*   **Proposed Changes**: 定義 `APP_HOST`、`APP_PORT`、`TLS_CERT_FILE`、`TLS_KEY_FILE`、`VISION_ENABLED`、`DB_PATH`、`BACKUP_DIR`、`ACTIVE_PACK_PATH`、`GEMINI_API_KEY_FILE`（指向 `~/keys/` 路徑）、`GEMINI_TTS_MODEL`、`GEMINI_TTS_VOICE` 等動態設定欄位。

#### 3. `scripts/run_server.sh` (Create)
*   **Type / Scope**: Linux 筆電單鍵啟動腳本。
*   **Proposed Changes**: 啟用 `.venv`，透過 `systemd-inhibit --what=idle:sleep` 防止筆電休眠，偵測是否設定 TLS 憑證（決定 `uvicorn` 啟用 `--ssl-certfile/--ssl-keyfile` 或本機 `localhost` 開發模式），並於終端輸出紅／綠 Preflight 健檢橫幅與區網連線位址。

#### 4. `scripts/setup_local_https.sh` (Create)
*   **Type / Scope**: 本機 `mkcert` TLS 憑證簽發與年度葉憑證續期腳本。
*   **Proposed Changes**: 依靜態 DHCP IP 與 Avahi `.local` 主機名簽發效期 `<= 365` 天之 SAN 葉憑證至 `certs/`（`chmod 600`），印出 `rootCA.pem` 匯出指引與簽發後將 `rootCA-key.pem` 移出筆電之安全提示。

#### 5. `scripts/launch_kiosk_client.sh` (Create)
*   **Type / Scope**: 共用筆電（媽媽筆電）兒童安全啟動腳本（同時於文件提供 Windows／macOS 對應指令）。
*   **Proposed Changes**: 以獨立 Chromium／Chrome 使用者設定檔搭配 `--app=<URL>`／`--kiosk` 全螢幕模式開啟，隔離媽媽工作分頁與書籤。

#### 6. `README.md` 與 `README.zh-TW.md` (Modify)
*   **Type / Scope**: 雙語專案說明文件（依使用者規則同步維護各語系版本）。
*   **Proposed Changes**: 實作落地後更新專案狀態、加入快速啟動／共用筆電 10 分鐘護眼輪流指引、各平台相機與憑證設定步驟，並建立 `CHANGELOG.md` 記錄 V1（M1/M2）變更歷程。

#### 7. `CHANGELOG.md` (Create)
*   **Type / Scope**: 版本變更日誌。
*   **Proposed Changes**: 採 Keep a Changelog 格式記錄 V1 M1 核心與 M2 視覺模組交付項目。

---

#### 二、離線建置期內容管線（`content_src/` 與 `tools/`）

#### 8. `content_src/curriculum_v1.json` (Create)
*   **Type / Scope**: V1 5 關課綱拓撲定義（`curriculum_graph` + `challenge_slot`）。
*   **Proposed Changes**: 宣告 S1（10 以內兩鎖暖身）、S2（10–20「一共有」十格框湊十）、S3（10–20「還剩下」十格框拆十）、S4（10–20「比誰多／比誰少」條狀圖＋環保綠救援犬回收微漫畫 `slot_kind: "story_beat"`）、S5（三類綜合 4 塊護甲 Boss 戰）之不可變語意 `stage_id`、`slot_id`、`pool_ref`、`dispatch_beat_id` 與過關裝備獎勵 `reward_part_ids`（S1 `badge_rookie`、S2 `hat_police_blue`、S3 `goggles_fire_red`、S4 `vest_eco_green`+`cape_eco_green`、S5 `hat_gold_captain`+`frame_rescue_cruiser`）。

#### 9. `content_src/templates/math_s1_s5/*.json` (Create — 10–15 份參數化模板)
*   **Type / Scope**: 參數化小二加減應用題模板。
*   **Proposed Changes**: 定義 `{actor, vehicle, item, a_range, b_range, op, allow_carry, allow_borrow, layout_frame, ConceptContract}`、2–3 格救援分鏡與 1 條含可讀破音字標註（如 `數[ㄕㄨˇ]`、`還[ㄏㄞˊ]`）之 6–10 字動作框架字幕。

#### 10. `content_src/templates/ethics_eco_01.json` (Create)
*   **Type / Scope**: V1 環保綠救援犬資源回收微漫畫節點（3–5 格）。
*   **Proposed Changes**: 定義具象視覺分鏡、1–3 詞短英文語音、每格 6–10 字破音字標註字幕、平靜低喚醒不當行為後果與正向回饋選擇（豁免數學同構重試題池）。

#### 11. `world_registry/{characters,vehicles,bosses,biomes,sfx,mission_dispatch,avatar_parts}.json` 與 `world_registry/assets/` (Create)
*   **Type / Scope**: 宣告式汪汪隊風格原創視覺、派任務過場、紙娃娃裝備與音效登錄（支援 `world_registry/local/` 圖檔與 `names.json` 本機顯示名稱覆寫）。
*   **Proposed Changes**: 定義總部指揮官＋5 隻色系職能救援犬（警犬藍／消防紅／工程黃／飛行粉／環保綠）× 4–5 表情 SVG/WebP 立繪、救援載具、瞭望塔總部與黃昏背景、Boss 與裂痕護甲圖層、每關 3–5 秒派任務與過關回報節拍（英文預製音檔採職能代號避免改名重錄）、分層紙娃娃 SVG 部位與錨點（`vehicle_frame`、`cape_back`、`uniform_body`、`eyewear`、`headgear`、`chest_badge`）、統一 WebP 縮放物件圖示（骨頭、餅乾、回收物）與 CC0 輕柔點擊／破甲音效。

#### 12. `tools/schemas.py` (Create)
*   **Type / Scope**: 建置期與執行期共用之單一真相 Pydantic v2 Schema。
*   **Proposed Changes**: 定義 `ContentPackManifest`、`CurriculumGraph`、`ChallengeSlot`（含 `interaction_type` 鑑別聯集 `two_lock_math_v1 | micro_comic_v1 | clock_face_v1`）、`VariantPool`、`LocalizedRichCue`、`ConceptContract`、`WorldRegistry`、`MissionDispatchBeat`、`AvatarPartSpec` 與 `LocalNameOverrides`。

#### 13. `tools/expand_and_validate.py` (Create)
*   **Type / Scope**: 參數化展開器與四向確定性驗證閘門。
*   **Proposed Changes**: 展開每槽 4–8 題同構變體；以明確算術分派驗證無意外進退位、誘答項唯一非負、`canonical_signature` 池內唯一、英文單複數文法正確，並驗證數學數值／`en_text`／`zh_tw`／`visual_groups` 四向一致；內建無頭通關模擬器驗證 Boss 4 塊護甲公式在獨立／L2 輔助下絕不死鎖。

#### 14. `tools/compile_bpmf_font.py` (Create)
*   **Type / Scope**: 台灣直式注音 `BpmfIVS` 編譯與字型子集驗證器。
*   **Proposed Changes**: 對照台灣教育部破音字表將可讀標註編譯為 `U+E01E0–U+E01E5`（遇未標註破音字直接報錯），剝離 IVS 碼點後斷言可見字數落於 `[6, 10]`；呼叫 `pyftsubset --retain-all-variation-sequences --layout-features=* --flavor=woff2` 產出雜湊字型檔並用 `fontTools.ttLib.TTFont` 驗證 `cmap` Format 14 `uvsDict` 100% 覆蓋，輸出破音字稽核清單。

#### 15. `tools/build_audio_gemini.py` (Create)
*   **Type / Scope**: 建置期離線 Gemini API AOT 英文音檔編譯器。
*   **Proposed Changes**: 從 `GEMINI_API_KEY_FILE`（`~/keys/`）讀取金鑰、從環境變數讀取動態模型與聲線名稱；依 `sha256(text + voice + speed)` 快取避免重算，輸出經 `ffmpeg` 轉碼為單聲道 AAC-LC `.m4a`（`mp4a.40.2`, 44.1/48kHz, 64–96kbps, `-movflags +faststart`, 去靜音, `-16 LUFS`），驗證時長合理性並寫入含 `human_verified` 欄位之 `audio_manifest.json`。

#### 16. `tools/build_pack.py` (Create)
*   **Type / Scope**: 一鍵不可變內容包組裝入口。
*   **Proposed Changes**: 串接展開驗證、注音字型編譯、音檔編譯與圖片 WebP 檢查，輸出不可變目錄 `content_packs/vX.Y.Z/` 與 SHA-256 `manifest.json`，通過所有閘門後原子更新 `content_packs/active_pack.json`。

---

#### 三、後端核心服務（M1 Core — `app/`）

#### 17. `app/config.py` (Create)
*   **Type / Scope**: 環境變數與運行期組態載入（Pydantic Settings）。
*   **Proposed Changes**: 載入 `VISION_ENABLED`、TLS 路徑、SQLite 路徑、預設計時參數（`turn_soft_cap_seconds=600`, `turn_cooldown_seconds=600`, `daily_active_quota_seconds=1800`, `daily_wall_cap_seconds=2700`）與 `RLIMIT_CORE=0` 安全初始化。

#### 18. `app/db/connection.py` 與 `app/db/migrations/001_init.sql` (Create)
*   **Type / Scope**: SQLite WAL 連線管理、`PRAGMA user_version` 遷移與 Online Backup 熱備份引擎。
*   **Proposed Changes**: 實作 WAL 初始化（`busy_timeout=5000`, `foreign_keys=ON`, `chmod 600`）、`BEGIN IMMEDIATE` 交易輔助、遷移前／每日結束自動執行 SQLite Online Backup API（保留 14 份快照）與 `wal_checkpoint(TRUNCATE)`；`001_init.sql` 建立 `profiles`（含 `avatar_photo_path`, `avatar_style`, `avatar_anchor_json`, `equipped_parts_json`, `unlocked_parts_json`）, `devices`, `face_embeddings`, `daily_usage_ledger`（含 `locker_visits_this_turn`）, `active_encounter_checkpoint`, `variant_exposure`, `stage_progress`, `telemetry_events`, `parent_settings` 九張表。

#### 19. `app/services/content_loader.py` (Create)
*   **Type / Scope**: 不可變內容包與 `world_registry`（含本機圖檔與 `names.json` 覆寫目錄）載入器。
*   **Proposed Changes**: 驗證 `manifest.json` 檔案完整性與 SHA-256，載入 `mission_dispatch.json`、`avatar_parts.json` 與選配之 `world_registry/local/names.json`，提供只讀關卡／槽位／題池／紙娃娃裝備查詢介面，支援內容包原子重載。

#### 20. `app/services/quota_service.py` (Create)
*   **Type / Scope**: 伺服器權威活躍計時與單輪 10 分鐘軟上限狀態機。
*   **Proposed Changes**: 依 `profile_id` 與 `Asia/Taipei` 換日計算活躍秒數（連續 >60 秒無觸控且非專注暫停扣秒）、單輪軟上限（預設 10 分鐘＋10 分鐘冷卻供兄弟輪流接手）、每日 30 分鐘活躍配額與 45 分鐘牆上硬上限、黃昏預告與 90–120 秒寬限收尾，並處理單帳號單活躍 Session 租約互斥。

#### 21. `app/services/encounter_service.py` (Create)
*   **Type / Scope**: 兩鎖應用題評分、Shuffle-Bag 重試換題、雙框架 Boss 戰與紙娃娃裝備解鎖引擎。
*   **Proposed Changes**: 實作 `SHA-256` 確定性 Shuffle-Bag（雙胞胎首題錯開、`attempt_id` 選項洗牌、跨輪排除 `last_served_variant_id`、Missing-ID Fallback）、兩鎖驗證（Lock 1 未過拒絕 Lock 2）、`boss_frame`＋`recharge_frame` 雙框架檢查點、`attempt_id`＋`turn_seq` 冪等防連點、獨立破甲與 L2 充能公式；通關時冪等寫入該關 `reward_part_ids` 至 `profiles.unlocked_parts_json`，並驗證穿戴請求僅引用已解鎖裝備。

#### 22. `app/services/telemetry_service.py` (Create)
*   **Type / Scope**: 行為遙測記錄、盲猜偵測與雙軌學習診斷聚合器。
*   **Proposed Changes**: 寫入 append-only `telemetry_events`（含 30–90 天 TTL 清理），計算雙胞胎各自獨立之「題意關係判斷正確率」、「計算正確率與無壓力平均反應秒數」、衝動連點／位置偏好警示、重試不重複斷言稽核與 CSV/JSON 匯出。

#### 23. `app/services/preflight.py` (Create)
*   **Type / Scope**: 啟動 <500ms 分級自檢模組。
*   **Proposed Changes**: 執行 `core_ready`（內容包雜湊、音檔與 `BpmfIVS` 存在性、SQLite WAL 可寫，失敗拒啟）與 `vision_ready`（TLS 憑證剩餘天數與 SAN IP、ONNX／MediaPipe 模型 SHA-256 與 dummy frame 暖機，失敗軟降級並於家長頁標紅）。

#### 24. `app/routes/{health,auth,sessions,encounters,telemetry,parent,assets}.py` (Create)
*   **Type / Scope**: FastAPI 路由層（含認證與原始二進位上限中介軟體）。
*   **Proposed Changes**: 實作 Technical Plan §3 所列全部端點（含 `POST /api/v1/parent/avatar/{profile_id}`、`GET /api/v1/profiles/{profile_id}/avatar` 之 `Cache-Control: private, no-store`、`PUT /api/v1/profiles/{profile_id}/equipment` 及擴充 `DELETE /api/v1/parent/biometrics` 一併刪除 `data/avatars/*.webp`）；強制 `/api/v1/auth/face-scan`、`/api/v1/vision/frame`、`/api/v1/parent/enroll/*`、`/api/v1/parent/avatar/*` 僅收 `application/octet-stream` 且 `Content-Length <= 100 KB`；`/parent/*` 與 `/dev/font-audit` 套用雜湊 PIN Session 驗證；靜態雜湊資產下發 `Cache-Control: public, max-age=31536000, immutable`，`manifest.json` 下發 `no-cache`；驗證 Starlette `>= 0.41+` 支援 `206 Partial Content`。

#### 25. `app/main.py` (Create)
*   **Type / Scope**: FastAPI 應用組裝與 Lifespan 管理。
*   **Proposed Changes**: 掛載中介軟體、路由、靜態前端頁面（HTML5 History API fallback）、Lifespan 啟動 Preflight、依 `VISION_ENABLED` 啟動／關閉 M2 視覺子行程，並排程每日 SQLite 熱備份與 `wal_checkpoint(TRUNCATE)`。

---

#### 四、後端隔離視覺子行程（M2 Vision Sidecar — `app/vision/`）

#### 26. `app/vision/worker.py` (Create)
*   **Type / Scope**: `multiprocessing` (`spawn`) 獨立推論子行程入口。
*   **Proposed Changes**: 於 import OpenCV／MediaPipe 前鎖定 `OMP_NUM_THREADS=1`、`OPENBLAS_NUM_THREADS=1`、`MKL_NUM_THREADS=1` 與 `cv2.setNumThreads(1)`；載入 `YuNet`、`SFace` 與 `MediaPipe FaceLandmarker`（`RunningMode.IMAGE`）；提供無狀態 `run_face_login(jpeg_bytes, enrolled_vectors)`（`FR_COSINE >=` 雙重門檻＋`faces==1`＋基準 `yaw_0/pitch_0`）、`run_attention_frame(jpeg_bytes, baseline, game_phase, last_touch_age_sec)`（推論完立即釋放緩衝、0 串流影格落盤），以及建檔期一次性 `process_portrait_avatar(jpeg_bytes, style)`（`YuNet` 5 點錨點計算＋選配本機輕量 OpenCV 卡通化濾鏡；當 `VISION_ENABLED=false` 時由主服務改走純居中裁切或預設救援犬頭像，零 CV 依賴）。

#### 27. `app/vision/attention_engine.py` (Create)
*   **Type / Scope**: 多模態專注力融合與 EMA 遲滯平滑器（記憶體內運作）。
*   **Proposed Changes**: 維護每台裝置的 10–15 秒滑動視窗 EMA、觸控優先覆寫（`<=20s`）、`THINKING_DOWN` 低頭數手指寬容、`luma < 35` 標記 `SIGNAL_LOST`（不計入分母）、離席 ≥20–25s＋90–120s 冷卻喚回判定、每 15–30 秒產出批次彙總寫入 SQLite，以及記憶體單幀覆寫式校準標註圖產生器。

#### 28. `app/vision/manager.py` (Create)
*   **Type / Scope**: M2 Facade、每裝置 `maxlen=1` Latest-Frame-Wins 槽位與 Circuit Breaker。
*   **Proposed Changes**: 管理 `ProcessPoolExecutor(mp_context=get_context("spawn"))`，強制 `timeout=1.0s`，連續 3 次逾時或捕捉 `BrokenProcessPool` 開啟斷路器並回覆 `{ ml_available: false, retry_after_sec: 30 }`，同時提供安全受控退避重啟，確保主行程零阻塞。

---

#### 五、跨平台零編譯前端（`web/` — Native ES Modules + HTML/CSS + SVG）

#### 29. `web/index.html` 與 `web/styles/{base,workspace,parent}.css` (Create)
*   **Type / Scope**: 兒童主入口與響應式樣式表（移除 `apple-mobile-web-app-capable`，採 History API 路由）。
*   **Proposed Changes**: 載入 `<link rel="preload" as="font" type="font/woff2" crossorigin>` `BpmfIVS` 字型、定義 `touch-action: manipulation`、`-webkit-user-select: none`、`100dvh`＋safe-area、`Calm-Solve → Exciting-Payoff` 視覺分層與 ≥64×64px 觸控按鈕規範。

#### 30. `web/js/state_machine.js` (Create)
*   **Type / Scope**: 前端單一真相純函式 Reducer FSM。
*   **Proposed Changes**: 實作 Technical Plan §2.4 完整狀態集合（含 `MISSION_DISPATCH`、`REWARD_EQUIP` 與受「每輪限進 1 次、單次 ≤ 60 秒」護欄約束之 `GEAR_LOCKER`）、嚴格時間相位分離（手部示範 → 英文優先窗 → 靜音常駐注音 → 卡片操作）、400ms 換題防誤觸與 1–1.5 秒連點冷卻、`turn_seq`／`attempt_in_flight` 冪等鎖、10 分鐘輪流冷卻退回掃描器與 30 分鐘日落軟著陸轉場。

#### 31. `web/js/media_controller.js` (Create)
*   **Type / Scope**: 跨平台音訊佇列與低頻相機擷取控制器。
*   **Proposed Changes**: 強制開局手勢先 `await getUserMedia(..., audio: false)` 再解鎖 `AudioContext` 與特徵偵測 `navigator.audioSession.type = 'playback'`（加靜音 `<audio>` fallback）；管理關卡級 `AudioBuffer` 預解碼與釋放；以 `1px × 1px opacity: 0.01` `<video>` 與複用離屏 `<canvas>` 等比縮放輸出 0.5 FPS 原始二進位 JPEG（`in_flight` 鎖、`track.onended`／`visibilitychange` 自癒）；登入後立即隱藏預覽；若 `VISION_ENABLED=false` 或相機失敗直接零錯誤退化。

#### 32. `web/js/api_client.js` (Create)
*   **Type / Scope**: 後端通訊與斷線補傳封裝。
*   **Proposed Changes**: 封裝所有 REST API 與 raw binary 上傳、心跳同步、短暫斷線本機重試佇列（exponential backoff）與前端健康遙測批次上報（`window.onerror`、`audio_ctx_state`、`camera_state`、`font_loaded`、`rapid_tap_burst`）。

#### 33. `web/js/components/{login_scanner,mission_dispatch,paper_doll_svg,gear_locker,story_panels,two_lock_math,ten_frame_svg,bar_compare_svg,boss_arena,eco_comic,twilight_overlay}.js` (Create)
*   **Type / Scope**: 兒童遊戲 UI 純渲染元件與 SVG 教具。
*   **Proposed Changes**: 實作汪汪隊掃描框與 3–4 秒自動浮現大頭貼（顯示紙娃娃頭像或預設救援犬，冷卻中兄弟顯示休息中）、3–5 秒瞭望塔派任務與過關回報過場、分層 SVG 真人頭像紙娃娃渲染器（零拖曳、零 `<canvas>`）與過關單鍵穿戴／限時整備櫃、2–3 格救援分鏡與 4–6 秒無文字小手示範、第一鎖語意關係卡、第二鎖互動十格框與上下對齊條狀圖、離散 4 塊護甲 Boss 與充電支線錨點、環保微漫畫、過關正向專注徽章、溫和喚回氣泡與黃昏睡覺儀式；統一綁定 `Pointer Events` 與鍵盤快捷鍵（`1`–`4`, `Space`）。

#### 34. `web/parent.html`、`web/js/parent_dashboard.js` 與 `web/font_audit.html` (Create)
*   **Type / Scope**: 家長 PIN 登入、雙胞胎獨立分頁診斷頁、人臉註冊精靈與字型實機稽核頁。
*   **Proposed Changes**: 實作分頁獨立視圖（禁止並排比較圖）呈現題意判斷率 vs 計算速度、0–100 專注分數與狀態占比、刷臉 margin 日誌、憑證／音訊／相機健康燈號、5–10 張照片註冊流程、單張紙娃娃頭像拍攝／上傳（含「本機輕量卡通化濾鏡／原臉裁切」切換與即時 SVG 頭盔錨點微調預覽）、按需校準預覽開關、10m/30m 輪流設定、一鍵刪特徵與本機頭像／停用鏡頭／匯出備份，以及 `/dev/font-audit` 全部 V1 `BpmfIVS` 字幕渲染檢核頁。

---

#### 六、自動化測試與驗證套件（`tests/`）

#### 35. `tests/unit/test_content_pipeline.py` (Create)
*   **Type / Scope**: 建置管線確定性驗證單元測試。
*   **Proposed Changes**: 驗證 10–15 份模板展開、無意外進退位、四向數值一致、破音字未標註必報錯、剝離 IVS 後 6–10 字驗證、`TTFont` `cmap` Format 14 覆蓋檢查與無頭 Boss 可通關求解器。

#### 36. `tests/unit/test_encounter_and_quota.py` (Create)
*   **Type / Scope**: 後端核心狀態機、Shuffle-Bag、裝備獎勵與計時單元測試。
*   **Proposed Changes**: 驗證兩鎖順序強制、重試 100% 不重複上一題與跨輪邊界排除、`boss_frame`/`recharge_frame` 隔離不覆寫、Missing-ID Fallback、過關裝備解鎖冪等性、未解鎖裝備穿戴請求必擋、`GEAR_LOCKER` 每輪 1 次／60 秒上限、SQLite WAL 併發寫入與 `turn_seq` 冪等性、活躍計時 >60s 暫停、10 分鐘單輪冷卻與 30 分鐘日鎖重置。

#### 37. `tests/unit/test_vision_and_attention.py` (Create)
*   **Type / Scope**: M2 視覺邏輯與安全隱私測試（含合成圖與 Mock Worker）。
*   **Proposed Changes**: 驗證異卵雙胞胎 `FR_COSINE` 雙重門檻（Top-1 + Margin）與多人入鏡拒識、觸控優先覆寫與 `THINKING_DOWN` 零扣分、`luma < 35` 標記 `SIGNAL_LOST`、Circuit Breaker 降級、`> 100 KB` 與非二進位上傳必擋、課中／登入推論全程零磁碟寫入檔案斷言，以及單張紙娃娃頭像 EXIF 剝除、`chmod 600`、`private, no-store` 回應標頭與 `DELETE /api/v1/parent/biometrics` 同步刪除頭像並退回預設救援犬。

#### 38. `tests/e2e/test_gameplay_playwright.py` (Create)
*   **Type / Scope**: 跨瀏覽器端對端測試（Playwright Chromium + WebKit）。
*   **Proposed Changes**: 實測 `VISION_ENABLED=false`（M1 純核心）與 `VISION_ENABLED=true`（假相機串流＋模擬退化）之完整 CUJ 1–4（含瞭望塔派任務過場 → 兩鎖作答 → 重試換題 → 通關 `REWARD_EQUIP` 單鍵穿戴至紙娃娃頭像 → 10 分鐘輪流切換與家長 `/parent/status` 報表），驗證 OpenAPI 合約一致、零 JS Console 錯誤、字型載入無 FOIT 與 `206 Partial Content` 音檔回應。

---

### Verification Plan

*   **Content Build & Deterministic Gate**: 執行 `python -m tools.build_pack` 驗證全部 V1 模板展開、四向一致性、`BpmfIVS` `cmap` Format 14 覆蓋、無頭 Boss 可通關性與 `.m4a` 時長／`-16 LUFS` 正規化皆為零錯誤通過。
*   **Unit & Integration Tests**: 於專案 `.venv` 執行 `pytest tests/unit --cov=app --cov=tools --cov-fail-under=80`，斷言後端與建置工具分支／行覆蓋率 ≥ 80%，涵蓋所有狀態機邊界與重試不重複不變量。
*   **Static Analysis & Linting**: 執行 `ruff check app tools tests`、`mypy app tools` 與前端 ES Modules 語法／OpenAPI 合約檢查，要求零錯誤。
*   **Cross-Browser E2E (Playwright)**: 執行 `pytest tests/e2e` 分別於 Chromium（模擬筆電／Android Chrome）與 WebKit（模擬 iPadOS Safari）驗證 M1 獨立運行、M2 視覺降級、兩鎖作答、重試換題、10 分鐘輪流切換與家長 `/parent/status`。
*   **Real-Hardware Sign-Off（上線給雙胞胎前實機驗收）**:
    1. 於媽媽筆電開啟獨立 Chrome Profile 全螢幕與外接滑鼠，實機檢核 `/dev/font-audit` 全部直式注音與破音字無跑版、無缺字。
    2. 實際以兩位異卵雙胞胎於居家日常／偏暗光線完成 5–10 張註冊並檢視 `/parent/status` 刷臉 `top1_cosine` 與 `margin` 分布，確認 10 分鐘單輪結束後另一位兄弟可無大人介入直接接手，且硬碟零原始影格檔案生成。

--------------------------------------------------------------------------------

<!-- Provenance: Indicates initial structural drafting via EGM. -->

*Drafted with EGM*
