# Spec Delta

## MODIFIED Requirements

### Requirement: 導覽標示目前區段
頂列 SHALL 顯示產品名與「資料」「問答」「設定」三個導覽連結;目前頁面所屬區段的連結 SHALL 以強調色底線標示並帶 `aria-current="true"`,其他連結 MUST NOT 有該標示與 `aria-current` 屬性。產品名 SHALL 比導覽連結大且粗。頂列不換行時,產品名區塊(含版號)右緣與第一個導覽連結左緣的距離 SHALL 約為 4.5rem(不小於 4rem);頂列換行時,換到下一列的導覽 MUST NOT 因這段距離而產生額外縮排。導覽連結的位址與文字 MUST 與現行相同。

#### Scenario: 在匯入文件頁
- **WHEN** 使用者位於 `/import/documents`
- **THEN** 「資料」標示為目前區段,「問答」「設定」沒有標示

#### Scenario: 在播放頁
- **WHEN** 使用者位於某筆錄音的播放頁
- **THEN** 「資料」標示為目前區段

#### Scenario: 在問答頁
- **WHEN** 使用者位於 `/ask`
- **THEN** 只有「問答」標示為目前區段,「資料」沒有標示

#### Scenario: 產品名與導覽的距離
- **WHEN** 視窗寬 2500px,使用者打開任一頁
- **THEN** 產品名區塊右緣到「資料」連結左緣約 4.5rem(以根字級 16px 計約 72px,不小於 64px)

#### Scenario: 窄視窗換行
- **WHEN** 頂列放不下而換行,導覽換到第二列
- **THEN** 第二列的「資料」左緣與產品名左緣對齊,沒有額外縮排

### Requirement: 視覺基準
介面 SHALL 使用一組固定的色彩:內文墨色 `#1E2A32`、內容底 `#FFFFFF`、頂列底 `#F3F5F7`、強調色 `#2F5D7C`、輔助灰 `#66737D`、線條 `#D5DCE1`;強調色 SHALL 只用於目前區段標示、頁內頁籤的目前頁籤標示、主要按鈕,以及原生勾選控制項(radio、checkbox)的選取色(`accent-color`),MUST NOT 用在其他地方。字體 SHALL 為 `'Microsoft JhengHei UI', 'Microsoft JhengHei', system-ui, sans-serif`,MUST NOT 載入網路字型。介面 MUST NOT 使用陰影與漸層,MUST NOT 以帶底色、圓角與陰影的卡片包裝各區塊。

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
- **THEN** 使用強調色的只有頂列「設定」的底線與「用量」頁籤的底線;其他三個頁籤沒有強調色,頁籤沒有底色、陰影或圓角卡片

### Requirement: 鍵盤焦點與對比
所有可聚焦的元件在以鍵盤取得焦點時 SHALL 顯示可見的外框。文字與背景的對比 SHALL 至少 4.5:1,表單元件框線、焦點外框、目前區段底線、目前頁籤底線與相鄰背景的對比 SHALL 至少 3:1(WCAG 2.x AA)。

#### Scenario: Tab 走過頂列
- **WHEN** 使用者在任一頁按 Tab 依序經過產品名與三個導覽連結
- **THEN** 每一個取得焦點的連結都有可見外框

#### Scenario: 頂列上的文字
- **WHEN** 檢查頂列上所有文字的顏色
- **THEN** 每一個與頂列底色的對比都至少 4.5:1

#### Scenario: 頁籤取得焦點
- **WHEN** 使用者在設定頁以 Tab 鍵把焦點移到選取中的頁籤
- **THEN** 該頁籤有可見外框

### Requirement: 窄視窗不破版
視窗寬約 800px 時,所有頁面 MUST NOT 出現整頁的橫向捲軸,文字與控制項 MUST NOT 相互重疊;頂列的項目放不下時 SHALL 換行。

#### Scenario: 800px 的設定頁
- **WHEN** 視窗寬 800px,使用者打開設定頁的「AI 服務」頁籤
- **THEN** 整頁沒有橫向捲軸;單價表格若過寬,只在表格本身的區域內捲動

#### Scenario: 800px 的設定頁頁籤列
- **WHEN** 視窗寬 800px,使用者打開設定頁的任一頁籤
- **THEN** 四個頁籤都完整顯示、文字不重疊,整頁沒有橫向捲軸;放不下時頁籤列換行

## ADDED Requirements

### Requirement: 頂列顯示版號
頂列 SHALL 在產品名右側以較小字級顯示目前執行的版號,文字為後端回報的版號前加「v」(已以「v」或「V」開頭則不重複加),例如後端回報 `0.2.1` 時顯示「v0.2.1」、開發模式回報 `0.0.0-dev` 時顯示「v0.0.0-dev」。版號讀取中、讀取失敗或回報為空時 SHALL 不顯示版號,MUST NOT 顯示錯誤訊息、MUST NOT 阻擋或延遲頁面其他部分。版號文字與頂列底色的對比 SHALL 至少 4.5:1。版號 MUST NOT 是連結。

#### Scenario: 正式版
- **WHEN** 後端版號為 `0.2.1`,使用者打開任一頁
- **THEN** 產品名右側顯示「v0.2.1」

#### Scenario: 開發模式
- **WHEN** 後端版號為 `0.0.0-dev`
- **THEN** 產品名右側顯示「v0.0.0-dev」

#### Scenario: 取不到版號
- **WHEN** 讀取版號失敗(例如後端回 HTTP 500)
- **THEN** 頂列只有產品名與導覽,沒有版號、沒有錯誤訊息,頁面內容照常顯示

#### Scenario: 已帶 v
- **WHEN** 後端版號為 `v1.0.0`
- **THEN** 顯示「v1.0.0」,不是「vv1.0.0」
