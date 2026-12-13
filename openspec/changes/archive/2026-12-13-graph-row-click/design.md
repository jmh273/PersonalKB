# Design:概念圖列表點整列進入概念圖

## Context

- `frontend/src/views/GraphsView.vue` 表格每列 `<tr v-for="g in graphs" :data-testid="\`graph-row-${g.category_id}\`">`,六格:分類(純文字 `{{ g.category_name }}`)、標題、概念、關係、更新時間、動作(`td.actions`)。
- 動作格現況(已歸檔 change `2026-12-13-graph-row-menu`):
  - 「檢視」:`RouterLink`,`v-if="g.status === 'ok'"`,`to="/graphs/<id>"`,`class="button"`,testid `graph-view-<id>`。
  - `<span class="menu">`:「⋯」按鈕(`graph-menu-<id>`,`@click="toggleMenu(id)"`)與 `v-if` 的 `.menu-body`(內含「重新匯入」`RouterLink` `graph-reimport-<id>`,`@click="openMenuId = null"`;「刪除」`button` `graph-delete-<id>`,`@click="askDelete(g)"`)。`.menu-body` 在格內往下展開(不絕對定位)。
- `ConfirmDialog` 渲染在 `<div class="graphs">` 底下、`.table-wrap` 之外(與表格是兄弟節點),**不在任何 `tr` 內**:對話框內的點擊不會冒泡到列,與本 change 的列點擊處理無關。
- `GraphsView.vue` 目前沒有 `useRouter`;導航全靠 `RouterLink`。
- 掃描式守門(讀原始碼,不在 import graph 上,`vitest related` 選不到):
  - `tests/unit/testids-preserved.test.ts` 的 `'views/GraphsView.vue'` 條目逐字列 `':data-testid="\`graph-view-${g.category_id}\`"'` 等七個樣板,`v-for` 別名綁 `g`。
  - `tests/unit/app-shell.test.ts` 的「概念圖首頁樣式宣告」:原始碼須含 `/overflow-x:\s*auto/`;不得含 `var(--accent)`、`#2f5d7c`、`v-html`、`innerhtml`。
- 前一個 change 的教訓(graph-row-menu tasks 3.2 I9):CSS 註解裡寫了 `overflow-x: auto` 字樣,使刪掉真正的宣告後掃描仍綠,守門形同虛設。
- 主規格另有一處提到列上的「檢視」:`concept-graph-viewer`「概念圖頁的位置與頁首」的情境「打開中醫的概念圖」(WHEN 使用者在概念圖首頁「中醫」那一列點「檢視」)。
- 全域樣式(`App.vue`)的 `--bar: #f3f5f7` 已被 `ConceptIndex.vue` 用作 `.item:hover` 的底色;`--accent` 依 `app-shell`「視覺基準」不得用在列與連結上。

## Goals / Non-Goals

**Goals:**

- 可讀列點任何位置(「⋯」選單區以外)都前往 `/graphs/<分類 id>`;有手指游標與滑過底色。
- 無法讀取的列完全不可點,外觀上也不暗示可點。
- 「⋯」、選單本體、「重新匯入」「刪除」的行為與現在完全相同,且不觸發整列前往。
- 「檢視」按鈕移除;分類名成為真正的連結,保留鍵盤(Tab 到連結後 Enter)與中鍵/Ctrl+點開新分頁;每次點擊只導航一次。
- 既有 testid 字面值不變(`graph-view-<id>` 換到分類連結上)。

**Non-Goals:**

- 不處理「在列上拖曳選取文字時不要前往」(放開滑鼠仍會觸發 `click` 而前往);要做再另開 change。
- 列本身(連結以外的位置)不支援中鍵、Ctrl+點開新分頁,也不讓 `tr` 取得鍵盤焦點(不加 `tabindex`、`role="link"`);這些需求由分類連結提供。
- 不做點選單外面或按 Esc 關閉選單(沿用 graph-row-menu 的 Non-Goal)。
- 不動後端、`services/**`、`router.ts`、`ItemList.vue`、`ConfirmDialog.vue`、其他頁面;不新增依賴;不抽共用元件。

## Decisions

### D1 列的點擊處理(`tr` 上的單一處理器)

- `GraphsView.vue` 引入 `useRouter`,新增:

  ```ts
  function openRow(g: GraphSummary, e: MouseEvent): void {
    if (g.status !== 'ok') return
    if ((e.target as Element | null)?.closest('a')) return
    void router.push(`/graphs/${g.category_id}`)
  }
  ```

  `tr` 加 `@click="openRow(g, $event)"`。每一列都綁同一個處理器;**錯誤列由處理器內的狀態判斷擋下**(不是靠不綁事件),好讓「錯誤列也可點」的注入能明確對應一條測試。
- `closest('a')` 這行只為一件事:**點在連結上(分類連結)時,交給連結自己導航,列不再 push**,避免同一次點擊 push 兩次;同時 Ctrl/中鍵點連結時,`RouterLink` 放行瀏覽器開新分頁,列也不會在目前分頁導航。
- 推導出的目的網址用字串 `` `/graphs/${g.category_id}` ``,與分類連結的 `to` 完全相同。
- 只聽 `click`:中鍵在現代瀏覽器發的是 `auxclick`,不會觸發 `openRow`(列上的中鍵不做事,屬 Non-Goal)。

### D2 「⋯」選單區不觸發整列(在 `span.menu` 上 `@click.stop`)

- 在既有的 `<span class="menu">` 加 `@click.stop`(無處理器的修飾子)。「⋯」按鈕、`.menu-body` 本體(含其 padding 空白)、「重新匯入」「刪除」都在這個 `span` 內,點擊冒泡到 `span` 即停止,不會到 `tr`。
- 這是擋選單區的**唯一**機制:MUST NOT 另在 `openRow` 判斷 `.menu`、`button` 或 `.actions`(兩道機制並存時,拿掉任一道注入都不會紅,守門無法證明各自有效)。
- 為何不會影響原有行為:元素自己的處理器先執行(冒泡順序是 目標 → 祖先):「⋯」的 `toggleMenu`、「刪除」的 `askDelete`、「重新匯入」`RouterLink` 的 `navigate` 與 `@click="openMenuId = null"` 都在事件抵達 `span` 前就跑完;`stopPropagation` 不會 `preventDefault`,`RouterLink` 的導航不受影響。
- 為何不把 `@click.stop` 放在整個 `td.actions`:決策要求「點列上任何位置都前往」,動作格內「⋯」以外的空白也屬於列;只擋 `span.menu` 範圍最小。
- `ConfirmDialog` 在 `tr` 之外(Context),不需處理。

### D3 分類格:可讀列是連結,錯誤列是純文字;移除「檢視」

- 分類格改為:

  ```html
  <td>
    <RouterLink
      v-if="g.status === 'ok'"
      :to="`/graphs/${g.category_id}`"
      :data-testid="`graph-view-${g.category_id}`"
      >{{ g.category_name }}</RouterLink
    >
    <template v-else>{{ g.category_name }}</template>
  </td>
  ```

  (`template v-else` 或直接文字皆可,錯誤列 MUST NOT 有 `a` 元素。)
- `:data-testid="\`graph-view-${g.category_id}\`"` 字面值**逐字**保留(`v-for` 別名維持 `g`),`testids-preserved.test.ts` 不需改。
- 動作格刪掉原本的「檢視」`RouterLink`;動作格只剩 `span.menu`。
- 連結 MUST NOT 加 `class="button"`(它是內文連結,不是按鈕);不另設顏色,沿用頁面既有連結外觀;MUST NOT 使用 `var(--accent)`、`#2f5d7c`(`app-shell` 視覺基準與掃描)。
- 點連結的導航次數:`RouterLink` 的 `navigate` 呼叫一次 `router.push`;事件冒泡到 `tr`,`openRow` 因 `closest('a')` 命中而返回 → 共一次。

### D4 樣式

- `tr` 加 `:class="{ clickable: g.status === 'ok' }"`;錯誤列沒有這個類別。
- 新增(scoped):

  ```css
  tr.clickable {
    cursor: pointer;
  }
  tr.clickable:hover {
    background: var(--bar);
  }
  ```

  以 `tr` 背景著色(`border-collapse: collapse` 下 `td` 透明,底色會透出);選單本體 `.menu-body` 自有 `background: #fff`,打開時仍可辨識。
- MUST 保留 `.table-wrap { overflow-x: auto; }` 與既有 `.menu`/`.menu-body` 樣式;MUST NOT 加陰影、漸層、`var(--accent)`。
- 🔴 **註解措辭**:新增或修改的 CSS/HTML/TS 註解 MUST NOT 出現任何被掃描的字樣——`overflow-x`(連同它的值)、`cursor: pointer`、`tr.clickable`、`var(--bar)`、`var(--accent)`、`#2f5d7c`、`v-html`、`innerHTML`、`graph-view-`/`graph-menu-` 等 testid 樣板。說明用白話(例如「可讀的列整列可點,滑過有底色」),不要把選擇器或宣告抄進註解。理由:掃描式守門讀原始碼全文,註解裡的字樣會讓「刪掉真宣告」的違規仍然綠(graph-row-menu 3.2 I9 的教訓)。

### D5 規格範圍

- `concept-graph-library` MODIFIED 三條需求(名稱不變):
  - 「壞掉或讀不到的概念圖不讓列表失敗」:錯誤列沒有「檢視」改為「分類名是純文字、整列不可點」。
  - 「從列表檢視與重新匯入」:列上「檢視」改為整列可點與分類連結;追加點選單不前往的規則;情境「檢視」改寫並新增情境。
  - 「從列表刪除」:追加「點『⋯』與『刪除』不前往」;情境「確認刪除」等不變。
- `concept-graph-viewer` MODIFIED「概念圖頁的位置與頁首」:需求本文一字不變,只把情境「打開中醫的概念圖」的 WHEN 從「點『檢視』」改為「點『中醫』那一列」(這是**自行補的**:按鈕移除後該情境描述的操作不存在,不改會讓主規格自相矛盾)。
- `concept-graph-import`、`app-shell` 的相關情境描述到達點與結果,不提「檢視」按鈕,不改。「概念圖首頁的窄視窗」不改(動作格少了一顆按鈕,只會變窄)。

### D6 測試

**`GraphsView.test.ts` 既有條目**:唯一允許的改動是條目「『檢視』連 /graphs/<id>、『重新匯入』連…」中的

- `expect(w.get('[data-testid="graph-view-1"]').text()).toBe('檢視')` → `.toBe('中醫')`,
- 條目名稱可改為「分類連結連 /graphs/<id>、『重新匯入』連 /import/graph?category=<id>、有『刪除』」。

其餘既有斷言一字不改(`graph-view-1` 的 `href` 斷言仍為 `/graphs/1`;error 列條目的「沒有 `graph-view-3`」仍成立)。附註列出改前改後。

**新增 `describe('整列點擊')`**(預期值寫字面值;導航判定用 `lastRouter.currentRoute.value.fullPath`,次數用 `vi.spyOn(lastRouter, 'push')`——在 `mountView` 之後、點擊之前建立 spy;`RouterLink` 於點擊時才從注入的 router 取 `push`,spy 攔得到):

- (h) 點非連結格前往:`[OK_TCM, OK_MEETING]`,點 `graph-row-1` 的第 3 格(概念數「521」那格)→ `flushPromises` 後 `fullPath` 為 `/graphs/1`,`push` 被呼叫 1 次、參數為 `'/graphs/1'`。
- (i) 點動作格的空白前往:點 `graph-row-2` 的 `td.actions` 本身(不是裡面的按鈕)→ `fullPath` 為 `/graphs/2`。
- (j) 分類連結:`graph-view-1` 是 `a`,文字「中醫」、`href` 為 `/graphs/1`;點它 → `fullPath` 為 `/graphs/1`,`push` 被呼叫**恰好 1 次**。
- (k) 錯誤列不前往:`[OK_TCM, BAD]`,點 `graph-row-3` 的分類格與第 3 格 → `fullPath` 仍為 `/graphs`,`push` 0 次;分類格內沒有 `a`、文字為「講座」;`graph-row-3` 沒有 `clickable` 類別,`graph-row-1` 有。
- (l) 「⋯」與選單本體不前往:點 `graph-menu-1` → `fullPath` 仍為 `/graphs`、`push` 0 次、選單已打開(`graph-reimport-1` 存在);再點 `graph-row-1` 內的 `.menu-body` 元素本身 → 仍為 `/graphs`、`push` 0 次。
- (m) 「刪除」不前往:開 `graph-menu-1`、點 `graph-delete-1` → `confirm-target` 為「刪除分類「中醫」的概念圖?」,`fullPath` 仍為 `/graphs`,`push` 0 次。
- (n) 「重新匯入」只導向匯入頁:開 `graph-menu-2`、點 `graph-reimport-2`、`flushPromises` → `fullPath` 為 `/import/graph?category=2`,`push` 恰好 1 次。
- (o) 沒有「檢視」按鈕:`graphs-table` 的文字不含「檢視」;`graph-row-1` 的 `td.actions` 內沒有 `a` 元素(選單收起時)。

「先證明會紅」:對**現行** `GraphsView.vue` 跑,預期 (h)(i)(j)(k 的「沒有 `clickable`/`graph-row-1` 有」)(o) 紅((h)(i) 紅在 `fullPath` 仍為 `/graphs`;(j) 紅在文字是「檢視」;(o) 紅在含「檢視」);(l)(m)(n) 與 (k) 的導航部分對現行會綠(現行列不可點)——附註寫「現行行為,紅綠由 3.2 注入證明」。D6 改的既有斷言對現行會紅(文字是「檢視」),附註註明。

**`app-shell.test.ts` 追加**(放在既有 `describe('概念圖首頁樣式宣告(concept-graph-section)')` 內,只追加不改既有兩條;條名註明「只掃原始碼」):

- GraphsView.vue 可點列有手指游標:原始碼符合 `/tr\.clickable\s*\{[^}]*cursor:\s*pointer/`。
- GraphsView.vue 可點列滑過有底色:原始碼符合 `/tr\.clickable:hover\s*\{[^}]*background:\s*var\(--bar\)/`。

以選擇器開頭錨定,降低被註解滿足的機會;仍依 D4 不在註解寫這些字樣。對現行跑 MUST 紅。盲區:只證明宣告存在,不證明瀏覽器實際呈現(jsdom 不算樣式);錯誤列沒有手指與底色由 (k) 的類別斷言負責。

### D7 驗證分級

- 動到的檔案集合:`src/views/GraphsView.vue`、`tests/unit/GraphsView.test.ts`、`tests/unit/app-shell.test.ts`。`GraphsView.vue` 只被 `router.ts` 懶載入,不是樞紐檔,也不是契約面 → 實作 task 為 L2:`npx vitest related --run src/views/GraphsView.vue` ＋掃描守門(`testids-preserved.test.ts`、`app-shell.test.ts`)＋ `npm run type-check`。
- L4 品質閘(前端全套、型別、build、亂序)整份 change 只在最後由驗證者跑一次。不動後端,後端不跑。
- 不需 LP:不屬於只有打包版會壞的類別。

## Risks / Trade-offs

- [拖曳選取分類名或標題文字時會前往] → Non-Goal,使用者明確接受。
- [列上(連結以外)不能中鍵開新分頁] → 由分類連結提供;Non-Goal。
- [`closest('a')` 依賴 DOM 結構] → 只有分類連結與選單內「重新匯入」是 `a`;後者已被 D2 擋在 `span` 外,所以 `closest('a')` 實際只對分類連結起作用。若日後在列上加其他連結,它們自動不觸發整列(符合預期)。
- [`span.menu` 的 `@click.stop` 也擋住冒泡給任何祖先的監聽] → 目前 `tr` 以上沒有其他 click 監聽(`ConfirmDialog` 在表格外、`App.vue` 沒有全域 click 處理);日後若加「點外面關閉選單」需改寫此處,已列在 Non-Goal。
- [jsdom 不算 `:hover` 與游標] → 樣式由 D6 掃描證明宣告存在,實際呈現列為已知未驗風險。

## Migration Plan

純前端畫面調整,無資料與契約變動;隨下一次發版生效,回退即還原 `GraphsView.vue`。

## Open Questions

(無)
