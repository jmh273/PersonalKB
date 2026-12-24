# app-shell Specification Delta

## MODIFIED Requirements

### Requirement: 視覺基準
介面 SHALL 使用一組固定的色彩:內文墨色 `#1E2A32`、內容底 `#FFFFFF`、頂列底 `#F3F5F7`、強調色 `#2F5D7C`、輔助灰 `#66737D`、線條 `#D5DCE1`;強調色 SHALL 只用於目前區段標示、頁內頁籤的目前頁籤標示、主要按鈕,以及原生勾選控制項(radio、checkbox)的選取色(`accent-color`),MUST NOT 用在其他地方。概念圖的關係種類色另見「概念圖的關係種類色」。字體 SHALL 為 `'Microsoft JhengHei UI', 'Microsoft JhengHei', system-ui, sans-serif`,MUST NOT 載入網路字型。介面 MUST NOT 使用陰影與漸層,MUST NOT 以帶底色、圓角與陰影的卡片包裝各區塊。

#### Scenario: 不載入網路字型
- **WHEN** 打開任一頁並檢查網路請求
- **THEN** 沒有任何字型檔或字型服務的請求

#### Scenario: 強調色的用途
- **WHEN** 使用者打開匯入文件頁
- **THEN** 使用強調色的只有頂列「資料」的底線、主要按鈕「匯入」,以及檔案清單勾選框的選取色

#### Scenario: 問答頁的範圍選項
- **WHEN** 使用者在問答頁選取「全部」或「指定分類」範圍選項
- **THEN** 被選取的 radio 以強調色顯示,而不是瀏覽器預設的選取色

#### Scenario: 設定頁的頁籤
- **WHEN** 使用者打開 `/settings?tab=usage`
- **THEN** 使用強調色的只有頂列「設定」的底線與「用量」頁籤的底線;其他四個頁籤沒有強調色,頁籤沒有底色、陰影或圓角卡片

### Requirement: 窄視窗不破版
視窗寬約 800px 時,所有頁面 MUST NOT 出現整頁的橫向捲軸,文字與控制項 MUST NOT 相互重疊;頂列的項目放不下時 SHALL 換行。

#### Scenario: 800px 的設定頁
- **WHEN** 視窗寬 800px,使用者打開設定頁的「AI 服務」頁籤
- **THEN** 整頁沒有橫向捲軸;單價表格若過寬,只在表格本身的區域內捲動

#### Scenario: 800px 的設定頁頁籤列
- **WHEN** 視窗寬 800px,使用者打開設定頁的任一頁籤
- **THEN** 五個頁籤都完整顯示、文字不重疊,整頁沒有橫向捲軸;放不下時頁籤列換行
