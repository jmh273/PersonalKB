# settings-layout Specification

## Purpose

規定設定頁的頁籤結構:設定內容如何歸類到各頁籤、目前頁籤如何反映在網址並可用瀏覽器上一頁切回、頁籤如何以鍵盤與輔助技術操作,以及切換頁籤時不遺失尚未儲存的輸入。

## Requirements

### Requirement: 設定頁的頁籤與內容歸類
設定頁 SHALL 在一級標題「設定」之下顯示一列頁籤,由左至右依序為「分類」「AI 服務」「用量」「知識庫」,同一時間只顯示一個頁籤的內容。「分類」SHALL 收納分類的新增、改名與刪除;「AI 服務」SHALL 收納 Gemini 金鑰、模型與單價;「用量」SHALL 收納用量與費用彙總;「知識庫」SHALL 收納索引狀態與重算、知識庫位置。每一項設定 MUST 只出現在一個頁籤裡,原有的欄位、按鈕與行為 MUST NOT 因歸類而改變。

#### Scenario: 頁籤順序與文字
- **WHEN** 使用者打開設定頁
- **THEN** 標題「設定」之下有四個頁籤,文字依序為「分類」「AI 服務」「用量」「知識庫」

#### Scenario: AI 服務頁籤的內容
- **WHEN** 使用者切到「AI 服務」頁籤
- **THEN** 看得到 Gemini 金鑰、模型與單價三個區塊,看不到用量表、重算索引按鈕與分類清單

#### Scenario: 知識庫頁籤的內容
- **WHEN** 使用者切到「知識庫」頁籤
- **THEN** 看得到索引狀態、「重算索引」按鈕與知識庫位置,看不到金鑰輸入框

### Requirement: 目前頁籤與網址
設定頁的目前頁籤 SHALL 由網址的 `tab` 查詢參數決定,值為 `categories`、`ai`、`usage`、`kb` 之一,分別對應「分類」「AI 服務」「用量」「知識庫」。沒有 `tab` 或值不在上列時 SHALL 顯示「分類」。使用者點選另一個頁籤時 SHALL 以新增一筆瀏覽紀錄的方式把網址改成該頁籤,瀏覽器上一頁 SHALL 回到前一個頁籤;點選目前已選的頁籤 MUST NOT 新增瀏覽紀錄。

#### Scenario: 直接開啟指定頁籤
- **WHEN** 使用者打開 `/settings?tab=usage`
- **THEN** 「用量」頁籤為選取狀態,顯示用量內容

#### Scenario: 未指定或無效
- **WHEN** 使用者打開 `/settings` 或 `/settings?tab=foo`
- **THEN** 「分類」頁籤為選取狀態,顯示分類維護

#### Scenario: 上一頁切回
- **WHEN** 使用者在 `/settings?tab=categories` 點「知識庫」,再按瀏覽器上一頁
- **THEN** 網址回到 `?tab=categories`,「分類」頁籤恢復為選取狀態

### Requirement: 頁籤的鍵盤與輔助技術操作
頁籤列 SHALL 依 WAI-ARIA tabs 樣式標示:容器為 `tablist`,每個頁籤為 `tab` 並以 `aria-selected` 表示是否選取、以 `aria-controls` 指向對應的 `tabpanel`,`tabpanel` 以 `aria-labelledby` 指回頁籤。只有選取中的頁籤 SHALL 在 Tab 鍵順序中。焦點在頁籤上時,右方向鍵 SHALL 選取下一個頁籤、左方向鍵選取上一個,到頭時繞回另一端;Home、End SHALL 選取第一個、最後一個;選取後焦點 SHALL 移到新選取的頁籤。

#### Scenario: 方向鍵切換
- **WHEN** 焦點在「分類」頁籤,使用者按右方向鍵
- **THEN** 「AI 服務」頁籤變成選取(`aria-selected="true"`)且取得焦點,網址為 `?tab=ai`

#### Scenario: 繞回
- **WHEN** 焦點在「分類」頁籤,使用者按左方向鍵
- **THEN** 「知識庫」頁籤變成選取並取得焦點

#### Scenario: 只有選取的頁籤可用 Tab 進入
- **WHEN** 「用量」為選取中的頁籤
- **THEN** 只有「用量」頁籤可經 Tab 鍵聚焦,其他三個頁籤不在 Tab 鍵順序中

### Requirement: 切換頁籤保留未儲存的輸入
在設定頁內切換頁籤(含以瀏覽器上一頁切回)時,各頁籤中已輸入而尚未儲存的內容 SHALL 保留;切換頁籤 MUST NOT 重新向後端讀取設定,MUST NOT 送出任何寫入。

#### Scenario: 改到一半切走再回來
- **WHEN** 使用者在「AI 服務」的問答模型欄位改成 `gemini-x` 但未儲存,切到「用量」再切回「AI 服務」
- **THEN** 問答模型欄位仍是 `gemini-x`,期間沒有任何設定的寫入請求

### Requirement: 設定頁的錯誤在任何頁籤都看得到
設定頁讀取或儲存設定、用量、索引狀態失敗時,原因 SHALL 顯示在頁籤列之上,不論目前在哪個頁籤都看得到;分類維護的失敗原因 SHALL 顯示在「分類」頁籤內。

#### Scenario: 讀取用量失敗
- **WHEN** 讀取用量失敗,原因為「HTTP 500」,使用者位在「分類」頁籤
- **THEN** 頁籤列之上顯示「HTTP 500」
