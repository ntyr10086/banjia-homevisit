# 伴家同行：兒少家庭追蹤訪視管理系統

動態網頁設計期末專題 Demo｜團隊：第＿＿組（待填）

把「兒少家庭促進追蹤訪視關懷服務方案」的家訪流程搬上網頁：派案、約訪、訪前安全報備、關懷訪視紀錄、風險回報、審核到結案，由系統自動計算時限，並以 WebSocket 即時推播保護情事與外訪安全狀態。

> 系統內所有人名、地址、電話與案情皆為虛構的展示資料。

![督導儀表板](docs/screenshots/02_dashboard_super.png)

---

## 1. 功能一覽

| 流程環節 | 系統功能 | 對應表單 |
|---|---|---|
| 派案 | 集中篩派案窗口填寫並簽署派案單 → 縣市督導／主管檢核簽署才派出 → 受案單位服務窗口指派關訪員；未完成培訓、見習與審查的關訪員不能被指派 | 派案單（表一） |
| 電話約訪 | 聯繫紀錄（時間、方式、對象、結果）；派案後 3 日內未約成自動標示；約成後自動列出「前 1 日電話確認」待辦 | 新增：聯繫紀錄 |
| 訪前準備 | 訪前安全評估（暴力史、藥酒癮等）＋出發報備；勾高風險自動建議兩人同行；沒有前 1 日確認、預計超過晚上 8 點結束，都要寫原因 | 新增：訪前安全評估與外訪報備 |
| 訪視中 | 一鍵「報平安」與「緊急求救」；超過預計返回時間未報平安，自動通知集中篩派案窗口、主管與受案單位窗口；實習生不能單獨外訪，只能由帶領社工列為同行者 | 新增 |
| 訪後紀錄 | 關懷訪視紀錄表：五面向十子項四等第、表單跳題、「不佳／極差」必填說明、顯示上次評估；與上次訪視間隔不到 1 週要寫加訪原因；每月訪視次數未達 2 次列入待辦 | 關懷訪視紀錄表（附件二） |
| 風險回報 | 勾選保護情事立即推播集中篩派案窗口、主管與受案單位窗口，24 小時內須簽收；簽收保護情事要填「已通報時間與對象」（法定通報≠系統簽收）；脆弱需求 72 小時 | 第十四項 |
| 審核 | 受案單位窗口簽署 → 集中篩派案窗口審核 → 縣市督導／主管覆核，三關都通過才算核定；實習生寫的紀錄前面多一關「帶領社工審核」；任一關退回，修改後從第一關重簽 | 紀錄表簽核欄 |
| 結案 | 系統預帶結案原因與風險因子；受案單位窗口簽署 → 集中篩派案窗口決定結案、繼續追蹤或轉派 → 主管同意，或不同意並說明原因 | 結案評估表（附件三） |
| 家訪錄音 | 取得案家同意後在瀏覽器錄音（或上傳手機錄音檔）→ 加密保存 → 本機語音辨識轉成逐字稿 → 校對 → 本機 AI 整理成訪視摘要並帶入紀錄表；音檔 30 天後自動刪除，只留逐字稿 | 新增 |
| 追蹤 | 案件頁以表格呈現五面向歷次等第變化 | — |
| 家系圖與生態圖 | 在網頁上用手指或筆畫，系統依形狀自動變成工整符號（圈＝女、方＝男、三角、X＝過世、直線／鋸齒＝婚姻、親子、衝突）；判斷不確定時跳出可能選項讓社工點選。也可以拍照上傳手繪圖，交給**本機** Ollama 看圖模型（預設 qwen2.5vl）依符號表辨識，社工確認後才存。存成成員、關係、外部系統資料，每次存檔留一個版本；可帶入訪視紀錄表「家庭關係」「家庭支持」說明欄、更新案家成員，訪視紀錄最上面顯示當次家系圖 | 新增 |
| AI 小幫手 | LangChain Agent + Ollama 本地 LLM，以工具查詢案件概況、評估趨勢、待辦 | — |

五種角色的權限：

- **家庭關訪員**（`worker1`、`worker2`；乙單位 `worker3`；新進未審查合格 `worker4`）：只看到指派給自己的案件，看得到完整聯絡資料，填聯繫紀錄、外訪報備、訪視紀錄、結案評估；`worker1` 是實習生的帶領社工，負責審核實習生寫的紀錄
- **實習生**（`intern1`）：看得到帶領社工的案件（個資遮罩、不能查看完整資料）、可新增聯繫紀錄、撰寫訪視紀錄交帶領社工審核；**不能自己建立外訪報備**，只能由帶領社工列為同行者，同行時可報平安、求救
- **受案單位服務窗口**（`orgwin`＝幸福社區發展協會，`orgwin2`＝安心家庭服務協會）：只看本單位、已派出的案件；指派關訪員、簽署訪視紀錄與結案評估表（第一關）
- **集中篩派案窗口**（`window`，在縣市家防中心）：填寫並簽署派案單、審核訪視紀錄（第二關）、決定結案或轉派、簽收風險回報
- **縣市督導／主管**（`super`，在縣市家防中心）：簽署派案單後才派出、覆核訪視紀錄（第三關，通過才核定）、覆核結案決定

所有展示帳號的密碼都是 `demo1234`，首頁按「登入系統」進入登入頁，點帳號即可快速登入。

### 資安設計

| 項目 | 做法 |
|---|---|
| CSRF | 自行實作：session 存隨機 token，16 個 POST 表單帶隱藏欄位 `_csrf`，fetch 帶 `X-CSRFToken` 標頭；token 不符回 400 |
| SECRET_KEY | 讀 `.env`；沒設定或沿用範例值時每次啟動隨機產生，不使用固定預設值 |
| WebSocket | 預設只接受同網域連線（`CORS_ORIGINS` 可另外開放） |
| 個資遮罩 | 承辦關訪員看完整資料；其他角色看到「張○芳」「0900-***-233」「○○市東區＊＊＊」，窗口與主管選擇事由後開放 10 分鐘，寫入 `audit_logs`，主管在「個資稽核」頁查看；實習生不能查看 |
| 重設展示資料 | 只有縣市督導／主管可以操作 |

### 家訪錄音與逐字稿

| 項目 | 做法 |
|---|---|
| 錄音 | 瀏覽器 MediaRecorder API（webm／opus，32 kbps，1 小時約 15 MB）；不能錄音時改上傳手機錄音檔。麥克風只在 https 或 localhost 可用，DevTunnel 是 https |
| 同意 | 錄音前必須記錄「誰同意、口頭或書面」並勾選已說明，否則後端拒收 |
| 加密 | 音檔以 Fernet（AES＋HMAC）加密後才寫入 `data/recordings/`，金鑰在 `.env` 的 `RECORDING_KEY` |
| 語音辨識 | `stt.py` 用 **faster-whisper**（本機執行，CPU 可用，MIT 授權），預設模型 `small`；可換聯發科 Breeze-ASR-25（臺灣華語、中英夾雜）或 Breeze-ASR-26（臺語）的 CTranslate2 版本 |
| 摘要 | 逐字稿先遮蔽電話、地址，再交給本機 Ollama 整理 3～5 句客觀摘要；Ollama 未啟動時用規則式；摘要只是草稿，帶入紀錄表後須自行確認 |
| 誰能聽 | 錄音的人、該案關訪員（帶領社工）、主管（須填事由）；受案單位窗口與集中篩派案窗口不能聽（待訪談確認）。每次播放寫入 `audit_logs`，回應標頭 `no-store` |
| 保存 | 音檔保存 `RECORDING_DAYS`（預設 30）天後自動刪除，也可在確認逐字稿後手動刪除 |

安裝語音辨識（選用）：

```powershell
uv sync --extra stt          # 或 pip install faster-whisper "av<19" opencc-python-reimplemented
```

第一次轉錄會下載模型到本機快取（small 約 460 MB），之後不需網路。沒安裝時頁面會標示「無法自動轉錄」，可手動輸入逐字稿；展示時可設 `STT_MODE=demo` 回傳示範逐字稿（畫面會標示「示範」）。

### 待訪談確認的假設

教材沒有寫清楚、目前由本組推定的兩件事，集中在 `codes.py`，訪談確認後改一行設定即可：

| 設定 | 目前假設 | 另一種做法 |
|---|---|---|
| `ASSIGNER_ROLE` | 派到受案單位後，由受案單位服務窗口指派關訪員（`"org_window"`） | 集中篩派案窗口直接指派（`"window"`） |
| `RECORD_DEADLINE_STOP` | 「1 週內交紀錄」算到紀錄送達集中篩派案窗口（`"待派案窗口審核"`） | 關訪員送出就算（`"待受案單位簽署"`） |

## 2. 使用技術與課程對應

本專題只使用「動態網頁設計」課程投影片教過的技術：

| 技術 | 課程章節 | 本專題用途 |
|---|---|---|
| Python、uv 虛擬環境 | ch2、ch4、ch6 | 後端語言與套件管理（`pyproject.toml`） |
| HTML5 語意標籤、表單、表格 | ch3 | 三張核心表單與新增表單 |
| CSS：盒子模型、Flexbox、Grid、@keyframes、RWD | ch3 | 版面、即時通知動畫、手機版（關訪員多用手機） |
| JavaScript：DOM、事件、fetch | ch3 | 表單跳題、必填檢查、AI 聊天、簽收不重新整理 |
| Flask：路由、GET／POST、Jinja2 模板繼承、靜態檔 | ch4 | 全部頁面（`templates/base.html` 為母版） |
| RESTful API、Flask-SocketIO（WebSocket） | ch5 | `/api/*`；保護情事、求救、外訪逾時即時推播 |
| MongoDB（pymongo）、JSON 資料庫、`.env`、Atlas、Render | ch6 | 9 個集合；連不到 MongoDB 時自動改用 JSON 檔 |
| Ollama 本地 LLM、System Prompt | ch7 | AI 小幫手使用 `llama3.2`，個資不送雲端 |
| LangChain：`@tool`、`create_agent` | ch8 | Agent 以三個工具查詢資料庫 |

與課程範例的兩個差異：

1. Flask-SocketIO 使用 `async_mode="threading"`（課程範例為 eventlet），因為 AI 呼叫是同步阻塞的，eventlet 也不支援 Python 3.13 以上。搭配 `simple-websocket` 仍是走 WebSocket。
2. `socket.io.min.js` 放在 `static/`，不從 CDN 載入，訪談現場沒有網路也能展示。

## 3. 安裝與執行

### 方法 A：uv（課程使用的方式）

```powershell
cd banjia
uv sync
copy .env.example .env      # macOS／Linux 用 cp
uv run python app.py
```

### 方法 B：venv + pip

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python app.py
```

開啟 <http://localhost:5000>。第一次啟動會自動建立展示資料；以主管 `super` 登入後，頁尾的「重設展示資料」可隨時還原。

### 資料庫

- **有安裝 MongoDB**：`.env` 設定 `MONGO_URI=mongodb://localhost:27017`，啟動後可在 MongoDB Compass 的 `banjia` 資料庫看到資料。
- **沒有 MongoDB**：設定 `USE_JSON_DB=1`（或連不到 MongoDB 時自動切換），資料存在 `data/*.json`。
- **雲端**：把 `MONGO_URI` 換成 MongoDB Atlas 連線字串。

頁尾會顯示目前是哪一種資料庫模式。

### AI 小幫手（選用）

1. 安裝 [Ollama](https://ollama.com)，執行 `ollama pull llama3.2`
2. 確認 Ollama 在背景執行，`.env` 的 `AI_MODE=auto`
3. 沒有 Ollama 時會自動改用規則式回覆，訊息下方會標示目前模式

### 部署到 Render（ch6-5）

1. 把專案上傳到 GitHub（`.env` 與 `data/` 已列在 `.gitignore`）
2. Render 建立 Web Service，Start Command：`uv run python app.py`
3. Environment Variables 加入 `MONGO_URI`（Atlas）、`SECRET_KEY`、`PYTHON_VERSION=3.12.6`、`AI_MODE=rule`（Render 上沒有 Ollama）

## 4. 3 分鐘 DEMO 腳本

建議開兩個瀏覽器視窗：左邊登入督導 `super`，右邊用無痕視窗登入關訪員 `worker1`（可用手機尺寸）。

| 時間 | 操作 | 要講的重點 |
|---|---|---|
| 0:00 | 督導儀表板 | 狀態統計、每案的 3 日約訪／7 日首訪、每月 2 次訪視、前 1 日確認由系統自動計算 |
| 0:30 | 關訪員開 C115-0072 →「訪前安全評估與報備」，勾「暴力史」，預計時間選「2 分鐘」，報備出發 | 督導畫面右側即時出現外訪中（WebSocket） |
| 1:00 | 關訪員填「關懷訪視紀錄」：某項選「極差」→ 說明欄變必填；第十四項勾「疏忽」→ 送出 | 督導畫面立刻跳出保護情事通知 |
| 1:40 | 督導點「填通報資料並簽收」，選通報對象與時間；案件頁看五面向歷次趨勢 | 系統簽收≠法定通報，兩個時間都留下來 |
| 2:00 | 關訪員按「緊急求救」 | 督導畫面紅色閃爍；若 2 分鐘未報平安也會自動警示 |
| 2:30 | AI 小幫手問「C115-0087 下次訪視要注意什麼？」 | 本地 LLM 不外傳個資 |

## 5. 資料庫設計

原規劃為 21 張關聯式資料表，依 MongoDB 文件模型精簡為 9 個集合。只會跟主文件一起讀取的一對多明細改為嵌入陣列，減少 JOIN。

| 集合 | 內容 | 嵌入陣列 | 對應原規劃 |
|---|---|---|---|
| `users` | 帳號、姓名、角色、單位、密碼雜湊 | — | users、organizations |
| `cases` | 派案單：案號、類型、案情、關訪員、狀態 | `members`、`dispatch_items`、`contacts` | cases、household_members、dispatch_requests、contact_logs |
| `safety_checks` | 訪前安全評估與外訪報備 | `risks` | safety_checks |
| `visits` | 關懷訪視紀錄 | `assessments`、`services`、`vulnerable`、`protection`、`risk_factors`、`reviews` | visits、visit_participants、visit_assessments、visit_services、reviews |
| `alerts` | 風險回報、拒訪、逾時、求救；簽收人與時間 | `items` | risk_reports |
| `closures` | 結案評估與督導決定 | `reasons`、`risk_factors` | closures、closure_reasons、closure_risk_factors、referrals |
| `ai_logs` | AI 對話紀錄 | — | — |
| `audit_logs` | 查看完整個資、上傳／播放／刪除錄音的人員、事由、時間、IP | — | audit_logs |
| `recordings` | 家訪錄音：案家同意、加密音檔路徑、逐字稿、摘要、保存期限 | `consent` | 新增 |

未納入 MVP：督導紀錄、費用核銷、居家安全檢核結果。代碼表改為 `codes.py`，時限參數集中在 `codes.DEADLINES`。

`cases` 範例文件：

```json
{
  "_id": "c1a2b3c4",
  "case_no": "C115-0072",
  "case_type": "哭哭案",
  "dispatch_date": "2026-10-28 09:00",
  "worker_id": "u_worker1",
  "status": "服務中",
  "members": [{"name": "吳佳婷", "relation": "母", "is_caregiver": true}],
  "dispatch_items": [{"item": "關心照顧者身心狀況", "note": "..."}],
  "contacts": [{"at": "2026-10-29 10:00", "method": "電話", "result": "約成"}]
}
```

## 6. API 與 WebSocket 事件

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/cases` | 目前登入者可見的案件與時限（JSON） |
| GET | `/api/stats` | 案件類型分布、7 日內首訪達成率、平均簽收時間（窗口、督導） |
| POST | `/api/assistant` | AI 小幫手，body：`{"question": "..."}` |
| POST | `/alerts/<id>/ack` | 簽收警示；保護情事須帶 `reported_to`、`reported_at` |

| WebSocket 事件 | 方向 | 說明 |
|---|---|---|
| `alert_new` | 伺服器 → 窗口、督導 | 保護情事、脆弱需求、拒訪、逾時、求救 |
| `alert_ack` | 伺服器 → 窗口、督導 | 某筆警示已被簽收 |
| `outing_update` | 伺服器 → 窗口、督導 | 外訪報備狀態變更 |
| `notify` | 伺服器 → 個人 | 新派案、紀錄核定或退回、逾時提醒 |
| `sos` | 關訪員 → 伺服器 | 緊急求救 |

背景工作 `watch_outings()` 每 15 秒檢查一次外訪報備，超過預計返回時間就升級為警示。

## 7. 專案結構

```
banjia/
├─ app.py            Flask 路由、權限、SocketIO 事件、外訪逾時背景工作
├─ logic.py          資料範圍、時限計算、個資遮罩、教材規則檢查
├─ db.py             資料存取層：MongoDB／JSON 自動切換
├─ codes.py          表單選項與時限參數（代碼表）
├─ seed.py           展示資料
├─ ai_assistant.py   LangChain Agent + Ollama，含規則式備援
├─ stt.py            本機語音轉文字（faster-whisper）
├─ recordings.py     錄音加密、保存期限、逐字稿整理成摘要
├─ templates/        Jinja2 模板（base.html 為母版）
├─ static/           style.css、app.js、socket.io.min.js
├─ docs/screenshots/ 畫面截圖
├─ pyproject.toml、requirements.txt、.env.example
```

## 8. 限制與後續

- 這是概念驗證版本：已有密碼雜湊、CSRF、個資遮罩與查看稽核，但沒有雙因子登入與欄位加密，不可存放真實個案資料。
- 系統回報不取代《兒童及少年福利與權益保障法》第 53 條的法定通報；畫面已提示立即危險請撥打 113 或 110。
- 後續可加入督導紀錄、費用清冊、居家安全檢核表，以及與縣市保護資訊系統的匯出介接。

## 9. 團隊分工（待填）

| 成員 | 負責 |
|---|---|
| ＿＿＿（隊長） | 系統架構、Flask 路由與權限、SocketIO 即時通知 |
| ＿＿＿ | 前端頁面、表單互動、RWD |
| ＿＿＿ | MongoDB 集合設計、展示資料、部署 |
| ＿＿＿ | LangChain／Ollama AI 小幫手、訪談與需求整理 |

## 自動化測試

`tests/` 內有 52 個 pytest（含 `test_recordings.py` 9 項：同意、加密、轉錄、存取範圍、播放稽核、刪除與到期清除、摘要帶入紀錄表）：`test_flows.py` 涵蓋角色資料範圍、派案單主管簽核、訪視紀錄三關簽核、結案決定與覆核、實習生不能單獨外訪、五種角色開啟每個頁面；`test_rules.py` 涵蓋關訪員資格、訪視間隔、前 1 日確認、20:00、CSRF、個資遮罩與稽核、保護情事通報欄位、實習生紀錄由帶領社工先審、實習生草稿勾保護情事也立即通知帶領社工，以及兩個假設可切換。測試一律使用暫存的 JSON 資料庫，不會動到展示資料。

```powershell
uv run --with pytest pytest -q     # 或：pip install pytest 後執行 pytest -q
```


## 部署到 Render（免費方案）

專案根目錄的 `render.yaml` 已寫好設定：gunicorn 單一 worker＋多執行緒（Flask-SocketIO threading 模式的要求）、規則式 AI 小幫手、示範逐字稿。

1. 把專案推到 GitHub（`.env`、`data/` 已在 `.gitignore`，不會上傳）。
2. 登入 Render → **New → Blueprint** → 選這個 repo → **Apply**，Render 會讀 `render.yaml` 建立服務。
3. 部署完成後打開 `https://<服務名稱>.onrender.com`。

免費方案的限制：

- 閒置 15 分鐘會休眠，下次開啟要等約 1 分鐘喚醒（展示前先開一次）。
- 沒有永久硬碟：沒接資料庫時，休眠或重新部署後資料會回到範例案件；上傳的錄音也會清掉。
- 要保留資料：到 MongoDB Atlas 建免費 M0 叢集，Network Access 允許 `0.0.0.0/0`，在 Render 的 Environment 新增 `MONGO_URI`（Atlas 連線字串），並把 `USE_JSON_DB` 改成 `0`。
