# Proposal

## Why

使用者原話:「將分類維護移至設定里面,並將設定的內容歸類並改為頁籤」。目前資料頁左欄每個分類都掛著「改名」「刪除」與一個「新增」表單,日常瀏覽時這些維護動作佔版面、也容易誤觸;設定頁則是一長串由上而下的區塊(金鑰、模型、單價、用量、索引、知識庫位置),沒有歸類,找不到東西。把維護動作集中到設定頁、並以頁籤分類,資料頁回到單純的「選分類看清單」。

## What Changes

- 資料頁左欄的分類清單改為**只用來選取篩選**:保留「全部」與各分類(含筆數),移除改名、刪除、新增;左欄加一個「管理分類」連結,前往 `/settings?tab=categories`。
- 設定頁改為四個頁籤,目前頁籤反映在網址的 `?tab=`:
  - 「分類」(`categories`):新增、改名、刪除分類(刪除經確認),錯誤直接顯示後端原因。
  - 「AI 服務」(`ai`):Gemini 金鑰、模型、單價。
  - 「用量」(`usage`):用量與費用彙總;**沒有任何用量時改為顯示空狀態說明**(目前整塊不顯示)。
  - 「知識庫」(`kb`):索引狀態與重算、知識庫位置。
- `?tab=` 未指定或無效時開「分類」;切頁籤以路由更新網址,瀏覽器上一頁可切回;頁籤依 WAI-ARIA tabs 樣式(`role=tablist/tab/tabpanel`、`aria-selected`、左右方向鍵切換),視覺沿用外殼的色彩 token。
- 匯入錄音頁、匯入文件頁**移除臨時新增分類**(使用者 2026-12-12 追加需求):匯入時只能選擇既有分類,分類選擇處以小字提示「要新增分類請到設定」並連到 `/settings?tab=categories`;還沒有任何分類時匯入按鈕停用、提示相同。**BREAKING**(使用者操作層面):原本可在匯入當下建立分類,改為先到設定頁建立。
- 頂列外殼(使用者 2026-12-12 再追加):產品名「個人知識庫」與主導覽的距離由約 3rem 拉大到約 4.5rem(換行時不影響);產品名右側以小字顯示目前版號(例如「v0.2.1」),取自既有的 `GET /api/v1/version`,讀取中或取不到時不顯示、不報錯。
- 純前端改動;後端、API 契約、資料模型都不動。

## Capabilities

### New Capabilities
- `settings-layout`:設定頁的頁籤結構——有哪些頁籤、各頁籤收納哪些設定、目前頁籤與網址的對應、鍵盤與輔助技術的操作方式,以及切換時不遺失尚未儲存的輸入。

### Modified Capabilities
- `kb-categories`:「分類清單與「全部」」改為:資料頁的分類清單只用來選取,分類的新增、改名、刪除改在設定頁的「分類」頁籤進行;資料頁提供前往該頁籤的入口;匯入頁不再能新增分類。
- `app-settings`:「用量與費用彙總」加上沒有任何用量時的空狀態說明(原本整塊不顯示)。
- `recording-import`:「匯入到分類」移除「或在匯入畫面新建分類」,加入提示連結與「沒有分類時匯入按鈕停用」。
- `document-import`:「匯入文件到分類」同上。
- `app-shell`:「導覽標示目前區段」把「明顯間距」具體化為約 4.5rem 並規定換行時不縮排;新增「頂列顯示版號」;「視覺基準」的強調色用途加上「目前頁籤標示」(現行條文只允許目前區段、主要按鈕與原生勾選控制項,頁籤用強調色會違規);「鍵盤焦點與對比」加上目前頁籤底線;「窄視窗不破版」追加設定頁頁籤列在 800px 的情境。

## Impact

- 前端程式:`frontend/src/views/SettingsView.vue`、`frontend/src/views/LibraryView.vue`、`frontend/src/views/ImportView.vue`、`frontend/src/views/DocumentImportView.vue`(移除新增分類欄位、加提示連結)、`frontend/src/components/CategoryList.vue`(縮減為只選取)、新增 `frontend/src/components/CategoryManager.vue`(分類維護)。`frontend/src/App.vue`(頂列間距與版號)、新增 `frontend/src/utils/version.ts`(版號字串格式化的純函式)。`stores/library.ts`、`services/`(沿用既有 `fetchVersion`)、`router.ts` 不改。
- 前端測試:`tests/unit/SettingsView.test.ts`(改以路由掛載、追加頁籤測試)、`LibraryView.test.ts`、`CategoryList.test.ts`(維護相關斷言移到新的 `CategoryManager.test.ts`)、`ImportView.test.ts`、`DocumentImportView.test.ts`(刪除「輸入新分類 → 先建立再匯入」,追加提示連結與無分類停用)、`app-shell.test.ts`(追加版號顯示與取不到時的測試;mock `services/api`)、`router.test.ts`(只加 `services/api` 的 mock)、新增 `version.test.ts`、`testids-preserved.test.ts`(追加新檔與新識別碼;兩個匯入頁的 `new-category` 從清單移除)。
- `data-testid`:兩個匯入頁的 `new-category` 隨功能移除(app-shell「外殼調整不改變頁面行為」只約束該能力自己的版面調整,不涵蓋本 change);其餘識別碼保留或只搬移,清單見 design D6。
- 後端、API、資料庫、打包流程:無影響;後端的新增分類端點仍由設定頁使用。
