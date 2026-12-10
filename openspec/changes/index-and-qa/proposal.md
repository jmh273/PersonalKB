# Proposal

## Why

階段 2 讓錄音能匯入、分類、邊聽邊看字幕,但知識庫還不能「問」:使用者要的是對自己聽過的會議、講座提問,拿到附出處的彙整回答,點出處直接跳到錄音的那一句(探索文件 §0 第 1、2 點)。這個 change 是探索文件 §9 的**階段 3**(F4 建索引、F6 問答、F7 用量與費用、F8 設定),接在階段 2 的項目表、字幕解析與播放頁 `?t=` 上;階段 4 的文件匯入再接在本 change 的段落表與切段介面上。

## What Changes

- **切段(F4)**:錄音項目的潤稿 TXT 依句子累積成段,不在句中切斷、相鄰段重疊;有時間對應的錄音每段帶「首句開始、末句結束」時間。段落表的位置欄位一次備齊時間範圍、句序範圍、頁碼、標題路徑、行號範圍,本 change 只實作錄音的切段。段長與重疊句數是常數(起點,未量測)。
- **向量索引(F4)**:每段以「分類名＋項目標題」為前綴算 `gemini-embedding-2` 向量(768 維),L2 正規化後以 float16 存在 `<知識庫位置>\.index\vectors\`(`vectors.npy`＋`vectors.json`,不進 repo、不進發版 zip)。`vectors.json` 記模型、維度、每段嵌入文字的雜湊;模型、維度或段落文字對不上時顯示「索引過期,需重算」,**不默默使用舊向量**。寫入一律先落暫存資料夾、驗證後才換名。匯入、更新、移動項目與分類改名後自動為受影響的項目補算;換模型或切段規則改版時要使用者看過預估費用後按「重算索引」。
- **問答(F6)**:問題＋分類(預設全部,可勾選多個)→ 先依分類過濾候選段落 → 二字詞 BM25 與向量兩路各取前幾名 → RRF 合併且各路保底 → 依據帳 `[S1]…[Sn]` 交給 Gemini 彙整。回答引用依據帳外的代號 → 整份回答擋下並說原因;沒有任何有效出處也擋下;模型判斷資料不足 → 明說「知識庫裡找不到相關內容」。錄音出處可點,有時間對應的開播放頁並以 `?t=` 跳到該段首句;沒有時間對應的只開播放頁、不跳播。每題獨立,不做多輪。
- **Gemini 閘道與用量(F7)**:所有 Gemini 呼叫經同一個閘道:沒金鑰就不呼叫、失敗分成六類並以中文說原因、每次呼叫(成功或失敗)記用途、模型、輸入/輸出/思考 token、當時單價、費用。費用＝輸入×輸入單價＋(輸出＋思考)×輸出單價;單價不明時費用記為未知、畫面顯示「—」,MUST NOT 顯示 0。
- **設定頁(F8)**:Gemini 金鑰(DPAPI 加密存資料庫,畫面只顯示是否已設定與末四碼)、問答模型與嵌入模型、單價表(每個模型的輸入/輸出單價與查價日期)、用量與費用彙總、索引狀態與重算、知識庫位置(顯示;尚無任何項目時可改)。
- **測試不打真 API**:測試一律用假傳輸層;另有守門在測試中建立真 Gemini 用戶端時直接失敗。
- 前端加入「問答」「設定」兩頁與頁首導覽;資料頁的項目在索引中、索引失敗、索引過期時顯示狀態與原因。
- 打包版:加入 `numpy`、`google-genai` 依賴;執行檔新增 `--self-test`(float16 向量存取、DPAPI 來回、Gemini SDK 可載入),冒煙腳本的版本段加跑它。

## Capabilities

### New Capabilities

- `kb-index`:段落與切段規則、段落位置資訊、嵌入文字前綴、向量檔的保管與一致性、自動補算與整批重算、索引狀態。
- `kb-qa`:提問與分類範圍、兩路檢索與合併、依據帳與出處代號驗證、找不到的回答、出處與跳播、問答的錯誤原因與本次費用。
- `llm-gateway`:Gemini 呼叫的金鑰前提、失敗分類與訊息、每次呼叫的用量紀錄與費用計算、測試中禁止真呼叫。
- `app-settings`:金鑰的加密保存與狀態、模型與單價表(含查價日期)、用量彙總、知識庫位置的顯示與變更。

### Modified Capabilities

(無:`openspec/specs/` 目前沒有主規格;階段 2 的 `kb-library`、`recording-player` 等仍在 change `import-recordings-and-player` 中,尚未歸檔。本 change 對它們的依賴與要加的掛勾寫在 design「對階段 2 的依賴」。)

## Impact

- 後端新增:`app/llm/`(閘道、傳輸層、失敗分類、單價、DPAPI)、`app/services/index/`(切段、向量檔、二字詞 BM25、RRF、索引工作)、`app/services/qa/`(依據帳、提示詞、出處驗證)、`app/services/settings.py`、`app/services/usage.py`、routers `index`、`ask`、`settings`、`usage`;migration `0003_index_and_settings`(`segments`、`item_index`、`app_settings`、`llm_usage`)。
- 後端修改(階段 2 完成後才動):`app/services/library/kb_location.py`(知識庫位置可由設定頁覆寫)、匯入/更新/移動/分類改名的成功路徑呼叫索引補算、`tests/unit/test_kb_write_gate.py`(白名單加向量檔模組、形狀加 `numpy.save` 類)、`__main__.py`(`--self-test`、啟動時回復中斷的向量換名、載入知識庫位置覆寫)、`app.spec`。
- 依賴:`numpy`、`google-genai`(版本記在 `uv.lock`)。前端不新增依賴。
- 前端:路由 `/ask`、`/settings`;`src/services/` 新增問答、設定、用量、索引的函式;新 view、元件、utils;`App.vue` 加導覽;資料頁加索引狀態。
- 腳本:`scripts/smoke_windows.ps1` 版本段加 `--self-test`(新標籤 `[SMOKE-SELFTEST]`、退出碼 14),Server 段的「建立再讀回」加一筆設定;`release.yml` 不必改。
- 對外:問答與建索引會向 Google Gemini API 送出段落文字與問題(付費層;條款見 design)。費用由使用者自己的計費帳戶支付。
