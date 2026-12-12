# Design

## Context

- 動機見 proposal.md「Why」;行為契約見 `specs/app-shell/spec.md` 與 `specs/qa-conversations/spec.md` 的 delta。方向(頂列所有頁面固定;問答頁寬螢幕不整頁捲動、左右各自捲動、輸入區固定在右欄底部;640px 以下退回整頁捲動;本次費用靠右;改名刪除改為行內 SVG 圖示按鈕、帶 `aria-label`/`title`、不用強調色;不改後端、API、`data-testid`、按鈕行為)由主 session 定案。本文件只決定落地方式與其餘待決點。
- 撰寫時(2026-12-12,`main` 在 `44427d9`)讀過的實際程式:
  - `src/App.vue`:模板根是兩個兄弟元素 `header.app-header` 與 `main.app-main`(沒有外層容器),直接掛在 `index.html` 的 `#app` 下。`.app-header` 為 `display:flex; flex-wrap:wrap; column-gap:4.5rem; padding:0 var(--page-pad-x); background:var(--bar); border-bottom:1px solid var(--line)`,沒有 `position`。`.app-main` 為 `box-sizing:content-box; max-width:var(--content-max); padding:1.25rem var(--page-pad-x) 2rem`。全域 `:focus-visible` 為墨色 2px 外框。
  - `src/router.ts`:`RouteMeta` 只擴充 `section?: Section`;七條路由,`/ask` 為 `{ section: 'ask' }`。
  - `src/views/AskView.vue`:`div.ask` > `h1[data-testid=page-title]` + `div.columns`(grid `15rem minmax(0,1fr)`、`align-items:start`)> `aside.left`(`ConversationList`)+ `section.right`(`div.turns[data-testid=turns]` 內含各輪與最後的空 `div ref="bottom"`,其後是 `form.composer`)。`.composer` 為 `position:sticky; bottom:0; padding-bottom:2rem; margin-bottom:-2rem`(註解:蓋住 `.app-main` 底部 padding)。`scrollToBottom()` 在 `nextTick` 後呼叫 `bottom.value?.scrollIntoView?.({ block: 'end' })`;送出時(待回覆出現)、有結果後、選取對話後各呼叫一次。640px 以下 `.columns` 改單欄。
  - `src/components/ConversationList.vue`:根是 `nav.conv-list[aria-label=對話清單]`(`max-height:100vh; overflow-y:auto`),依序為 `new-conversation` 按鈕、`conversation-search`、`conversation-error`、`conversation-action-error`、`list-empty`、`ul`、`ConfirmDialog`。每個 `li[data-testid=conversation-<id>]` 非改名狀態時是 `button.pick`(`display:block; width:100%`,內含 `span.title`、`span.time`)加下一行的 `span.actions`(兩個 `button.mini`,文字「改名」「刪除」,`--muted` 帶底線)。
  - `src/components/ConversationTurn.vue`:`article.turn` 的最後(有結果時)是 `div.cost`(`display:flex; gap:0.5rem`,沒有對齊設定)內含 `cost-toggle` 與展開時的 `cost`;待回覆時最後是 `turn-pending`。
  - 會被頂列遮住的既有捲動:`DocumentView.vue` 以 `scrollIntoView({ block: 'start' })` 把反白第一行捲到視窗頂端;`TranscriptList.vue` 以 `scrollIntoView({ block: 'nearest' })` 跟隨目前句(會連帶捲動視窗)。頁面內浮層:`ItemList`、`DocumentView`、`PlayerView` 的選單 `z-index:10`;`ConfirmDialog` 為 `position:fixed; z-index:100`。
  - 測試:`testids-preserved.test.ts` 掃 `App.vue`、`AskView.vue`、`ConversationTurn.vue` 等,**沒有**掃 `ConversationList.vue`;`AskView.test.ts` 沒有 stub `scrollIntoView`(現行程式以 `?.()` 容忍 jsdom 沒有它)。專案沒有 Playwright 或其他瀏覽器測試;vitest 不處理 SFC 的 CSS,`getComputedStyle` 拿不到 scoped 樣式。

## Goals / Non-Goals

**Goals**

- 頂列在所有頁面固定;問答頁寬螢幕時頁面本身不捲,左欄清單、右欄輪次各自捲,「新對話」、搜尋、輸入區永遠看得到。
- 本次費用靠右;改名、刪除改為同列右側的圖示按鈕。
- 每一項能用 jsdom 驗的(結構、class、aria、呼叫)都有測試;驗不到的(實際排版)以樣式宣告掃描守住並列為已知未驗風險。

**Non-Goals**

- 不改任何後端、API、`services/`、`stores/`、`utils/`、`composables/`。
- 不改其他頁面的版面(資料頁、設定頁等只多了「頂列固定」)。
- 不加瀏覽器端對端測試框架(Playwright 等);不新增依賴、不載入圖示字型或圖示套件。
- 不改 `ConfirmDialog`、`MicButton`、`AnswerBody`、`SourceList`。

## Decisions

### D1. 頂列固定:`position: sticky`,視窗仍是捲動容器

- `.app-header` 加 `position: sticky; top: 0; z-index: 20;`。背景本來就是不透明的 `--bar`、下緣 1px `--line`,不加陰影。
- **為什麼不改成「頂列在外、`.app-main` 內部捲動」**:那會把所有頁面的捲動容器從視窗換成內部元素——寬螢幕時捲軸會出現在 72rem 內容區右緣而不是視窗右緣,頁面一開始沒有焦點時 PageDown/空白鍵不一定捲得動,影響面遠大於需求。sticky 讓其他頁面的捲動行為完全不變。
- `z-index: 20`:高於頁面內浮層(10),低於確認對話框(100)。
- **避免捲動目標被頂列蓋住**:全域加 `html { scroll-padding-top: 4rem; }`。頂列不換行時高約 3rem(導覽連結上下 0.75rem padding＋字高＋3px 底線＋1px 框線),4rem 留餘量。`scrollIntoView` 會尊重根元素的 `scroll-padding`,所以 `DocumentView` 的 `block: 'start'` 與 `TranscriptList` 的 `block: 'nearest'` 都不必改程式。

### D2. 「佔滿視窗」的版面模式:路由宣告 `layout: 'fill'`,`App.vue` 加外層 `.app-shell`

- `src/router.ts`:`RouteMeta` 加 `layout?: 'fill'`;只有 `/ask` 的 meta 改為 `{ section: 'ask', layout: 'fill' }`。用路由宣告而不是看 `section === 'ask'`:與「區段宣告」同一套作法(由宣告決定,不由別的欄位推測),日後別頁要用也不必改 `App.vue` 的判斷。
- `src/App.vue` 模板改為單一根 `div.app-shell`,內含原本的 `header` 與 `main`(兩者的內容、屬性、`data-testid` 不變);`div.app-shell` 加 `data-testid="app-shell"`,並在 `route.meta.layout === 'fill'` 時加 class `app-shell--fill`。
- 全域樣式(寫在 `App.vue` 的非 scoped `<style>`;選擇器與宣告照抄,`ask-layout-styles.test.ts` 會掃這些字面值):

  ```css
  html {
    scroll-padding-top: 4rem;
  }
  .app-shell--fill {
    display: flex;
    flex-direction: column;
    height: 100vh;
    height: 100dvh;
    min-height: 30rem;
  }
  .app-shell--fill > .app-header {
    flex: none;
  }
  .app-shell--fill > .app-main {
    flex: 1 1 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  @media (max-width: 640px) {
    .app-shell--fill {
      display: block;
      height: auto;
      min-height: 0;
    }
    .app-shell--fill > .app-main {
      display: block;
    }
  }
  ```

  - `height: 100vh` 在前作為不支援 `dvh` 時的退路。
  - `min-height: 30rem`:視窗高度低於 30rem 時,外殼撐到 30rem、整頁捲動,而不是把輪次區壓成 0 高或讓輸入區溢出(見「風險」)。
  - `.app-main` 的上下 padding(1.25rem / 2rem)、`max-width` 不變:問答頁輸入區下方保留 2rem 留白,這段留白不再需要被輸入區蓋住(後面沒有會捲過去的內容)。
- 640px 是 `AskView` 既有的單欄斷點,沿用同一個值。

### D3. 問答頁兩欄(`AskView.vue`)

- 模板結構不變(`h1` → `.columns` → `aside.left` + `section.right` → `.turns` + `form.composer`;`bottom` 哨兵仍是 `.turns` 的最後一個子元素)。
- scoped 樣式(選擇器與宣告照抄):

  ```css
  .ask {
    flex: 1 1 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .columns {
    flex: 1 1 0;
    min-height: 0;
    display: grid;
    grid-template-columns: 15rem minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    gap: 1.5rem;
    align-items: stretch;
  }
  .left,
  .right {
    min-width: 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .turns {
    flex: 1 1 0;
    min-height: 0;
    overflow-y: auto;
  }
  .composer {
    flex: none;
    background: #fff;
    border-top: 1px solid #d5dce1;
    padding-top: 0.5rem;
  }
  @media (max-width: 640px) {
    .ask,
    .left,
    .right {
      display: block;
    }
    .columns {
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: none;
    }
    .turns {
      overflow-y: visible;
    }
  }
  ```

  - `.composer` 拿掉 `position: sticky; bottom: 0; padding-bottom: 2rem; margin-bottom: -2rem` 與那行註解(`ce6599f` 為了整頁捲動時不透出回答而加,整頁不再捲動後不需要)。
  - 🔴 **窄螢幕 MUST 把 `.ask`、`.left`、`.right` 重設為 `display: block`(修正,2026-12-12 驗證發現)**。原稿寫「窄螢幕父層是 block,這些宣告無作用」只對 `.ask` 自己的 `flex: 1 1 0` 成立;`.ask`、`.left`、`.right` 本身在任何寬度都是 flex column,所以它們的子元素 `.columns`、`.conv-list`(ConversationList 根)、`.turns` 的 `flex: 1 1 0; min-height: 0` 在窄螢幕仍然生效——高度為 auto 的 flex column 裡,基準 0 加上可縮到 0,這三者塌成 0 高、內容溢出重疊(驗證者以 headless Chrome 在 640px 以下重現,寬螢幕正常)。
  - **為什麼選「容器改 block」而不是「子元素改 `flex: none`」**:改容器是一處重設三個選擇器,讓「窄螢幕父層是 block、子元素的 flex 宣告無作用」這個前提真的成立;子元素的 flex 宣告之後再增減(例如右欄多一個區塊)也不會再踩同一個雷。改子元素要逐一列出跨兩個元件的 `.columns`、`.turns`、`.conv-list`,漏一個就重演。
  - **左欄清單在窄螢幕仍在自己的區塊內捲動**:`.left` 改 block 後,`ConversationList` 的根 `.conv-list` 不再是 flex item(它的 `flex: 1 1 0` 無作用、高度依內容),但 `.conv-list` 自己仍是 flex column,其子 `.conv-items` 的 `flex: 1 1 0; min-height: 0` 同樣會塌——所以 D4 的 640px 媒體查詢 `.conv-items { flex: none; max-height: 40vh; }` MUST 保留:`flex: none` 讓清單高度回到內容高、`max-height: 40vh` 設上限,超過時由 `.conv-items` 既有的 `overflow-y: auto` 在清單內捲動。兩處重設(AskView 的容器、ConversationList 的 `.conv-items`)缺一不可,都由 D7 的掃描斷言守住。
  - 寬螢幕(> 640px)不受影響:重設只寫在媒體查詢內,MUST NOT 寫在媒體查詢外。
- 捲到最底:`scrollToBottom()` 不改。寬螢幕時 `bottom.scrollIntoView({ block: 'end' })` 捲動最近的可捲祖先 `.turns`(頁面本身不捲,視窗不動);窄螢幕時捲動視窗(`scroll-padding-top` 不影響 `block: 'end'`)。
- 窄螢幕的輸入區接在輪次之後、不固定(proposal 所述「退回整頁捲動」);送出後捲到哨兵,最新一輪的底部在視窗底緣,輸入區在其下方、需往下捲才看得到——接受,見「待決與預設」3。

### D4. 對話清單(`ConversationList.vue`)

- 模板:根 `nav.conv-list` 不變;其內改為兩段——
  - `div.conv-head`:`new-conversation`、`conversation-search`、`conversation-error`、`conversation-action-error`、`list-empty`(原順序、原條件)。
  - `ul.conv-items[data-testid="conversation-items"]`:各 `li` 與現行相同。
  - `ConfirmDialog` 仍在 `nav` 末端(`position: fixed`,不受捲動影響)。
- 每列(非改名狀態):`li` 內改為 `div.row`,依序 `button.pick`(內容不變)與 `span.actions`(兩個圖示按鈕)。改名狀態的 `rename-input`、`rename-error` 不變(取代整個 `div.row`,與現行取代 `pick`＋`actions` 相同)。
- 圖示按鈕(兩顆結構相同,只差圖示與文字):

  ```html
  <button
    type="button"
    class="icon-btn"
    :disabled="disabled"
    aria-label="改名"
    title="改名"
    :data-testid="`conversation-rename-${item.id}`"
    @click="startRename(item)"
  >
    <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false"
         fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <path d="M4 20h4L18.5 9.5a2.1 2.1 0 0 0-3-3L5 17v3z" />
      <path d="M13.5 6.5l3 3" />
    </svg>
  </button>
  ```

  - 刪除鈕:`aria-label="刪除"`、`title="刪除"`、`` :data-testid="`conversation-delete-${item.id}`" ``、`@click="deleting = item"`,圖示路徑 `M4 7h16`、`M9 7V4h6v3`、`M6 7l1 13h10l1-13`、`M10 11v6`、`M14 11v6`。
  - 按鈕內**沒有文字節點**(可及名稱來自 `aria-label`);`svg` 不含 `<use href>`、`<image>`,不引用外部資源。路徑資料是建議值,實作者可換成同等簡單的線條圖示,但 MUST 保持 `aria-hidden="true"`、`stroke="currentColor"`、不引用外部資源。
- scoped 樣式(選擇器與宣告照抄):

  ```css
  .conv-list {
    flex: 1 1 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }
  .conv-head {
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }
  .conv-items {
    flex: 1 1 0;
    min-height: 0;
    overflow-y: auto;
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .row {
    display: flex;
    align-items: flex-start;
    gap: 0.25rem;
  }
  .pick {
    flex: 1 1 auto;
    min-width: 0;
    text-align: left;
    border: none;
    background: none;
    padding: 0;
    color: var(--ink);
    font-weight: inherit;
  }
  .actions {
    flex: none;
    display: flex;
    gap: 0.125rem;
  }
  .icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.5rem;
    height: 1.5rem;
    padding: 0;
    border: none;
    border-radius: 2px;
    background: none;
    color: var(--muted);
  }
  .icon-btn:hover:not(:disabled) {
    color: var(--ink);
  }
  .icon-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
  @media (max-width: 640px) {
    .conv-items {
      flex: none;
      max-height: 40vh;
    }
  }
  ```

  - 640px 媒體查詢的 `.conv-items { flex: none; max-height: 40vh; }` 是窄螢幕清單不塌、仍在自己區塊內捲動的必要條件(`.conv-list` 在任何寬度都是 flex column),與 D3 的容器重設搭配,MUST NOT 刪。
  - 拿掉 `.conv-list` 的 `max-height: 100vh; overflow-y: auto`、`.mini` 規則、`.actions` 的 `margin-top`;既有 `ul` 規則併入 `.conv-items`。`li`、`li.selected`、`.title`、`.time`、`.muted`、輸入框寬度規則不變。
  - 對齊頂端(`align-items: flex-start`):標題可能折成多行,圖示固定在第一行旁,不隨列高上下跳。
  - 圖示色 `--muted`(#66737D)對內容底白色 4.8:1、對選取列底 `#F3F5F7` 約 4.45:1,都高於非文字元件的 3:1;MUST NOT 用 `--accent`。焦點外框沿用全域 `:focus-visible`,`.icon-btn` MUST NOT 設 `outline: none`。
  - 1.5rem(24px)見方:符合 WCAG 2.5.8 的最小目標尺寸。
- 行為(`startRename`、`deleting`、`disabled` 判斷、`ConfirmDialog` 參數)一行不改。

### D5. 本次費用靠右(`ConversationTurn.vue`)

- 只改 `.cost` 樣式:

  ```css
  .cost {
    margin-top: 0.5rem;
    display: flex;
    justify-content: flex-end;
    align-items: baseline;
    gap: 0.5rem;
  }
  ```

- DOM 順序不變(先 `cost-toggle`、後 `cost`),`.cost` 仍是有結果時 `article.turn` 的最後一個子元素。展開時金額出現在按鈕右側、按鈕向左移一個金額寬——接受(讀起來是「本次費用 US$0.0060」);見「待決與預設」4。

### D6. `data-testid`

- 全部既有的保留,值與綁定寫法不變。新增:`App.vue` 的 `app-shell`、`ConversationList.vue` 的 `conversation-items`。
- `testids-preserved.test.ts` 新增 `components/ConversationList.vue` 一項:`new-conversation`、`conversation-search`、`conversation-error`、`conversation-action-error`、`list-empty`、`rename-input`、`rename-error`、`conversation-items`,以及 `` :data-testid="`conversation-${item.id}`" ``、`` :data-testid="`conversation-pick-${item.id}`" ``、`` :data-testid="`conversation-rename-${item.id}`" ``、`` :data-testid="`conversation-delete-${item.id}`" ``;`App.vue` 一項加 `app-shell`。檔頭註解的檔數同步更新。

### D7. 測試配置(jsdom 能驗什麼、驗不到什麼)

jsdom 不排版、vitest 不載入 SFC 的 CSS:能驗結構、class、屬性、呼叫;驗不到「位置」「是否真的捲動」「是否被蓋住」。因此分三類:

1. **結構與行為斷言(各元件測試檔,追加)**
   - `app-shell.test.ts`:
     - (a) 路由宣告表:`routes` 中只有 `/ask` 的 `meta.layout` 為 `'fill'`,其餘六條為 `undefined`(字面值表)。
     - (b) `mountAt('/ask')`:`[data-testid="app-shell"]` 有 class `app-shell--fill`;`mountAt('/')`、`mountAt('/settings')`、`mountAt('/items/3/play')` 沒有。
     - (c) `header.app-header` 與 `main.app-main` 都是 `[data-testid="app-shell"]` 的直接子元素,且 header 在前。
   - `ConversationList.test.ts`(既有 fixture:清單有 id 3、4):
     - (d) 圖示按鈕:`conversation-rename-3` 的 `text()` 為空字串、`attributes('aria-label')` 與 `attributes('title')` 都是「改名」、內含 `svg[aria-hidden="true"]`;`conversation-delete-3` 同樣為「刪除」。兩顆都沒有 `img`、`i`、`use` 子元素。
     - (e) 同列且在右側:`conversation-rename-3`、`conversation-delete-3` 與 `conversation-pick-3` 的最近共同容器是 `[data-testid="conversation-3"] .row`(三者都是它的後代)、兩顆按鈕不在 `pick` 之內、DOM 順序為 pick → 改名 → 刪除(`compareDocumentPosition`)。
     - (f) 頂端區與可捲清單分開:`[data-testid="conversation-items"]` 是 `ul`,包含 `conversation-3`、`conversation-4`,不包含 `new-conversation` 與 `conversation-search`。
     - (g) 停用:`disabled: true` 時兩顆圖示按鈕仍有 `disabled`(既有第 132 行那條已涵蓋,不重複寫;附註註明)。
   - `ConversationTurn.test.ts`:
     - (h) answered、not_found、blocked 三種,`.cost` 都是 `[data-testid="turn"]` 的最後一個元素子節點(`lastElementChild`),且 `cost-toggle` 在 `.cost` 內;展開後 `cost` 也在 `.cost` 內且在 `cost-toggle` 之後。
   - `AskView.test.ts`:
     - (i) 版面結構:`[data-testid="turns"]` 與 `form.composer` 是同一個 `section.right` 的直接子元素、`turns` 在前;`turns` 不包含 `question`、`submit`;`[data-testid="conversation-items"]` 不包含 `new-conversation`。
     - (j) 捲到最底:`beforeEach` 以 `vi.fn()` 設 `Element.prototype.scrollIntoView`(`afterEach` 還原為原值——jsdom 原本沒有,還原成 `undefined` 以免影響其他測試)。成功送出一題、`flushPromises` 後,最後一次呼叫的 `mock.contexts.at(-1)` 是 `[data-testid="turns"]` 的 `lastElementChild`,參數為 `{ block: 'end' }`;選取一段舊對話後同樣成立。
2. **樣式宣告掃描(新檔 `tests/unit/ask-layout-styles.test.ts`)**——讀原始碼文字、不在 import graph 上(`vitest related` 選不到),盲區:只證明宣告寫在檔案裡,不證明瀏覽器真的這樣排版、不證明沒被其他規則覆寫。helper `blocks(source, selector)`:以多行正規式找出所有「行首為該選擇器字串、後接 ` {`」的規則區塊內文(含 `@media` 內的同名規則)。斷言(全部字面值):
   - `App.vue`:`.app-header` 有區塊含 `position: sticky`、`top: 0`、`z-index: 20`;`html` 有區塊含 `scroll-padding-top: 4rem`;`.app-shell--fill` 有區塊含 `height: 100dvh` 與 `min-height: 30rem`;`.app-shell--fill > .app-main` 有區塊含 `min-height: 0`。
   - `views/AskView.vue`:`.turns` 有區塊含 `overflow-y: auto`;`.composer` 的所有區塊都不含 `sticky`、`margin-bottom: -2rem`;`.columns` 有區塊含 `grid-template-rows: minmax(0, 1fr)`。
   - `components/ConversationList.vue`:`.conv-items` 有區塊含 `overflow-y: auto`;整檔不含 `100vh`、`--accent`、`#2f5d7c`(不分大小寫)、`outline: none`、`<img`、`@import`、`url(`。
   - `components/ConversationTurn.vue`:`.cost` 有區塊含 `justify-content: flex-end`。
   - 四個檔整檔都不含 `box-shadow`、`gradient`。
   - **窄螢幕重設(修正追加,見 D3)**:現有 `blocks` 只認單一選擇器、也分不出規則在不在媒體查詢內,另加兩個 helper——`mediaBodies(source, '(max-width: 640px)')` 以括號計數取出所有該媒體查詢的內文(回傳陣列),`outsideMedia(source)` 回傳移除所有 `@media` 區塊後的原始碼;`rules(css)` 把每條規則拆成 `{ selectors: string[], body }`(選擇器清單以逗號分隔、去空白,可跨行)。斷言:
     - `views/AskView.vue`:640px 媒體查詢內,`.ask`、`.left`、`.right` 三者各自出現在某條規則的選擇器清單中,且該規則內文含 `display: block`。
     - `views/AskView.vue`:媒體查詢**外**沒有任何選擇器清單含 `.ask`、`.left` 或 `.right` 的規則內文含 `display: block`(防止重設被搬到全寬度而弄壞寬螢幕)。
     - `components/ConversationList.vue`:640px 媒體查詢內,`.conv-items` 的規則內文含 `flex: none` 與 `max-height: 40vh`。
     - helper 自測:一段內嵌字串(媒體查詢外有 `.x { display: flex; }`、媒體查詢內有 `.a,\n.b {\n display: block;\n}`)——`mediaBodies` 回傳 1 段、`rules` 在其中找到選擇器 `['.a', '.b']`、`outsideMedia` 的結果不含 `display: block`;證明 helper 不是對任何輸入都回同一個答案。
3. **已知未驗風險(不寫測試,寫進「風險」並在驗證 task 附註原句列出)**:實際的高度分配、兩欄真的各自捲動、頂列在捲動中真的不動且蓋在浮層之上、`scroll-padding-top` 真的讓 `DocumentView` 第一行不被蓋住、費用與圖示真的在右側、視窗高度低於 30rem 時的樣子。這些是使用者打開畫面就會看到的,依 AGENTS.md 不列為發版前的使用者動作。

既有斷言 MUST NOT 修改或刪除;本 change 預期**沒有**例外(圖示按鈕保留 `data-testid` 與 `click`、`disabled` 行為,既有測試不讀按鈕文字)。若實作時發現某條既有斷言非改不可,停下回報。

### D8. 守門先行與紅綠

- `testids-preserved.test.ts` 的新增項目與 `ask-layout-styles.test.ts` 先寫,對**現行**原始碼跑 MUST 紅(`conversation-items`、`app-shell` 不存在;sticky、`overflow-y: auto` on `.turns`、`justify-content: flex-end` 等尚未寫;`ConversationList.vue` 現行含 `100vh`)。
- 結構斷言 (a)(b)(c)(d)(e)(f)(h)(i) 對現行元件應紅((h) 中 `.cost` 為最後子元素在現行已成立、會綠——它守的是「不被搬走」,紅綠由驗證 task 的注入證明);(j) 是現行行為,會綠,紅綠同樣由注入證明。

## Risks / Trade-offs

- [D3 原稿前提錯誤:窄螢幕兩欄塌成 0 高(2026-12-12 驗證發現)] → 已修正(D3 窄螢幕重設、D7 掃描斷言、tasks 第 7 組)。教訓:「父層不是 flex 所以宣告無作用」要逐層檢查每個 flex 容器,不能只看最外層;掃描守門只證明重設寫了,實際高度仍靠瀏覽器實看(驗證者有 headless Chrome 時於 7.4 重拍)。
- [jsdom 驗不到排版] → 以結構斷言＋樣式宣告掃描守住「寫了什麼」,實際畫面列為已知未驗風險(D7 第 3 類);掃描不證明規則沒被覆寫,例如 `.app-main` 若之後被加上 `overflow: hidden` 會讓 fill 失效而掃描仍綠。
- [`scroll-padding-top: 4rem` 是固定值] → 頂列換行(視窗約 420px 以下)時頂列約 5rem,`DocumentView` 捲到的第一行可能被蓋住約 1rem;接受(800px 以上不換行,app-shell 規格的窄視窗基準是 800px)。
- [視窗高度很矮] → `min-height: 30rem` 以下整頁捲動;30rem 以上但輸入區(範圍選項多、錯誤訊息、隱私說明)很高時,輪次區可能只剩幾行。接受,不另做收合。
- [右欄輪次區、左欄清單成為內部捲動容器] → 鍵盤使用者:Chrome/Edge 會讓可捲動區塊可以 Tab 取得焦點;輪次內的出處連結本來就可聚焦。不另加 `tabindex`。
- [瀏覽器上一頁回到問答頁的捲動位置] → 問答頁進入時本來就是新對話,不受影響;其他頁仍是視窗捲動,行為不變。
- [sticky 頂列蓋在 `z-index: 10` 的頁內選單上] → 選單打開後往下捲,選單上緣會滑到頂列下面;這是預期(頂列應在最上層),選單不會被永久遮住。
- [`ce6599f` 的「輸入區蓋住底部留白」被取代] → 寬螢幕不再整頁捲動,留白後面沒有內容;窄螢幕輸入區不固定,也沒有要蓋的對象。

## 待決與預設

以下為主 session 未明定、本文件直接採用的預設;實作者照做,有異議停下回報。

1. **頂列固定的作法**:`position: sticky`,視窗仍是捲動容器(D1),不改成內部捲動。
2. **佔滿視窗如何宣告**:路由 meta `layout: 'fill'`,只有 `/ask`(D2)。
3. **窄螢幕(≤640px)**:整頁捲動;對話清單最高 40vh 並在清單內捲動;輪次區不獨立捲動;輸入區接在輪次之後、不固定;送出後捲到最新一輪的底部,輸入區需往下捲才看得到。
4. **費用的排列**:按鈕在左、金額在右,整組靠右;展開時按鈕左移(D5)。不改 DOM 順序。
5. **圖示按鈕的垂直對齊**:對齊頂端(與標題第一行同高),不垂直置中(D4)。
6. **圖示**:鉛筆(改名)、垃圾桶(刪除),16px 線條、`currentColor`,平時輔助灰、滑過變墨色,停用半透明;不加文字、不加 tooltip 元件(只用原生 `title`)。
7. **頂列層級**:`z-index: 20`(頁內浮層 10 之上、對話框 100 之下)。
8. **問答頁底部留白**:保留 `.app-main` 既有 2rem 底部 padding,不為問答頁另調。
9. **矮視窗門檻**:`min-height: 30rem`。
10. **左欄寬度**:維持 15rem。

## 與既有規格的關係

- 未發現衝突。`app-shell`「視覺基準」(不用陰影、漸層,強調色只用於指定處)由 D1、D4 遵守並由掃描斷言守住;「外殼調整不改變頁面行為」由 D6 與 `testids-preserved` 守住;「內容寬度與對齊」不受影響(`.app-main` 的 `max-width`、padding 不變)。
- `qa-conversations`「問答頁左右兩欄」原文「左欄頂端有『新對話』按鈕與搜尋框」「右欄上方列出輪次、下方是輸入區」與本 change 一致,本 change 只加上捲動方式;「同一段對話的輪次都留在畫面上」的「捲到最新的一輪」改寫為更具體的「右欄輪次區捲到最底」,並補上選取舊對話後的捲動(現行程式已如此,原規格未寫)。
- `kb-qa`「本次費用」(平常收起、展開顯示、未知顯示「—」)不變;位置的規定加在 `qa-conversations`,不改 `kb-qa`。
- `ce6599f`(輸入區以負 margin 蓋住底部留白)不在任何規格中,只是實作;本 change 以 D3 取代。
