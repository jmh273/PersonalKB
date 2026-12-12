# Design

## Context

- 動機見 proposal.md「Why」;行為契約見 `specs/settings-layout/spec.md`(新)與 `specs/kb-categories`、`specs/app-settings`、`specs/recording-import`、`specs/document-import`、`specs/app-shell` 的 delta。設計方向(資料頁左欄只選取＋「管理分類」連結、設定頁四個頁籤與各自內容、`?tab=` 與預設、WAI-ARIA tabs、純前端、盡量保留 `data-testid`)由主 session 定案;使用者 2026-12-12 追加:匯入頁移除臨時新增分類、改為提示連結到設定(取代原定案「匯入頁不變」);再追加:頂列產品名與導覽距離拉大、產品名旁顯示版號(D9)。本文件只決定落地方式與其餘待決點。
- 撰寫時(2026-12-12,`main` 在 `3496b5f`)讀過的實際程式:
  - `src/components/CategoryList.vue`(130 行):同一元件同時負責選取(`category-all`、`` `category-${category.id}` `` 列內的 `button.name` 與 `span.count`,`item_count > 0` 才顯示數字)與維護(`rename-btn`、`delete-btn`、`rename-input`、`rename-commit`、`form.add` 內的 `new-category`/`add-category`、`ConfirmDialog`,以及 `showError` 為真時的 `p[data-testid="error"]`)。props `selectedId`、`showError`(預設 `true`);刪除目前選取的分類後 `emit('select', null)`。只有 `LibraryView` 使用它,且傳 `:show-error="false"`。
  - `src/stores/library.ts`:`addCategory`/`renameCategory`/`removeCategory` 經 `write()` 包裝,成功後 `reloadAll()`(分類＋目前篩選下的項目),失敗把原因放進 `store.error` 並回 `null`/`false`;`removeCategory` 刪到目前選取的分類時把 `currentCategoryId` 設回 `null`。`load()` 讀分類與項目並把讀取錯誤放進 `store.error`。
  - `src/views/LibraryView.vue`:`aside` 內只有 `CategoryList`;選取以 `router.push('/?category=<id>')` 反映到網址,`watch(route.query.category)` 同步(上一頁也走這裡)。`p[data-testid="error"]` 顯示 `store.error`。
  - `src/views/SettingsView.vue`(393 行):不用 router、不用 pinia;`onMounted` 平行讀 `getSettings`、`getUsage`、`getIndexStatus`(索引工作執行中每 2 秒輪詢);單一 `error` ref 顯示在 `h1` 之下;區塊依序為 Gemini 金鑰、模型、單價(`v-if="settings"`)、用量(`v-if="usage && usage.total.calls > 0"`,`data-testid="usage"`)、索引(`v-if="indexStatus"`)、知識庫位置(`v-if="settings"`);三個 `ConfirmDialog`(清除金鑰、重算預估、變更位置)放在根元素末端。
  - `src/App.vue`:`:root` token(`--ink`、`--paper`、`--bar`、`--accent`、`--muted`、`--line`),`.app-nav a` 為 `border-bottom: 3px solid transparent`、`.is-current` 換成 `--accent` 並 600 字重;全域 `button` 有 1px `--muted` 框線;`:focus-visible` 為墨色 2px 外框。
  - 頂列(`App.vue`):`header.app-header` 是 `display: flex; flex-wrap: wrap; column-gap: 3rem; row-gap: 0.25rem`,子元素只有 `RouterLink.app-title`(18px/700)與 `nav.app-nav`;沒有 `onMounted`、沒有呼叫任何 service。`app-shell` 主規格「導覽標示目前區段」只寫「兩者之間 SHALL 有明顯間距」,沒有寫死 3rem。
  - 版號:後端 `GET /api/v1/version` 回 `{ "version": VERSION }`(`backend/app/main.py`),`VERSION` 來自 `backend/app/version.py` 的 `runtime_version()`:讀隨附的 `_version.txt`(打包與映像建置時由 git tag 寫入,內容不含「v」,例如 `0.2.1`),讀不到或為空時回 `DEFAULT_VERSION = "0.0.0-dev"`,所以**原始碼開發模式回 `0.0.0-dev`**。前端 `src/services/api.ts` 已有 `fetchVersion(): Promise<VersionInfo>`(`request('/version')`),目前沒有任何呼叫端。
  - `tests/unit/app-shell.test.ts`、`router.test.ts` 掛載 `App`(stub `RouterView`),兩檔都沒有 mock `services/api`。
  - `src/router.ts`:`/settings` 單一路由,`meta.section = 'settings'`;無巢狀路由。只改 query 時 vue-router 沿用同一個元件實例(不重新掛載)。
  - `ImportView.vue`、`DocumentImportView.vue`(兩者結構相同):`onMounted` 以 `store.loadCategories()` 讀分類(失敗放進 `localError`);`div.target`(`v-if="scan"`)內為 `select[data-testid="category-select"]`(第一個選項 `value=""` 文字「分類」)、`input[data-testid="new-category"]`、`button.primary[data-testid="import-btn"]`(`:disabled="busy || selected.size === 0"`);`doImport()` 若 `newCategory` 非空先 `store.addCategory(name)` 再以新 id 匯入,沒有目標時 `hint = '請選擇分類'`(`p.error[data-testid="hint"]`)。`ImportView.test.ts` 有「輸入新分類 → 先建立再以新分類匯入」一條;`DocumentImportView.test.ts` 沒有對應的測試(只 mock 了 `createCategory`)。兩檔測試都以 `createAppRouter(createMemoryHistory())` + `createPinia()` 掛載,所以頁內放 `RouterLink` 不必改掛載方式。
  - 測試:`tests/unit/SettingsView.test.ts` 以 `mount(SettingsView)` 掛載,不帶 router 與 pinia,mock `services/settings`、`services/usage`、`services/indexing`;「沒有任何呼叫 → 不顯示用量區塊」斷言 `usage` 不存在。`CategoryList.test.ts` 7 條,其中 5 條測維護(第 1、3～7 條,見 D8)。`LibraryView.test.ts` 用 `[data-testid="category-1"] .name` 點選分類。`testids-preserved.test.ts` 掃 8 個檔的原始碼文字,不含 `components/`。

## Goals / Non-Goals

**Goals:**

- 資料頁左欄只剩選取;維護動作只在設定頁「分類」頁籤。
- 設定頁四個頁籤,網址可分享、可上一頁;鍵盤與螢幕報讀可用。
- 切頁籤不遺失未儲存的輸入、不重複讀取、不中斷索引輪詢。
- 匯入頁只選既有分類,並指路到設定頁。
- 頂列產品名與導覽拉開距離,產品名旁顯示執行中的版號,取不到時安靜退場。

**Non-Goals:**

- 不改 `src/stores/`、`src/services/`、`src/router.ts`、後端與 API。`App.vue` 只動頂列(D9)。
- 不把設定頁各頁籤拆成子路由或各自的 view 元件檔(D3)。
- 不改匯入頁除了分類選擇處以外的任何部分(讀取、勾選、結果列、麵包屑);不改 `ConfirmDialog`、不改分類清單「目前選取」的底色(`#eaf2ff`,現況照舊)。
- 不加 e2e 框架;真瀏覽器檢查由驗證者以截圖與 Chrome 量測做(tasks 第 6 組)。

## Decisions

### D1. 把 `CategoryList` 拆成「選取」與「維護」兩個元件

- `components/CategoryList.vue` 縮減為只選取:props `selectedId: number | null`,emit `select`;模板保留 `nav.categories > ul`、`li` 的 `selected` class、`category-all`、`` :data-testid="`category-${category.id}`" ``、`button.name`(含 `span.count`,`item_count > 0` 才顯示)。移除 `showError` prop、改名與刪除相關狀態、`form.add`、`ConfirmDialog`、`p.error`、`useLibraryStore` 以外的 import。
- 新增 `components/CategoryManager.vue`(分類維護):無 props、無 emit;`onMounted` 呼叫 `store.load()`;每列顯示分類名(`span.name`)與項目數,以及「改名」「刪除」;下方 `form.add` 新增;`p.error[data-testid="error"]` 顯示 `store.error`(永遠顯示,不需 `showError`);刪除經 `ConfirmDialog`。新增、改名、刪除的邏輯與現行 `CategoryList` 相同(`trim`、空白不送、成功才清空輸入或結束改名、`Enter` 送出、`Esc` 取消改名)。不顯示「全部」。
- 替代方案:在 `CategoryList` 加 `mode: 'select' | 'manage'` prop。不採用:兩種用途沒有共同的互動,一個元件兩套模板只是把分支藏起來;拆開後資料頁的元件裡**不存在**維護程式碼,「資料頁沒有維護動作」可以由原始碼層面保證。
- 刪除目前選取的分類:`CategoryManager` 不 emit;`store.removeCategory` 已把 `currentCategoryId` 設回 `null`。資料頁的篩選以網址為準,見「待決與預設」5。
- `CategoryManager` 用 `store.load()` 而不是 `store.loadCategories()`:前者已有「讀取錯誤放進 `store.error`」的處理,後者會把例外丟給呼叫端;代價是多讀一次目前篩選的項目清單(本機後端,可忽略)。不為此改 store。

### D2. 資料頁左欄

- `aside` 內:`<CategoryList :selected-id="store.currentCategoryId" @select="select" />`(拿掉 `:show-error`),其下 `<RouterLink :to="{ path: '/settings', query: { tab: 'categories' } }" class="manage-link" data-testid="manage-categories-link">管理分類</RouterLink>`。`href` 必為 `/settings?tab=categories`。
- 樣式:`.manage-link` 用 `var(--muted)` 文字、底線、`font-size: 14px`、上方留 `0.5rem`;MUST NOT 用 `--accent`(視覺基準)。
- 其餘(標題列、`?category=` 同步、錯誤顯示、索引標記)不動。

### D3. 設定頁頁籤:同一個 view、`v-show` 切換、狀態由 `route.query.tab` 推導

- `SettingsView.vue` 加 `useRoute()`、`useRouter()`;常數
  `const TABS = [{ id: 'categories', label: '分類' }, { id: 'ai', label: 'AI 服務' }, { id: 'usage', label: '用量' }, { id: 'kb', label: '知識庫' }] as const`;
  `active = computed(() => { const raw = route.query.tab; const v = Array.isArray(raw) ? raw[0] : raw; return TABS.some(t => t.id === v) ? v : 'categories' })`。
- 四個 `tabpanel` 都渲染,以 `v-show="active === '<id>'"` 切換。選 `v-show` 而非 `v-if` 的理由:(1) 切頁籤保留未儲存輸入(`keyInput`、`textModel`、`prices`、`kbDirInput`、改名草稿等)不需要另存狀態;(2) 只改 query 時元件實例不重建,`onMounted` 的三個讀取只做一次,符合「切換不重新讀取」;(3) 索引輪詢不因切走而停。替代方案 `v-if`+把草稿上提到 store/元件外:多一層狀態同步,沒有得到任何好處。替代方案子路由(`/settings/ai`):要改 `router.ts`、`app-shell` 的路由數守門與區段表,超出定案的 `?tab=` 設計。
- 切換:`select(id)`:`if (id === active.value) return; void router.push({ path: '/settings', query: { tab: id } })`。一律 `push`(含方向鍵),所以上一頁會逐一退回走過的頁籤。無效或缺少的 `tab` **不改寫網址**(不 `replace`),只是顯示「分類」。
- 版面順序:`h1[data-testid="page-title"]` → `p.error[data-testid="error"]`(現行的頁面層錯誤,位置不變,因此在頁籤列之上、任何頁籤都看得到)→ `div[role="tablist"]` → 四個 panel → 三個 `ConfirmDialog`(仍在根元素末端,不放進 panel,避免被 `display:none` 藏住)。
- 各 panel 內容(既有模板整段搬入,`data-testid` 與 `v-if` 條件原樣保留):
  - `categories`:`<CategoryManager />`。
  - `ai`:`<template v-if="settings">` 內的金鑰、模型、單價三個 `section`。
  - `usage`:現行 `section[data-testid="usage"]`(條件不變:`usage && usage.total.calls > 0`);另加 `<p v-if="usage && usage.total.calls === 0" class="empty" data-testid="usage-empty">尚無用量紀錄。使用問答或建立索引後,這裡會列出呼叫次數與費用。</p>`。
  - `kb`:索引 `section`(`v-if="indexStatus"`)與知識庫位置 `section`(`v-if="settings"`)。
- 分類 panel 的錯誤(`store.error`)由 `CategoryManager` 自己顯示,所以設定頁可能同時有兩個 `data-testid="error"`(頁面層與分類 panel 內);測試以 `[data-testid="panel-categories"] [data-testid="error"]` 區分。

### D4. WAI-ARIA tabs 標記與鍵盤

- `div.tabs[role="tablist"][aria-label="設定分類"][data-testid="settings-tabs"]`,內含四個 `button[type="button"][role="tab"]`:`:id="`tab-${t.id}`"`、`:data-testid="`tab-${t.id}`"`、`:aria-selected="active === t.id ? 'true' : 'false'"`、`:aria-controls="`panel-${t.id}`"`、`:tabindex="active === t.id ? 0 : -1"`、`@click="select(t.id)"`、`@keydown="onTabKeydown($event, i)"`。
- 每個 panel:`div[role="tabpanel"]`、`:id="`panel-${t.id}`"`、`:data-testid="`panel-${t.id}`"`、`:aria-labelledby="`tab-${t.id}`"`、`tabindex="0"`(APG:panel 第一個內容不可聚焦時讓 panel 可聚焦)。四個 panel 各自寫在模板上(內容不同,不用 `v-for`);`id`/`data-testid` 寫成靜態字面值(例如 `id="panel-ai" data-testid="panel-ai"`),讓守門能逐字比對。
- `onTabKeydown(e, i)`:`ArrowRight` → `(i+1) % 4`;`ArrowLeft` → `(i+3) % 4`;`Home` → 0;`End` → 3;其他鍵不處理(不 `preventDefault`)。處理的鍵 `preventDefault()`,呼叫 `select(TABS[n].id)`,再 `await nextTick()` 後 `tabRefs[n].focus()`(以 template ref 陣列取得按鈕)。自動啟用(焦點移到哪個就選哪個),不做「方向鍵只移焦點、Enter 才選」的手動啟用:四個頁籤內容都是本地已載入的資料,切換沒有成本。
- 替代方案:引入 headless UI 套件。不採用:只為 40 行的行為新增依賴。

### D5. 頁籤樣式(沿用外殼 token)

- `.tabs { display: flex; flex-wrap: wrap; gap: 0 1.5rem; border-bottom: 1px solid var(--line); margin: 0.75rem 0 1.25rem }`。
- `.tabs [role='tab'] { padding: 0.5rem 0; border: none; border-bottom: 3px solid transparent; border-radius: 0; background: none; color: var(--ink); font-size: 15px; font-weight: 400; margin-bottom: -1px }`;`[aria-selected='true'] { border-bottom-color: var(--accent); font-weight: 600 }`。以 scoped 樣式覆寫全域 `button` 的框線。
- 焦點外框沿用全域 `:focus-visible`,MUST NOT 寫 `outline: none`。MUST NOT 有 `box-shadow`、`gradient`、頁籤底色。強調色只出現在選取中頁籤的底線(`app-shell`「視覺基準」delta)。`--accent #2F5D7C` 對白底對比約 7:1,滿足 3:1。
- `.empty { color: var(--muted) }`。
- 800px:四個頁籤文字總寬遠小於 800px;`flex-wrap: wrap` 作為保險。

### D6. `data-testid` 異動表

| 檔案 | 保留 | 新增 | 移出(搬到別的檔,名稱不變) |
|---|---|---|---|
| `components/CategoryList.vue` | `category-all`、`` `category-${category.id}` `` | — | `rename-btn`、`delete-btn`、`rename-input`、`rename-commit`、`new-category`、`add-category`、`error` → `CategoryManager.vue` |
| `components/CategoryManager.vue`(新) | — | 上一列搬來的七個,加 `` `category-${category.id}` ``(每列) | — |
| `App.vue` | 全部既有(`nav-library`、`nav-ask`、`nav-settings`) | `app-version` | — |
| `views/LibraryView.vue` | 全部既有 | `manage-categories-link` | — |
| `views/ImportView.vue` | 除 `new-category` 外全部既有 | `category-note`、`category-settings-link` | **移除** `new-category`(功能刪除,不搬) |
| `views/DocumentImportView.vue` | 除 `new-category` 外全部既有 | `category-note`、`category-settings-link` | **移除** `new-category`(功能刪除,不搬) |
| `views/SettingsView.vue` | 全部既有(含 `usage`、`error`) | `settings-tabs`、`tab-categories`、`tab-ai`、`tab-usage`、`tab-kb`、`panel-categories`、`panel-ai`、`panel-usage`、`panel-kb`、`usage-empty` | — |

- `CategoryList.vue` 不在現行 `testids-preserved` 的掃描範圍,搬移不會使它變紅;本 change 把 `CategoryList.vue`、`CategoryManager.vue` 加入守門,並把 SettingsView、LibraryView、兩個匯入頁的新識別碼加入各自清單(D8)。
- 🔴 守門清單唯一允許的**刪除**:`views/ImportView.vue` 與 `views/DocumentImportView.vue` 兩個案例裡的 `new-category`。這是功能移除的必然結果,不是改名;其他任何既有項目 MUST NOT 從清單刪除。
- `tab-*` 若用 `v-for` 綁定,原始碼中只會有 `` :data-testid="`tab-${t.id}`" `` 而不是四個字面值;守門清單照實寫這個綁定字串。`panel-*` 為靜態字面值(D4)。

### D7. 匯入頁只選既有分類

- `ImportView.vue`、`DocumentImportView.vue` 同樣處理:
  - 刪除 `newCategory` ref、`input[data-testid="new-category"]`、`doImport()` 內「先 `store.addCategory`」那段;`targetId` 只來自 `categoryId`。`useLibraryStore` 仍用於 `categories`、`loadCategories`。
  - `div.target` 之內、`select` 與匯入按鈕之後加一行小字:`<p class="category-note" data-testid="category-note">要新增分類請到<RouterLink :to="{ path: '/settings', query: { tab: 'categories' } }" data-testid="category-settings-link">設定</RouterLink></p>`(`href` 必為 `/settings?tab=categories`;文字整句為「要新增分類請到設定」)。樣式:`font-size: 13px`、`color: var(--muted)`、連結沿用墨色加底線;MUST NOT 用強調色。`.target` 已是 `flex-wrap: wrap`,提示放在 `.target` 之下單獨一行(放在 `div.target` 之後、`hint` 之前),不擠進同一列。
  - 匯入按鈕:`:disabled="busy || selected.size === 0 || store.categories.length === 0"`。分類讀取失敗(`localError` 有值)時 `categories` 為空,按鈕同樣停用,原因由既有 `error` 顯示。
  - 「有分類但沒選」:維持現行——按鈕可按,按下後不送出、`hint` 顯示「請選擇分類」(既有測試照舊)。
- 替代方案:沒有分類時把提示改成另一句(例如「還沒有分類,請先到設定新增」)。不採用:主 session 建議「提示同上」,一句話在兩種情況都成立,少一個分支與一組測試。
- 替代方案:沒有分類時隱藏整個 `.target`。不採用:使用者看不到為什麼不能匯入。

### D8. 測試配置

- **守門先行**:`testids-preserved.test.ts` 追加 `components/CategoryList.vue`、`components/CategoryManager.vue` 兩個案例,App.vue 清單加 `app-version`,LibraryView 清單加 `manage-categories-link`,SettingsView 清單加 D6 的新識別碼(`tab-*` 寫綁定字串),兩個匯入頁清單加 `category-note`、`category-settings-link` 並刪除 `new-category`。檔頭註解的「這八個檔」改成「這十個檔」。另加一個**反向**斷言案例:`views/ImportView.vue`、`views/DocumentImportView.vue`、`components/CategoryList.vue` 的原始碼 MUST NOT 含 `data-testid="new-category"`、`addCategory`(以 `not.toContain` 寫;證明功能真的移除,而不是只是沒被掃)。先跑 MUST 紅(CategoryManager 檔不存在、各檔缺新識別碼、反向案例因現行仍有 `new-category` 而紅)。
- **`CategoryManager.test.ts`(新)**:把 `CategoryList.test.ts` 的維護測試搬過來並改掛 `CategoryManager`(mock `services/api` 的 `listCategories` 回傳兩個分類,因為元件 `onMounted` 會 `store.load()`):刪除取消不呼叫、確認呼叫一次、後端原因原句顯示、新增後清空、改名送出;並加:沒有「全部」(`category-all` 不存在)、每列各有一組改名與刪除(2 個)、`Esc` 取消改名不送出、名稱空白不送出。
- **`CategoryList.test.ts`(改)**:第 1 條「「全部」沒有改名與刪除;每個分類各有一組」**改寫**為「整個元件沒有 `rename-btn`、`delete-btn`、`new-category`、`add-category`、`form`」;第 3～7 條(刪除取消、刪除確認、後端原因、新增、改名)**刪除**(已搬到 CategoryManager.test.ts);第 2 條「項目數為 0 時不顯示數字」保留;追加「點分類 emit `select` 該 id、點全部 emit `null`」。這是本 change 唯一允許改寫或刪除既有斷言的檔案,且每條都要在附註寫明去處。
- **`LibraryView.test.ts`(追加)**:左欄沒有 `rename-btn`、`delete-btn`、`new-category`、`add-category`;`manage-categories-link` 的 `href` 為 `/settings?tab=categories`、文字為「管理分類」。既有斷言不動。
- **`ImportView.test.ts`、`DocumentImportView.test.ts`**:`ImportView.test.ts` 的「輸入新分類 → 先建立再以新分類匯入」**刪除**(功能移除;附註寫明)。兩檔各追加:(a) 讀取後 `new-category` 不存在;`category-note` 文字為「要新增分類請到設定」;`category-settings-link` 的 `href` 為 `/settings?tab=categories`。(b) `listCategories` 回 `[]`、讀取並勾選一項 → `import-btn` 有 `disabled`,點它後 `importGroups`/`importDocuments` 與 `createCategory` 都沒被呼叫;`category-note` 仍在。(c) 對照組:同一情境 `listCategories` 回一個分類 → `import-btn` 沒有 `disabled`。既有「沒選分類按匯入 → 提示請選擇分類」不動(它的假資料有分類)。
- **頂列(D9)**:
  - `tests/unit/version.test.ts`(新,L1):`formatVersion('0.2.1')` → `'v0.2.1'`;`'0.0.0-dev'` → `'v0.0.0-dev'`;`'v1.0.0'` → `'v1.0.0'`;`'V1.0.0'` → `'V1.0.0'`;`' 0.2.1 '` → `'v0.2.1'`;`''`、`'   '`、`undefined`、`null`、`123` → `null`。
  - `tests/unit/app-shell.test.ts` 追加(`vi.mock('../../src/services/api', () => ({ fetchVersion: vi.fn() }))`,既有 `mountAt` 在掛載前設預設 `fetchVersion` 回 `{ version: '0.2.1' }`;既有 `it` 的斷言不改):(a) 回 `0.2.1` → `app-version` 文字為 `v0.2.1`,且它不在任何 `a` 元素內(`element.closest('a')` 為 `null`);(b) 回 `0.0.0-dev` → `v0.0.0-dev`;(c) `fetchVersion` reject `new Error('HTTP 500')` → `app-version` 不存在、`nav-library` 等三個連結仍在、整個 wrapper 文字不含「HTTP 500」;(d) 讀取未完成(`fetchVersion` 回一個永不 resolve 的 Promise)→ `app-version` 不存在、三個連結在;(e) 回 `{ version: '' }` → 不存在;(f) `fetchVersion` 只被呼叫 1 次。距離不在 jsdom 量(jsdom 不算版面),改由 6.3 真瀏覽器量。
  - `tests/unit/router.test.ts`:只加同樣的 `services/api` mock(`fetchVersion` 回 `{ version: '0.2.1' }`),避免掛 `App` 時打真的 `fetch`;斷言不動。
- **`SettingsView.test.ts`**:`mountView` 改為接受 `url`(預設 `/settings`),以 `createAppRouter(createMemoryHistory())` push 該網址、`createPinia()` 掛載,並 mock `services/api`(`listCategories` 回 `[]`、`listItems` 回 `[]`、`createCategory`/`renameCategory`/`deleteCategory`);回傳 `{ wrapper, router }` 或維持回傳 wrapper 並另給 router——實作者擇一,但**既有 `it` 內的斷言文字不改**(只改 helper 與 `w` 的取得方式所需的最小變動)。追加:
  1. 頁籤:`settings-tabs` 的 `role` 為 `tablist`;四個 `tab-*` 文字依序「分類」「AI 服務」「用量」「知識庫」,`role="tab"`,`aria-controls` 指向 `panel-*`,`panel-*` 的 `aria-labelledby` 指回。
  2. 預設與無效:`/settings`、`/settings?tab=foo` → `tab-categories` 的 `aria-selected` 為 `"true"`、`panel-categories` `isVisible()` 為真、其他三個 panel 為假;`/settings?tab=usage` → `tab-usage` 選取。
  3. 內容歸類(對照組):`?tab=ai` 時 `key-input` 可見、`rebuild` 不可見;`?tab=kb` 時 `rebuild` 可見、`key-input` 不可見;`?tab=categories` 時 `new-category` 可見、`key-input` 不可見。
  4. 點頁籤:點 `tab-kb` → `router.currentRoute.value.query.tab === 'kb'`;`await router.back()` 後(等 `flushPromises`)`tab-categories` 恢復選取。點目前已選的頁籤 → `router.push` 沒被呼叫(`vi.spyOn(router, 'push')`)。
  5. 鍵盤(`mount(..., { attachTo: document.body })`,測完 `unmount`):在 `tab-categories` 觸發 `keydown` `ArrowRight` → `query.tab === 'ai'` 且 `document.activeElement` 是 `tab-ai`;`ArrowLeft` 從 `categories` → `kb`;`End` → `kb`、`Home` → `categories`。`tabindex`:選取中為 `"0"`,其他三個為 `"-1"`。
  6. 保留輸入:`?tab=ai`,`text-model` 設為 `gemini-x`,點 `tab-usage` 再點 `tab-ai` → `text-model` 值仍為 `gemini-x`;`getSettings` 只被呼叫 1 次、`patchSettings` 沒被呼叫。
  7. 用量空狀態:`calls: 0` → `usage-empty` 文字為字面值「尚無用量紀錄。使用問答或建立索引後,這裡會列出呼叫次數與費用。」且 `usage` 不存在;`calls > 0` → `usage-empty` 不存在(對照組)。
  8. 錯誤位置:`getUsage` reject `new Error('HTTP 500')`,位在 `/settings` → 頁面層 `error`(根元素的直接子元素那個)文字為「HTTP 500」、可見,且在 `settings-tabs` 之前(`compareDocumentPosition` 含 `DOCUMENT_POSITION_FOLLOWING`)。
  9. 分類 panel:`listCategories` 回一個分類時 `panel-categories` 內有該列的 `rename-btn`;`deleteCategory` reject 原因後,`[data-testid="panel-categories"] [data-testid="error"]` 顯示原句。
- 每組新增測試先對**現行**元件跑一次 MUST 紅,記下;再改元件。
- `isVisible()`:`v-show` 寫的是行內 `display: none`,`@vue/test-utils` 的 `isVisible()` 可判讀;若實測判讀失敗,改斷言 `element.style.display === 'none'`,附註寫明。

### D9. 頂列:產品名與導覽的距離、版號

- 結構:`header.app-header` 的第一個子元素改為 `div.app-brand`(`display: flex; align-items: baseline; gap: 0.5rem`),內含原 `RouterLink.app-title`(不變)與 `<span v-if="version" class="app-version" data-testid="app-version">{{ version }}</span>`;第二個子元素仍是 `nav.app-nav`(不變)。版號放在 `RouterLink` 之外,所以不是連結,點產品名仍回 `/`。
- 距離:`.app-header { column-gap: 4.5rem }`(`row-gap` 不變)。`column-gap` 只作用在同一列相鄰項目之間,換行後第二列的 `nav` 從列首開始,不會多出縮排——符合「換行時不受影響」,不需 media query。距離量的是 `.app-brand`(含版號)右緣到 `nav` 左緣;版號因此不會吃掉導覽前的空白。
- 版號字串:新增純函式 `src/utils/version.ts` 的 `formatVersion(raw: unknown): string | null`:非字串或 `trim()` 後為空 → `null`;以 `v`/`V` 開頭 → 原樣(trim 後);其他 → `'v' + trimmed`。開發模式的 `0.0.0-dev` **照規則顯示為「v0.0.0-dev」**,不特別改寫成「開發版」:字串本身已說明是開發建置,少一個分支,也不會讓「把開發建置誤當正式版」的情況被文字遮掉。
- 讀取:`App.vue` 的 `<script setup>` 加 `const version = ref<string | null>(null)`、`onMounted(async () => { try { version.value = formatVersion((await fetchVersion()).version) } catch { version.value = null } })`。不 `await` 在任何渲染路徑上,讀取中 `version` 為 `null` → 不顯示;失敗靜默(不寫 `console.error`、不顯示錯誤),只讀一次、不重試、不輪詢。`App.vue` 是元件,依 AGENTS.md 經 `services/` 呼叫後端,符合分層;`utils/version.ts` 不 import services。
- 樣式:`.app-version { font-size: 12px; color: var(--ink); font-weight: 400 }`。🔸**偏離主 session 建議的 muted 色**:`--muted #66737D` 對頂列底 `#F3F5F7` 的對比實算為 4.45:1,低於 `app-shell`「鍵盤焦點與對比」要求頂列文字至少 4.5:1;調色盤是固定的(「視覺基準」),不能另加較深的灰,所以改用墨色(13.41:1)並以小字級(12px 對產品名 18px/700)區分層次。若使用者仍要灰色,需同時修改對比或調色盤規格,屬另一個決定。
- 替代方案:版號放頁尾或設定頁。不採用:使用者指定在產品標題旁。替代方案:建置時把版號注入前端(`import.meta.env`)。不採用:前端建置與後端打包的版號可能不同步,執行中的後端才是「目前執行的版號」,且後端已有端點。

## Risks / Trade-offs

- [設定頁同時有兩個 `data-testid="error"`] → 既有測試用 `w.get('[data-testid="error"]')` 取第一個;頁面層的在前(D3 版面順序),且分類 panel 的只在 `store.error` 非空時渲染。新測試一律以 panel 範圍選取。
- [`v-show` 讓四個 panel 都在 DOM,既有測試對隱藏 panel 內的按鈕 `trigger` 仍會成功] → 既有測試因此不需改斷言,但它們不證明「在正確的頁籤」;歸類由 D8 第 3 條的可見性對照組負責。
- [方向鍵一律 `push`,連按會堆多筆瀏覽紀錄] → 接受:符合「上一頁可切回」的定案;四個頁籤,實際累積有限。
- [資料頁的篩選以網址為準:在設定頁刪掉資料頁正在篩選的分類後,用瀏覽器上一頁回到 `/?category=<已刪 id>`] → 沿用現行「找不到分類」的行為(標題「資料」、以該 id 讀項目);從頂列「資料」回去則是 `/`。見「待決與預設」5。
- [`CategoryManager` 掛載時呼叫 `store.load()`,會覆寫 `store.currentCategoryId` 下的 `items`] → `items` 讀的是同一個 `currentCategoryId`,內容一致;資料頁 `onMounted` 本來也會重讀。
- [匯入頁不能當場建分類,第一次使用者要先到設定頁] → 由提示連結一鍵前往;BREAKING 寫在 proposal。從設定頁回到匯入頁要重新讀取來源(匯入頁沒有保存路徑),屬已知的操作成本,不在本 change 處理。
- [SettingsView 測試改以路由與 pinia 掛載] → helper 變動;以「既有 `it` 內斷言文字不變、通過數不減」把關(tasks 5.1、6.1 以 `git diff` 判讀)。

## 待決與預設

以下為主 session 未明定、本文件直接採用的預設;實作者照做,有異議停下回報。

1. **切頁籤是否保留未儲存的輸入**:保留(`v-show`,D3)。離開設定頁(換路由)則與現行相同,不保留、不提示。
2. **無效或缺少 `?tab=` 是否改寫網址**:不改寫,只顯示「分類」;避免多一筆紀錄或與上一頁互相干擾。
3. **方向鍵的啟用方式與歷史紀錄**:自動啟用,每次切換都 `push`;點目前頁籤不 `push`。另支援 `Home`/`End`(APG 建議)。
4. **讀取中或讀取失敗時頁籤內容**:「AI 服務」「知識庫」維持現行 `v-if`(資料到之前不顯示該區塊),失敗原因由頁籤列之上的頁面層錯誤說明;不另加「讀取中」字樣(本機後端,讀取是毫秒級)。「用量」只在讀到 `calls === 0` 時顯示空狀態句。
5. **刪除資料頁正在篩選的分類**:不額外處理;資料頁以網址為準,沿用「找不到分類 → 標題『資料』」的既有行為。
6. **「全部」是否顯示總筆數**:不加(現況沒有;「含筆數」指各分類的數字,維持 `item_count > 0` 才顯示)。
7. **「管理分類」連結位置與樣式**:左欄分類清單正下方,`--muted` 色帶底線的文字連結,不做成按鈕、不用強調色。
8. **設定頁「分類」頁籤是否顯示「全部」**:不顯示(它不是分類,不能維護)。
9. **各頁籤是否加 `h2` 標題**:「AI 服務」「知識庫」沿用既有各區塊 `h2`;「分類」頁籤不加 `h2`(頁籤文字已說明);「用量」沿用既有 `h2`「用量」只在有資料時出現,空狀態只有說明句。
10. **用量空狀態文字**:「尚無用量紀錄。使用問答或建立索引後,這裡會列出呼叫次數與費用。」
11. **設定頁 `max-width: 52rem`**:不變。
12. **匯入頁沒有任何分類時**:匯入按鈕停用,提示與有分類時相同(「要新增分類請到設定」＋連結),不另寫一句(D7)。分類讀取失敗視同沒有分類(按鈕停用),原因由既有錯誤列顯示。
13. **匯入頁提示連結是否開新分頁**:不開,同一分頁以路由前往;匯入頁的讀取結果不保留(現況如此)。
14. **匯入頁分類下拉的「分類」預設選項**:保留(`value=""`),有分類但未選時沿用「請選擇分類」提示,不自動選第一個分類,避免誤匯入。
15. **頂列距離**:`column-gap` 由 3rem 改 4.5rem,量測對象是「產品名＋版號」區塊到導覽;窄視窗換行行為不變(D9)。
16. **版號讀取中與取不到**:都不顯示、不報錯、不重試;回報為空字串也不顯示(D9)。
17. **版號前綴與開發模式**:一律前加「v」(已帶 v/V 不重複);開發模式回 `0.0.0-dev`,顯示「v0.0.0-dev」,不改寫成「開發版」(D9)。
18. **版號顏色**:用墨色小字而非 muted 灰(muted 對頂列底只有 4.45:1,不達頂列文字 4.5:1 的規格,D9)。
