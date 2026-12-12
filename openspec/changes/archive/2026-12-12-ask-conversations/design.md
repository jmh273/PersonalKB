# Design

## Context

動機見 proposal.md。本節只記影響做法的現況(2026-12-12 讀過的程式):

- 問答協調在 `backend/app/services/qa/ask.py` 的 `ask(db, gateway, question, category_ids)`:範圍過濾 → `gateway.embed`(用途 `query_embedding`)→ 兩路檢索 → RRF → 依據帳 → `gateway.generate_json`(用途 `answer`)→ `citations.verify` → 組出處;本次費用以 `sum_costs([嵌入, 生成])` 算,任一筆未知就是 `None`。router `app/routers/ask.py` 只把例外轉 HTTP(`AskUnavailableError` → 409、`LlmError` → `HTTP_STATUS[code]`)。
- 所有 Gemini 呼叫經 `app/llm/gateway.py` 的 `LlmGateway`:取金鑰(沒有就不碰傳輸層)、取模型與單價、呼叫 `Transport`、分類例外、寫 `llm_usage`(成功失敗都寫)。`app/llm/transport.py` 是唯一 import `google.genai` 的模組;測試由 `tests/conftest.py` 把 `GeminiTransport._new_client` 換成丟 `AssertionError`,另有 `tests/unit/test_no_real_gemini.py` 的 import 掃描守門;假傳輸層在 `tests/fakes/fake_transport.py`。
- 用量用途常數在 `app/services/usage.py`(`answer`、`query_embedding`、`index_embedding`);前端 `SettingsView.vue` 的 `PURPOSE_LABEL` 對照中文。
- 單價表 `PriceRow` 只有一欄輸入單價、一欄輸出單價(`app/llm/pricing.py`),`compute_cost` 在需要的單價不明時回 `None`。
- migration:`backend/alembic/versions/0001`～`0003`;打包版進入點 `__main__.py` 在啟動伺服器前呼叫 `upgrade_database_if_present()`(server 模式先拍快照),`app.spec` 已把 `alembic/` 整個目錄收進執行檔,所以新 migration 檔不必改打包設定。SQLite 連線已開 `PRAGMA foreign_keys=ON`(`app/database.py`),`ON DELETE` 動作會生效。刪除項目走 `services/library/items.delete_item` 的 `db.delete(item)`。
- `python-multipart` 已在依賴中,但 app 目前沒有任何 `UploadFile` 端點。
- 前端 `src/services/http.ts` 的 `request()` 預設帶 `Content-Type: application/json`,但 `init.headers` 會覆蓋它。`AskView.vue` 目前單一結果;`AnswerBody.vue` 對 `sources` 找不到的代號已會渲染成不可點的 `<span>`。`ConfirmDialog.vue` 可重用。
- 既有測試:`frontend/tests/unit/AskView.test.ts`(含「送出第二題時第一題的回答與出處被清掉」,與本 change 衝突)、`services-qa.test.ts`(以 `toEqual` 比對請求本體)、`testids-preserved.test.ts`(AskView 的 testid 清單)、`citations.test.ts`;後端 `tests/unit/test_ask_api.py`、`test_citations.py`、`test_gateway.py`、`test_no_real_gemini.py`、`test_migration_0003.py`。
- 打包版冒煙 `scripts/smoke_windows.ps1`(ASCII only):分類、設定、txt、PDF 的建立再讀回;沒有 Gemini 金鑰。
- app-shell 視覺基準:強調色只用於目前區段、頁籤、主要按鈕、原生勾選控制項;不得用陰影、漸層、卡片。

## Goals / Non-Goals

**Goals:**
- 對話與每一輪的完整保存與讀回;舊對話可接續提問。
- 接續提問時檢索對準「改寫後的獨立問題」,回答的依據規則(依據帳、代號、擋下帳外代號、找不到就說找不到)一條都不鬆。
- 語音輸入兩條路,結果只進輸入框;任何狀態都說得出原因。
- 打包版上新 migration 與轉寫端點經實測。

**Non-Goals:**
- 不做串流回答(回答仍一次回來)。
- 不在網址記錄目前對話(重新整理或再進問答頁 = 新對話;舊對話從左欄點回)。
- 不保存錄音、不保存語音辨識的中間結果。
- 不做對話匯出、分享、釘選、分頁載入;不做 Enter 送出的快捷鍵(維持按鈕送出)。
- 不讓回答生成看到前文(前文只進改寫);不做「改寫失敗就自動重試」。
- 不改單價表的欄位(音訊輸入單價另案,見 Open Questions)。

## Decisions

### D1. 資料模型:migration `0004_conversations`

三張表(全部 `created_at` 由服務層以 UTC 寫入、不依賴 SQLite 的 `CURRENT_TIMESTAMP`;API 以帶時區的 ISO 8601 輸出,前端轉本地時間顯示):

| 表 | 欄位 | 約束 |
| --- | --- | --- |
| `conversations` | `id`、`title`(String 100)、`created_at`、`updated_at` | — |
| `conversation_turns` | `id`、`conversation_id`、`seq`(從 1 起)、`question`(Text,使用者原文去頭尾空白)、`standalone_question`(Text,可 NULL:第一輪或沒有改寫)、`rewrite_fallback`(Boolean,改寫失敗退回原問題)、`category_ids`(Text,JSON 整數陣列;NULL = 全部)、`category_names`(Text,JSON 字串陣列,當時的分類名快照;NULL = 全部)、`status`(`answered`/`not_found`/`blocked`)、`answer`(Text,可 NULL)、`reason`(Text,可 NULL)、`excluded_items`(Integer)、`cost_usd`(Float,可 NULL = 單價不明)、`created_at` | FK `conversations.id` `ON DELETE CASCADE`;`UNIQUE(conversation_id, seq)`;`CHECK status IN (...)` |
| `turn_sources` | `id`、`turn_id`、`position`(出處清單的順序,從 1 起)、`code`(回答裡的 `S<n>` 的 n)、`item_id`(可 NULL)、`title`、`category_name`、`kind`、`doc_type`、`timed`、`start_ms`、`end_ms`、`page`、`heading_path`(JSON 文字)、`line_from`、`line_to`、`excerpt` | FK `conversation_turns.id` `ON DELETE CASCADE`;**FK `items.id` `ON DELETE SET NULL`**;`UNIQUE(turn_id, code)` |

- 為什麼出處存快照而不是 `segment_id`:索引重算會刪掉重建段落(id 會變),舊對話若只存段落 id,重算後全部失聯。快照(標題、位置、摘錄)讓舊對話在重算後照樣可讀可點。
- 為什麼 `item_id` 用 `ON DELETE SET NULL` 而不是讀取時查存在:SQLite 沒有 `AUTOINCREMENT` 時,刪掉最大 id 的項目後新項目可能拿到同一個 id,讀取時查「存在」會把舊出處接到別的項目上。`SET NULL` 在刪除的同一個交易裡切斷關聯,不會誤接。
- 替代方案:把整輪存成一個 JSON 欄位。否決:關鍵字搜尋要查問題與回答,`SET NULL` 也需要真的外鍵。
- 失敗的提問(Gemini 錯誤、範圍內沒有可用段落、輸入無效)不寫任何一張表;`not_found` 與 `blocked` 照存(它們是結果,而且已花費用)。新對話在第一輪成功產生結果時才建立(與第一輪同一個交易)。

### D2. 模組切分(後端)

- `app/services/qa/conversations.py`:對話與每一輪的讀寫、標題、搜尋、刪除;不碰 HTTP、不呼叫 Gemini。
- `app/services/qa/rewrite.py`:改寫的提示詞、JSON schema、前文組裝(純函式)與 `rewrite(gateway, history, question)`。
- `app/services/qa/ask.py`:`ask(...)` 增加 `conversation_id: int | None` 參數。順序:驗證輸入 → (有 `conversation_id`)讀對話,不存在丟 `NotFoundError`(不呼叫 Gemini)→ 範圍與候選檢查(與現行相同,失敗不呼叫 Gemini)→ 有前文時改寫 → 以「檢索用問題」做向量、BM25、依據帳、生成 → 驗證出處 → 寫入一輪(新對話則先建對話)→ 回傳。
  - 範圍檢查放在改寫之前:範圍內沒資料時連改寫的錢都不花。
- `app/services/speech.py`:`transcribe(gateway, audio: bytes, mime_type: str) -> TranscribeOutcome`;格式與大小檢查、提示詞。
- router:`app/routers/ask.py` 擴充;新增 `app/routers/conversations.py`、`app/routers/speech.py`,在 `app/routers/__init__.py` 掛上。
- schema:`app/schemas/ask.py` 擴充;新增 `app/schemas/conversations.py`、`app/schemas/speech.py`。

### D3. 接續提問與問題改寫

- 前文 = 這段對話最近 `HISTORY_TURNS = 3` 輪(依 `seq`),每輪給「問題」(有改寫就給改寫後的)與「回答」:`answered` 給回答文字,先移除 `[S<n>]` 代號(舊依據帳的代號對改寫沒有意義,還會誘導模型抄代號),超過 `HISTORY_ANSWER_CHARS = 500` 字截斷加「…」;`not_found` 給「(知識庫裡找不到相關內容)」;`blocked` 給「(沒有回答)」。🟡 3 輪與 500 字是起點,未量測,用真實對話調。
- 改寫只在對話已有至少一輪時做;新對話的第一題不呼叫改寫(省一次費用,也與現行單題行為一致)。
- 改寫呼叫:`gateway.generate_json(PURPOSE_QUERY_REWRITE, REWRITE_SYSTEM, prompt, {"standalone_question": string})`,用問答模型。系統提示:把最新問題改寫成不需要前文就能理解的完整問題;補上代名詞與省略的主詞;不要回答問題、不要加入前文沒有的事實;已經完整就原樣輸出;繁體中文。
- 退路(預設):
  - 改寫回應格式不符(`LlmError("bad_response")`,含 JSON 缺欄位、`standalone_question` 去空白後為空、或長度超過 `REWRITE_MAX_CHARS = 500`)→ 以使用者原問題檢索,`rewrite_fallback = true`,`standalone_question = NULL`;畫面在問題下方顯示「未能改寫,以原問題檢索」。理由:格式問題是這一次的偶發,原問題仍可能檢索得到,讓使用者拿到結果比整題失敗好;改寫已花的費用照記、計入本次費用(gateway 在 `bad_response` 時把實際費用放在 `LlmError.cost_usd`)。
  - 其他失敗(沒金鑰、金鑰無效、額度、網路、服務端)→ 整題失敗,照 kb-qa「問答的錯誤直接說原因」顯示;不寫入這一輪。理由:這些失敗下後面的向量與生成也必然失敗。
- 改寫結果與原問題相同(去空白後逐字相同)時,`standalone_question` 仍存,但畫面不顯示「以…檢索」那一行(避免重複)。
- 回答生成只帶「檢索用問題」與依據帳,MUST NOT 帶前文(kb-qa 修改後的需求)。理由:前文的回答不是知識庫的段落,帶進去等於允許模型拿舊回答當依據。
- 依據帳、代號、`citations.verify`、找不到就說找不到——全部沿用,不改。
- 本次費用 = `sum_costs([改寫(有才算), 問題向量, 回答生成])`;改寫退路時改寫的費用取 `LlmError.cost_usd`。任何一筆未知 → 「—」。
- 改寫後的問題顯示給使用者(在問題下方,較小的灰字「以「…」檢索」)。理由:模型可能自己補了錯的主詞(外部約束文件 §5.3「AI 解析出來的欄位不是來源提供的值」),使用者要看得到才知道檢索偏了。

### D4. 每一輪的分類範圍

- 每一輪可以換範圍;輸入區的範圍選擇器在切到某段舊對話時,預設為該對話最後一輪的範圍(只保留仍存在的分類;一個都不剩時回到「全部」並在輸入區顯示「上一輪選的分類已不存在,已改為全部」)。新對話預設「全部」(kb-qa 現行規則)。
- 每一輪存 `category_ids` 與 `category_names` 快照;畫面在每一輪的問題旁以灰字顯示「範圍:全部」或「範圍:會議、講座」(用快照的名字;分類後來改名或刪除不影響舊輪的顯示)。
- 改寫用的前文不分範圍(前文是對話脈絡,與檢索範圍無關)。

### D5. 對話標題、清單、搜尋、刪除

- 預設標題:第一題原文去頭尾空白、換行與連續空白壓成一個空白,取前 `TITLE_CHARS = 30` 個字元,有截斷時加「…」。
- 改標題:去頭尾空白後 1～100 字元;空白或超長 → 422,原因「標題不可為空」/「標題最多 100 字」。改標題不改 `updated_at`(清單順序只隨新的一輪變動)。
- 清單:依 `updated_at` 新到舊,同時間以 `id` 大者在前;每筆回 `id`、`title`、`created_at`、`updated_at`、`turn_count`。不分頁(個人規模;🟡 未量測,若之後上千筆再加)。
- 搜尋 `q`:去頭尾空白後為空 = 不過濾;否則比對標題、每一輪的問題、改寫後的問題、回答文字,任一包含即列出(子字串比對,英文字母不分大小寫;`%`、`_`、`\` 跳脫後用 `LIKE ... ESCAPE`)。
- 刪除:`DELETE /conversations/{id}`,串接刪除每一輪與出處快照;前端以 `ConfirmDialog` 確認(target 為對話標題、confirmLabel「刪除」)。刪的是右欄目前這段時,右欄回到空白的新對話。
- 不存在的對話:讀、改名、刪除、接續提問都回 404「找不到這段對話」。

### D6. API 契約(前後端兩側同一份)

```
POST /api/v1/ask/
  請求  { question: string, category_ids: int[] | null, conversation_id?: int | null }
  回應  AskResult(既有欄位不變:status, answer, reason, sources: SourceRead[], excluded_items, cost_usd)
        + conversation_id: int
        + turn: TurnRead
  錯誤  既有(409/429/503/502/422),另加 404「找不到這段對話」

GET    /api/v1/conversations/?q=<關鍵字>  → ConversationSummary[]
GET    /api/v1/conversations/{id}         → ConversationRead
PATCH  /api/v1/conversations/{id}         { title: string } → ConversationSummary
DELETE /api/v1/conversations/{id}         → 204

ConversationSummary { id, title, created_at, updated_at, turn_count }
ConversationRead    { id, title, created_at, updated_at, turns: TurnRead[] }   // turns 依 seq 由舊到新
TurnRead { id, seq, question, standalone_question: string|null, rewrite_fallback: bool,
           category_ids: int[]|null, category_names: string[]|null,
           status, answer: string|null, reason: string|null,
           sources: StoredSourceRead[], excluded_items, cost_usd: number|null, created_at }
StoredSourceRead = SourceRead 的全部欄位,其中 item_id: int|null,另加 available: bool
                   (available = item_id 不為 null;item_id 為 null 時連結不可點)

POST /api/v1/speech/transcribe
  請求  原始位元組本體,Content-Type: audio/wav(可帶參數,只看主型別)
  回應  { text: string, cost_usd: number|null }
  錯誤  415「語音格式不支援」;413「錄音太長,請在 2 分鐘內」;422「沒有收到錄音」;
        LlmError 照 HTTP_STATUS(沒有金鑰 409…)
```

- 前端 `ask(question, categoryIds, conversationId?)`:`conversationId` 為 `undefined` 時請求本體不含 `conversation_id` 鍵(`JSON.stringify` 自然省略),所以既有 `services-qa.test.ts` 對本體的 `toEqual` 不必改。
- `AskResult.sources`(新鮮回答)型別不變;`turn.sources` 是 `StoredSource[]`。保留 `AskResult` 頂層欄位是為了相容既有前後端測試;畫面一律用 `turn` 渲染。
- 轉寫不走 multipart:前端直接送 WAV 位元組,router 以 `await request.body()` 讀取。理由:不引入 `UploadFile` 的執行期依賴路徑(打包版的字串 import 風險),也不需要檔名。

### D7. 語音輸入:路徑選擇與狀態

可用性判定(依序,先中先停),結果決定麥克風按鈕的狀態:

1. `window.isSecureContext` 為 false → 不可用,原因「語音輸入需要以本機網址(localhost)或 https 開啟」。(NAS 容器以 http + 區網位址開啟時就是這一條。)
2. 有 `SpeechRecognition` 或 `webkitSpeechRecognition` → 走「瀏覽器辨識」。
3. 有 `MediaRecorder` 與 `navigator.mediaDevices.getUserMedia` → 走「Gemini 轉寫」,但先讀設定的金鑰狀態(`getSettings().key.state`):`unset` → 不可用,原因「這個瀏覽器不支援語音辨識;要改用 Gemini 轉寫,請先到設定頁輸入金鑰」並附到 `/settings?tab=ai` 的連結;`unreadable` → 同上但說金鑰無法解開。讀設定失敗 → 視為可用(真正送出時後端會再擋)。
4. 都沒有 → 不可用,原因「這個瀏覽器不支援語音輸入」。

按鈕狀態:`unavailable`(停用,旁邊灰字顯示原因)、`idle`(「語音輸入」)、`listening`(瀏覽器辨識中,按鈕字「停止」,旁邊「聆聽中…」)、`recording`(Gemini 路錄音中,按鈕字「停止」,旁邊顯示已錄秒數與上限「0:12 / 2:00」)、`transcribing`(停用,「轉寫中…」)。錯誤以按鈕旁的灰字原因顯示,下一次按下時清掉。狀態以文字表達,不用強調色或其他新顏色(app-shell 視覺基準)。

- 瀏覽器辨識:`lang = 'zh-TW'`、`continuous = true`、`interimResults = true`。聆聽中輸入框唯讀,內容 = 開始時的原文 + 已定案文字 + 暫定文字(邊講邊出字);停止(使用者按停止、瀏覽器因靜音自行結束、或達上限)後輸入框恢復可編輯,內容 = 原文 + 已定案文字。原文非空且不以空白結尾時,中間補一個空白。
- Gemini 轉寫:`getUserMedia({audio:true})` → `MediaRecorder` 錄音;停止後在瀏覽器把錄音解碼(`AudioContext.decodeAudioData`)並以 `OfflineAudioContext` 重採樣成 16 kHz 單聲道,再由純函式 `encodeWav` 編成 16-bit PCM WAV 上傳。理由:Gemini 文件列出的音訊格式含 WAV,但不確定接受各瀏覽器 `MediaRecorder` 的 WebM/Opus(🟡 未查證);統一轉 WAV 消除這個不確定。2 分鐘 × 16000 × 2 位元組 ≈ 3.84 MB,後端上限 5 MB(5,242,880 位元組)。結果文字依上一條的規則附加到輸入框。
- 錄音上限 `MAX_SECONDS = 120`(兩條路相同),到時自動停止並照常出字。
- 停止錄音後一律關閉麥克風軌道(`track.stop()`),離開問答頁時也要停止辨識或錄音並關閉軌道。
- 兩條路的結果都只填入輸入框,MUST NOT 自動送出;送出中(`busy`)麥克風按鈕停用。
- 錯誤原因對照(預設):
  - 瀏覽器辨識 `not-allowed` 或 `getUserMedia` 的 `NotAllowedError` →「麥克風權限被拒,請在瀏覽器網址列左側允許使用麥克風後再試」
  - `service-not-allowed` →「瀏覽器不允許使用語音辨識服務」
  - `audio-capture` 或 `NotFoundError` →「找不到麥克風」
  - `no-speech`,或轉寫結果為空字串 →「沒有聽到可辨識的語音,請再試一次」
  - `network` →「連不上瀏覽器的語音辨識服務,請檢查網路」
  - `aborted` → 不顯示(使用者自己停的或頁面離開)
  - 其他辨識錯誤 →「語音辨識失敗(<錯誤碼>)」
  - 轉寫的 HTTP 錯誤 → 後端 `detail` 原句(沒金鑰、額度、網路…沿用 llm-gateway 的中文原因)
  - 解碼或重採樣失敗 →「無法處理這段錄音,請再試一次」
- 隱私說明:麥克風按鈕可用或處於任何非 `unavailable` 狀態時,輸入區下方常駐一行灰字:「語音會送到外部服務轉成文字:瀏覽器內建辨識送到瀏覽器廠商(Chrome 為 Google、Edge 為微軟),不支援時改送 Gemini;本系統不保存錄音。」
- 瀏覽器辨識失敗時不自動改走 Gemini 轉寫(避免使用者不知情時把語音送到第二家服務)。

### D8. 後端轉寫

- `LlmGateway.transcribe(purpose, system, prompt, audio, mime_type, schema) -> GenerateResult`:流程同 `generate_json`(取金鑰 → 傳輸層 → 分類 → 記用量),但記用量時**費用一律 `None`**、單價快照照記。理由:Gemini 對音訊輸入另有單價(以往 Flash 系列的音訊輸入單價高於文字,🟡 3.5 系列未查證),單價表只有一欄輸入單價,拿文字單價算會少算;llm-gateway「費用計算」規定不明就記未知、MUST NOT 記成 0。
- `Transport.transcribe(api_key, model, system, prompt, audio, mime_type, json_schema)`:`contents=[prompt, types.Part.from_bytes(data=audio, mime_type=mime_type)]`。假傳輸層加同名方法,記下收到的位元組長度與 mime。
- 模型用設定的問答模型;用途 `PURPOSE_TRANSCRIPTION = "transcription"`。
- 系統提示:把錄音逐字轉成文字;中文一律用繁體中文(台灣用語);不要摘要、不要回答錄音裡的問題、不要加標點以外的內容;聽不出內容時 `text` 回空字串。schema `{"text": string}`。
- 服務層檢查順序:本體長度 0 → 422;超過 5,242,880 → 413;主型別不是 `audio/wav`(也接受 `audio/x-wav`、`audio/wave`)→ 415;以上都不呼叫 Gemini、不記用量。router 先檢查 `Content-Length` 標頭超過上限就直接 413,不讀本體。
- MUST NOT 把音訊寫入磁碟、資料庫或日誌;測試以假傳輸層斷言「傳輸層收到的位元組與上傳的一致」並以掃描/監看斷言資料目錄沒有新增檔案(見 tasks)。

### D9. 用量用途

`app/services/usage.py` 新增 `PURPOSE_QUERY_REWRITE = "query_rewrite"`、`PURPOSE_TRANSCRIPTION = "transcription"`;前端 `PURPOSE_LABEL` 加 `query_rewrite: '問題改寫'`、`transcription: '語音轉寫'`。未知用途照現行顯示原鍵。

### D10. 前端結構

- `src/views/AskView.vue`:兩欄容器;持有目前對話(`conversationId: number | null`、`turns`)、輸入狀態、`busy`。
- `src/components/ConversationList.vue`:左欄——「新對話」按鈕、搜尋框(輸入後 300 ms 去抖動再查)、清單(標題、更新日期)、每筆的「改名」「刪除」;改名為行內輸入框(Enter 確認、Esc 取消)。
- `src/components/ConversationTurn.vue`:一輪——問題、範圍灰字、改寫灰字或「未能改寫」、回答(`AnswerBody` + `SourceList`)或 not_found / blocked、未納入筆數、本次費用開合。既有 testid(`blocked`、`cost`、`cost-toggle`、`excluded`、`not-found`)搬進這個元件,AskView 仍保留 `error`、`question`、`scope-*`、`submit`、`need-category`、`page-title`。🔴 `testids-preserved.test.ts` 的 AskView 清單依此拆成兩個檔(AskView 與 ConversationTurn),字串一個都不能少。
- `src/components/MicButton.vue`:按鈕、狀態灰字、隱私說明;邏輯在 `src/composables/useSpeechInput.ts`(可用性判定、兩條路、計時、錯誤對照);`useSpeechInput` 透過參數注入 `window` 相依(`SpeechRecognition` 建構子、`MediaRecorder`、`getUserMedia`、`AudioContext` 工廠、`isSecureContext`),測試以 fake 注入。
- `src/services/conversations.ts`、`src/services/speech.ts`(`transcribe(blob)` 用 `request()` 並以 `headers: {'Content-Type': 'audio/wav'}` 覆蓋)。
- `src/utils/wav.ts`(`encodeWav(samples: Float32Array, sampleRate: number): ArrayBuffer`,純函式)、`src/utils/conversation.ts`(`appendTranscript(base, text)`、`scopeLabel(names)`、`shouldShowRewrite(turn)` 等純函式)。utils MUST NOT import services(AGENTS.md)。
- `SourceList.vue`:`available === false` 的出處標題渲染成純文字並加「(項目已刪除)」,不產生連結;`AnswerBody` 由呼叫端只傳 `available` 的出處,已刪除者的代號自然成為不可點的 `<span>`。`SourceList` 的 prop 型別放寬為 `(Source | StoredSource)[]`,未帶 `available` 視為可用(新鮮回答)。
- 送出流程:按送出 → 問題先以「待回覆」的一輪顯示在對話底部(「查詢中…」),輸入框清空 → 成功:換成 `turn`,`conversationId` 設為回應的 `conversation_id`,重新讀左欄清單(保留搜尋字)並把右欄捲到底;失敗:移除待回覆的一輪、把問題放回輸入框、在輸入區上方顯示 `error`。
- `busy` 期間:送出、麥克風、「新對話」、清單的點選、改名、刪除全部停用。
- 選取舊對話:`GET /conversations/{id}` → 顯示全部輪次、捲到底、範圍選擇器套 D4;讀取失敗顯示原因,右欄維持原內容。
- 版面:左欄固定寬約 15rem、右欄填滿;總寬照 app-shell 72rem。右欄輸入區 `position: sticky; bottom: 0`、白底、上緣一條 `#D5DCE1` 線;左欄清單可獨立捲動(`max-height` 約一個視窗高)。選取中的對話以墨色粗體 + 頂列底色 `#F3F5F7` 背景 + 左側 3px 墨色線標示,MUST NOT 用強調色。送出按鈕維持 `primary`(強調色,app-shell 允許);麥克風按鈕是一般按鈕。視窗 800px 時兩欄並排不破版;窄於 640px 時左欄移到右欄上方(非規格要求,避免更窄時擠壞)。
- 一級標題「問答」在兩欄之上,左緣與產品名對齊(app-shell 現行規則)。

### D11. 既有測試的例外(其餘斷言 MUST NOT 修改或刪除,只能追加)

- `frontend/tests/unit/AskView.test.ts`:
  1. 「送出第二題時第一題的回答與出處被清掉」→ 刪除,改為「送出第二題時第一題的回答保留、第二題在其下方」(kb-qa 需求改變)。
  2. 「本次費用預設收起;展開顯示;null → —」與「excluded_items=1 → …;0 → 不顯示」的第二次送出:改為只看最後一輪(`findAll(...).at(-1)`),斷言的值不變。
  3. `result()` helper 加 `conversation_id` 與 `turn` 的預設值(由同一份輸入組出 `turn`);`mountView` 加 `services/conversations` 的 mock(`listConversations` 回 `[]`)與 `services/settings` 的 mock。
  4. 「預設全部;送出帶 category_ids=null」的 `toHaveBeenCalledWith('預算何時審查', null)`:新對話第一題呼叫時不傳第三個參數,所以原斷言不必改。
- `frontend/tests/unit/testids-preserved.test.ts`:AskView 的清單中 `blocked`、`cost`、`cost-toggle`、`excluded`、`not-found` 移到新增的 `components/ConversationTurn.vue` 條目;字串一個都不少。
- 後端 `tests/unit/test_ask_api.py`:若有對整個回應做 `==` 的斷言,只允許為新鍵 `conversation_id`、`turn` 調整比對方式(例如改比對子集),原有鍵的值不變;「每題獨立」的既有測試保留不動(不帶 `conversation_id` 時仍是獨立的新對話)。

### D12. 守門

- 「回答生成不帶前文」:後端測試以假傳輸層記錄每次 `generate` 的 prompt,接續提問時斷言回答那次的 prompt 不含前一輪的問題與回答文字,改寫那次的 prompt 含它們。會紅:暫時把前文拼進回答的 prompt,該測試 MUST 紅。
- 「失敗不保存」:假傳輸層在回答生成丟 503,斷言三張表筆數不變。會紅:暫時把寫入移到生成之前。
- 「刪除項目後出處不誤接」:建立一輪引用項目 A → 刪除 A → 新增項目 B(必要時讓 B 拿到 A 的舊 id)→ 讀對話,出處 `available=false`、`item_id=null`。會紅:migration 暫時拿掉 `ON DELETE SET NULL`。
- 「轉寫不落地」:上傳前後比對資料目錄(含知識庫目錄)的檔案清單相同;會紅:暫時在服務層把音訊寫到資料目錄。
- 「不自動送出」:前端測試在兩條路出字後斷言 `ask` 沒被呼叫;會紅:暫時在出字後呼叫 submit。
- 既有守門照跑:`test_no_real_gemini.py`(新增的轉寫仍只在 `transport.py` import `google.genai`)、`tests/conftest.py` 的真用戶端守門、`test_kb_write_gate.py`。

### D13. 打包版驗證與冒煙

- 新 migration:打包版啟動時由既有 `upgrade_database_if_present()` 執行;`alembic/` 整個目錄已在 `app.spec` 的 datas 中,新檔自動收入。仍 MUST 在建好的執行檔上驗證(AGENTS.md 硬約束)。
- 冒煙擴充(`scripts/smoke_windows.ps1`,ASCII only):冒煙沒有 Gemini 金鑰,而建立對話必須先問答成功,所以冒煙**無法**「建立對話再讀回」。取捨:
  1. `GET /conversations/` MUST 回 200 且為陣列;`GET /conversations/999999` MUST 回 404(不是 500)。migration 沒跑時兩者都會是 500,這兩條在打包版上是會紅的。
  2. `POST /speech/transcribe` 送 44 位元組的空 WAV 標頭(Content-Type `audio/wav`)MUST 回 409 且 detail 為沒有金鑰的原因;送 `text/plain` MUST 回 415。證明路由在執行檔裡、原始本體讀得到,且沒金鑰時不對外呼叫。
  3. 「建立對話再讀回」改由驗證者在打包版上以真金鑰手動做一次(問一題 → 讀清單 → 讀對話 → 改名 → 刪除);沒有金鑰時列為已知未驗,並說明自動化只證明了表存在與讀路徑,沒有證明打包版的寫入路徑。
  - 替代方案:在產品程式加「假 Gemini」環境變數讓冒煙能問答。否決:llm-gateway 規定假實作不進產品程式。
  - 替代方案:加一個只為冒煙存在的「建立空對話」端點。否決:沒有使用者行為對應,會留下空對話。

### D14. 規模與拆分建議

本 change 同時含三塊:對話保存與管理(後端三表 + 5 個端點 + 前端兩欄)、接續提問改寫、語音輸入(兩條路 + 後端轉寫)。建議(由主 session 決定):

- 方案 A(預設,照本文件一次做):tasks 已把語音輸入獨立成第 4、8 組,與其他組檔案集合大致不相交,可平行。
- 方案 B(拆分):本 change 保留對話與改寫;語音輸入搬到新 change `speech-input`(帶走 `specs/speech-input/`、llm-gateway「費用計算」的修改、`app-settings` 與 llm-gateway 中「語音轉寫」的用途、D7、D8、tasks 第 4、8 組與 9.x 中的語音項)。拆分理由:語音輸入的真實驗證依賴真瀏覽器的麥克風與外部服務,驗收節奏與對話功能不同;拆開後對話功能可先發版。

## Risks / Trade-offs

- [改寫自己補了錯的主詞,檢索偏掉] → 改寫後的問題顯示在畫面上;使用者可改寫原問題重問。
- [前文只取 3 輪,更早的指涉會丟失] → 常數可調;🟡 未量測。
- [音訊費用記為未知,用量表會一直出現「N 筆單價不明」] → 誠實優先;Open Questions 列出加「音訊輸入單價」欄的後續。
- [瀏覽器提供了 `webkitSpeechRecognition` 卻沒有後端服務(例如部分 Chromium 衍生瀏覽器)] → 會顯示 `network` 原因;不自動改走 Gemini(D7)。列為已知風險。
- [NAS 容器以 http 開啟時麥克風不可用] → D7 第 1 條明說原因;不在本 change 處理 https。
- [Gemini 對 16 kHz WAV 的轉寫品質未量測] → 真金鑰驗證時記一次結果;無金鑰時列為已知未驗。
- [SQLite `LIKE` 對非 ASCII 字母不做大小寫折疊] → 中文無大小寫,影響只在全形英文字母;接受。
- [對話數多時清單不分頁] → 個人規模;🟡 未量測。
- [舊對話的文件出處在文件後來被「更新」(重新匯入)後,行號可能對不上] → 出處是當時快照;檢視頁照行號反白,可能偏移。接受並寫進規格(出處為當時的位置)。

## Migration Plan

- 升級:`0004_conversations` 只新增三張表,不動既有表;打包版啟動自動升級,server 模式先拍快照(既有流程)。
- 回退:`downgrade()` 依序刪 `turn_sources`、`conversation_turns`、`conversations`。回到舊版程式時,舊版不認得新表但不會讀它們,資料庫仍可用;若要完全回到升級前,用升級前的快照(server 模式)。

## Open Questions

- 單價表是否加一欄「音訊輸入單價」,讓語音轉寫的費用可算——不影響本 change 的規格(本 change 記未知),可另案。
