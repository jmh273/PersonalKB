# Proposal

## Why

使用者在寬螢幕(約 2500px)上用匯入頁與資料頁時回報四個版面問題:

1. 資料頁的「匯入錄音」「匯入文件」被 `.toolbar { justify-content: flex-end }` 推到內容區最右端,主功能表在左上,視線與滑鼠來回距離過長。
2. 頂列的「個人知識庫」與「資料、問答、設定」只隔 `gap: 1.5rem`,字級字重幾乎相同,看不出哪個是產品名、哪個是功能。
3. 匯入頁的路徑輸入框撐滿整列;所有頁面的內容都沒有最大寬度,寬螢幕上一行拉得極長。
4. 看不出目前在哪個功能:匯入頁沒有頁面標題;nav 以 `router-link-exact-active` 標示目前項目,在 `/import`、`/import/documents`、播放頁、文件檢視頁時「資料」不亮。

這些都是「外殼」(頂列、頁首、內容寬度)的問題,與任何一頁的資料與行為無關,集中在一個 change 一次處理,避免每頁各自補。

## What Changes

- **視覺基準(token)**:以 CSS 自訂屬性定義墨色 `#1E2A32`、紙白 `#FFFFFF`、頂列底 `#F3F5F7`、書背藍 `#2F5D7C`(唯一強調色,只用在「目前位置」與主要按鈕)、輔助灰 `#66737D`、線條 `#D5DCE1`;字體 `'Microsoft JhengHei UI', 'Microsoft JhengHei', system-ui, sans-serif`,不載入網路字型。定位是單人 Windows 上整理錄音與文件的工具:安靜、有秩序的檔案櫃感,不用圓角卡片、陰影、漸層。
- **頂列**:淡灰底;產品名 18px 粗體、nav 15px,兩者間距約 3rem;目前所在區段以書背藍底線標示。
- **區段歸屬**:每條路由以 route meta 宣告所屬區段(`library`/`ask`/`settings`);匯入錄音、匯入文件、播放、文件檢視都歸「資料」。nav 依區段標示目前位置,不再依 exact-active,也不靠路徑字串猜。
- **頁首**:每頁都有一個 `h1` 頁面標題(22px 半粗)。子頁(匯入錄音、匯入文件、播放、文件檢視)頂端有麵包屑「資料 › <子頁名>」,「資料」可點回資料頁(保留目前選取的分類)。兩個匯入頁的標題下一行有一句說明。
- **內容寬度**:內容區最大寬約 72rem、靠左,左側留白與頂列產品名對齊;路徑輸入框限制寬度,不再撐滿整列。
- **資料頁**:清單上方改成「<分類名> N 筆 [匯入錄音][匯入文件]」,匯入按鈕緊接在清單標題旁;分類名與筆數取自既有 store,不新增後端欄位。
- **品質底線**:鍵盤 focus 一律可見;文字與介面元件對比達 WCAG AA;窄視窗(約 800px)不出現橫向捲軸、不破版。

不變:所有欄位、按鈕行為、既有 `data-testid`;後端、`src/services/`、`src/stores/` 的行為。

## Capabilities

### New Capabilities

- `app-shell`:頂列與區段導覽(區段宣告、目前位置的標示)、頁首(頁面標題、子頁麵包屑、匯入頁說明句)、內容寬度與對齊、資料頁清單標題列與匯入入口的位置、視覺基準(色彩、字體、focus、對比、窄視窗)。

### Modified Capabilities

無。`recording-player` 主規格「分類只在標題選單中顯示」「頁面不放說明句子」與本 change 的麵包屑有交集,本 change 以「麵包屑不顯示分類名、播放頁不加說明句」遵守它,不改寫該需求(見 design D5)。

## Impact

- 前端修改:`src/App.vue`(頂列、token、全域樣式、區段標示)、`src/router.ts`(route meta 與型別擴充)、`src/views/LibraryView.vue`、`ImportView.vue`、`DocumentImportView.vue`、`AskView.vue`、`SettingsView.vue`、`PlayerView.vue`、`DocumentView.vue`(頁首與版面樣式)。
- 前端新增:`src/components/Breadcrumb.vue`;測試 `tests/unit/app-shell.test.ts`、`tests/unit/testids-preserved.test.ts`;既有 `router.test.ts` 與各頁測試只追加斷言。
- 不新增依賴、不動後端、不動 `src/services/`、`src/stores/`、不動打包與發版腳本。
