# Proposal

## Why

使用者需求(2026-12-12,問答頁版面改善):

1. 表頭固定不動,左右版面各自捲動。
2. 每一輪問答的「本次費用」靠右。
3. 對話歷史清單的「改名」「刪除」改用 icon、靠右側。

目前整個問答頁跟著視窗一起捲:對話一長,頂列、頁面標題與左欄的「新對話」、搜尋框都捲出畫面;左欄清單用 `max-height: 100vh` 自己捲,又和整頁捲動疊在一起;輸入區靠 `position: sticky` 加負 margin 蓋住 `.app-main` 的底部留白。每一列對話下方還多一排帶底線的「改名」「刪除」文字,佔高度也容易誤點;「本次費用」擠在每一輪左下角,和出處清單混在一起。

## What Changes

- **頂列固定(所有頁面)**:頂列固定在視窗頂端,頁面內容捲動時頂列不動;頂列疊在頁面內的浮動選單之上、確認對話框之下;頁面內「捲到某一行／某一句」的動作 MUST NOT 讓目標被頂列蓋住。
- **問答頁不整頁捲動(寬於 640px)**:頁面標題「問答」與左右兩欄佔滿頂列以下的視窗高度,頁面本身不捲動:
  - 左欄:「新對話」與搜尋框固定在左欄頂端,對話清單在其下獨立捲動。
  - 右欄:輪次區獨立捲動;輸入區固定在右欄底部,不隨輪次捲動。
  - 送出、有結果、選取對話後,右欄輪次區仍捲到最底(沿用現行的捲動機制)。
- **窄螢幕(視窗寬 640px 以下,單欄)**:退回整頁捲動;左欄在上、右欄在下,對話清單最高 40vh 並在清單內捲動,輪次區不另外捲動,輸入區接在輪次之後。
- **本次費用靠右**:「本次費用」切換按鈕與金額在該輪底部靠右對齊。
- **改名、刪除改為圖示按鈕**:每一列的標題與時間右側(同一列、對齊頂端)放兩個只有圖示的按鈕(行內 SVG 鉛筆與垃圾桶、輔助灰、不載入網路字型或新套件、不用強調色),按鈕帶 `aria-label` 與 `title`(「改名」「刪除」);既有 `data-testid`、停用狀態、確認對話框行為不變。
- 純前端改動;後端、API、資料模型、既有 `data-testid`、按鈕行為都不動。

## Capabilities

### New Capabilities

(無)

### Modified Capabilities

- `app-shell`:新增「頂列固定在視窗頂端」。
- `qa-conversations`:「問答頁左右兩欄」加入佔滿視窗高度、左右各自捲動、窄螢幕退回整頁捲動;「同一段對話的輪次都留在畫面上」把「捲到最新的一輪」具體化為右欄輪次區捲到最底,並補上選取舊對話後同樣捲到最底(現行行為,原規格未寫);新增「每一輪的本次費用靠右」與「對話清單的改名與刪除以圖示按鈕呈現」。

## Impact

- 前端:`src/App.vue`(頂列 sticky、外層 `.app-shell` 與佔滿視窗的版面模式、`scroll-padding-top`)、`src/router.ts`(`RouteMeta` 加 `layout`,只有 `/ask` 宣告 `'fill'`)、`src/views/AskView.vue`(兩欄與輪次區、輸入區的版面)、`src/components/ConversationList.vue`(頂端區與可捲清單拆開、圖示按鈕、同列排版)、`src/components/ConversationTurn.vue`(`.cost` 靠右)。
- 測試:`tests/unit/app-shell.test.ts`、`AskView.test.ts`、`ConversationList.test.ts`、`ConversationTurn.test.ts`、`testids-preserved.test.ts`(加入 `ConversationList.vue`)、新增 `tests/unit/ask-layout-styles.test.ts`(樣式宣告的掃描式守門)。
- 不動:`backend/`、`src/services/`、`src/stores/`、`src/utils/`、`src/composables/`、其他 view 與元件、`package.json`、`index.html`、`main.ts`;不新增依賴。
- 已知未驗:jsdom 不排版,「真的各自捲動」「頂列真的不動」「費用真的在右邊」「圖示真的在同一列右側」這些畫面結果沒有自動化證據,只以結構斷言與樣式宣告掃描守住(design「風險」)。
