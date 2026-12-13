# Proposal:概念圖獨立成區段(concept-graph-section)

## Why

v0.4.0 的概念圖(knowledge-graph)上線後,使用者回饋:「更新完選資料頁籤,無法連結知識圖譜,只能從設定進入,匯入知識圖譜應與匯入資料類似,應歸於資料層級,檢視概念圖提升為功能表主項目,匯入知識圖譜應設定分類,將知識圖譜提升為各種知識圖譜的管理,而非只有中醫」。實查原因:資料頁的「概念圖」入口只在左欄選到有圖的分類時出現,預設「全部」時看不到;匯入、取代、刪除又藏在設定頁「分類」頁籤每一列。概念圖已經是「一個分類一張、可以有很多張」的東西,需要自己的入口與管理頁,匯入則應和匯入錄音、匯入文件走同一種流程。

## What Changes

- 頂列主導覽由「資料、問答、設定」改為「資料、問答、概念圖、設定」;新增區段 `graph`,概念圖首頁與概念圖檢視頁都屬於它。
- 新增**概念圖首頁** `/graphs`:列出所有有概念圖的分類(每個分類最多一張),每列顯示分類名、圖標題、概念數、關係數、更新時間,動作有「檢視」「重新匯入」「刪除」(刪除先確認);讀不到或壞掉的圖在該列顯示原因,不讓整個列表失敗;沒有任何概念圖時顯示空狀態與「匯入知識圖譜」;頁首也有「匯入知識圖譜」。
- 新增後端列表端點 `GET /api/v1/graphs/`(只讀),回傳每張概念圖的摘要與狀態。
- **BREAKING(網址)**:概念圖檢視頁搬到 `/graphs/<分類 id>`,舊網址 `/categories/<id>/graph` 轉址到新網址(保留查詢參數,既有連結不斷);麵包屑改為「概念圖 › <分類名>」;頁內可用下拉切換到其他分類的概念圖;沒有概念圖時的連結改指向新的匯入頁。
- 新增**匯入知識圖譜頁** `/import/graph`(屬於「資料」區段,與匯入錄音、匯入文件一致):選檔 → 選既有分類(小字提示到設定新增分類;沒有分類時停用)→ 該分類已有圖時先確認取代 → 顯示結果(概念/關係/群組數、對不上的筆數與來源)與「檢視概念圖」連結。可由 `?category=<id>` 預選分類;概念圖首頁的「匯入知識圖譜」與「重新匯入」都走這一頁。
- 資料頁標題列在「匯入錄音」「匯入文件」之後加「匯入知識圖譜」;選到有圖的分類時原有的「概念圖」入口保留,改指新網址。
- **BREAKING(介面)**:設定頁「分類」頁籤移除概念圖的匯入、重新匯入、開啟與刪除,只保留分類的新增、改名、刪除;刪除有概念圖的分類仍擋下,訊息改為指向「概念圖」頁刪除。
- 不變:每個分類一張圖、檔案位置與格式(`<知識庫>\<分類>\.pkb-graph.json`)、`PUT/GET/DELETE /api/v1/categories/{id}/graph`。本 change 不做同一分類多張圖。
- 打包版冒煙擴充:匯入後以新列表端點讀回該圖的摘要。

## Capabilities

### New Capabilities

- `concept-graph-library`:概念圖首頁與列表端點——列出所有分類的概念圖、每張的摘要與讀取狀態、從列表檢視、重新匯入與刪除。

### Modified Capabilities

- `app-shell`:區段增加「概念圖」;導覽四項;概念圖首頁與匯入知識圖譜頁的標題、麵包屑與說明句;概念圖頁改屬概念圖區段且麵包屑改為「概念圖 › <分類名>」;資料頁標題列多「匯入知識圖譜」、「概念圖」入口改指新網址;焦點與頂列固定的情境改為四個導覽連結。
- `concept-graph-viewer`:概念圖頁的網址、麵包屑、舊網址轉址、頁內切換分類;沒有概念圖時的連結改到匯入頁。
- `concept-graph-import`:匯入改由「匯入知識圖譜頁」進行(選檔、選分類、確認取代、結果與檢視連結);刪除改在概念圖首頁;打包版冒煙加列表讀回。
- `kb-categories`:刪除有概念圖的分類時的原因文字改指向「概念圖」頁;匯入知識圖譜頁與其他匯入頁一樣不能新增分類。
- `settings-layout`:「分類」頁籤不再收納概念圖的動作。

## Impact

- 前端:`router.ts`(新路由、轉址、`Section` 加 `graph`)、`App.vue`(第四個導覽)、`components/Breadcrumb.vue`(可指定根為「概念圖」)、`views/ConceptGraphView.vue`(新網址、切換、參數變動時重載、空狀態連結)、新增 `views/GraphsView.vue` 與 `views/GraphImportView.vue`、`views/LibraryView.vue`(新入口)、`components/CategoryManager.vue`(移除概念圖動作)、`services/graph.ts`(`listGraphs` 與 `GraphSummary`);對應測試與 `tests/unit/testids-preserved.test.ts`。
- 後端:`app/schemas/graph.py`(`GraphSummary`)、`app/services/graph/store.py`(`list_graphs`,只讀)、`app/routers/graph.py` 與 `app/routers/__init__.py`(新路由 `/graphs/`)、`app/services/library/categories.py`(擋下刪除的原因文字);對應測試。
- 腳本:`scripts/smoke_windows.ps1`(列表端點讀回)。
- 不新增依賴、不加 migration、不改檔案格式與既有三個概念圖端點的契約。
