# llm-gateway Specification

## Purpose

讓所有 Gemini 呼叫走同一條路:沒有金鑰就不呼叫、失敗時說得出原因、每次呼叫都留下用量與費用紀錄,並保證自動化測試不會打到真的 Gemini API。

## Requirements

### Requirement: 沒有金鑰不呼叫
任何 Gemini 呼叫前 SHALL 先取得已保存的金鑰;沒有金鑰或金鑰無法解開時 MUST NOT 對外發出請求,並回報「尚未設定 Gemini 金鑰」或「已存的金鑰無法在這個 Windows 帳戶解開,請重新輸入」。

#### Scenario: 沒有金鑰
- **WHEN** 尚未設定金鑰時要算向量
- **THEN** 沒有任何對外請求,錯誤原因為尚未設定 Gemini 金鑰

#### Scenario: 金鑰解不開
- **WHEN** 資料庫裡的金鑰是在另一個 Windows 帳戶加密的
- **THEN** 沒有任何對外請求,錯誤原因說明金鑰無法解開、請重新輸入

### Requirement: 失敗分類
Gemini 呼叫失敗時 SHALL 歸入下列一類並給中文原因:沒有金鑰、金鑰無效或沒有權限(HTTP 401、403)、額度或速率上限(HTTP 429)、連不上網路(連線或逾時)、服務端錯誤(HTTP 5xx)、回應格式不符(含找不到模型、回應缺內容或向量數量/維度不對)。錯誤訊息 MUST NOT 含金鑰或原始例外文字。

#### Scenario: 429
- **WHEN** Gemini 回 HTTP 429
- **THEN** 歸為額度或速率上限,原因建議稍後再試或確認帳戶額度

#### Scenario: 逾時
- **WHEN** 呼叫逾時
- **THEN** 歸為連不上網路

#### Scenario: 向量數量不對
- **WHEN** 送出 3 段文字,回應只有 2 個向量
- **THEN** 歸為回應格式不符

### Requirement: 每次呼叫都記用量
每次 Gemini 呼叫(成功或失敗)SHALL 記下時間、用途(問答回答、問題向量、建索引、問題改寫、語音轉寫)、模型、輸入 token、輸出 token、思考 token、當時的輸入與輸出單價、費用、是否成功、失敗類別,以及 token 數是否為估計值。傳輸失敗而不知道 token 數時 SHALL 記 0 並標為估計。

#### Scenario: 成功的回答
- **WHEN** 一次問答回答用了輸入 1000、輸出 200、思考 300 token
- **THEN** 用量紀錄有一筆用途為問答回答、三種 token 各為 1000、200、300 的紀錄,並記下當時單價

#### Scenario: 回應格式不符
- **WHEN** Gemini 回了內容但格式不符
- **THEN** 仍記下這次實際的 token 與費用,標為失敗

#### Scenario: 問題改寫
- **WHEN** 接續提問時呼叫 Gemini 改寫問題
- **THEN** 用量紀錄有一筆用途為問題改寫的紀錄

#### Scenario: 語音轉寫失敗
- **WHEN** 語音轉寫呼叫逾時
- **THEN** 用量紀錄有一筆用途為語音轉寫、標為失敗、失敗類別為連不上網路、token 為 0 並標為估計的紀錄

### Requirement: 費用計算
費用 SHALL 為「輸入 token × 輸入單價＋(輸出 token＋思考 token)× 輸出單價」,單價以每百萬 token 美元計。計算所需的單價不在單價表時,費用 SHALL 記為未知,畫面顯示「—」,MUST NOT 記成或顯示為 0。只有輸入 token 的呼叫(例如算向量)只需要輸入單價。輸入含音訊的呼叫(語音轉寫)因單價表沒有音訊輸入單價,費用 SHALL 記為未知,token 與當時單價照記。

#### Scenario: 含思考 token
- **WHEN** 輸入單價 1.50、輸出單價 9.00,輸入 1000、輸出 200、思考 300 token
- **THEN** 費用為 0.006 美元

#### Scenario: 模型不在單價表
- **WHEN** 使用了單價表中沒有的模型
- **THEN** 這次呼叫的費用為未知,畫面顯示「—」

#### Scenario: 算向量
- **WHEN** 嵌入模型輸入單價 0.20、沒有輸出單價,一次向量呼叫輸入 5000 token
- **THEN** 費用為 0.001 美元

#### Scenario: 語音轉寫
- **WHEN** 問答模型在單價表中有輸入與輸出單價,一次語音轉寫輸入 3000、輸出 50 token
- **THEN** 這次呼叫的費用為未知,紀錄中 token 為 3000 與 50,單價為當時單價表的值

### Requirement: 自動化測試不呼叫真 API
自動化測試 MUST NOT 對 Gemini 發出真實請求;測試中若有程式碼建立真正的 Gemini 用戶端,該測試 SHALL 立即失敗並指明原因。真實金鑰的驗證只以人工冒煙進行。

#### Scenario: 測試誤用真用戶端
- **WHEN** 某個測試讓程式建立真正的 Gemini 用戶端
- **THEN** 該測試失敗,訊息說明測試中不得呼叫真 Gemini API
