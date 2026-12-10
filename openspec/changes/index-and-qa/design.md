# Design

## Context

- 動機見 proposal.md「Why」;行為契約見 `specs/`(`kb-index`、`kb-qa`、`llm-gateway`、`app-settings`)。
- 本 change 建立在階段 2(change `import-recordings-and-player`)的 design 上,以那份 design 為準:資料模型 D1(`categories`、`items`、`item_files`,`items.id` 給段落表接外鍵)、模組切分 D5(`app/services/library/`,`kb_files.py` 是知識庫唯一寫檔模組)、寫入集中守門 D9、API 契約 D11(集合路徑結尾帶斜線、錯誤一律 `{"detail": "<中文原因>"}`)、前端路由 D12(`/items/:id/play?t=<秒>`)。撰寫本文時(2026-12-10)階段 2 正由另一個 agent 實作中(工作樹已有 `kb_location.py`、`roles.py`、`transcripts.py`、`vue-router` 等未提交的改動);**本 change 的實作 MUST 在階段 2 完成並驗收後才開始**。
- 骨架現況:SQLite 已開 `PRAGMA foreign_keys=ON`(`app/database.py`),所以 `ON DELETE CASCADE` 有效;`app.spec` 以 `collect_submodules("app")` 收整個套件,註解要求「加了有原生庫的套件時加一個在打包版上執行的自測旗標」;`release.yml` 的 Windows job 只建置與冒煙、不跑 pytest(pytest 只在本機跑)。
- 參考實作 ReplyMocs(`C:\vue\ReplyMocs` HEAD `45b43c5`,只讀)讀過的部分與沿用程度:

  | 讀過的檔 | 內容 | 本 change 怎麼用 |
  | --- | --- | --- |
  | `backend/app/retrieval/bigram.py` | `tokenize`:非中英數字元當分隔、每段取相鄰兩字、單字段保留單字;`Bm25Index`(K1 1.2、B 0.75、標題權重 2),只對候選集合計分 | 照搬規則;候選集合改成「所選分類內且向量最新的段落」 |
  | `backend/app/retrieval/fusion.py` | `rrf_merge`:k=60、每路保底前 3 名(先向量路再字面路)、其餘依 RRF 分數補滿、最後依分數排序 | 照搬 |
  | `backend/app/retrieval/vectors.py` | 缺檔(`VectorsMissingError`)與不一致(`VectorsStaleError`)分開、互不為子類別;載入轉 float32、內積排名只計候選 | 照搬「缺檔與不一致分開」;一致性改為逐段雜湊(D4) |
  | `backend/app/retrieval/vector_build.py` | 計畫/預估/建置分離;每批 100 段、網路與服務端錯誤重試 3 次;寫暫存資料夾 → 以載入端同一套檢查驗證 → 整個資料夾換名,舊的先改名成 `.prev-*`;啟動時 `recover_interrupted_replace` | 照搬骨幹(D5) |
  | `backend/app/llm/gateway.py`、`transport.py` | 閘道先取金鑰再呼叫傳輸層(沒金鑰時傳輸層完全沒被碰);成功失敗都記用量;思考 token 取 `thoughts_token_count`(不含在 `candidates_token_count`);向量每段各包一個 `Content`;文件前綴 `title: none \| text: `、查詢前綴 `task: search result \| query: `;`FakeTransport` 放在 `app/llm/transport.py` | 骨幹照搬;**兩處刻意不同**:單價不明時費用為未知而不是 0(D7);假傳輸層放 `tests/` 不進產品程式(D8) |
  | `backend/app/llm/errors.py` | 六類:`no_key`、`invalid_key`、`quota`、`network`、`server`、`bad_response`,訊息不含原始例外 | 照搬,另加「金鑰無法解開」的訊息(D6) |
  | `backend/app/llm/pricing.py` | `compute_cost` 在 `price is None` 時回 `0.0`;預設文字模型常數是 `gemini-4-hydrogen`,單價表另有 `gemini-3.5-flash-lite`(0.30/2.50)與 `gemini-embedding-2`(0.20),查價 2026-12-08 | 公式照搬、`None` 的處理不照搬;本專案預設模型與單價依主 session 2026-12-10 的查價(D7) |
  | `backend/app/llm/secrets.py` | ctypes 呼叫 crypt32 `CryptProtectData`/`CryptUnprotectData`(`CRYPTPROTECT_UI_FORBIDDEN`),存 `{"dpapi": base64}`;非 Windows 存明文;解不開當作沒金鑰 | DPAPI 呼叫照搬;非 Windows 改為拒絕保存、解不開改為明說(D6) |
  | `backend/app/drafting/postprocess.py` | 代號正規式含全形與多種括號、一個括號多個代號;帳外代號**移除後照常顯示** | 正規式照搬;帳外代號改為**整份擋下**(D10) |

- 外部事實(主 session 2026-12-10 查證,本文直接引用,未自行重查):`gemini-3.5-flash` 標準層輸入 US$1.50、輸出(含思考 token)US$9.00 每百萬 token(ai.google.dev/gemini-api/docs/pricing、cloud.google.com/model-garden/pricing);`gemini-embedding-2` 文字輸入 US$0.20 每百萬 token(Google Cloud 線上價;開發者頁只確認批次 0.10);付費層的 prompt 與回應不用於改進產品,但啟用 Contributor Tier/資料分享則改適用免費條款(ai.google.dev/gemini-api/terms)。

## Goals / Non-Goals

**Goals:**

- 錄音項目自動切段、算向量,能在指定分類內問答,出處點了跳播。
- 向量與目前內容不一致時永遠看得出來、永遠不被拿來用。
- 每一分 Gemini 花費都有紀錄,單價不明不假裝成 0。
- 段落表與切段介面讓階段 4(PDF 頁碼、docx 標題路徑、txt/md 行號)只需加切段器,不改表結構與檢索。

**Non-Goals:**

- 文件的切段與匯入(階段 4);本 change 的段落表欄位為它預留,但沒有任何非錄音的切段器。
- 問答紀錄的保存與瀏覽、多輪追問、串流輸出回答。
- 搬移已有資料的知識庫(設定頁只在沒有項目時能改位置,D12)。
- 段長、重疊、取幾名等常數的調校:以常數起步,用真實資料問過再調(探索文件 §10「探索裡的數字只是估算」)。
- 向量資料庫、近似最近鄰索引(探索文件 §4.3:個人規模全部載入記憶體即可)。

## Decisions

### D1. 資料模型:migration `0003_index_and_settings`

```
segments     id PK | item_id FK→items.id ON DELETE CASCADE | seq Integer(項目內 0 起算)
             | text Text | text_sha256 String(64)
             | start_ms Integer NULL | end_ms Integer NULL            ← 時間範圍(錄音)
             | sentence_from Integer NULL | sentence_to Integer NULL  ← 句序範圍(錄音,與字幕逐句同序)
             | page Integer NULL                                      ← 頁碼(階段 4 PDF)
             | heading_path Text NULL                                 ← 標題路徑,JSON 字串陣列(階段 4 docx/md)
             | line_from Integer NULL | line_to Integer NULL          ← 原檔行號範圍,1 起算(階段 4 txt/md)
             | UNIQUE(item_id, seq) | CHECK((start_ms IS NULL) = (end_ms IS NULL))
item_index   item_id PK FK→items.id ON DELETE CASCADE
             | segmenter String(40)(切段器名稱＋版本,例 'recording/1')
             | source_sha256 String(64)(切段當下的來源指紋,D3)
             | error_code String(30) NULL | error_message Text NULL(最近一次索引工作的失敗)
             | updated_at DateTime
app_settings key String(100) PK | value Text(JSON)
llm_usage    id PK | created_at | purpose String(30) | model String(200)
             | input_tokens | output_tokens | thinking_tokens Integer
             | price_input Float NULL | price_output Float NULL | cost_usd Float NULL
             | ok Boolean | error_code String(30) NULL | estimated Boolean
```

- 不改階段 2 的三張表。段落以 `item_id` 外鍵接上,刪項目時段落與索引狀態跟著刪(外鍵已開)。
- 位置欄位分開成具名欄位而不是一個 JSON 欄位:問答出處要依種類組顯示(時間、頁碼、標題路徑),具名欄位讓「時間範圍成對」能用 CHECK 守住。錄音用「句序」而不是「行號」:潤稿 TXT 的句子是**非空行**(VoiceTranscribe 跳過空句),句序直接對得上播放頁字幕的索引;`line_*` 留給階段 4 的原檔行號(含空行),兩者語意不同,不共用欄位。
- `item_index` 是「切段做到哪一版、最近一次失敗是什麼」;「向量是否最新」不存資料庫,每次由向量說明檔與段落表算出(D4),避免兩份真相。
- `llm_usage.cost_usd` 可為 NULL(= 未知,D7);ReplyMocs 的同名欄位是 NOT NULL default 0,這裡刻意不同。
- `app_settings` 鍵:`gemini_api_key`(`{"dpapi": "<base64>"}`)、`text_model`、`embedding_model`、`prices`(D7)、`kb_dir`(D12)。

### D2. 模組切分

```
app/llm/
  errors.py      六類失敗＋中文訊息、classify_exception(照 ReplyMocs)
  transport.py   Transport 協定、GeminiTransport(google-genai;唯一 import google.genai 的模組)
  pricing.py     預設模型、預設單價表、compute_cost(單價不明回 None)
  secrets.py     DPAPI protect/unprotect(Windows 限定)
  gateway.py     LlmGateway:取金鑰 → 呼叫 → 分類 → 記用量;generate_json()、embed()
  deps.py        get_gateway()(FastAPI 依賴;索引工作也經它取得,測試可替換)
app/services/settings.py   app_settings 讀寫、金鑰狀態、模型、單價表驗證、知識庫位置
app/services/usage.py      寫用量、彙總
app/services/index/
  segmenter.py   純函式:句子 → 段落(D3)
  embed_text.py  純函式:文件前綴、查詢前綴、雜湊
  bigram.py      純函式:tokenize、Bm25Index(照 ReplyMocs)
  fusion.py      純函式:rrf_merge(照 ReplyMocs)
  vector_store.py 🔴 `.index` 的唯一寫檔模組:load、write_replace、recover(D5)
  segments.py    依項目讀知識庫 TXT/SRT(經階段 2 的 transcripts)、重切段寫資料庫
  state.py       逐項目狀態(D4)、候選段落集合
  jobs.py        索引工作(D6)
app/services/qa/
  ledger.py      純函式:依據帳、提示詞、JSON schema
  citations.py   純函式:抽代號、正規化、驗證(D10)
  ask.py         協調:過濾 → 兩路 → 合併 → 生成 → 驗證 → 組出處
app/routers/ settings.py、usage.py、index.py、ask.py
```

- 純函式模組不碰資料庫與檔案,單元測試直接打;`ask.py`、`jobs.py` 以 API 測試＋假傳輸層測。
- `services` 不碰 HTTP(AGENTS.md);`LlmError` 由 routers 轉成 HTTP 狀態(D11)。

### D3. 切段(錄音)

- 句子:`transcripts` 解碼並取潤稿 TXT 去頭尾空白後的非空行,序號 0 起。帶時間的條件:`items.timed` 為真**且** SRT 可解析且開始時間不遞減(階段 2 的 `starts_non_decreasing`);成立時第 i 句取字幕第 i 塊的 `start_ms`/`end_ms`。`timed` 已保證逐行文字相同,所以序號對得上。
- 演算法(`segment(sentences, target_chars, overlap)`):
  1. `start = 0`;句子為空 → 沒有段落。
  2. `end = start`、`length = len(s[start])`;當 `length < target_chars` 且還有下一句:`end += 1`、`length += len(s[end])`。
  3. 產生段落 `[start..end]`:文字 = 這些句子以 `\n` 連接;句序 = `start`、`end`;有時間時 `start_ms = s[start].start_ms`、`end_ms = s[end].end_ms`。
  4. `end` 是最後一句 → 結束;否則 `start = max(end + 1 - overlap, start + 1)`,回到 2。
  - 字數 = 句子文字的字元數(`len`),不含連接的換行。
- 常數:`TARGET_CHARS = 500`、`OVERLAP_SENTENCES = 1`、`SEGMENTER = "recording/1"`。🔴 這兩個數字是探索文件 §4.1「約 400～600 字、重疊 1～2 句」的起點,**未量測**,程式註解照寫;調整任一個 MUST 同時把 `SEGMENTER` 版本加一,讓既有項目顯示過期。
- 為什麼用「達到目標就停」而不是「不超過上限」:後者遇到超長單句要嘛切斷句子、要嘛產生空段;前者讓超長句自成一段,永不切斷,規則也簡單到能手算測試預期值。
- 來源指紋 `source_sha256 = sha256("{txt_sha}|{srt_sha 或空字串}|{timed}")`,取自階段 2 `item_files.sha256` 與 `items.timed`;與 `item_index.source_sha256` 不同或 `segmenter` 不同 → 需要重切段。重切段＝刪掉該項目全部段落再插入新的(段落 id 會變,向量隨之需要補算,D4)。
- 階段 4 的擴充點:`segments.py` 依 `items.kind` 選切段器;切段器的輸出型別 `SegmentDraft` 已含全部位置欄位。

### D4. 嵌入文字、向量說明檔與「最新」的判定

- 文件嵌入文字:`title: {分類名} / {項目標題} | text: {段落文字}`;查詢:`task: search result | query: {問題}`。格式沿用 ReplyMocs 的前綴樣式(那邊文件前綴固定 `title: none`),把 `none` 換成分類與標題以滿足「項目標題＋分類名」前綴的裁定。🟡 前綴樣式是否為 `gemini-embedding-2` 的建議格式,本文沒有查證 Google 文件,只是沿用 ReplyMocs 的實作紀錄。
- 向量:768 維、L2 正規化後轉 float16。說明檔 `vectors.json`:

  ```
  {"format": 1, "model": "...", "dims": 768,
   "rows": [{"segment_id": 12, "sha256": "<嵌入文字的 SHA-256>"}, ...]}
  ```
  `vectors.npy` 第 k 列對應 `rows[k]`。
- 雜湊的是**嵌入文字(含前綴)**而不是段落文字:這樣移動項目、改標題、分類改名都會讓雜湊不同,不需要另外追蹤「前綴變了」(規格「嵌入文字帶分類與標題前綴」的移動後需重算)。
- 載入(`vector_store.load`)結果三選一:`Missing(缺的檔名)`、`Stale(原因)`(說明檔無法解析、`format` 不認得、`npy` 形狀與 `rows` 數或 `dims` 不符)、`VectorSet`。缺檔與不一致分開(照 ReplyMocs)。
- 「最新」逐段判定(`state.py`):向量集載入成功、`model`/`dims` 等於目前設定、該段 id 在 `rows` 中且 `sha256` 等於目前嵌入文字的雜湊。模型或維度不同 → 全部段落都不是最新(整份過期);段落已不存在的列被忽略,下次寫入時丟掉。
- 項目狀態(對外):`queued`/`running`(在索引工作佇列中)> `failed`(`item_index.error_code` 有值)> `stale`(沒有 `item_index` 列、切段版本或來源指紋不同、或任一段不是最新)> `ready`。全域狀態另報 `Missing`、`Stale` 與「模型不同」的原因。
- 快取:載入的向量集與 BM25 索引放在記憶體,以「向量檔寫入次數」與「段落表變更次數」兩個行程內計數器當版本,變了才重建。

### D5. 向量檔的寫入與回復(`vector_store.py`)

- 位置:`<kb_root>\.index\vectors\vectors.npy`、`vectors.json`。`.index` 不會與分類資料夾撞名:階段 2 的分類名稱規則拒絕 `.index`(階段 2 tasks 1.2 的違規例)。
- 寫入 `write_replace(rows, matrix, model, dims)`:
  1. 建 `.index\vectors.staging-<8 碼>\`;以 `open(…, "wb")` 開檔後 `np.save(fh, matrix)`,說明檔以 UTF-8 寫入;兩檔 `flush`＋`fsync`。
  2. 以 `load` 讀回暫存資料夾驗證(形狀、列數、模型、維度);不通過 → 丟錯,不動現有檔。
  3. 現有 `vectors\` → `vectors.prev-<8 碼>\`(`os.replace`),暫存 → `vectors\`;第二步失敗就把 prev 改回。
  4. 成功後刪 prev 與殘留的 `vectors.staging-*`;刪不掉只警告。
- 每個寫入原語進場先確認目的地在 `kb_root()/.index` 之內(用階段 2 的 `kb_location.is_inside`),不在就丟錯不寫 — 與階段 2 `kb_files._require_inside` 同一層級的執行期檢查。
- 回復 `recover()`:`vectors\` 不存在而有 `vectors.prev-*` → 把最新的一個改回 `vectors\`;另刪殘留的 `vectors.staging-*`。`__main__.serve()` 在 migration 與「載入知識庫位置覆寫」之後、與階段 2 的 `kb_files.recover()` 並列呼叫(主 session 2026-12-10 裁定:覆寫先載入,因回復都用 `kb_root()`);失敗只印 stderr、不阻止啟動。
- 為什麼 `.index` 的寫入不放進階段 2 的 `kb_files.py`:`kb_files` 的原語是「分類資料夾＋角色檔＋改名日誌」,向量檔是整個資料夾換名的另一種協定;分開成第二個白名單檔,各自的執行期檢查範圍更窄(`vector_store` 只能寫 `.index` 內)。代價是掃描守門白名單多一項(D13)。
- 為什麼不寫進資料庫(BLOB):探索文件與使用者裁定把向量放 `.index\`、可刪掉重建;資料庫在執行期資料目錄,換知識庫位置時向量應跟著知識庫走。

### D6. 索引工作(`jobs.py`)

- 行程內單一工作者:一個 `asyncio.Task`,一把 `asyncio.Lock`;狀態(佇列中的項目、進度 `done/total`、目前階段)放記憶體,`GET /index/` 讀它。
- `kick(item_ids)`:把項目加進待辦集合;沒有工作在跑就啟動一個。工作跑完若待辦集合又有新項目,接著跑(同一時間只有一個)。**不等待**,呼叫端立即返回。
- 每輪工作:
  1. 對待辦項目重切段(D3,本機運算、不花錢);讀不到 TXT(使用者在檔案總管刪了)→ 該項目 `error_code = 'source_missing'`、訊息含檔名。
  2. 目前設定的嵌入模型/維度與現有向量集不同,或向量集 `Stale` → **自動工作不算向量**,這些項目維持 `stale`,全域顯示需要重算(規格「模型已換」)。向量集 `Missing` 視為空集合,可以補算(第一次建索引)。
  3. 收集這些項目中不是最新的段落,每批 100 段經閘道算向量;`network`/`server` 重試 3 次(第 n 次失敗後等 2n 秒,測試注入 0)。
  4. 新矩陣＝舊向量集中仍有效的列(段落仍存在且雜湊相符)＋新算的列,一次 `write_replace`。
  5. 成功 → 清掉這些項目的 `error_code`;閘道失敗 → 這些項目記 `error_code`/`error_message`(閘道的中文原因),已算好的向量**不寫入**(與 ReplyMocs 相同:寫入只在全部完成後一次做)。
- `rebuild()`(「重算索引」):範圍＝全部項目;第 2 步改為「以目前設定為準,舊向量集模型不同就整份捨棄」。`estimate()` 只切段與數字元、不呼叫 Gemini:段數、字元數、估計 token＝`ceil(字元數 × 1.0)`(探索文件 §4.3「中文每字約 1 token」推估,🟡 未量測;ReplyMocs 實測為每字 0.85 token,但那是法規語料)、估計費用＝token × 嵌入輸入單價(單價不明 → `null`)。
- 觸發點(都在階段 2 的成功路徑、資料庫提交之後):匯入成功的項目、覆寫更新、移動項目、分類改名(該分類全部項目)。刪除項目不觸發(段落隨外鍵刪除,孤兒列在下次寫入時丟掉)。儲存金鑰後觸發「最近一次失敗為 `no_key`/`invalid_key`/`key_unreadable`」的項目。
- 為什麼自動工作遇到「模型不同」就不算:那代表所有段落都要重算,是一筆使用者沒預期的花費;規格要求整批重算先看預估。
- 為什麼不用持久化佇列:待辦能從資料庫重新推得(沒有 `item_index` 或狀態非 `ready` 的項目),程式中途結束最多是使用者再按一次「重算索引」;持久化佇列的回復邏輯不划算。

### D7. 模型、單價與費用

- 預設:問答 `gemini-3.5-flash`、嵌入 `gemini-embedding-2`、維度 768。
- 單價表存 `app_settings.prices`:`[{"model": str, "input": float|null, "output": float|null, "checked_on": "YYYY-MM-DD"}]`。預設兩列:`gemini-3.5-flash` 1.50/9.00、`gemini-embedding-2` 0.20/null,`checked_on` 都是 `2026-12-10`(來源見 Context)。ReplyMocs 實際用的 `gemini-3.5-flash-lite` 不放進預設表:主 session 只查證了 flash 與 embedding,flash-lite 的 0.30/2.50 是 ReplyMocs 12-08 的值、本 change 沒有重查;使用者要用時自己加一列並填查價日期。
- 驗證:模型名去頭尾空白後非空且不重複;單價為 null 或非負有限數;`checked_on` 是有效日期。距今超過 180 天的列,API 回 `stale: true`、畫面標示需重查(使用者全域規則「查證日期超過半年要重驗」)。
- `compute_cost(price, in, out, think) -> float | None`:沒有這個模型的列 → `None`;`in > 0` 而 `input` 為 null → `None`;`out + think > 0` 而 `output` 為 null → `None`;否則 `(in × input + (out + think) × output) / 1e6`(null 的那一項乘數為 0 時不參與)。
- 每筆用量記下當時的 `price_input`/`price_output`(快照),改單價表不回頭改紀錄。
- 彙總(`usage.py`):依用途、依模型、總計;每組 `cost_usd` = 已知費用合計,另回 `unknown_cost_calls`;全部未知時 `cost_usd = null`。前端 `formatUsd(null) = "—"`。
- 用途值:`answer`(問答回答)、`query_embedding`(問題向量)、`index_embedding`(建索引)。

### D8. 閘道、傳輸層與「測試不打真 API」

- 閘道骨幹照 ReplyMocs(Context 表)。`generate_json(purpose, system, prompt, schema)`:回應文字空白或 JSON 解析失敗 → `bad_response`,token 照記(已計費)。`embed(purpose, texts, kind)`:每批 100、每段一個 `Content`、`output_dimensionality=768`;回應沒有 token 數 → `count_tokens` → 再失敗以字元數估計並標 `estimated`(照 ReplyMocs)。
- `GeminiTransport` 是 app 內唯一 `import google.genai` 的地方。
- 假傳輸層 `tests/fakes/fake_transport.py`:可設定回應文字、usage、向量(可依文字決定向量,讓向量路排名可控)、要丟的例外;記錄每次呼叫的參數(測試據以斷言送了什麼給 Gemini)。放在 `tests/` 而不是 app:產品程式裡不留假實作。
- 🔴 守門 `tests/conftest.py` 的 autouse fixture:把 `app.llm.transport.GeminiTransport` 的用戶端建立函式換成「丟 `AssertionError("測試中不得呼叫真 Gemini API:請改用 tests/fakes 的假傳輸層")`」。任何測試走到真傳輸層都會立即紅,不會變成網路錯誤或真的花錢。
- 射程:守的是「經 `GeminiTransport` 建立用戶端」這條路;測試直接 `import google.genai` 自己建 `Client` 看不到 — 用掃描補:同一個守門測試檔另斷言 `tests/` 與 `app/` 下只有 `app/llm/transport.py` 出現 `google.genai`/`from google import genai`(ast 掃 import)。

### D9. 檢索與依據帳

- 候選集合 = 所選分類(`null` = 全部)內、狀態判定為「最新」的段落 id。**先算候選、再排名**:BM25 與向量都只對候選計分(照 ReplyMocs `Bm25Index.search(candidates=…)`、`search_vectors(candidates=…)`)。
- BM25 文件:`title` = 項目標題(權重 2)、`content` = 段落文字;分類名不放進 BM25(分類已是過濾條件)。
- 常數:`ROUTE_TOP = 50`(每路取前 50 名)、`RESERVED_PER_ROUTE = 3`、`RRF_K = 60`(照 ReplyMocs)、`LEDGER_SIZE = 10`(探索文件「8～12 段」取中間,🟡 未量測)、`EXCERPT_CHARS = 120`。
- 範圍內沒有候選 → 不呼叫 Gemini,回 409:範圍內沒有項目時「所選分類裡沒有資料」;有項目但沒有最新段落時「索引過期,需重算」或「尚未建立索引」(依全域狀態)。
- 範圍內有項目被排除(非最新)→ 回應帶 `excluded_items`(項目數)。
- 依據帳:合併後的名次順序編 `S1…Sn`。提示詞(system)要點:只根據依據帳回答;每個論點後以 `[S編號]` 標出處,可多個;依據不足時 `found=false`;不得引用依據帳以外的代號;以繁體中文(台灣用語)回答。prompt 本體:問題＋依據帳(代號、項目標題、分類、時間(有時)、段落文字)。
- 輸出 JSON schema:`{"found": boolean, "answer": string}`。

### D10. 出處代號驗證(`citations.py`)

- 抽取:括號 `[`、`［`、`【`、`〔`、半形 `(`、全形 `（`(各配對應的右括號)內**只有代號**(可多個,以半形 `,`、全形 `，`、頓號 `、` 分隔)時才算;代號 `S`/`s`/`Ｓ`/`ｓ` 加 ASCII 或全形數字;NFKC 正規化成 `S<n>`(去掉前導 0 後的整數)。正規式照 ReplyMocs `postprocess.py`(把 `R`/`L` 換成 `S`)。
- 驗證:`found=false` → 結果 `not_found`(答案文字丟棄)。`found=true`:任何代號 `n` 不在 `1..len(ledger)` → `blocked`,原因「回答引用了不存在的出處:S4、S0」;沒有任何代號 → `blocked`,原因「回答沒有附出處」;否則 `answered`,答案中的代號括號一律改寫成 `[S<n>]`(多個時拆成相鄰的 `[S1][S3]`),前端只需辨認這一種形式。
- 為什麼整份擋下而不是像 ReplyMocs 移除後照常顯示:ReplyMocs 的初稿還要人工審稿;這裡的回答直接給使用者讀,帶著捏造出處的論點刪了代號就變成「沒有出處的論點」,使用者分不出來。擋下的代價是要再問一次(再付一次錢),本次費用照常顯示。
- 射程(寫在模組 docstring):不在括號內的裸代號(`S4`)不抽取 — 它不會變成可點的出處,但也不會被擋;括號內混了其他文字(`[見 S4]`)不抽取。

### D11. API 契約(前後端兩側同一份)

沿用階段 2 D11 的規則(集合路徑結尾帶斜線、錯誤 `{"detail": "<中文原因>"}`)。

| 方法與路徑 | 本體 / 參數 | 回應 |
| --- | --- | --- |
| `GET /api/v1/settings/` | — | `Settings` |
| `PATCH /api/v1/settings/` | `{text_model?, embedding_model?, prices?: PriceRow[]}` | `Settings`;400 指出哪一列哪一欄 |
| `PUT /api/v1/settings/key` | `{key}` | `Settings`;400 太短;400 非 Windows 不支援加密保存 |
| `DELETE /api/v1/settings/key` | — | `Settings` |
| `PUT /api/v1/settings/kb-dir` | `{path}` | `Settings`;400 不是完整路徑/上下層;409 已有 N 筆項目 |
| `GET /api/v1/usage/` | — | `{by_purpose: UsageGroup[], by_model: UsageGroup[], total: UsageGroup}` |
| `GET /api/v1/index/` | — | `IndexStatus` |
| `POST /api/v1/index/estimate` | — | `{segments, chars, tokens, model, cost_usd: number\|null}` |
| `POST /api/v1/index/rebuild` | — | 202 `IndexStatus`;409 已有工作 |
| `POST /api/v1/ask/` | `{question, category_ids: number[] \| null}` | `AskResult`;400 空問題/空分類清單;409 範圍內無可用段落;Gemini 失敗見下 |

```
Settings   = {key: {state: 'unset'|'set'|'unreadable', last4: string|null},
              text_model, embedding_model, prices: PriceRow[],
              kb_dir: {path, source: 'default'|'env'|'ui', item_count}}
PriceRow   = {model, input: number|null, output: number|null, checked_on: string, stale: boolean}
UsageGroup = {key, calls, failures, input_tokens, output_tokens, thinking_tokens,
              cost_usd: number|null, unknown_cost_calls}
IndexStatus= {global: {state: 'ok'|'missing'|'stale'|'model_changed', reason: string|null},
              job: {running: boolean, done: number, total: number} ,
              items: {item_id, state: 'queued'|'running'|'failed'|'stale', reason: string|null}[]}  ← 只列非 ready
AskResult  = {status: 'answered'|'not_found'|'blocked', answer: string|null, reason: string|null,
              sources: Source[], excluded_items: number, cost_usd: number|null}
Source     = {code, item_id, title, category_name, timed: boolean,
              start_ms: number|null, end_ms: number|null, excerpt}
```

- Gemini 失敗的 HTTP 狀態:`no_key`、`invalid_key`、`key_unreadable` → 409;`quota` → 429;`network`、`server` → 503;`bad_response` → 502。`detail` 是閘道的中文原因。被擋下的回答是 200 `status: 'blocked'`(不是錯誤:它有費用、有原因要顯示)。
- `sources` 只含被引用的,依第一次出現順序;`answered` 以外為空陣列。
- 前端出處連結:`timed && start_ms !== null` → `/items/{item_id}/play?t={start_ms/1000}`;否則 `/items/{item_id}/play`。

### D12. 知識庫位置可由設定頁覆寫(改階段 2 的 `kb_location`)

- 優先序:`app_settings.kb_dir`(設定頁)> `PKB_KB_DIR`(環境)> 預設 `runtime_path("KnowledgeBase")`。`kb_root()` 維持同步函式:`kb_location` 加一個行程內覆寫值,`__main__.serve()` 啟動時(migration 之後)從資料庫載入,`PUT /settings/kb-dir` 成功後更新;測試以 fixture 重設。
- 變更條件:`items` 為 0 筆(有就 409「已有 N 筆資料,目前不支援搬移整個知識庫」);新路徑為絕對路徑;新舊兩者解析後不互為上下層(casefold 比對,同階段 2 D6)。成功後經 `kb_files.create_category_dir` 在新位置為每個既有分類建資料夾;舊位置的空分類資料夾與 `.index` 不刪(避免刪錯使用者的資料夾),回應不另行提醒。
- 為什麼只做「沒有項目時可改」:搬移整個知識庫(可能數 GB 的 MP3、跨磁碟)需要自己的回滾與進度設計;最常見的需求是第一次使用前把位置設到資料磁碟,這個條件就夠。
- 為什麼不寫 `.env`:程式改寫使用者的設定檔會與手動編輯衝突,且 `.env` 帶金鑰。

### D13. 階段 2 寫入守門的擴充

- 白名單加 `app/services/index/vector_store.py`(理由:`.index` 的唯一寫入點,D5)。
- 寫檔形狀加:`np.save`、`np.savez`、`np.savez_compressed`、`numpy.save*`、方法 `.tofile(...)`、`np.ndarray.dump` 類的 `.dump(...)`(只有一個位置參數時)。理由:這些是第三方函式,原本的形狀清單看不到;本 change 的寫法是先 `open(…, "wb")` 再 `np.save(fh, …)`,形狀擴充是防別處直接 `np.save(path)`。
- 錨點加一條:`vector_store.py` 被掃到且找到至少一個寫入模式的 `open` 與一個 `os.replace`。

### D14. 金鑰(`secrets.py`、`settings.py`)

- DPAPI 呼叫照 ReplyMocs(`CryptProtectData`、描述字串改 `"PersonalKB"`、`CRYPTPROTECT_UI_FORBIDDEN`)。非 Windows:`protect_key` 丟錯「這個平台不支援加密保存金鑰」,不存明文(本專案只發 Windows 版;ReplyMocs 存明文的退路在這裡不需要)。
- 狀態:沒有列 → `unset`;解得開 → `set`＋末四碼;解不開(`OSError`、base64 錯、UTF-8 錯)→ `unreadable`。閘道遇到 `unreadable` 丟 `LlmError("key_unreadable")`(第七個代碼,只在取金鑰時出現,不是呼叫失敗)。
- 長度下限 20 字元(照 ReplyMocs `MIN_API_KEY_LENGTH`)。不做「儲存時打一次 API 驗證金鑰」:那是一次對外呼叫,金鑰有誤會在第一次真呼叫時以 `invalid_key` 說清楚。
- 不支援環境變數金鑰(ReplyMocs 有):`.env` 是明文,與「DPAPI 加密存資料庫」的裁定衝突。

### D15. 前端

- 路由加 `/ask`、`/settings`;`App.vue` 頁首導覽:資料、問答、設定。
- `src/services/`:`ask.ts`、`settings.ts`、`usage.ts`、`indexing.ts`(型別照 D11)。
- `src/utils/`(純函式、可單測):`citations.ts` 的 `splitAnswer(text)` → `[{kind:'text', text} | {kind:'code', n}]`(只認 `[S<n>]`,後端已正規化);`sourceLink(source)` → 路由位置;`money.ts` 的 `formatUsd(v)`(`null` → `—`、`< 1` 四位小數、`≥ 1` 兩位小數,前綴 `US$`);`format.ts` 加 `formatMs`(75500 → `1:15`)。
- `AskView.vue`:問題框、分類選擇(「全部」或勾選)、送出(請求中停用);`answered` → 本文(代號是連結)＋出處清單(標題、時間(有時)、摘錄)＋可展開的本次費用;`not_found` → 「知識庫裡找不到相關內容」;`blocked` → 原因＋本次費用;錯誤 → `detail` 原句;`excluded_items > 0` → 「N 筆未納入」。
- `SettingsView.vue`:金鑰(輸入框、儲存、清除;只顯示狀態與末四碼)、模型、單價表(可編輯列、`stale` 標示)、用量彙總表、索引(全域狀態、進度、「重算索引」→ 預估 → `ConfirmDialog` → 開始)、知識庫位置(路徑、來源;`item_count = 0` 時可改)。
- 資料頁 `ItemList.vue`:合併 `GET /index/` 的 `items`,只在非 ready 時顯示「索引中」「索引失敗:原因」「索引過期」;有工作在跑時每 2 秒重讀一次索引狀態,沒有就不輪詢。
- UI 元素表照探索文件 §6.3;不放說明句子、空值不顯示。

### D16. 打包與自測

- `pyproject.toml` 加 `numpy`、`google-genai`(版本由 `uv add` 當下決定,記在 `uv.lock`);ReplyMocs 用 `numpy>=2.4.6`、`google-genai>=3.8.0` 可作下界參考。
- `__main__.py --self-test`:① `numpy` float16 `np.save`/`np.load` 來回(暫存目錄);② DPAPI `protect`/`unprotect` 來回;③ `import google.genai`。全過印 `self-test ok` 退出 0,任一失敗印原因退出非 0。不需要網路、不碰資料庫與知識庫。
- `scripts/smoke_windows.ps1` 的 Version 段先跑 `--self-test`,失敗 → `[SMOKE-SELFTEST]`、退出碼 14,通過後再跑 `--health-check` 比對版號(主 session 2026-12-10 裁定:self-test 先於 health-check,因 app 頂層 import numpy,反序時缺 numpy 會先紅在 health-check 退出碼 10);Server 段在階段 2 的分類建立再讀回之後,加 `PATCH /api/v1/settings/ {"text_model":"smoke-model"}` → `GET` 讀回相符(證明 migration `0003` 在打包版有跑),失敗歸 `[SMOKE-DATA]` 13。`release.yml` 呼叫方式不變。
- `app.spec`:`numpy` 有 PyInstaller 內建 hook;是否需要 `collect_data_files`/`collect_dynamic_libs` 由自測決定,不預先加。

## 對階段 2 的依賴

本 change **不修改**階段 2 的規劃文件;以下是本 change 依賴的階段 2 產物,以及本 change 實作時要在階段 2 的程式上加的東西(在階段 2 驗收後由本 change 的 tasks 做)。

| 依賴的階段 2 產物 | 本 change 怎麼用 | 若階段 2 實作與 design 不同 |
| --- | --- | --- |
| D1 `items`(`id`、`kind`、`category_id`、`title`、`timed`)、`item_files`(`role`、`sha256`)、`categories.name` | 段落外鍵、來源指紋、嵌入前綴 | 停下回報 |
| D5 `transcripts.py` 的解碼、`parse_txt`、`parse_srt`、`starts_non_decreasing`;`roles.py` 角色後綴;由「分類＋標題＋角色」推得檔案路徑的函式 | 切段讀 TXT/SRT | 推檔案路徑的函式若不存在,本 change 在 `roles.py` 加純函式 `item_file_path(kb_root, category, title, role)` |
| D5 `kb_location.kb_root()`、`is_inside()` | 向量檔位置與執行期檢查;D12 加覆寫值 | — |
| D5 `kb_files.create_category_dir` | D12 換位置時建分類資料夾 | — |
| D5 知識庫變更的行程內鎖 | 換知識庫位置時拿同一把鎖;索引工作不拿(只讀知識庫檔案、只寫 `.index`) | — |
| D8 `kb_files.recover()` 在 `__main__.serve()` 的呼叫點 | `vector_store.recover()` 接在其後 | — |
| D9 `tests/unit/test_kb_write_gate.py` | D13 加白名單、形狀、錨點 | — |
| D11 `request()` 以 `detail` 為錯誤訊息、集合路徑帶斜線 | 新端點沿用 | — |
| D12 路由、`/items/:id/play?t=<秒>`(有限非負才接受、`loadedmetadata` 後套用)、`ConfirmDialog.vue`、`ItemList.vue`、`utils/format.ts` | 出處跳播、重算確認、索引狀態標記 | — |
| 階段 2 tasks 2.3 改過的 `scripts/smoke_windows.ps1` Server 段(分類建立再讀回) | D16 在其後加設定讀回 | — |

要加在階段 2 程式上的掛勾(本 change tasks 第 5 組):`imports` 匯入成功、`update-from-source` 成功、`PATCH /items/{id}` 移動成功、`PATCH /categories/{id}` 改名成功之後呼叫 `jobs.kick(...)`;`kb_location` 的覆寫值;`__main__.serve()` 的 `vector_store.recover()` 與覆寫值載入;`ItemList.vue` 的索引標記;`App.vue` 導覽。

## Risks / Trade-offs

- [整批重算在中途失敗時,已算好的向量不寫入,費用白花(1,000 小時錄音估 US$2～3,探索文件 §4.3 估算)] → 失敗原因與已花費用都顯示;網路與服務端錯誤先重試 3 次。若實際遇到,再加「每 N 批寫一次」的檢查點(只改 `jobs.py`)。
- [二字詞 BM25 與向量全部在記憶體:向量 float32 化後 3 萬段約 92 MB(估算,未量測)] → 個人規模可接受;超過十萬段再議。
- [提示詞與段長、名次常數都是起點] → 使用者用過後若覺得不對,優先調這裡(探索文件 §10「先問使用者實際在問什麼」);常數集中在各模組頂端。
- [模型輸出不照 JSON schema 或不用方括號代號] → `bad_response` 或 `blocked` 並說原因,費用照記;不自動重試(重試會再花錢,由使用者決定)。
- [裸代號與括號內混文字不被抽取(D10 射程)] → 不會變成可點出處,也不會偽裝成有出處;規格只保證「括號代號」被驗證。
- [`count_tokens` 失敗時以字元數估計 token] → 紀錄標 `estimated`,彙總照計。
- [段落文字送往 Google] → 付費層條款:prompt 與回應不用於改進產品;但使用者若在 Google 帳戶啟用 Contributor Tier/資料分享,改適用免費條款(主 session 12-10 查證)。設定頁不放說明句子(使用者偏好),這件事寫在 `release/README.txt` 的一行提醒;程式無法偵測帳戶設定。
- [自動索引在背景花錢] → 只對使用者剛匯入、更新、移動的項目;模型改變引起的全量重算一定先看預估。
- [jsdom 沒有版面] → 下列為已知未驗風險(不派給使用者):出處連結在真實瀏覽器裡開播放頁並自動播放(瀏覽器自動播放政策可能擋下,階段 2 規格已定「停在該時間、不顯示錯誤」)、資料頁輪詢在背景分頁的行為。壞了的樣子是點出處後停在 0 秒或沒有反白、索引狀態不更新。
- [真金鑰行為只在人工冒煙驗證] → tasks 7.4 由主 session 以使用者提供的金鑰執行一次;自動化測試只證明「我們送了什麼、怎麼處理回應」,不證明 Gemini 真的照提示詞回答。

## Migration Plan

- 部署:新版啟動時 `upgrade_database()` 跑到 `0003`(建四表,不動階段 2 的表);`kb_files.recover()` 之後 `vector_store.recover()`(第一次沒有 `.index`,不動作)。既有項目沒有 `item_index` 列 → 資料頁顯示索引過期,使用者在設定頁按「重算索引」(看預估、確認)建立第一份索引。
- 回退:舊版不認得 `0003`;回退前 `alembic downgrade 0002` 或還原升級前的資料庫快照。`.index` 資料夾可直接刪除(下次重算重建)。金鑰在 `app_settings`,downgrade 會刪掉,回到新版要重新輸入。

## Open Questions

(無會改變規格、做法或 tasks 切分的待決事項。常數的調校屬使用後的調整,不在此列。)
