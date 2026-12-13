# Design:概念圖獨立成區段

## Context

動機見 proposal.md「Why」。現況(v0.4.0,knowledge-graph 已歸檔):

- 路由 `frontend/src/router.ts` 每條宣告 `meta.section`(`'library' | 'ask' | 'settings'`),頂列 `App.vue` 依它標示目前區段;概念圖頁 `/categories/:id/graph`(name `concept-graph`)屬「資料」。
- 概念圖的匯入、取代、開啟、刪除都在 `components/CategoryManager.vue`(設定頁「分類」頁籤的每一列);資料頁 `LibraryView.vue` 只在選到 `has_graph` 的分類時顯示「概念圖」(`concept-graph-link`)。
- 後端 `app/routers/graph.py`(prefix `/categories`)有 `GET/PUT/DELETE /{id}/graph`;邏輯在 `app/services/graph/store.py`(讀取為唯讀、寫入只經 `kb_files` 的原語並在 `kb_lock()` 內)。沒有「列出所有概念圖」的端點,前端只能從 `Category.has_graph` 知道哪些分類有圖。
- `components/Breadcrumb.vue` 固定是「資料 › <子頁名>」;`categoryId` 參數讓概念圖頁的「資料」回到該分類清單。
- 守門:`frontend/tests/unit/testids-preserved.test.ts`(讀原始碼,確保 testid 只增不減)、`frontend/tests/unit/app-shell.test.ts`(每條路由宣告合法區段、各路由的區段與版面)、`backend/tests/unit/test_kb_write_gate.py`(掃描寫入呼叫)。打包版冒煙 `scripts/smoke_windows.ps1` 已有概念圖匯入再讀回(失敗碼 13、`[SMOKE-DATA]`)。

## Goals / Non-Goals

**Goals:**

- 概念圖有自己的區段與首頁,任何時候都能從頂列進入,看得到所有分類的概念圖。
- 匯入走一個與匯入錄音、匯入文件同型的頁面,在頁內選分類。
- 既有連結(`/categories/<id>/graph`、帶 `?concept=`)不斷。

**Non-Goals:**

- 同一分類多張圖、跨分類合併圖、圖的編輯。
- 改檔案格式、檔案位置、既有三個概念圖端點(`PUT/GET/DELETE /api/v1/categories/{id}/graph`)的契約。
- 改概念圖檢視頁的圖、清單、卡片與出處行為(沿用 `concept-graph-viewer` 主規格)。
- 在列表顯示「對不上」統計(需要逐張查項目、成本高;匯入結果與檢視頁已有)。

## Decisions

### D1 區段與導覽

- `Section` 型別改為 `'library' | 'ask' | 'graph' | 'settings'`。
- `App.vue` 導覽依序「資料」(`/`)「問答」(`/ask`)「概念圖」(`/graphs`,`data-testid="nav-graph"`)「設定」(`/settings`);標示方式沿用(`is-current` 底線＋`aria-current="true"`)。
- 屬於 `graph`:概念圖首頁 `/graphs`、概念圖頁 `/graphs/:id`、舊網址轉址紀錄 `/categories/:id/graph`。
- **匯入知識圖譜頁 `/import/graph` 屬於「資料」**。理由:(1) 使用者原話「匯入知識圖譜應與匯入資料類似,應歸於資料層級」;(2) 另兩個匯入頁都在資料區段,同型頁面同區段,頂列標示一致;(3) 匯入是「把東西放進知識庫」,與資料頁的三個匯入入口並排。代價:從概念圖首頁按「匯入知識圖譜」或「重新匯入」時,頂列標示會從「概念圖」跳到「資料」;以匯入結果的「檢視概念圖」連結把使用者帶回概念圖區段。替代方案「屬於概念圖」被否決:會出現三個匯入頁兩種區段,且資料頁的三個並排入口裡有一個會跳到別的區段。

### D2 路由表(`router.ts`)

| 路徑 | name | 元件 | section |
|---|---|---|---|
| `/graphs` | `graphs` | `views/GraphsView.vue`(新) | `graph` |
| `/graphs/:id` | `concept-graph`(沿用名稱) | `views/ConceptGraphView.vue` | `graph` |
| `/import/graph` | `import-graph` | `views/GraphImportView.vue`(新) | `library` |
| `/categories/:id/graph` | (無) | 轉址 | `graph` |

- 轉址:`redirect: (to) => ({ path: \`/graphs/${String(to.params.id)}\`, query: to.query })`,保留 `?concept=` 等查詢參數;轉址紀錄也宣告 `meta.section`,讓「每條路由都有宣告」的測試不必為轉址開例外。
- 參數名維持 `:id`(`ConceptGraphView` 讀 `route.params.id` 不變)。其他路由不動。

### D3 列表端點契約(跨前後端,兩側以此為準)

**`GET /api/v1/graphs/`**(結尾斜線與 `/categories/`、`/items/` 一致)→ 200 `GraphSummary[]`:

```
GraphSummary {
  category_id: int
  category_name: str
  status: "ok" | "error"
  error: str | null        // status=error 時的原因,否則 null
  title: str | null        // status=error 時 null
  concepts: int | null     // status=error 時 null
  relations: int | null    // status=error 時 null
  groups: int | null       // status=error 時 null
  updated_at: str | null   // 檔案修改時間,ISO 8601 帶時區(UTC);讀不到檔案資訊時 null
}
```

- 只列「分類資料夾內有 `.pkb-graph.json`(是檔案)」的分類;順序與分類清單相同(`name_key`、`id`)。
- 每張圖:先取檔案修改時間,再讀位元組並以既有 `parse_concept_graph` 驗證;成功 → `ok` 與標題、三個數;讀檔 `OSError` → `error`,原因「概念圖檔無法讀取:<strerror>」;驗證失敗 → `error`,原因「概念圖檔無法讀取:<驗證原因>」(與 `GET /categories/{id}/graph` 對同一檔的訊息相同,沿用 `_load` 的字串)。檢查存在後到讀取前檔案消失(`FileNotFoundError`)→ 該分類不列。**任何一張的錯誤 MUST NOT 讓整個回應失敗**。
- 知識庫位置設定無效(`KbLocationError`)→ 整個端點 503 帶原因(沿用 `to_http`)。理由:列表的唯一資料來源就是知識庫資料夾;回空陣列會讓首頁顯示「還沒有任何概念圖」而誤導,顯示原因較誠實。這與分類清單「視為沒有概念圖」不同,因為分類清單的主資料在資料庫。
- 不做出處對應(不查項目),不回傳 `unmatched`、`sources`;只讀不寫、不取 `kb_lock()`(與 `read_graph` 一致),不影響寫入掃描守門。
- 實作位置:schema `GraphSummary` 加在 `app/schemas/graph.py`;服務 `store.list_graphs(db) -> list[GraphSummary]` 加在 `app/services/graph/store.py`(檔案 I/O 放進 `asyncio.to_thread`);HTTP 在 `app/routers/graph.py` 新增第二個 `APIRouter(prefix="/graphs", tags=["graph"])`(變數名 `graphs_router`),由 `app/routers/__init__.py` 掛上。
- 前端 `services/graph.ts`:`export interface GraphSummary`(欄位逐字對應)與 `listGraphs(): Promise<GraphSummary[]>`(`request('/graphs/')`)。

### D4 概念圖首頁 `GraphsView.vue`(`/graphs`)

- 頁首:一級標題「概念圖」;說明句(`page-desc`)「每個分類可以有一張概念圖,匯入時選擇分類」;標題列右側(緊接標題,與資料頁標題列同樣不推到最右)「匯入知識圖譜」(`a.button`,`data-testid="graphs-import-link"`,連 `/import/graph`)。
- 掛載時呼叫 `listGraphs()` 與 `store.loadCategories()`(後者失敗不影響列表)。載入中 `graphs-loading`「載入中…」;端點失敗 → `error` 顯示後端原因,不顯示空狀態。
- 空陣列 → `graphs-empty`:「還沒有任何概念圖。」與按鈕樣式連結「匯入知識圖譜」(`graphs-empty-import`,連 `/import/graph`)。
- 有資料 → 表格(`graphs-table`,外包一層 `overflow-x: auto` 讓 800px 時只有表格本身捲動),欄:分類、標題、概念、關係、更新時間、動作。每列 `graph-row-<category_id>`:
  - `ok`:標題(沒有則「(沒有標題)」)、概念數、關係數、更新時間以本地 `YYYY-MM-DD HH:mm` 顯示(重用 `utils/conversation.ts` 的 `formatTurnTime`,`null` 顯示「—」);動作「檢視」(`graph-view-<id>`,連 `/graphs/<id>`)、「重新匯入」(`graph-reimport-<id>`,連 `/import/graph?category=<id>`)、「刪除」(`graph-delete-<id>`)。
  - `error`:標題欄改顯示原因(`graph-status-<id>`,錯誤色),數字欄「—」;動作只有「重新匯入」與「刪除」(沒有「檢視」)。
- 刪除:`ConfirmDialog`,`target` 為「刪除分類「X」的概念圖?」、`confirm-label`「刪除」;確認 → `deleteGraph(id)` → 成功後重讀列表與 `store.loadCategories()`;失敗 → `error` 顯示後端原因;取消不送。
- 「重新匯入」不在首頁確認:到匯入頁後因該分類已有圖,送出前一定經過取代確認(D6),確認只發生在一處。
- 不使用強調色以外的新顏色;不使用關係種類色。

### D5 概念圖頁(`ConceptGraphView.vue`)的變更

- 麵包屑:「概念圖 › <分類名>」;「概念圖」連 `/graphs`。分類名未知(分類不存在、分類清單尚未載入或讀取失敗)時目前項為「檢視」。理由:在概念圖區段,分類就是這一頁的身分(一級標題也含分類名);`app-shell`「子頁麵包屑不顯示分類名」的規則是為資料區段(分類在標題選單)訂的,不延伸到這裡。原本「資料」回到該分類清單的行為隨之移除;要回分類清單改用頂列「資料」。
- `Breadcrumb.vue` 加選用參數 `root?: 'library' | 'graphs'`(預設 `'library'`,既有呼叫不變)。`'graphs'` 時根連結文字「概念圖」、目的 `/graphs`、`data-testid="breadcrumb-graphs"`,忽略 `categoryId`;`'library'` 時維持原文字、目的與 `breadcrumb-library`。
- 切換分類:一級標題下方(標題小字之後)一個 `<select aria-label="切換分類" data-testid="graph-switch">`。選項 = 分類清單中 `has_graph` 為真的分類,再加上目前分類(若不在其中且名稱已知),依分類清單順序,值為分類 id,目前分類為選取值。選項少於 2 個時不顯示。選了另一個 → `router.push('/graphs/<id>')`(新增瀏覽紀錄、不帶 `concept`)。載入中、沒有概念圖、載入失敗時也照上述規則顯示,讓使用者能直接切走。
- 參數變動重載:`watch(() => route.params.id)` → 清空頁內「上一個」歷史並重新 `load()`(同一元件實例在 `/graphs/1` → `/graphs/2` 時不會重新掛載)。
- 沒有概念圖:文字「這個分類還沒有概念圖。」不變;`graph-import-link` 文字改「匯入知識圖譜」,連 `/import/graph?category=<id>`。
- 其他(三欄、搜尋、中心、`concept` 參數以 replace 同步、卡片、出處)不動。`layout` 不改為 `fill`。

### D6 匯入知識圖譜頁 `GraphImportView.vue`(`/import/graph`)

- 頁首:`Breadcrumb current="匯入知識圖譜"`(根為「資料」,回到資料頁目前選的分類,與其他匯入頁一致);一級標題「匯入知識圖譜」(`page-title`);說明句「選擇概念圖檔(.json)並指定分類;每個分類一張概念圖,再次匯入會取代原本的」(`page-desc`)。
- 檔案:看得見的 `<input type="file" accept=".json,application/json" data-testid="graph-file-input">`。
- 分類:`<select data-testid="category-select">`,第一個選項「分類」(值 `''`),其後依分類清單順序列出既有分類;已有概念圖的分類選項文字為「<名稱>(已有概念圖)」。沒有任何分類時 `select` 停用。網址 `?category=<id>` 對應到既有分類時預選它,否則不預選。下方小字 `category-note`「要新增分類請到設定」,其中「設定」為 `category-settings-link`(連 `/settings?tab=categories`),一律顯示。MUST NOT 有新增分類的輸入框。
- 「匯入」(`import-btn`,主要按鈕):沒選檔、沒選分類、沒有分類、或送出中時停用;送出中文字「匯入中…」。
- 按下:選的分類 `has_graph` 為真 → `ConfirmDialog`「取代分類「X」的概念圖?原本的概念圖會被覆蓋。」(確認鈕「取代」),確認才 `importGraph(id, file, true)`,取消不送;否則直接 `importGraph(id, file, false)`。後端回 409(例如別處剛匯入)或其他錯誤 → `error` 顯示後端原因。
- 成功:`graph-result`「已匯入到「X」:N 個概念、M 個關係、G 個群組」;有對不上時同一段接「。其中 a 個概念、b 個關係的出處在這個分類找不到對應項目(來源:x、y)」(句型沿用 knowledge-graph D8);其後連結「檢視概念圖」(`graph-view-link`,連 `/graphs/<id>`)。成功後 `store.loadCategories()`,使選單的「(已有概念圖)」與 `has_graph` 更新(同檔再按匯入會先確認)。
- `has_graph` 來源:掛載時 `store.loadCategories()` 讀到的分類清單。

### D7 資料頁(`LibraryView.vue`)

- 標題列順序:分類名、筆數、「匯入錄音」「匯入文件」「匯入知識圖譜」(`import-graph-link`;選了分類時連 `/import/graph?category=<id>`,選「全部」時連 `/import/graph`),再接(條件成立時)「概念圖」。
- 「概念圖」(`concept-graph-link`)**保留**,條件不變(選到 `has_graph` 的分類),目的改 `/graphs/<id>`。理由:從某分類的清單一鍵看它的圖仍有用,且不再是唯一入口(頂列已有「概念圖」),原本的問題(「全部」時看不到)由頂列解決;移除反而讓既有使用路徑多一步。

### D8 設定頁與刪除分類

- `CategoryManager.vue` 移除:概念圖的四個按鈕/連結、隱藏檔案輸入、匯入結果與錯誤、取代與刪除概念圖的兩個確認對話框,以及對 `services/graph` 的 import。分類的新增、改名、刪除與其確認不動。
- 後端 `app/services/library/categories.py` 擋下刪除的原因改為「分類「X」有概念圖,請先到「概念圖」頁刪除概念圖」(仍是 `ConflictError` → 409,檢查順序不變)。設定頁照常把後端原因顯示在「分類」頁籤內。

### D9 `data-testid` 清單(`testids-preserved.test.ts` 依此改)

- **保留(位置不變)**:`App.vue` 全部;`LibraryView.vue` 全部(`concept-graph-link` 目的改變);`ConceptGraphView.vue` 的 `graph-heading`、`graph-title`、`graph-loading`、`graph-empty`、`graph-import-link`(文字與目的改變)、`graph-error`、`graph-layout`、`graph-back`;`Breadcrumb.vue` 的 `breadcrumb`、`breadcrumb-library`、`breadcrumb-current`;`CategoryManager.vue` 的分類維護 testid(`add-category`、`delete-btn`、`error`、`new-category`、`rename-btn`、`rename-commit`、`rename-input`、`category-${category.id}`)。
- **自 `CategoryManager.vue` 移除**(功能搬家):`graph-file-input` → 移到 `GraphImportView.vue`;`graph-reimport-${id}`、`graph-delete-${id}` → 移到 `GraphsView.vue`(以 `category_id` 為 id);`graph-result-${id}` → `GraphImportView.vue` 的 `graph-result`(不帶 id);`graph-open-${id}` → 由 `GraphsView.vue` 的 `graph-view-${id}` 取代;`graph-import-${id}`、`graph-error-${id}` → 不再存在(匯入頁用 `import-btn`、`error`)。
- **新增**:`App.vue` `nav-graph`;`LibraryView.vue` `import-graph-link`;`Breadcrumb.vue` `breadcrumb-graphs`;`ConceptGraphView.vue` `graph-switch`;`GraphsView.vue` `graphs-import-link`、`graphs-loading`、`graphs-empty`、`graphs-empty-import`、`graphs-table`、`error`、`graph-row-${id}`、`graph-view-${id}`、`graph-reimport-${id}`、`graph-delete-${id}`、`graph-status-${id}`;`GraphImportView.vue` `page-title`、`page-desc`、`graph-file-input`、`category-select`、`category-note`、`category-settings-link`、`import-btn`、`graph-result`、`graph-view-link`、`error`。
- 守門改法:`CategoryManager.vue` 的清單拿掉上述七個概念圖 testid(唯一允許的刪減);加入 `GraphsView.vue`、`GraphImportView.vue`、`ConceptGraphView.vue`、`Breadcrumb.vue` 四個條目;`App.vue`、`LibraryView.vue` 只追加。反向案例追加:`CategoryManager.vue` 原始碼 MUST NOT 含 `importGraph`、`deleteGraph`、`graph-file-input`(證明是真的移除);`GraphImportView.vue` 加進既有「沒有 `new-category` 與 `addCategory`」的迴圈。

### D10 打包版冒煙

`scripts/smoke_windows.ps1` 在既有概念圖段(匯入、讀回、`has_graph`、409)之後:`GET <base>/api/v1/graphs/`,要求 200,且結果(以 `@(...)` 包成陣列,避免單筆被 PowerShell 展開)中 `category_id` 等於冒煙建立的分類那一筆的 `status` 為 `ok`、`concepts` 2、`relations` 1、`groups` 0、`category_name` 與建立時相同;任一不符 → `New-SmokeError 13`,訊息以 `[SMOKE-DATA]` 開頭並含 `concept graph list`;通過印 `[SMOKE-DATA] ok: concept graph list reads the imported graph back`。內容維持 ASCII。理由:新端點是新的路由與新的檔案讀取路徑,打包版缺路由或凍結後讀檔出錯只有在執行檔上才看得到(AGENTS.md 硬約束),且要「建立再讀回」。

### D11 平行分工與契約

- 後端線只動 `backend/app/**`、`backend/tests/unit/**`、`scripts/smoke_windows.ps1`;前端線只動 `frontend/src/**`、`frontend/tests/unit/**`。契約以 D3 逐字為準;任何一線認為要改,停下回報,不自行改。
- 前端線測試以假的 `listGraphs` 回應進行,不需要等後端。

## Risks / Trade-offs

- [舊網址轉址依賴前端路由] 書籤若是打包版的 `/categories/<id>/graph`,後端兼當靜態站台時須把未知路徑回 `index.html`(現況已如此,`/categories/<id>/graph` 本來就是前端路由)→ 打包版冒煙不涵蓋前端路由;在 dev 環境以真瀏覽器驗轉址(tasks 第 5 組)。
- [匯入頁屬資料區段,從概念圖首頁過來時頂列標示跳到「資料」] → 結果區提供「檢視概念圖」回到概念圖區段;已在 D1 說明取捨。
- [列表每次都完整解析每張圖] 圖大小有上限(既有 `MAX_GRAPH_BYTES`)、張數 = 分類數,個人規模可接受;未量測,列為未驗風險。
- [`has_graph` 與列表不同步] 首頁用列表端點、檢視頁切換用分類清單的 `has_graph`;壞掉的圖在分類清單仍是 `has_graph: true`,切換過去會顯示讀取原因,不會壞頁。
- [移除設定頁概念圖按鈕是使用者可見的變動] 使用者明確要求;刪除有圖分類的訊息改指「概念圖」頁,不會找不到路。
- [匯入頁的 `has_graph` 可能過時](另一個分頁剛匯入)→ 送 `replace=false` 時後端回 409,頁面顯示原因,原檔不變;使用者重按會因重讀後的 `has_graph` 而先確認。

## Migration Plan

- 無資料遷移、無 migration;檔案位置與格式不變,既有 `.pkb-graph.json` 直接出現在概念圖首頁。
- 回退:回到前一版即可;新端點只讀。

## Open Questions

(無)
