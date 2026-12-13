# Design:概念圖列表的列動作收進「⋯」選單

## Context

- `frontend/src/views/GraphsView.vue` 的表格每一列「動作」欄(`td.actions`)目前並排:`graph-view-<id>`「檢視」(`RouterLink`,只在 `status === 'ok'` 時出現)、`graph-reimport-<id>`「重新匯入」(`RouterLink` 到 `/import/graph?category=<id>`)、`graph-delete-<id>`「刪除」(`button`,設 `pendingDelete` 後由 `ConfirmDialog` 確認)。
- 既有先例 `frontend/src/components/ItemList.vue`:每列一個 `<span class="menu">`,內含 `⋯`(`&#8943;`)按鈕(`item-menu-<id>`)與 `v-if="openMenuId === item.id"` 的 `.menu-body`;`toggleMenu(id)` 以單一 `openMenuId` 記錄目前打開的列(同時只開一列、再按一次收起);選單內的動作(`askDelete`、`askUpdate`、`move`)先把 `openMenuId` 設回 `null` 再做事。它的 `.menu-body` 是 `position: absolute`。
- `GraphsView.vue` 的表格外層 `.table-wrap` 宣告 `overflow-x: auto`(主規格「概念圖首頁的窄視窗」與 `app-shell.test.ts` 的樣式掃描都依賴它)。
- `frontend/tests/unit/testids-preserved.test.ts` 的 `'views/GraphsView.vue'` 條目**有列**這三個列動作的 testid,以原始碼字面值掃描:
  - `':data-testid="\`graph-view-${g.category_id}\`"'`
  - `':data-testid="\`graph-reimport-${g.category_id}\`"'`
  - `':data-testid="\`graph-delete-${g.category_id}\`"'`
  (另有 `graph-row-`、`graph-status-` 與六個靜態 testid。)這道守門只證明字串仍在原始碼中,不證明元素何時渲染。
- `frontend/tests/unit/app-shell.test.ts` 對 `GraphsView.vue` 有兩條原始碼掃描:必須含 `overflow-x: auto`;不得含 `var(--accent)`、`#2f5d7c`、`v-html`、`innerhtml`。
- `frontend/tests/unit/GraphsView.test.ts` 目前 12 條;其中 5 條直接找 `graph-reimport-*` 或點 `graph-delete-*`(見 D6)。

## Goals / Non-Goals

**Goals:**

- 「重新匯入」「刪除」平常看不到,要先按該列的「⋯」才出現,降低誤按並讓動作欄只剩「檢視」與「⋯」。
- 選單行為與資料頁項目列表一致(同時只開一列、再按收起、點動作先關選單)。
- 既有 testid 一個不少;刪除確認、目的網址、錯誤顯示等行為完全不變。

**Non-Goals:**

- 不做點選單外面或按 Esc 關閉(`ItemList.vue` 也沒有;要做就兩處一起,另開 change)。
- 不把選單抽成共用元件、不動 `ItemList.vue`、`DocumentView`/`PlayerView` 的 `title-menu`。
- 不動後端、`services/graph.ts`、路由、其他頁面;不新增依賴。
- 不改「檢視」的位置與出現規則。

## Decisions

### D1 每列的動作配置

- 動作欄依序為:「檢視」(`status === 'ok'` 才有,與現行相同)、「⋯」選單。無法讀取的列只有「⋯」選單。
- 「⋯」按鈕:`<button type="button">`,文字 `&#8943;`(與 `ItemList.vue` 相同字元),testid `graph-menu-<id>`(`:data-testid="\`graph-menu-${g.category_id}\`"`,`v-for` 別名維持 `g`)。
- 選單打開時,選單內依序為「重新匯入」(`RouterLink`,目的與現行相同:`{ path: '/import/graph', query: { category: String(g.category_id) } }`)與「刪除」(`button`)。
- 理由:「檢視」是最常用、無副作用的動作,留在列上;兩個有副作用的動作收進一層,點兩下才能觸發,誤按成本降低。

### D2 選單狀態與行為(沿用 `ItemList.vue`)

- `const openMenuId = ref<number | null>(null)`,以 `category_id` 為鍵;`toggleMenu(id)`:`openMenuId.value = openMenuId.value === id ? null : id`。
  - 同時只開一列:打開 B 列時 A 列自動收起(單一變數的自然結果)。
  - 再按同一列的「⋯」收起。
- 選單本體以 `v-if="openMenuId === g.category_id"` 渲染(**不是** `v-show`):收起時「重新匯入」「刪除」元素不存在於 DOM,測試以 `exists()` 判定。
- 點「刪除」:先 `openMenuId = null`,再 `pendingDelete = g`(仿 `ItemList.vue` 的 `askDelete`)。確認對話框、確認句「刪除分類「<分類名>」的概念圖?」、`confirmDelete` 流程完全不變;取消後選單維持收起。
- 點「重新匯入」:`RouterLink` 加 `@click` 先 `openMenuId = null`,導覽由 `RouterLink` 照常進行(目的網址不變)。
- 列表重新載入(刪除成功後)不需另外處理選單狀態:進入確認流程時選單已關。
- 「⋯」按鈕加 `aria-label="更多動作"` 與 `:aria-expanded="openMenuId === g.category_id"`(`'true'`/`'false'`)。這是在 `ItemList.vue` 之外**額外**加的無障礙屬性,不改行為;`ItemList.vue` 不跟著改(Non-Goals)。

### D3 版面:選單在格內展開,不用絕對定位

- `ItemList.vue` 的 `.menu-body` 用 `position: absolute`。在 `GraphsView.vue` 裡,表格包在 `overflow-x: auto` 的 `.table-wrap` 內;依 CSS 規則,`overflow-x` 不是 `visible` 時 `overflow-y` 也會算成 `auto`,絕對定位的選單在最後幾列會被裁切或在表格區內冒出直向捲軸。
- 決定:`.menu-body` **不用** `position: absolute`,在動作格內順著版面往下展開(打開時該列變高、收起時恢復)。樣式沿用 `ItemList.vue` 的外觀(直向排列、`gap: 0.25rem`、`padding: 0.4rem`、`background: #fff`、`border: 1px solid #d8dee4`、`border-radius: 6px`),類別名仍叫 `.menu`/`.menu-body`(scoped,不衝突)。
- MUST 保留 `.table-wrap { overflow-x: auto; }`;MUST NOT 使用 `var(--accent)`、`#2f5d7c`、`v-html`(`app-shell.test.ts` 掃描)。
- 取捨:打開選單時列高會變,但只影響使用者正在操作的那一列,換來不被裁切、不必處理定位。

### D4 `data-testid` 與 `testids-preserved.test.ts`

- 保留(字面值不變,原始碼仍須逐字含這三行,`v-for` 別名必須維持 `g`):
  - `:data-testid="\`graph-view-${g.category_id}\`"`(列上,不在選單)
  - `:data-testid="\`graph-reimport-${g.category_id}\`"`(只在選單打開後出現)
  - `:data-testid="\`graph-delete-${g.category_id}\`"`(只在選單打開後出現)
- 新增:`:data-testid="\`graph-menu-${g.category_id}\`"`(「⋯」按鈕,每列都有)。
- `testids-preserved.test.ts`:`'views/GraphsView.vue'` 條目**只追加** `':data-testid="\`graph-menu-${g.category_id}\`"'`,既有項目一個不刪;檔頭註解追加一行「graph-row-menu 追加:GraphsView 的 graph-menu-<id>(只增不減)」。
- 盲區:這道守門只證明字串在原始碼裡,不證明 `graph-reimport-*`/`graph-delete-*` 只在選單打開後才渲染——那由 `GraphsView.test.ts` 的行為測試負責(D6)。

### D5 規格範圍

- delta spec 以 MODIFIED 改寫 `concept-graph-library` 的三條需求:「壞掉或讀不到的概念圖不讓列表失敗」「從列表檢視與重新匯入」「從列表刪除」。需求名稱不變。
- `concept-graph-import` 的「從概念圖首頁重新匯入」「在概念圖首頁對『中醫』按刪除並確認」與 `app-shell` 的「從概念圖首頁的『重新匯入』進入匯入知識圖譜頁」仍成立(動作仍在該列,只是位於選單內),不修改;它們描述的是到達點與結果,不是按鈕位置。
- 「概念圖首頁的窄視窗」需求不改;D3 的版面決定是為了不違反它。

### D6 `GraphsView.test.ts` 的改動

既有條目的**斷言一律不刪不改**;唯一允許的改動是在找 `graph-reimport-*`/`graph-delete-*` 之前**插入**打開對應列選單的步驟(`await w.get('[data-testid="graph-menu-<id>"]').trigger('click')`),附註逐處列出。受影響的既有條目(行號以改動前為準):

1. 約第 114 行「『檢視』連 /graphs/<id>、『重新匯入』連 /import/graph?category=<id>、有『刪除』」:第 118～119 行前開 `graph-menu-2`;第 120 行前開 `graph-menu-1`(同時只開一列,開 1 會關 2,故放在 2 的斷言之後)。
2. 約第 123 行「error 列…」:第 132 行前開 `graph-menu-3`。第 131 行「沒有 `graph-view-3`」與第 135 行「`graph-view-1` 存在」不受選單影響,不動。
3. 約第 174、184、190、205 行四條「刪除」:各自在 `trigger('click')` 點 `graph-delete-2` 之前開 `graph-menu-2`。

新增條目(放在新的 `describe('列動作選單')`;預期值寫字面值):

- (a) 預設收起:兩筆 `ok` 加一筆 `error`(`[OK_TCM, OK_MEETING, BAD]`)掛載後,`graph-menu-1/2/3` 都存在、文字為 `⋯`、`aria-expanded` 為 `'false'`;`[data-testid^="graph-reimport-"]` 與 `[data-testid^="graph-delete-"]` 的數量都是 0;`graph-view-1`、`graph-view-2` 仍在列上。
- (b) 打開才看得到:點 `graph-menu-1` 後,`graph-reimport-1`(文字「重新匯入」、`href` `/import/graph?category=1`)與 `graph-delete-1`(文字「刪除」)出現,`aria-expanded` 為 `'true'`;`graph-reimport-2`、`graph-delete-2` 仍不存在。
- (c) 再按一次收起:再點 `graph-menu-1`,`graph-reimport-1`、`graph-delete-1` 消失,`aria-expanded` 回 `'false'`。
- (d) 同時只開一列:開 `graph-menu-1` 再開 `graph-menu-2`,`graph-reimport-1` 不存在、`graph-reimport-2` 存在。
- (e) 點「刪除」先關選單:開 `graph-menu-2`、點 `graph-delete-2` → 確認對話框出現(`confirm-target` 為「刪除分類「會議」的概念圖?」)且 `graph-delete-2`、`graph-reimport-2` 已不存在;按取消後仍不存在、`deleteGraph` 未被呼叫。
- (f) 點「重新匯入」先關選單:開 `graph-menu-2`、點 `graph-reimport-2`、`flushPromises` 後,測試掛載用的 router 目前網址為 `/import/graph?category=2`,且 `graph-reimport-2` 已不存在。(取 router 的方式由實作者決定,例如讓 `mountView` 一併回傳 router;這屬於測試輔助函式的追加,不改既有斷言。)
- (g) 無法讀取的列也有選單:`[OK_TCM, BAD]` 時開 `graph-menu-3`,`graph-reimport-3` 的 `href` 為 `/import/graph?category=3`、`graph-delete-3` 存在,`graph-view-3` 不存在。

「先證明會紅」:(a)～(g) 對**現行** `GraphsView.vue` 跑一次 MUST 全紅((a) 紅在 `graph-menu-1` 不存在或 `graph-reimport-` 數量不是 0;其餘紅在找不到 `graph-menu-*`),記下紅的條名與斷言行。D6 第 1～3 點改過的既有條目對現行也會紅(找不到 `graph-menu-*`),那只是步驟找不到元素,不算守門證據;守門有效性由驗證者的注入證明(tasks 第 3 組)。

### D7 驗證分級

- 動到的檔案集合:`src/views/GraphsView.vue`、`tests/unit/GraphsView.test.ts`、`tests/unit/testids-preserved.test.ts`。`GraphsView.vue` 不是樞紐檔(只被 `router.ts` 懶載入),也不是契約面 → 實作 task 為 L2:`npx vitest related --run src/views/GraphsView.vue` ＋掃描守門(`testids-preserved.test.ts`、`app-shell.test.ts` 讀原始碼、不在 import graph 上,要另外跑)＋ `npm run type-check`。
- L4 品質閘(前端全套、型別、build、亂序)整份 change 只在最後跑一次。不動後端,後端不跑。
- 不需要 LP:這次不屬於「只有打包版會壞」的類別(凍結路徑、字串 import、migration、`.env` BOM),打包版的靜態站台與 dev 載入的是同一份建置產物。

## Risks / Trade-offs

- [`testids-preserved` 只掃字串] → 若實作把 `v-for` 別名從 `g` 改名,既有三行字面值會對不上而紅;實作 MUST 維持 `g`。反過來它也證明不了「只在打開後出現」,由 D6 的 (a)(b) 負責。
- [選單在格內展開使該列變高] → 只影響正在操作的列;換來不被 `.table-wrap` 裁切(D3)。
- [沒有點外面關閉] → 與 `ItemList.vue` 一致;使用者可再按「⋯」收起或點另一列的「⋯」。
- [`RouterLink` 的 `@click` 與導覽順序] → 先關選單再導覽;GraphsView 被換頁後卸載,關選單只在測試(元件未卸載)裡可觀察,由 (f) 涵蓋。
- [`aria-*` 屬性為 ItemList 所無] → 只多不少,不影響行為;若主 session 要求完全一致可在實作前拿掉,屆時刪 (a)(b)(c) 中 `aria-expanded` 的斷言。

## Migration Plan

純前端畫面調整,無資料與契約變動;隨下一次發版生效,回退即還原 `GraphsView.vue`。

## Open Questions

(無)
