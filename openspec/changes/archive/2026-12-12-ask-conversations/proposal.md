# Proposal

## Why

現在的問答頁一次只顯示一題:送出第二題,第一題的回答與出處就被清掉;關掉頁面,問過的東西全部消失;追問「那是誰提的」時,系統不知道「那」指什麼。使用者要的是對話紀錄的模式:左邊是過去的對話,右邊是目前這段對話(上面是問答內容,下面是輸入框),選一段舊對話可以接著往下問,並且能用講的代替打字。

## What Changes

- 問答頁改成左右兩欄:左欄是對話清單(新對話、關鍵字搜尋、改標題、刪除帶確認);右欄上方依序列出這段對話的每一輪問答,下方是輸入區(分類範圍、問題、麥克風、送出)。打開問答頁時右欄是一段空白的新對話。
- 對話與每一輪問答(問題、改寫後的問題、回答、出處快照、費用、時間、分類範圍)持久保存在知識庫資料庫;新增 alembic migration `0004_conversations`(打包版啟動時照既有流程自動升級)。
- 接續提問:同一段對話的第二題起,先把新問題連同最近 3 輪問答交給 Gemini 改寫成獨立完整的問題,再以改寫後的問題檢索與生成回答;回答仍只依知識庫並附出處,沿用 kb-qa 的依據帳、出處代號、擋下帳外代號等規則。改寫後的問題顯示在使用者的問題下方。
- **BREAKING(行為)**:kb-qa「每次提問獨立處理、送出第二題清掉第一題」改為「同一段對話內的回答保留在畫面上;接續提問的前文只用於改寫問題,回答生成的提示內容仍不含先前的問答」。
- 每一輪可以換分類範圍;預設沿用這段對話上一輪的範圍。
- 舊對話的出處以「當時的快照」呈現:索引重算不影響;出處指到的項目被刪除時,出處與回答裡的代號改成不可點並標「項目已刪除」。
- 語音輸入:優先用瀏覽器內建的語音辨識(Chrome、Edge,邊講邊出字);瀏覽器不支援時改為「錄音 → 後端 → Gemini 轉寫」(按一下開始、再按一下停止)。兩條路的結果都只填入輸入框,不自動送出。介面有一句隱私說明(語音會送到外部服務)。
- 後端新增對話的 CRUD 端點、`POST /ask/` 增加可選的 `conversation_id` 並回傳這一輪的保存結果、新增 `POST /speech/transcribe`(收 WAV、不保存錄音)。
- 用量紀錄新增兩種用途:「問題改寫」「語音轉寫」;設定頁用量表顯示其中文名稱。語音轉寫的費用記為「單價不明」(單價表沒有音訊輸入單價)。

## Capabilities

### New Capabilities
- `qa-conversations`: 問答的對話紀錄——對話與每一輪的保存、標題、清單與搜尋、刪除、接續提問的問題改寫、每輪的分類範圍、舊對話出處的呈現,以及問答頁左右兩欄的版面與操作。
- `speech-input`: 問題的語音輸入——瀏覽器語音辨識與後端 Gemini 轉寫兩條路的選擇、按鈕狀態、錄音上限、權限與失敗原因、隱私說明、結果只填入輸入框,以及後端轉寫端點的約束。

### Modified Capabilities
- `kb-qa`: 「提問與分類範圍」(每題獨立 → 對話內接續提問只把前文用於改寫,回答生成仍不帶前文;每輪可換分類)、「本次費用」(合計納入問題改寫)。
- `llm-gateway`: 「每次呼叫都記用量」(用途新增問題改寫、語音轉寫)、「費用計算」(含音訊輸入的呼叫費用記為未知)。
- `app-settings`: 「用量與費用彙總」(新用途在用量表上的中文名稱)。

## Impact

- 後端:`app/models`(新增三張表)、`alembic/versions/0004_conversations.py`、`app/services/qa/`(ask 協調加入對話與改寫、新增 conversations 與 rewrite 模組)、新增 `app/services/speech.py`、`app/llm/gateway.py` 與 `transport.py`(新增轉寫呼叫)、`app/services/usage.py`(新用途常數)、`app/schemas/`(ask 擴充、conversations、speech)、`app/routers/`(ask 擴充、新增 conversations、speech)、`tests/fakes/fake_transport.py`、`tests/unit/` 新增與擴充測試。不新增 Python 依賴(音訊以原始位元組上傳,不走 multipart)。
- 前端:`src/views/AskView.vue` 改寫為兩欄;新增 `src/components/ConversationList.vue`、`ConversationTurn.vue`、`MicButton.vue`;新增 `src/services/conversations.ts`、`src/services/speech.ts`,擴充 `src/services/ask.ts`;新增 `src/composables/useSpeechInput.ts`;新增 `src/utils/wav.ts`、`src/utils/conversation.ts`(純函式);`SourceList.vue` 支援已刪除的出處;`SettingsView.vue` 只加兩個用途名稱。
- 契約:`POST /ask/` 回應增加 `conversation_id` 與 `turn`;新增 `/conversations/*`、`/speech/transcribe`。兩側同步修改並跑兩側全套與 `type-check`。
- 打包:新 migration 與轉寫端點 MUST 在建好的執行檔上驗證;`scripts/smoke_windows.ps1` 擴充對話表與轉寫端點的檢查(建立對話需要 Gemini,冒煙沒有金鑰;取捨見 design D13)。
- 規模:本 change 偏大;design 附拆分建議(把語音輸入拆成獨立 change),由主 session 決定。
