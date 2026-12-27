# Pup Quest：狗狗救援大冒險（Happy Learning）

> **歷史文件註記（Superseded）：** 本文件為早期腦力激盪紀錄；現行 V1 設計（原創貓貓救援隊 `Meow Quest`、單台共用筆電 10 分鐘輪流首發、Gemini AOT TTS 與紙娃娃系統）請一律以 [meow_quest_v1_design.md](docs/designs/meow_quest_v1_design.md) 為準。

* **Author:** adombciha
* **Date:** 2026-12-27
* **Repository:** https://github.com/adombciha/happy-learning

## Overview

本專案為兩位台灣國小二年級、發展遲緩且專注力不足的**異卵雙胞胎兄弟**，建置一套運行於家長 Linux 筆電區域網路（不對外公開）的 iPad 網頁學習系統（標準 Safari 搭配 iPadOS 引導使用模式）。兩位孩子英文為零基礎初心者，已能自行閱讀附直式注音的 6–10 字繁體中文短句；數學方面**已會基本加減運算，但核心痛點為「計算常出錯、速度太慢，且看不懂應用題題意而直接亂回答」**。系統以**汪汪隊風格之狗狗救援隊（瞭望塔總部、多色系職能救援犬、專屬救援載具與任務徽章）**包裝成類勇者鬥惡龍（Dragon Quest）的關卡式 RPG，支援兩台 iPad 透過**網頁刷臉輔助登入（OpenCV 預訓練模型＋頭像零卡死保底）**、家長全程不介入、步驟級自動儲存、筆電伺服器權威的每日 30 分鐘鎖定控管，以及**雙端即時專注力評鑑**（家長診斷頁量化分數＋兒童遊戲內純正向故事化回饋）。

系統底層採可擴展至 100 關、橫跨四科（數學、英文、品德／道德、國文）的資料驅動架構；為控管交付風險，**第一版（V1）聚焦為「5 關小二加減應用題理解與十格框提速降錯＋1 個環保品德微漫畫節點」的垂直切片**，內部採 **M1 核心數學 RPG（`VISION_ENABLED=false` 獨立可玩）→ M2 選配本機 HTTPS 視覺模組（刷臉登入＋即時專注力）** 硬隔離交付，並以手工參數化模板搭配確定性建置驗證腳本產出靜態資源包（`multi-agent-orch` 延至 21 關以上擴張期導入）。核心教學設計為**純英文語音（`en-US`）＋常駐 6–10 字繁體中文直式注音字幕（`BpmfIVS`）＋無文字手部動畫示範**，將傳統 25–40 字小二數學應用題拆解為 **2–3 格狗狗救援情境分鏡＋強制兩鎖推算卡**，搭配正向破防 Boss 戰（無 Game Over 重打）與**重試硬不變量：每次答錯重試或錯題充能，必須切換為同一概念方向的全新同構題，不可重複原題**。

## Analysis

### Goldfish 審查覆蓋狀態（Round 1 全視角＋Round 2 語言/重試轉向＋Round 3 相機/辨識/專注力重審）

| Reviewer Lens | Round 1 | Round 2（語言與重試） | Round 3（相機、刷臉與專注力） |
| --- | --- | --- | --- |
| `egm-zoom-out`（Contrarian / YAGNI） | completed | — | completed |
| `egm-design`（系統架構、成本、HTTPS 與失效模式） | completed | — | completed |
| `egm-comprehension`（UX、認知負荷與 ADHD 心理安全） | completed | completed | completed |
| `egm-codebase-details`（iPad Safari、音訊、字型與 CV 堆疊） | completed | completed | completed |
| `egm-implementation-readiness`（規格、重試與遷移安全） | completed | completed | —（契約併入 Round 3 技術與結構要求） |
| `egm-structural`（題池 Schema、狀態快照與擴展性） | completed | completed | —（視覺與狀態隔離併入設計要求） |
| `egm-inventive-catalyst`（TRIZ 矛盾消除與 IFR） | completed | completed | completed |

### 核心矛盾與發明式解法（TRIZ 與 Ideal Final Result）

1. **台灣小二數學應用題（25–40 字長題幹） vs. 6–10 字注音上限與「看不懂亂答／算慢常錯」痛點**
   - **解法模式（情境分鏡分割＋強制兩鎖推算卡＋十格框組塊）**：本專案數學主線聚焦五大主題：**加法、減法、乘法與九九乘法表、除法（平分／分裝與表內除法）、時鐘（整點、半點、幾點幾分）**。系統將每道應用題拆為 **2–3 格狗狗救援隊動態分鏡**（每格嚴守 6–10 字直式注音＋1–4 字短英文語音＋具象動畫物件）：
     - 分鏡 1（原有狀態）→ 分鏡 2（事件變化）→ 分鏡 3（**強制兩鎖推算作答**）：**第一鎖（題意轉譯鎖，過關前隱藏數字答案）**強制先點選語意關係卡（如「合起來變多 `+`」／「拿走變少 `-`」；比較型「比誰多／少」搭配上下對齊條狀圖標示落差），選對後物件才動畫合併或劃掉並解鎖**第二鎖（十格框視覺推算鎖）**，以五格／十格框呈現「湊十／拆十」結構（無倒數計時壓迫），推算後點選數字卡破甲。
   - **Ideal Final Result**：從機制上阻斷沒看懂題目就直接抓數字亂猜，並在無時間焦慮下以視覺組塊提升加減準確率與速度。

2. **異卵雙胞胎網頁刷臉登入精準度 vs. 無人看管 0% 登入卡關保證**
   - **解法模式（反轉為敘事預選器＋免訓練預載 ONNX＋雙重門檻＋3–4 秒自動保底）**：放棄從頭訓練模型與脆弱的傳統 Haar/LBPH，採用 `opencv-python-headless >= 4.8.0` 內建預訓練 ONNX 模型 **`cv2.FaceDetectorYN`（`face_detection_yunet_2023mar.onnx`, ~230 KB）＋ `cv2.FaceRecognizerSF`（`face_recognition_sface_2021dec.onnx`, ~38 MB）**。家長於 `/parent/enroll` 為每人拍攝 5–10 張日常光線／角度照片，僅提取並儲存 128 維特徵向量於 SQLite（原圖零落盤，免訓練）。
     - **異卵雙胞胎防誤認契約**：注意 OpenCV `FR_COSINE` 回傳**相似度（越大越像，判定用 `>=`）**。因異卵雙胞胎共享約 50% 基因，判定必須同時滿足 `faces == 1`、絕對門檻（`S_top1 >= 0.42–0.45`）、雙胞胎間距門檻（`S_top1 - S_top2 >= 0.08–0.12`）與 2 秒內 2/3 幀一致投票。
     - **零卡死保底（Zero Lockout）**：將刷臉從硬性認證閘門反轉為「汪汪隊基地掃描器」智慧預選。命中時顯示單鍵確認頭像（防止極端誤認污染另一人存檔）；若 3–4 秒超時、暗光、雙人擠框（`faces > 1` 提示一次掃一人）、或鏡頭遭拒／故障，**嚴禁紅叉或無限重試**，直接平滑浮現高對比大頭貼單鍵按鈕（搭配該台 iPad 綁定之裝置先驗）確保 0% 卡關。

3. **雙端即時專注力評鑑（「家長＋遊戲內都要」） vs. ADHD 鏡頭分心、羞恥焦慮與低頭數手指誤判**
   - **解法模式（多模態互動優先引擎＋雙端非對稱投影＋正向故事化鷹架）**：
     - **判定階層（觸控覆寫鏡頭，絕不冤枉低頭算數）**：(a) 過去 **15–20 秒內**有主動操作十格框／兩鎖卡片／重播語音，一律判為 **`ENGAGED`（專注中）**，無視低頭或手遮側邊鏡頭；(b) 低頭（`Δpitch` 向下、臉仍在畫面內）歸為 **`THINKING_DOWN`（低頭數手指／思考中，100% 不扣分）**；(c) 僅於無觸控且連續 **≥15–20 秒臉部離席（`AWAY`）**或 **≥20–25 秒大幅側頭離軸（`|Δyaw| > 40°–45°`）**，經 **10–15 秒 EMA＋遲滯平滑**才下調狀態；暗光（`luma < 35`）或鏡頭中斷標為 `signal_lost` 從分母排除，絕不計 0 分；多人入鏡時鎖定畫面中央最大主臉，兒童端完全靜默不反應（避免兄弟搶鏡遊戲），僅於家長頁標註 `co_presence`。
     - **兒童遊戲內投影（純正向、零干擾）**：登入完成**立即隱藏相機預覽**（防 ADHD 對鏡頭做鬼臉）；答題期間**嚴禁出現即時數字分數、百分比、跳動能量條或紅字分心警告**，救援狗狗專注徽章在解題期完全靜止（守住 `Calm-Solve`），僅於**過關結算**依穩定投入點亮光暈／質性貼紙（如 `「超穩定的救援隊長！」`）。確認持續離席／離軸 ≥20–25 秒（單機冷卻 ≥90–120 秒且不打斷播音）時，由狗狗發出一次無羞辱故事化喚回（`"Ready, Captain?"`／`「隊長，再聽一次題目嗎？」`）附帶重播大按鈕。
     - **家長投影（`/parent/status`）**：雙胞胎採**獨立分頁（禁止並排比較長條圖）**，顯示即時與歷史綜合專注分數（0–100）、專注節奏區間、狀態占比（專注作答／低頭算數／離席次數）、以及「光線偏暗參考度低」警示與「低頭數手指不扣分」說明。

4. **雙 iPad 連續 30 分鐘相機與 CV 推論 vs. iPad Safari 穩定性、音訊完整度與單機筆電算力**
   - **解法模式（iPad 低頻快照＋筆電隔離 `spawn` 子行程＋原始二進位零落盤）**：徹底放棄瀏覽器端 WASM/WebGL 模型（避免 30 分鐘發熱與 WebKit Jetsam 閃退）與 WebRTC 串流。
     - **iPad 前端擷取**：使用單一複用離屏 `<canvas>`，`<video autoplay playsinline muted>` 以 `1px × 1px opacity: 0.01` 掛載 DOM（**嚴禁 `display: none`**，否則 WebKit 暫停硬體解碼產出全黑幀），以 `ideal` 解析度約束（`480×360` max `640×480`、等比縮放、不鏡像原圖上傳）與 `in_flight` 鎖在登入期 2 FPS、課中 **0.5 FPS（每 2 秒 1 張 ~10–18 KB JPEG）**透過 `Content-Type: application/octet-stream` 原始二進位上傳（雙機總頻寬 < 40 KB/s）。
     - **Linux 筆電隔離推論**：嚴禁在 FastAPI `async def` 或預設 `ThreadPoolExecutor` 跑 OpenCV（`FaceDetectorYN`/`SFace` 非執行緒安全易 `SIGSEGV`），亦嚴禁 Linux 預設 `fork()`（與 OpenCV/MediaPipe 背景執行緒互斥鎖死鎖）。改以 **`ProcessPoolExecutor(max_workers=1..2, mp_context=multiprocessing.get_context("spawn"))`** 載入模型並強制 `OMP_NUM_THREADS=1`、`cv2.setNumThreads(1)`；每台裝置採 **`maxlen=1` Latest-Frame-Wins 覆寫槽位**＋`timeout=1.0s`＋Circuit Breaker，CV 故障或逾時自動降級為純觸控模式，**絕不影響 FastAPI 答題與 SQLite WAL 自動存檔**。
     - **精準頭姿與側邊鏡頭視差校正**：因 YuNet 僅有 5 點無法可靠區分說話／微笑與視線，專注力推論採用無狀態 **MediaPipe `FaceLandmarker`（`RunningMode.IMAGE`, `output_facial_transformation_matrixes=True`, `output_face_blendshapes=True`，Linux CPU 單幀 15–35ms，安全跨 2 台 iPad 無 timestamp 衝突）**，並於 1–2 秒**刷臉登入瞬間記錄基準 `(yaw_0, pitch_0)`**，後續皆算相對偏移 `Δyaw / Δpitch`，一次抵銷非最新款 iPad 橫放側邊前鏡頭 15°–25° 的先天偏角。

5. **重試必換同構新題＋自然靜態英文語音 vs. V1 單人家長手動維護成本**
   - **解法模式（參數化應用題模板＋建置期 AOT 預編譯＋確定性驗證閘門）**：家長為 V1 5 關手寫約 10–15 份參數化數學模板（每份只配定型動作框架 `BpmfIVS` 字幕）＋ 1 份環保品德微漫畫 JSON。建置期確定性展開每格 4–8 題同構變體池（共約 150–210 段 2–4 秒英文整句），以本地離線神經 TTS 預編譯為 `sha256` 快取之靜態 `.m4a`（V1 總計約 5–9 MB），並做數學、文法與音畫四向一致性驗證。

6. **純英文語音＋常駐 6–10 字直式注音字幕 vs. ADHD 注意力分裂與跳過英文聽力**
   - **解法模式（嚴格時間相位分離＋非冗餘通道分工）**：常駐注音列（6–10 字）僅承載操作行動框架（不劇透英文目標詞），英文語音限 1–4 具象詞（0.8–0.85× 語速）對應脈動視覺物件，0 音量下仍可 100% 視覺解題；嚴格錯開「4–6 秒手部示範 → 0–1.2 秒英文優先窗（注音暗態不跳動）→ 靜音亮起常駐注音 → 卡片操作區」時間相位。

7. **鷹架教學（L1/L2）與重試換題硬不變量 vs. 零 Game Over 正向破防 Boss 戰**
   - **解法模式（兩段式錯題收束＋同框架只換數值＋離散護甲雙框架存檔）**：答錯 `v1` 先鎖定輸入播放 1.5–3 秒非懲罰視覺收束動畫，再翻牌切換維持相同版面／角色主題與同等或更低數值的新變體 `v2` 計分重試。Boss 採離散護甲（4 塊），解題期靜止收合（Calm-Solve），答對才展開 2–3 秒破甲動畫（Exciting-Payoff）；獨立答對 `-1` 護甲，L2 輔助通過 `+1` 充能格（2 格觸發合力破甲並標記 `assisted`）；進入 1–2 題裝備充電支線時保留 Boss 殘血與雙層檢查點（`boss_frame`＋`recharge_frame`）防止覆寫 `last_failed_variant_id`。

8. **30 分鐘強制鎖定與品德節點邊界**
   - 由筆電 SQLite WAL 權威控管每日 30 分鐘額度（隔日 `Asia/Taipei 00:00` 重置、家長 PIN 解鎖）＋裝置綁定與單活躍 Session 互斥＋黃昏瞭望塔軟著陸（剩 5 分鐘預告禁開新關，到期寬限 90–120 秒完成當前題落地快照後鎖定）。V1 的 1 個品德節點鎖定為汪汪隊風格「環保綠救援犬資源回收微漫畫」（3–5 格平靜低喚醒自然後果，豁免數學同構重試題池），「自我保護」延至後續多節點章節。

### 跨視角關鍵平台、PKI 與維運硬要求

1. **推翻純 HTTP 與 Standalone PWA：改採 `mkcert` 本機 HTTPS＋標準 Safari（`egm-codebase-details` / `egm-design`）**
   - **本地 HTTPS 必要契約**：iPadOS Safari 在非 HTTPS 區網停用 `navigator.mediaDevices`。須於 Linux 筆電設定路由器 **DHCP 靜態 IP 保留＋Avahi mDNS `.local`**，以 `mkcert` 簽發 SAN 同時含靜態 IP 與 `.local`、**效期 ≤ 365 天**的葉憑證並由 `uvicorn --ssl-certfile --ssl-keyfile` 直接終結 TLS（單機入口不額外加反代）。兩台 iPad 一次性完成**兩步驟 Root CA 信任**（安裝描述檔 → `設定 → 一般 → 關於本機 → 憑證信任設定` 開啟完全信任）。簽發後將 **`rootCA-key.pem` 移出運行筆電磁碟離線保存**，**嚴禁啟用 HSTS**，並於啟動檢查與 `/parent/status` 加入**憑證到期前 30 天強制告警**。
   - **放棄 Standalone PWA 避開權限重問缺陷（WebKit Bug `#215884` / `#327237`）**：iPadOS「加入主畫面」獨立模式每次冷啟動皆會重彈相機授權框，與無人監督及引導使用模式衝突。V1 改用**標準 Safari 書籤開啟**（移除 `apple-mobile-web-app-capable`，使用 HTML5 History API 路由、禁用 `#` hash），事前由家長於 Safari 網址列 **`aA → 網站設定 → 相機 → 允許`** 持久化該站點授權，再用 iPadOS **引導使用模式（Guided Access）停用上方網址列區域觸控**並設「自動鎖定：永不」。

2. **iPadOS 相機與 Web Audio 音訊通道協調及 `BpmfIVS` 字型驗證（`egm-codebase-details`）**
   - **嚴格音訊啟動順序**：iPadOS 啟動 `getUserMedia({ video: ..., audio: false })` 仍會重協商系統 Audio Session 導致 `AudioContext` 暫停或音量變小。必須在開局大按鈕點擊事件中**先 `await getUserMedia(..., audio: false)`，再建立／`resume()` `AudioContext` 並設定 `navigator.audioSession.type = 'playback'`**（加靜音 `<audio>` fallback 避開實體靜音鍵）；監聽 `track.onended`、`audioCtx.onstatechange` 與 `visibilitychange` 自動自癒，音檔統一單聲道 `.m4a`（AAC-LC, `-16 LUFS`, 禁用 `.ogg`），Starlette 鎖定 `>= 0.41+`。
   - **`BpmfIVS` 直式注音防呆**：源檔採可讀破音字標註（`數[ㄕㄨˇ]`、`還[ㄏㄞˊ]`）編譯為 `BpmfIVS`（未標註報錯），剝離 IVS 碼點後驗證 `[6, 10]` 字；`pyftsubset --retain-all-variation-sequences --layout-features=* --flavor=woff2` 搭配 `TTFont` 驗證 `cmap` Format 14 `uvsDict` 完整覆蓋；提供 `/dev/font-audit` 實機檢查。

3. **隱私零落盤、三層內容 Schema 與家長可觀測性（`egm-design` / `egm-structural` / `egm-codebase-details`）**
   - **兒童影像隱私最小化**：嚴禁使用 FastAPI `UploadFile`（會 spool 至 `/tmp`）或 Base64 JSON（422 錯訊易漏圖進日誌）；強制使用 `application/octet-stream`（`Content-Length <= 100 KB` 硬擋）於記憶體推論完立刻 `del` 緩衝並關閉 `RLIMIT_CORE = 0`；SQLite 僅存 128 維向量（`chmod 600`）與每 15–30 秒批次彙總的純數值遙測，提供家長**一鍵刪除所有生物特徵**（`DELETE` + `VACUUM`）與一鍵停用鏡頭開關。所有視覺端點須驗證裝置 Token，`/parent/*` 強制家長 PIN。
   - **三層正規化內容 Schema**：`curriculum_graph` → `challenge_slot` → `variant_pool`（不可變語意 ID、`active: false` 軟下架、後端 Shuffle-Bag＋Missing-ID Fallback），搭配 `world_registry` 與語系資料化 `LocalizedRichCue`（預留 `clock_face_v1` 雙色時鐘原語與未來國文科 `zh-TW` 語音）。
   - **分級啟動 Preflight 與 `/parent/status` 監控**：啟動自檢拆為 `core_ready`（數學驗證、音檔雜湊、字型 IVS、SQLite WAL，硬閘門）與 `vision_ready`（TLS 憑證剩餘天數＋SAN IP 檢查、YuNet/SFace/FaceLandmarker SHA-256＋dummy frame 暖機，軟降級）；`/parent/status` 呈現雙胞胎獨立分頁之題意判斷率／計算速度、專注分數與狀態分布、刷臉相似度／margin 稽核日誌、`camera_state`、`audio_ctx_state`、推論延遲與 `tls_cert_days_remaining`，並提供按需單次拉取記憶體疊加校準預覽以確認鏡頭擺放與光線（建議 45°–60° 立架橫放，鏡頭遠離慣用手）。

### 次生權衡（Secondary Trade-offs）

* 將相機與專注力直接納入 V1，迫使網路層從零設定純 HTTP 升級為 `mkcert` 本機 HTTPS（含兩台 iPad 憑證信任與年度葉憑證續簽）並放棄 Standalone PWA 改用標準 Safari＋Guided Access 遮擋網址列；透過 `VISION_ENABLED` 硬隔離與 M1→M2 實作排序，可確保核心數學 RPG 不受視覺層拖累。
* 導入 MediaPipe `FaceLandmarker` 取代純 YuNet 5 點推估頭姿，使 Linux 筆電記憶體增加約 100–150 MB（總計 ~350–500 MB），換取了對側邊鏡頭視差與低頭數手指的精準判定，避免對 ADHD 兒童造成大量假分心誤判。
* 雙端非對稱投影刻意隱藏兒童端即時數字分數並設 15–20 秒遲滯冷卻，雖使孩子無法即時看見分數變化，但根除了對鏡頭做鬼臉分心、低頭算數被扣分焦慮與兄弟互比心態。

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * 交付 V1 垂直切片（採內部 M1 核心 → M2 視覺模組硬隔離）：**5 關小二加減應用題理解與十格框流暢度（S1 10 以內兩鎖暖身 → S2 10–20「一共有」湊十 → S3 10–20「還剩下」拆十 → S4「比誰多／比誰少」條狀圖＋環保綠救援犬回收微漫畫 → S5 三類綜合正向破防 Boss 戰）**。
  * 鎖定 6–100 關五大數學主線（**加減乘除、九九乘法表、時鐘**，自 V1 預留 `clock_face_v1` 原語）及英文、品德與國文擴展骨架。
  * 實作 **V1 網頁刷臉輔助登入**（Linux 筆電隔離 `spawn` 子行程跑 OpenCV `YuNet`＋`SFace`，每人 5–10 張免訓練註冊，異卵雙胞胎雙重門檻＋3–4 秒零卡死大頭貼保底）。
  * 實作 **V1 雙端即時專注力評鑑**（0.5 FPS 原始二進位低解析快照→筆電 MediaPipe `FaceLandmarker`＋登入基準校正＋觸控優先融合；家長 `/parent/status` 獨立分頁看量化分數與診斷，兒童端零數字、零鏡頭預覽、僅過關正向徽章與長時間離席溫和喚回）。
  * 建立 **本機 HTTPS（`mkcert`＋Uvicorn TLS）＋標準 Safari 站點相機永久允許＋Guided Access 遮網址列** 之穩定連線架構，以及嚴格 `getUserMedia` → `AudioContext` + `audioSession='playback'` 初始化契約。
  * 建立汪汪隊風格視覺（外部可替換 `world_registry`＋`Calm-Solve → Exciting-Payoff` 分層）、純英文預製 `.m4a`＋常駐 6–10 字直式注音時間分離架構、無 Game Over Boss 戰與重試必換新同構題硬不變量、SQLite WAL 三表隔離＋每日 30 分鐘伺服器鎖定與日落軟著陸。
* **Out-of-Scope Non-Goals:**
  * 從頭訓練自訂 OpenCV/CNN 模型、使用脆弱的傳統 Haar/LBPH，或在 iPad 瀏覽器執行 WASM/WebGL 視覺 ML 與 WebRTC 連續視訊串流。
  * 在兒童遊戲畫面上顯示即時鏡頭預覽（登入後）、即時跳動專注分數／百分比、紅字分心警示或扣血懲罰，或在 `/parent/status` 並排比較雙胞胎分數。
  * 落盤儲存兒童相機原始影像幀（僅記憶體即算即丟與儲存 128 維向量／數值遙測）。
  * 以 iPadOS Standalone PWA（「加入主畫面」獨立模式）運行相機流程（因 WebKit Bug `#215884` 冷啟動重問權限），以及對 LAN 啟用 HSTS。
  * 直接顯示 25–40 字傳統文字應用題、單題倒數計時壓迫、錢幣／長度等未列入主線之數學單元。
  * 原生 iOS/iPadOS `.ipa` 打包、V1 串接 `multi-agent-orch` 或執行期 LLM、Web Speech API、`.ogg` 音檔、麥克風語音辨識、Drag-Only 拖曳、`<canvas>` 引擎、硬寫入受版權保護之《汪汪隊》官方抓圖與對外網部署。

## Alternatives Weighed

* **維持純 HTTP 區網與 iPadOS Standalone PWA（「加入主畫面」獨立模式）** — Rejected after Round 3：純 HTTP 下 iPadOS Safari 停用 `navigator.mediaDevices` 無法開啟相機；Standalone PWA 受 WebKit Bug `#215884` 影響每次冷啟動重問相機權限且與引導使用模式衝突。改採 `mkcert` 本機 HTTPS＋標準 Safari 站點永久授權＋Guided Access 遮擋網址列。
* **以傳統 OpenCV Haar/LBPH 或自訓深度學習模型實作雙胞胎刷臉登入** — Rejected：Haar/LBPH 抗光線與歪頭能力極差，自訓模型對 2 人封閉集合屬過度設計且易過擬合背景。改用 OpenCV 4.8+ 內建預訓練 `YuNet` + `SFace`（5–10 張照計算 embedding，零訓練）。
* **在 iPad 瀏覽器端跑 MediaPipe WASM/WebGL 或串流 WebRTC 即時算專注力** — Rejected：連續 30 分鐘在兩台 iPad 跑瀏覽器視覺 ML 易引發發熱、觸控卡頓與 WebKit Jetsam 閃退。改採 iPad 0.5 FPS 低解析原始二進位 JPEG 快照送 Linux 筆電單一隔離 `spawn` 子行程推論。
* **在兒童遊戲畫面即時顯示 0–100 專注分數條或鏡頭小窗** — Rejected：誘發 ADHD 兒童對鏡頭做鬼臉玩分數條，且低頭數手指誤判扣分將造成焦慮並引發雙胞胎互比。改採同一多模態引擎之雙端非對稱投影。
* **直接呈現台灣小二 25–40 字長文字應用題／於專案內硬寫入《汪汪隊》版權抓圖／Linux 開發免開發者帳號原生 iPad App** — Rejected in Rounds 1–2：分別因閱讀牆、版權與畫質不齊、及 macOS 編譯限制與免費 Apple ID 7 天過期死穴而捨棄。
* **執行期 `multi-agent-orch` 動態出題、Web Speech API / 音檔拼接、`t=0` 同步全翻譯字幕、純能量條移除 Boss 戰、傳統 DQ 迷宮／拖曳／Canvas 引擎／無後端純前端 PWA** — Rejected in Rounds 1–2（詳見前期審查紀錄）。

## Key Decisions & Staging for Next Steps

### 已鎖定共識（帶入 `/egm-draft`）
1. **V1 分層交付（M1 Core → M2 Vision 硬隔離）與數學五大主線**：
   - 數學主線聚焦 **加減乘除、九九乘法表、時鐘**；V1 5 關鎖定雙胞胎實際痛點（兩鎖作答防亂答＋十格框無壓力提速降錯：S1 10 以內兩鎖暖身 → S2 10–20「一共有」湊十 → S3 10–20「還剩下」拆十 → S4「比誰多／比誰少」條狀圖＋環保綠救援犬回收微漫畫 → S5 三類綜合 Boss 戰），S6–S100 依序展開時鐘（`clock_face_v1`）、二位數加減、九九乘法表、除法及英／品／國。
   - 透過 `VISION_ENABLED` Feature Flag 確保 M1 核心數學 RPG 零視覺依賴即可完整驗證，M2 掛入本機 HTTPS 與視覺子行程且任何相機／ML 故障於 0ms 靜默降級為純觸控模式。
2. **本機 HTTPS、標準 Safari 與音訊防衝突契約**：
   - 採路由器靜態 DHCP＋Avahi `.local`＋`mkcert`（葉憑證 ≤365 天，簽完移出 `rootCA-key.pem`，禁用 HSTS，Uvicorn 直接終結 TLS）；兩台 iPad 完成兩步驟 Root CA 信任後，以**標準 Safari**（`aA → 網站設定 → 相機 → 允許`＋History API 路由）搭配 Guided Access 停用網址列觸控與自動鎖定永不。
   - 嚴格遵守開局按鈕點擊後先 `await getUserMedia(..., audio: false)` → 再 `resume()` `AudioContext`＋設 `navigator.audioSession.type = 'playback'`；`<video autoplay playsinline muted>` 以 `1px × 1px opacity: 0.01` 掛載防黑幀。
3. **免訓練 OpenCV 刷臉＋隔離子行程專注力評鑑（雙端非對稱呈現）**：
   - 筆電獨立 `spawn` 子行程（`OMP_NUM_THREADS=1`, `cv2.setNumThreads(1)`, per-device `maxlen=1` drop-oldest, `timeout=1.0s`＋Circuit Breaker）載入 `opencv-python-headless >= 4.8.0`（`YuNet`＋`SFace`）與 `MediaPipe FaceLandmarker`（`RunningMode.IMAGE`）；原始影像採 `application/octet-stream`（≤100KB）記憶體即算即丟零落盤。
   - 刷臉採 5–10 張免訓練註冊＋異卵雙胞胎 `FR_COSINE` 雙重門檻（Top-1 + Margin）＋3–4 秒零卡死大頭貼保底；登入瞬間記錄 `(yaw_0, pitch_0)` 抵銷 iPad 側邊鏡頭偏角。
   - 專注力採「觸控優先覆寫鏡頭＋容忍低頭數手指」融合模型：家長 `/parent/status` 獨立分頁看 0–100 分數、狀態占比與健檢燈號（含憑證剩餘天數與一鍵刪特徵）；兒童端登入後隱藏預覽、零即時數字、僅過關正向徽章與持續離席 ≥20–25 秒之溫和故事喚回。
4. **汪汪隊視覺、時間分離雙語與重試／存檔基線**：
   - 外部 `world_registry` 載入原創汪汪隊風格素材（支援本機零改碼替換）＋`Calm-Solve → Exciting-Payoff` 分層；100% 預製 `en-US` `.m4a`＋時間錯開常駐 6–10 字 `BpmfIVS` 動作框架字幕＋4–6 秒手部示範；無 Game Over 離散護甲 Boss 戰＋兩段式錯題收束與同框架換題硬不變量（參數化模板展開＋雙框架 SQLite WAL 存檔＋Shuffle-Bag＋每日 30 分鐘伺服器鎖定與日落軟著陸）。
