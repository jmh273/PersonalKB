# 概念圖列表:點整列進入概念圖

## Why

使用者原話:「概念圖改為點整行都可進入圖譜」。目前概念圖首頁要點每列最右邊的小按鈕「檢視」才能進入,目標小、位置遠;整列是一筆概念圖,點列上任何位置就進入最符合直覺。

## What Changes

- 可讀(狀態為可讀)的那一列:點列上任何位置都前往 `/graphs/<分類 id>`;游標為手指,滑過整列有底色變化。
- 無法讀取的那一列:不可點,沒有手指游標與底色變化,點了不前往任何地方。
- 「⋯」按鈕、選單本體、選單內的「重新匯入」與「刪除」:點擊 MUST NOT 觸發整列前往;「重新匯入」照原本前往匯入頁,「刪除」照原本開確認。
- **移除**動作欄的「檢視」按鈕;改把可讀列的「分類」格內容做成連結(前往 `/graphs/<分類 id>`),保留鍵盤操作與中鍵/Ctrl 開新分頁;testid `graph-view-<id>` 移到這個連結上。點這個連結只導航一次。無法讀取的列分類名稱是純文字。
- 純前端,不動後端、API 與契約。

## Capabilities

### New Capabilities

(無)

### Modified Capabilities

- `concept-graph-library`:「壞掉或讀不到的概念圖不讓列表失敗」「從列表檢視與重新匯入」「從列表刪除」三條需求改寫(列上不再有「檢視」;可讀列整列可點、分類名是連結;錯誤列不可點;選單相關點擊不觸發整列前往)。
- `concept-graph-viewer`:「概念圖頁的位置與頁首」的情境「打開中醫的概念圖」寫的是「點『檢視』」,按鈕移除後改為「點『中醫』那一列」。需求本文不變,只改該情境的 WHEN。

## Impact

- 程式:`frontend/src/views/GraphsView.vue`(列的點擊處理、分類格連結、移除「檢視」、樣式)。
- 測試:`frontend/tests/unit/GraphsView.test.ts`(新增整列點擊測試;既有一條斷言「`graph-view-1` 文字為『檢視』」改為「中醫」,見 design D6)、`frontend/tests/unit/app-shell.test.ts`(追加兩條樣式掃描)。`testids-preserved.test.ts` 不需改(`graph-view-` 樣板字面值不變)。
- 不動:後端、`services/**`、`router.ts`、`ItemList.vue`、`ConfirmDialog.vue`、其他頁面;不新增依賴。
