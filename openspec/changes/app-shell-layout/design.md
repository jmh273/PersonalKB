# Design

## Context

- 動機見 proposal.md「Why」;行為契約見 `specs/app-shell/spec.md`。設計方向(定位、色彩、字體、層次、區段歸屬、麵包屑、內容寬度、資料頁按鈕位置、品質底線、範圍)由使用者 2026-12-11 核准,本文件只決定「怎麼落地」,不改方向。
- 撰寫時(2026-12-11,`main` 在 `d86971c`)讀過的實際程式:
  - `src/App.vue`:`<header class="app-header">` 內是產品名 `RouterLink.app-title` 與 `nav.app-nav`(`gap: 1.5rem`、`align-items: baseline`、`padding: 0.6rem 1rem`、底線 `#d8dee4`);`.app-nav a.router-link-exact-active { font-weight: 600 }` 是唯一的目前位置標示;`.app-main { padding: 1rem }`,沒有最大寬度。全域樣式(`body`、`button`、`.error`)都寫在 App.vue 的非 scoped `<style>`。
  - `src/router.ts`:`routes` 是沒有型別註記的扁平陣列,七條:`/`(library)、`/import`(import)、`/import/documents`(import-documents)、`/items/:id/play`(player)、`/items/:id/view`(document)、`/ask`、`/settings`;沒有 `meta`、沒有巢狀路由、沒有萬用路由。
  - `LibraryView.vue`:`.library` 是 `grid-template-columns: 15rem 1fr`;右欄頂端 `.toolbar { justify-content: flex-end }` 放兩個 `RouterLink.button`(`import-link`、`import-documents-link`)。分類名與筆數已在 store:`store.categories`(`Category { id, name, item_count }`)、`store.currentCategoryId`(`null` = 全部)、`store.items`(目前篩選下列出的項目)。
  - `ImportView.vue`、`DocumentImportView.vue`:頂端 `form.path`,`.path input { flex: 1 }` → 撐滿整列;沒有標題。
  - `PlayerView.vue`、`DocumentView.vue`:`<template v-if="item">` 內 `header.head` 有 `h2[data-testid="title"]`、標題選單(`title-menu`)。載入失敗時只有 `p.error`。
  - `AskView.vue`:`.ask { max-width: 48rem }`,沒有標題。`SettingsView.vue`:`.settings { max-width: 52rem }`,各段 `h2`,沒有頁面標題;單價表格有 5 欄輸入框。
  - 測試:各頁測試以 `createAppRouter(createMemoryHistory())` + `createPinia()` 掛載(`AskView` 以 RouterLink stub、`SettingsView` 不帶 router/pinia);`router.test.ts` 掛 `App` 並 stub `RouterView`,只驗三條 nav 的 `href` 與文字。
- 主規格 `recording-player`「播放頁的版面」:「分類 SHALL 只在標題選單中顯示與修改(同一資訊只出現一次)…頁面 MUST NOT 放說明句子」。本 change 的麵包屑與說明句要遵守它(D5)。

## Goals / Non-Goals

**Goals:**

- 頂列看得出產品名與功能的層次;任何頁面都能從 nav 看出目前在哪個區段。
- 每頁有頁面標題;子頁有回到資料頁的麵包屑。
- 寬螢幕上內容不再拉滿;匯入按鈕在視線附近。
- 鍵盤 focus 可見、對比達 WCAG AA、800px 寬不出現橫向捲軸。

**Non-Goals:**

- 不改任何欄位、按鈕行為、事件、資料流程、`data-testid`;不改 `src/services/`、`src/stores/`、後端。
- 不重做 `CategoryList`、`ItemList`、`TranscriptList`、`SourceList`、`AnswerBody`、`ConfirmDialog` 的版面(它們只會繼承全域 token 的字體與墨色)。分類清單「目前選取」的樣式是否改用書背藍,留給之後(見「待決」3)。
- 不做深色模式、不做 RWD 手機版(只保證 800px 不破版,D8)、不載入網路字型、不加圖示庫。
- 不加 e2e 框架;畫面比對由驗證者以 Chrome 截圖人工判讀(D9)。

## Decisions

### D1. 視覺基準:CSS 自訂屬性放在 App.vue 的全域 `<style>`

- 沿用既有做法(全域樣式本來就在 App.vue 非 scoped `<style>`),不新增 css 檔、不動 `main.ts`。
- `:root` 定義:

  | 屬性 | 值 | 用途 |
  |---|---|---|
  | `--ink` | `#1E2A32` | 內文、nav 文字、次要按鈕文字、連結文字、focus 外框 |
  | `--paper` | `#FFFFFF` | 內容底 |
  | `--bar` | `#F3F5F7` | 頂列底 |
  | `--accent` | `#2F5D7C` | **只**用在:nav 目前區段的底線、主要按鈕底色、原生勾選控制項的 `accent-color`(核准方向:唯一強調色,只用在「目前位置」與主要按鈕;勾選控制項是 2026-12-11 使用者追加的例外,見下) |
  | `--muted` | `#66737D` | 輔助文字(說明句、筆數、狀態、麵包屑分隔符)、表單元件與次要按鈕的框線 |
  | `--line` | `#D5DCE1` | 分隔線(頂列下緣、換頁線)——**只**作裝飾線,不當表單元件框線 |
  | `--font` | `'Microsoft JhengHei UI', 'Microsoft JhengHei', system-ui, sans-serif` | `body` 字體 |

- 原生勾選控制項的選取色(2026-12-11 驗證後使用者決定):全域 `input[type="radio"], input[type="checkbox"] { accent-color: var(--accent); }`,寫在 App.vue 全域 `<style>`。理由:問答頁的範圍 radio、匯入頁與問答頁的勾選框原本是瀏覽器預設的亮藍,與書背藍並列時像兩種強調色;改成書背藍後全站只有一種強調色。這是「強調色只用在目前位置與主要按鈕」的**明文例外**,只涵蓋 `accent-color` 一個屬性,不延伸到勾選框的 label 文字、外框或其他元件。對比:`--accent` 對 `--paper` 7.05,高於介面元件的 3:1。
- 錯誤 `#b42318`、警告 `#9a6700`、標記底 `#fff4d6` 是語意狀態色,沿用不改(不算強調色)。各頁 scoped 樣式裡的 `#6b7280`(狀態灰)改用 `var(--muted)`;`#d8dee4` 改用 `var(--line)`;`#8c959f` 框線改用 `var(--muted)`。
- 對比(主 agent 依 WCAG 2.x 相對亮度公式計算,2026-12-11;驗證者 MUST 自己重算,不以此表為證):

  | 前景/背景 | 比 | 判定 |
  |---|---|---|
  | `--ink` / `--paper` | 14.66 | 文字 AA |
  | `--ink` / `--bar` | 13.41 | 文字 AA |
  | `--muted` / `--paper` | 4.87 | 文字 AA(≥4.5) |
  | `--muted` / `--bar` | **4.45** | **小字不合格**(<4.5) |
  | `--accent` / `--paper` | 7.05 | 文字、介面元件都合格 |
  | `--accent` / `--bar` | 6.45 | nav 底線合格(≥3) |
  | `#FFFFFF` / `--accent` | 7.05 | 主要按鈕文字 AA |
  | `--line` / `--paper` | **1.39** | **不可**當表單元件框線(WCAG 1.4.11 要 ≥3) |

  由此得兩條規則:(a) 頂列(`--bar` 底)上 MUST NOT 用 `--muted` 寫文字;(b) 輸入框、下拉選單、次要按鈕的框線用 `--muted`,不用 `--line`。
- 不用圓角卡片、陰影、漸層:任何 `box-shadow`、`linear-gradient`/`radial-gradient` 都不新增;按鈕與輸入框圓角 ≤ 2px;不新增「每一區包一個有底色有框的盒子」。既有 `.menu-body`(標題選單的浮層)保留框線、去掉 `border-radius: 6px` 改 2px。

### D2. 頂列

- 結構不變(`header.app-header` > 產品名 `RouterLink.app-title` + `nav.app-nav` 三個 `RouterLink`,`data-testid` 不變)。
- 樣式:背景 `var(--bar)`、下緣 `1px solid var(--line)`;`display: flex; align-items: center; flex-wrap: wrap; column-gap: 3rem; row-gap: 0.25rem`;左右內距 `var(--page-pad-x)`(`1.5rem`,與 D6 共用)。
- 產品名:`font-size: 18px; font-weight: 700; color: var(--ink)`,無底線。
- nav:`font-size: 15px`;三個連結間距 `1.75rem`;每個連結 `padding: 0.75rem 0` 並以 `border-bottom: 3px solid transparent` 佔位,目前區段改為 `border-bottom-color: var(--accent)`(底線貼齊頂列下緣)。目前區段字重 600、其餘 400;顏色都是 `var(--ink)`(不在 `--bar` 上用 `--muted`,D1 規則 a)。
- MUST NOT 再以 `.router-link-exact-active`/`.router-link-active` 寫任何樣式(它們只是 RouterLink 自動加的 class,無法表達「子頁歸屬」)。

### D3. 區段:route meta 宣告,App 依 meta 標示

- `src/router.ts` 每條路由加 `meta: { section: ... }`:`/`、`/import`、`/import/documents`、`/items/:id/play`、`/items/:id/view` → `'library'`;`/ask` → `'ask'`;`/settings` → `'settings'`。
- 型別:在 `router.ts` 內擴充

  ```ts
  export type Section = 'library' | 'ask' | 'settings'
  declare module 'vue-router' {
    interface RouteMeta {
      section?: Section
    }
  }
  ```

  `section` 宣告成可選,是為了不讓 vue-router 的其他型別(例如 `RouteLocationNormalized` 的預設 meta `{}`)出錯;「每條路由都宣告了區段」由單元測試守(D9 的 `app-shell.test.ts` 逐條檢查 `routes`),不靠型別。
- `App.vue`:`const route = useRoute()`;`const current = computed(() => route.meta.section ?? null)`。每個 nav 連結綁 `:class="{ 'is-current': current === '<section>' }"` 與 `:aria-current="current === '<section>' ? 'true' : undefined"`。
  - 用 `aria-current="true"` 而非 `"page"`:子頁時「資料」不是目前這一頁,而是目前所屬的那一組;`"true"` 表示「集合中的目前項目」。綁在 RouterLink 上的屬性會覆蓋 RouterLink 在 exact-active 時自己加的 `aria-current="page"`(Vue 的 fallthrough attrs 後合併者勝);實作後以測試確認(D9 第 3 條),若實測 RouterLink 仍輸出 `"page"`,改傳 `aria-current-value="true"` 並在 task 附註寫明,不改規格。
- 不靠路徑字串猜(例如 `path.startsWith('/import')`):`/items/:id/...` 與未來的路由無法以前綴判斷歸屬;meta 是宣告,改路由時同一處一起改。

### D4. 麵包屑元件 `src/components/Breadcrumb.vue`

- Props:`current: string`(目前子頁名,例:「匯入文件」)。
- 結構:

  ```html
  <nav class="breadcrumb" aria-label="位置" data-testid="breadcrumb">
    <RouterLink :to="libraryTo" data-testid="breadcrumb-library">資料</RouterLink>
    <span class="sep" aria-hidden="true">›</span>
    <span aria-current="page" data-testid="breadcrumb-current">{{ current }}</span>
  </nav>
  ```

- `libraryTo`:`store.currentCategoryId === null ? { path: '/' } : { path: '/', query: { category: String(store.currentCategoryId) } }`(`useLibraryStore()`,只讀 `currentCategoryId`,不呼叫任何 action)。理由:「回上一層」應回到使用者剛才看的那個分類清單;`LibraryView` 已會依 `?category=` 選取分類(既有行為)。
- 樣式:`font-size: 14px`;「資料」連結 `color: var(--ink)`、有底線(以底線與一般文字區分;不用書背藍,強調色只留給目前位置、主要按鈕與勾選控制項的 `accent-color`,D1);分隔符與目前子頁 `color: var(--muted)`(在 `--paper` 底上,4.87 合格);與下方 `h1` 間距 `0.25rem`。

### D5. 各頁頁首

全部頁面的 `h1`:`font-size: 22px; font-weight: 600; margin: 0 0 0.25rem; color: var(--ink)`(寫在 App.vue 全域 `h1`)。說明句:`p.page-desc`,`color: var(--muted); margin: 0 0 1.25rem`(全域)。

| 頁面 | 麵包屑 `current` | `h1` 文字 | `h1` 的 `data-testid` | 說明句(`data-testid="page-desc"`) |
|---|---|---|---|---|
| 資料 `/` | 無 | 目前分類名;`currentCategoryId === null` →「全部」;找不到該 id 的分類(尚未載入或已刪除)→「資料」 | `list-heading` | 無 |
| 匯入錄音 `/import` | 匯入錄音 | 匯入錄音 | `page-title` | 貼上錄音資料夾或其中一個檔案的路徑,匯入 MP3 與潤稿文字(SRT 字幕可有可無) |
| 匯入文件 `/import/documents` | 匯入文件 | 匯入文件 | `page-title` | 貼上檔案或資料夾路徑,支援 PDF、Word、TXT、Markdown |
| 播放 `/items/:id/play` | 播放錄音 | 項目標題 | `title`(既有,`h2` 改 `h1`) | 無(主規格禁止) |
| 文件檢視 `/items/:id/view` | 檢視文件 | 項目標題 | `title`(既有,`h2` 改 `h1`) | 無 |
| 問答 `/ask` | 無 | 問答 | `page-title` | 無 |
| 設定 `/settings` | 無 | 設定 | `page-title` | 無 |

- 錄音匯入的說明句依主規格 `recording-import`:「讀取來源路徑」(主題資料夾或其中某組的任一檔)、「可否匯入的判定」(有 MP3 且有潤稿 TXT 才可匯入、SRT 可有可無)濃縮而成。
- 播放頁與文件檢視頁:
  - 麵包屑放在 `<template v-if="item">` **之外**、最上方,載入失敗時仍可點回資料頁;`h1` 留在原處(`header.head` 內,與標題選單同列)。
  - 麵包屑**不顯示分類名**,目前子頁名用固定的「播放錄音」「檢視文件」:主規格 `recording-player` 規定分類只出現在標題選單(同一資訊只出現一次),也不重複項目標題(`h1` 已有)。播放頁不加說明句(主規格「頁面 MUST NOT 放說明句子」)。文件檢視頁比照,不加說明句。
- 資料頁沒有麵包屑(它就是「資料」本身);清單標題列見 D7。
- 設定頁既有各段 `h2` 保留,成為 `h1「設定」` 之下的第二層;`h2` 改 `font-size: 16px; font-weight: 600`。

### D6. 內容寬度與對齊

- App.vue 全域:`:root { --page-pad-x: 1.5rem; --content-max: 72rem }`。
- `.app-main { box-sizing: content-box; max-width: var(--content-max); padding: 1.25rem var(--page-pad-x) 2rem; }`,不加 `margin: auto`(靠左)。頂列左內距也是 `var(--page-pad-x)` → 內容左緣與產品名左緣對齊。
- 資料頁例外(2026-12-11 使用者接受,見「待決」2):資料頁內容區第一欄是分類清單,與產品名左緣對齊的是分類清單;`h1`(分類名)依 D7 在右欄 `.list-head` 頂端,左緣落在分類清單寬度之後。不為了讓 `h1` 對齊產品名而改動 `.library` 的兩欄格線。
- 各頁自己的 `max-width`:`AskView` 的 `48rem` 保留(問答文字行長);`SettingsView` 的 `52rem` 保留。兩者都在 72rem 之內,不衝突。
- 路徑輸入框(兩個匯入頁):`.path input { flex: 1 1 auto; min-width: 0; max-width: 40rem; }`,`.path` 不再撐滿;「讀取」緊接在輸入框右側。`size="60"` 屬性保留(不改 DOM 屬性,只以 CSS 限寬)。
- 其他輸入:匯入頁的分類選單與「新分類」輸入框維持內容寬度,不加 `flex: 1`。

### D7. 資料頁清單標題列

- `LibraryView` 右欄頂端,原 `.toolbar` 改為 `div.list-head`(`data-testid` 不加在容器上):

  ```html
  <div class="list-head">
    <h1 data-testid="list-heading">{{ heading }}</h1>
    <span class="count" data-testid="list-count">{{ store.items.length }} 筆</span>
    <RouterLink to="/import" class="button" data-testid="import-link">匯入錄音</RouterLink>
    <RouterLink to="/import/documents" class="button" data-testid="import-documents-link">匯入文件</RouterLink>
  </div>
  ```

- `heading`:`computed`,規則見 D5 表格第一列;只讀 `store.categories`、`store.currentCategoryId`。
- 筆數用 `store.items.length`(目前清單實際列出的筆數),不用 `Category.item_count`:「全部」沒有對應的 `Category`,而且清單與數字同源才不會對不上。不新增後端欄位、不改 store。
- 樣式:`display: flex; align-items: baseline; flex-wrap: wrap; column-gap: 0.75rem; row-gap: 0.5rem; margin-bottom: 0.75rem`;`h1` 與 `.count` 之後兩個按鈕緊接(按鈕組 `margin-left: 0.75rem`),MUST NOT 用 `justify-content: flex-end`、`margin-left: auto` 把按鈕推到最右。`.count` 顏色 `var(--muted)`。
- 兩個匯入連結是次要按鈕樣式(D8),不是主要按鈕:資料頁的主要內容是清單本身。

### D8. 按鈕、focus、窄視窗

- 主要按鈕(`.primary`,每頁最多一個):匯入錄音頁與匯入文件頁的 `import-btn`、問答頁的 `submit`。`background: var(--accent); color: #fff; border: 1px solid var(--accent)`;`:disabled` 時 `opacity: 0.5` 且 `cursor: not-allowed`。
- 次要按鈕(全域 `button` 與 `a.button`):`background: var(--paper); color: var(--ink); border: 1px solid var(--muted); border-radius: 2px; padding: 0.3rem 0.8rem; font: inherit`。`a.button` 無底線。
- 文字輸入框、`select`、`textarea`(全域):`border: 1px solid var(--muted); border-radius: 2px; padding: 0.3rem 0.5rem; font: inherit`。
- focus(全域):`:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }`。用墨色而不用書背藍:核准方向限定強調色只用在目前位置與主要按鈕(另有 D1 的勾選控制項 `accent-color` 例外,不含 focus 外框);墨色在紙白與頂列底上對比 14.66 / 13.41,遠高於 3:1。主要按鈕(書背藍底)取得焦點時外框畫在按鈕外 2px 的紙白上,仍是墨色對紙白。任何檔案 MUST NOT 寫 `outline: none`/`outline: 0` 而沒有替代的可見樣式。
- 窄視窗(目標:視窗寬 800px 時 `document.documentElement.scrollWidth <= document.documentElement.clientWidth`):
  - 頂列 `flex-wrap: wrap`(D2)。
  - `LibraryView`:`@media (max-width: 40rem) { .library { grid-template-columns: 1fr } }`;800px 時仍是兩欄(15rem + 其餘)。
  - `SettingsView` 單價表格外包一層 `div.table-scroll { overflow-x: auto }`,表格過寬時只在這一層捲動。
  - 匯入頁 `.path`、`.target` 加 `flex-wrap: wrap`。
  - 長標題(播放、文件檢視的 `h1`)加 `overflow-wrap: anywhere`。

### D9. 測試分層與守門

- 新增 `tests/unit/app-shell.test.ts`(掛 `App`、真 router 以 `createMemoryHistory`、`createPinia()`、stub `RouterView`):
  1. 逐條檢查 `routes`:每條都有 `meta.section`,值屬於 `library|ask|settings`;且 `/import`、`/import/documents`、`/items/:id/play`、`/items/:id/view`、`/` 為 `library`(以路徑字面值列出預期,不從 `routes` 推)。
  2. 參數化路徑 `['/', '/import', '/import/documents', '/items/3/play', '/items/3/view']`:`router.push` 後 `nav-library` 有 class `is-current`、`aria-current="true"`;`nav-ask`、`nav-settings` 都沒有 `is-current`、沒有 `aria-current` 屬性。
  3. `/ask`:只有 `nav-ask` 是目前;`/settings`:只有 `nav-settings` 是目前(對照組:同一個斷言在相反輸入下要得到相反答案)。並斷言 `nav-ask` 在 `/ask` 時 `aria-current` 是 `"true"` 不是 `"page"`(D3 的覆蓋行為)。
- 各頁測試檔追加(不改既有斷言):
  - `ImportView.test.ts`、`DocumentImportView.test.ts`:`breadcrumb` 存在,`breadcrumb-library` 文字「資料」、`href` 為 `/`;`breadcrumb-current` 文字為「匯入錄音」/「匯入文件」;`h1[data-testid="page-title"]` 文字同;`page-desc` 文字等於 D5 表格的字面值。另一條:store 的 `currentCategoryId` 設為 `5` 後掛載,`breadcrumb-library` 的 `href` 為 `/?category=5`。
  - `PlayerView.test.ts`、`DocumentView.test.ts`:載入成功時 `breadcrumb-current` 為「播放錄音」/「檢視文件」、`[data-testid="title"]` 的標籤名為 `H1`;載入失敗(既有的錯誤情境)時 `breadcrumb` 仍存在;`breadcrumb` 文字不含分類名(以測試資料的分類名字面值斷言 `not.toContain`)。
  - `LibraryView.test.ts`:選「全部」時 `list-heading` 為「全部」、`list-count` 為「<測試資料筆數> 筆」(字面值);`?category=<id>` 時 `list-heading` 為該分類名字面值;`list-heading` 的標籤名為 `H1`;`import-link`、`import-documents-link` 與 `list-heading` 在同一個父元素下(`element.parentElement` 相同)。
  - `AskView.test.ts`、`SettingsView.test.ts`:`h1[data-testid="page-title"]` 文字為「問答」/「設定」。
- 新增 `tests/unit/testids-preserved.test.ts`(掃描式守門,讀原始碼文字):以 `fs.readFileSync` 讀八個檔(App.vue 與七個 view),對每個檔逐一斷言撰寫時存在的 `data-testid` 字面值仍出現在原始碼中(清單見 tasks 2.1,為本 design 撰寫時以 `grep -o 'data-testid="[^"]*"'` 取得的結果)。
  - 盲區:它只證明字串還在原始碼,不證明元素有渲染、不證明行為;行為由既有各頁測試負責。它不在 import graph 上,`vitest related` 不會選到它 → 每條動到這八個檔的 task 都要加跑它(tasks 稱「＋testid 守門」)。
- 不做的守門:CSS 值(色碼、字級、寬度)jsdom 不計算 SFC 樣式,單元測試量不到 → 由驗證者以 Chrome 截圖與 DevTools 量(tasks 第 6 節),不寫「讀 CSS 字串」的掃描測試(那只證明字串存在,不證明畫面)。

## 待決

1. **播放頁、文件檢視頁的麵包屑目前子頁名**:本 design 用固定的「播放錄音」「檢視文件」,不顯示分類名與項目標題(理由見 D5:主規格 `recording-player` 規定分類只在標題選單出現)。若使用者希望麵包屑帶分類(「資料 › 會議 › 週會」),需要先改 `recording-player` 主規格,不在本 change 範圍。實作照本 design,不等此項。
2. ~~**資料頁的 `h1` 是分類名而不是「資料」**~~ **已決(2026-12-11 使用者接受)**:核准方向要求「每頁都有 h1」且清單標題是「<分類名> N 筆」;兩者合併為「`h1` = 分類名」,區段由 nav 的「資料」標示。驗證時(tasks 6.3)量到資料頁 `h1` 左緣在右欄(288px),不與產品名(24px)同線;使用者接受現狀:不另加「資料」`h1`、不移動 `h1`,改規格「內容寬度與對齊」的措辭,明訂資料頁例外(與產品名對齊的是左側分類清單,`h1` 位在清單右欄頂端),見 D6。
3. **`CategoryList` 的「目前選取」樣式**:不在核准範圍內,維持原樣;它與 nav 的書背藍底線可能不一致,截圖後由使用者決定是否另開 change。
4. **與未歸檔 change 的關係**:`import-documents`(5.4 瀏覽器驗證待做)與 `index-and-qa` 尚未歸檔,`DocumentImportView`、`DocumentView`、`AskView`、`SettingsView` 屬於它們。本 change 不改它們的 delta specs、不改行為;但 `import-documents` 5.4 的瀏覽器驗證若在本 change 之後做,看到的是新版面。歸檔順序沒有規格上的依賴(`app-shell` 是新 capability)。

## Risks / Trade-offs

- **RouterLink 的 `aria-current` 覆蓋**:若 vue-router 版本把 `aria-current` 放在 fallthrough attrs 之後合併,綁定會失效 → D3 已寫備案(`aria-current-value`),D9 第 3 條會抓到。
- **全域 `button`、`input` 樣式外溢**:全域樣式會影響範圍外的元件(`CategoryList` 的改名按鈕、`ConfirmDialog` 的按鈕、`TranscriptList` 的句子按鈕若是 `button`)。接受:它們只會換成同一套框線與字體;驗證者截圖時逐頁看有無破版。若某元件的 `button` 本來無框(例 `AskView` 的 `.link`、`TranscriptList` 的句子),它們的 scoped 樣式權重高於全域元素選擇器,維持原樣;實作者若發現被覆蓋,在該元件既有 scoped 樣式內補回,不動其模板。
- **截圖比對是人工判讀**:沒有像素比對工具;以固定視窗寬、固定頁面清單、前後並排降低遺漏。

## Migration Plan

純前端樣式與模板調整,沒有資料遷移。回退 = 還原本 change 動到的前端檔案。
