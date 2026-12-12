## Context

動機見 proposal.md。這裡只列影響做法的現況與限制(以 `58f8ac4` 的 main 為準):

- **知識庫寫入**集中在 `backend/app/services/library/kb_files.py`:每個寫入原語進場先 `_require_inside`(目的地必須在 `kb_root()` 內);掃描式守門 `backend/tests/unit/test_kb_write_gate.py` 以 `ast` 掃 `backend/app/**/*.py` 與 `backend/__main__.py`,白名單外出現寫檔形狀(`os.replace`、`.write_bytes`、寫入模式 `open` 等)就紅。現有原語只有「從來源路徑複製到暫存檔」(`copy_to_temp`)與「批次改名＋日誌」(`apply_renames`),**沒有「把一段位元組寫成檔」的原語**。
- **分類資料夾**:`<kb_root>\<分類名稱>`;分類名稱 MUST NOT 以 `.` 開頭(`names.py`)。刪除分類時 `remove_category_dir` 以 `os.scandir` 列出資料夾內**所有**項目,非空就以 `CategoryDirNotEmptyError` 擋下並列出檔名;改名是單一 `os.rename`(整個資料夾連內容一起動)。
- **項目與來源鍵**:`items.source_prefix` 對錄音是來源前綴(例 `週會`,潤稿 TXT 檔名是 `<前綴>.polished.txt`),對文件是來源檔的完整檔名(例 `講義.pdf`、只有 TXT 的錄音組為 `訪談.polished.txt`);`items.source_key` 含來源資料夾的絕對路徑;`title` 可能因撞名被加「 (2)」;`item_files.sha256` 是匯入或更新當下那份位元組的 SHA-256(錄音的潤稿 TXT 角色為 `polished_txt`,文件為 `original_<格式>`)。
- **時間對應**:`items.timed` 為真代表潤稿 TXT 的非空行(去頭尾空白)與 SRT 區塊一對一且逐行相同(`transcripts.align`);為假時規格明定 MUST NOT 依位置硬配時間。
- **出處連結**:前端 `utils/citations.ts` 的 `sourceLink()` 已把 `{item_id, kind, doc_type, timed, start_ms, page, line_from, line_to, …}` 轉成播放頁 `?t=<秒>` 或檢視頁 `?from=&to=` 的路由;播放頁與檢視頁對不合法參數靜默忽略。
- **graphify 輸出**(試做資料,不進版控):`graph.json` 的 `nodes[].source_file` 是切分後的小檔名(`<短名>-<兩位數段號>.txt`),`links[]` 同;`hyperedges` 在頂層與 `graph.hyperedges` 各有一份(同 id)。切分規則 `kg-split.py`:原檔以 `utf-8-sig` 解碼、`str.splitlines(keepends=True)` 分行,逐行累積,加入下一行會超過 10000 字且目前段非空時就切段;短名由寫死在腳本裡的「關鍵字 → 短名」對照決定;輸出檔前面加兩行標頭。試做資料的 6 份原檔沒有 `\n` 以外的分行字元、沒有空行,每行對應 SRT 一個區塊。
- **打包版冒煙** `scripts/smoke_windows.ps1` 的 Server 階段已有「建立分類 → 匯入一份 ASCII 文字文件 → 讀回」(`[SMOKE-DATA]`,失敗碼 13),沒有金鑰。
- **畫面**:`app-shell` 視覺基準把色彩鎖成六色,強調色只能用在四種地方;`layout: 'fill'` 在 640px 以下曾塌版(ask-layout-scroll 第 7 組),本 change 不沿用它。

## Goals / Non-Goals

**Goals:**

- 概念圖檔是知識庫資料夾的一部分,不進資料庫;任何只讀到資料夾與資料庫的電腦(親友的)都能顯示同一張圖。
- 出處以「來源檔名＋行號」表示,在**讀取時**才對應到本分類的項目,所以圖譜先匯入、項目後匯入,或項目移走再移回,都會自動接上或斷開,不需要重新匯入。
- 格式與轉換工具各自有測試;產品端的驗證不依賴轉換工具,轉換工具不 import 產品程式。

**Non-Goals:**

- 不做全圖總覽、不做圖上拖曳縮放、不做概念搜尋以外的篩選(例如依關係種類過濾)。
- 不把概念圖納入問答檢索、索引或資料庫快照。
- 不在產品內提供「下載概念圖檔」;複製資料夾即可。

## Decisions

### D1 概念圖檔放在分類資料夾內:`<kb_root>\<分類名稱>\.pkb-graph.json`

- 一個分類至多一份。檔名以 `.` 開頭:分類名稱不能以 `.` 開頭,錄音角色檔以 `.audio.mp3`/`.polished.srt`/`.polished.txt` 結尾,文件只有 `.pdf`/`.docx`/`.txt`/`.md`,所以不會與任何項目的檔名或標題相撞;`title_of_file('.pkb-graph.json')` 為 `None`,不影響撞名判定與移動。
- 分類改名是整個資料夾 `os.rename`,概念圖自然跟著走,不需額外程式。
- 不設 Windows「隱藏」屬性(複製工具與壓縮檔對該屬性處理不一,反而可能漏帶)。
- **替代方案**:(a) 存資料庫——親友複製資料夾時不一定一起帶資料庫,且違背「資料夾就是備份」;(b) 放 `<kb_root>\.index` 旁的集中資料夾——分類改名、刪除要額外同步;(c) 分類資料夾下的子資料夾 `.pkb\graph.json`——多一層資料夾,刪除分類時多一個要處理的目錄,好處不明顯。

### D2 寫入只經 kb_files:新增兩個原語

`kb_files.py` 新增(皆先 `_require_inside`,錯誤以 `KbFileError` 帶中文原因):

- `write_file_atomic(target: Path, data: bytes) -> None`:在同一資料夾寫 `<target>.pkb-tmp`(`open(..., "wb")`、`flush`、`fsync`),再 `os.replace(tmp, target)`;任一步失敗刪掉暫存檔(刪不掉就留著,不掩蓋原錯誤)。`os.replace` 在同一磁碟區是原子的:取代時舊檔要嘛完整保留、要嘛完整換新,不需要日誌。
- `remove_file(target: Path) -> None`:刪除單一檔案;不存在不算錯;被占用時沿用 `_rename_with_retry` 同樣的重試間隔(共用違規 5 次、200 ms)後丟 `KbFileError`。

概念圖的服務層(`app/services/graph/`)**只**呼叫這兩個原語寫檔,讀檔用唯讀 `open`/`read_bytes`。掃描式守門的白名單與形狀清單**不改**;驗證時以注入(在 `app/services/graph/` 放一行 `Path.write_bytes`)證明守門看得到新目錄。

匯入、刪除概念圖與分類改名、刪除一樣在 `kb_lock()` 內執行,避免與改名同時進行時寫到舊資料夾。

### D3 檔案格式(版本 1)

UTF-8 JSON(可帶 BOM),頂層是物件:

```json
{
  "format": "pkb-concept-graph",
  "version": 1,
  "title": "古中醫 體質自療師",
  "sources": [
    { "id": "s1", "file": "古中醫-…-第一集.polished.txt", "sha256": "<64 位小寫十六進位,可省略>" }
  ],
  "concepts": [
    { "id": "tcm_abdominal_pulsation", "label": "腹動悸", "topic": "水飲與苓桂系列",
      "note": "肚臍附近的跳動感…", "aliases": [],
      "refs": [ { "source": "s1", "line_from": 401, "line_to": 652, "anchor_line": 433 } ] }
  ],
  "relations": [
    { "from": "tcm_uterine_fibroid", "to": "tcm_guizhi_fuling_pill", "type": "treated_by",
      "confidence": "ambiguous", "refs": [ { "source": "s1", "line_from": 120, "line_to": 388 } ] }
  ],
  "groups": [
    { "id": "four_examinations_set", "label": "望聞問切四診", "concepts": ["tcm_four_examinations", "…"] }
  ]
}
```

驗證規則(產品端與轉換工具輸出共同遵守;規格見 `concept-graph-format`):

- `format` 必須是 `"pkb-concept-graph"`;`version` 必須是整數 `1`(其他整數 → 「這個概念圖是版本 N,本程式只支援版本 1」)。
- `concepts` 至少 1 筆;`id` 非空字串且唯一;`label` 非空字串;`topic`、`note`、`title` 可省略或為字串;`aliases` 可省略或為字串陣列(**保留給日後的同義詞合併,本 change 讀進來但不顯示、不使用**)。
- `relations` 可為空陣列;`from`/`to` 必須是存在的概念 id 且不相同;`type` 是符合 `^[a-z][a-z0-9_]*$` 的字串(未知種類可接受,見 D9);`confidence` 是 `extracted`/`inferred`/`ambiguous` 之一,省略視為 `extracted`。
- `groups` 可省略;`concepts` 內每個 id 必須存在。
- `sources[].id` 唯一、`file` 非空且不含 `\`、`/`(只是檔名);`sha256` 可省略,有則為 64 位十六進位(比對時不分大小寫)。
- `refs` 可省略;每筆 `source` 必須存在於 `sources`;`line_from`、`line_to` 為正整數且 `line_from ≤ line_to`;`anchor_line` 可省略,有則落在 `[line_from, line_to]`。
- 未列出的欄位一律忽略(同一版本內往後相容);任何一條不符就**整份拒絕**,原因指出第幾筆、哪個欄位(例:「關係第 12 筆的 to 指向不存在的概念 tcm_x」)。
- 大小上限 20 MiB(試做資料轉檔後約 0.5 MB 量級,上限只為擋誤選的大檔;此數字是估算,實作時以轉出的真檔大小附註)。

**為什麼產品端從嚴**:轉換工具已負責清理 graphify 的雜訊(D10);產品端若寬鬆接受懸空的關係,顯示層就得到處防呆。嚴格驗證把錯誤擋在匯入當下、原因可讀。

### D4 出處鍵 = 來源檔名;讀取時才對應

`sources[].file` 是「建圖時讀的那個文字檔的檔名」。讀取概念圖時,對**本分類目前的項目**依序比對(不分大小寫,`casefold`):

1. 錄音:`source_prefix + ".polished.txt"` 等於 `file`;
2. 文件:`source_prefix` 等於 `file`;
3. 以上都沒有時退而比對知識庫內的檔名:錄音 `title + ".polished.txt"`、文件 `title + 副檔名`。

同一層有多筆符合時取 `id` 最小者。都沒有 → 這個來源「對不上」。

- **為什麼不用 `source_key`**:它含來源資料夾的絕對路徑,作者的電腦與建圖時讀的位置未必相同,也帶不到別台電腦的語意。
- **為什麼不用標題為主**:標題可能因撞名被加「 (2)」;來源檔名是匯入時就記下、之後不變的。第 3 步保留給「直接拿知識庫內的檔案去建圖」的情況(試做資料就是如此:`KnowledgeBase\中醫` 的檔名等於前綴)。
- **為什麼不用項目 id**:圖譜檔要隨資料夾走,id 是資料庫內部值。
- **讀取時對應**而非匯入時寫死:項目後匯入、移動到別的分類(出處隨之斷開)、移回來(又接上)都不需重新匯入。匯入回應裡的「對不上」統計是匯入當下的快照,讀取回應另帶當下的統計。

**雜湊不同**:來源有 `sha256` 且與對應項目的 `item_files.sha256`(錄音取 `polished_txt`,文件取原檔角色)不同時,出處仍可點,但標 `stale: true`,畫面顯示「原文已更新,位置可能有偏差」。沒有 `sha256` 時不比對。

### D5 行號與時間

- **行號定義**:以 `\r\n`、`\r`、`\n` 分行(只認這三種),從 1 起算,空行也算一行;與文件檢視頁 `.txt`/`.md` 的行號、潤稿 TXT 的行序一致。
- **錄音的開始時間**(伺服器算):項目 `timed` 為真時,讀潤稿 TXT 與 SRT(既有 `transcripts` 純函式),把「去頭尾空白後非空的行」依序編號 k(0 起),對到第 k 個 SRT 區塊;一筆出處的定位行 = `anchor_line`(有的話)否則 `line_from`;從定位行往下找到範圍內第一個非空行,取其區塊的開始毫秒為 `start_ms`。`timed` 為假、檔案讀不到、或範圍內沒有非空行 → `start_ms = null`,連結開播放頁但不帶 `t`(不硬配時間)。
- **文件的反白範圍**:有 `anchor_line` 時連到 `from=to=anchor_line`(只反白那一行並捲過去);沒有時連到 `from=line_from&to=line_to`。行號超出文件行數時檢視頁本來就靜默不反白,不另處理。
- 同一個項目在一次讀取中只讀一次 TXT/SRT。

### D6 API(跨前後端契約,兩條線都以此為準)

所有路徑在 `/api/v1` 下;錯誤一律 `{"detail": "<中文原因>"}`,沿用 `routers/_errors.py` 的對應(`InvalidInputError` 400、`NotFoundError` 404、`ConflictError`/`KbFileError` 409、`KbLocationError` 503)。

**`CategoryRead` 增加欄位**(所有回傳分類的端點):

```
has_graph: bool   // 分類資料夾內有 .pkb-graph.json
```

列分類時知識庫位置設定無效(`KbLocationError`)→ `has_graph` 一律 `false`,**MUST NOT** 讓分類清單因此失敗(現行分類清單不碰檔案系統)。

**`GET /categories/{id}/graph`** → 200 `ConceptGraphRead`:

```
ConceptGraphRead {
  category_id: int
  title: str | null
  concepts:  [ { id: str, label: str, topic: str | null, note: str | null, refs: [GraphRef] } ]
  relations: [ { from: str, to: str, type: str,
                 confidence: "extracted" | "inferred" | "ambiguous", refs: [GraphRef] } ]
  groups:    [ { id: str, label: str, concepts: [str] } ]
  sources:   [ GraphSource ]
  unmatched: GraphUnmatched
}
GraphRef {
  source: str           // sources[].id
  line_from: int
  line_to: int
  anchor_line: int | null
  start_ms: int | null  // 只有對上 timed 錄音時才有值(D5)
}
GraphSource {
  id: str
  file: str
  item_id: int | null   // null = 對不上
  item_title: str | null
  kind: "recording" | "document" | null
  doc_type: "pdf" | "docx" | "txt" | "md" | null
  timed: bool           // 對不上時 false
  stale: bool           // D4;對不上時 false
}
GraphUnmatched {
  concepts: int         // 至少有一筆出處對不上的概念數
  relations: int        // 至少有一筆出處對不上的關係數
  files: [str]          // 對不上的來源檔名,依檔名排序
}
```

`concepts`、`relations`、`groups` 的順序與檔案內相同;`aliases` 不回傳。錯誤:分類不存在 404「找不到這個分類」;沒有概念圖 404「這個分類還沒有概念圖」;檔案存在但不合格(例如被手動改壞)400「概念圖檔無法讀取:<原因>」。

**`PUT /categories/{id}/graph?replace=<true|false>`**(預設 `false`):本體是概念圖檔的原始位元組,`Content-Type: application/json`(其他 → 415「概念圖檔必須是 JSON」)。不用 multipart:與語音轉寫端點同理,只有一個檔、不需要欄位。

- 宣告的 `Content-Length` 超過上限 → 413,不讀本體;讀到的超過上限 → 413。
- 驗證不過 → 400,原因同 D3,知識庫內不產生任何檔案。
- 已有概念圖且 `replace` 不是 `true` → 409「分類「X」已有概念圖」,原檔不變。
- 成功 → 200 `GraphImportResult`;寫入的檔案與上傳本體**逐位元組相同**(不重新序列化)。

```
GraphImportResult {
  concepts: int
  relations: int
  groups: int
  unmatched: GraphUnmatched   // 匯入當下的對應結果
}
```

**`DELETE /categories/{id}/graph`** → 204;沒有概念圖 → 404「這個分類還沒有概念圖」;被占用 → 409 帶檔名。

前端 `services/graph.ts`:`getGraph(categoryId)`、`importGraph(categoryId, file: Blob, replace: boolean)`(`fetch` 本體直接放 `Blob`,標頭 `Content-Type: application/json`)、`deleteGraph(categoryId)`;型別名稱與欄位照上面逐字對應。`services/api.ts` 的 `Category` 加 `has_graph: boolean`。

### D7 刪除分類遇到概念圖:擋下

`delete_category` 的檢查順序:項目數 → **概念圖存在** →(`remove_category_dir` 既有的)其他檔案。有概念圖時以 `ConflictError` 擋下,原因「分類「X」有概念圖,請先刪除概念圖」,不刪任何檔案。

- **為什麼不一併刪掉**:概念圖是使用者在別台電腦花錢建的,且刪除分類的確認對話框原本只講分類;擋下並指名原因最不意外,使用者在同一列就能先刪概念圖。
- 意外留下的 `.pkb-graph.json.pkb-tmp`(寫入途中斷電)仍由既有規則以「還有其他檔案」列出,使用者手動刪;見風險。

### D8 匯入入口:設定頁「分類」頁籤的每一列;資料頁有開啟入口

- `CategoryManager.vue` 每一列在改名、刪除之後加:沒有概念圖時「匯入概念圖」;有時「概念圖」(連到概念圖頁)、「重新匯入概念圖」、「刪除概念圖」。
- 匯入:按下 → 開檔案選擇(`<input type="file" accept=".json,application/json">`,不顯示)→ 選了檔:有概念圖時先跳確認「取代分類「X」的概念圖?原本的概念圖會被覆蓋。」→ 確認後 `PUT …?replace=true`;沒有概念圖時直接 `PUT …?replace=false`。在檔案選擇時取消 → 什麼都不送;在確認時取消 → 不送出。
- 結果顯示在該列下方(`data-testid="graph-result-<id>"`):「已匯入:N 個概念、M 個關係、G 個群組」;有對不上時接著「其中 a 個概念、b 個關係的出處在這個分類找不到對應項目(來源:x.txt、y.txt)」。失敗顯示後端原因(`graph-error-<id>`)。成功後重讀分類清單(`has_graph` 更新)。
- 刪除:確認「刪除分類「X」的概念圖?」→ `DELETE`。
- 資料頁:選到 `has_graph` 為真的分類時,清單標題列在「匯入文件」之後多一個連結「概念圖」(`data-testid="concept-graph-link"`)。選「全部」時不顯示。
- **替代方案**:放在資料頁——資料頁的規格明定分類清單只用來篩選、維護動作在設定頁,匯入屬維護。

### D9 概念圖頁

- 路由 `/categories/:id/graph`,名稱 `concept-graph`,`meta: { section: 'library' }`;**不**用 `layout: 'fill'`(見 Context:640px 以下塌版的前例)。查詢參數 `concept=<概念 id>` 表示目前中心,換中心時以 `router.replace` 更新(不新增瀏覽紀錄;「上一個」是頁內的歷史,與 `learn.html` 相同)。
- 頁首:麵包屑「資料 › 概念圖」,其中「資料」連到 `/?category=<本分類 id>`(`Breadcrumb.vue` 加選用 prop `categoryId`,有值時優先於 store 的目前分類);一級標題「<分類名> 概念圖」;檔案有 `title` 時在標題下以輔助灰小字顯示。
- 版面:三欄 grid(左 14rem、中 1fr、右 22rem),整體高度 `calc(100dvh - <頂列與標題高>)`、最低 28rem,左右欄各自捲動;寬度 ≤ 60rem 時改單欄依序排列(清單最高 16rem 可捲、圖高 26rem、卡片自然高度),整頁捲動。在內容區 72rem 之內。
- 元件:`views/ConceptGraphView.vue`(載入、狀態、歷史)、`components/ConceptIndex.vue`(左欄)、`components/ConceptEgoGraph.vue`(SVG)、`components/ConceptCard.vue`(右欄);純函式在 `utils/conceptGraph.ts`(`buildIndex`、`groupByTopic`、`filterConcepts`、`egoNeighbors`、`egoLayout`、`relationSentence`、`RELATION_LABELS`、`RELATION_COLORS`、`refLink`、`refText`),`utils/` 不 import `services/`(型別以 `import type` 引用可以,與 `citations.ts` 同)。
- **左欄**:搜尋框(標籤字串含輸入字即符合,去頭尾空白;不分全半形不處理)；依 `topic` 分組(沒有 topic 的歸「未分類」),組依概念數由多到少、組內依相鄰關係數由多到少、同數依標籤;每列顯示標籤與關係數;目前中心標示(粗體＋輔助灰底線,不用強調色)。沒有符合 →「沒有符合的概念」。
- **初始中心**:`concept` 參數存在且合法用它;否則取關係數最多者(同數取檔案中較前者)。
- **放射狀圖**(移植 `learn.html` 的 `drawEgo`):相鄰概念以「另一端的概念 id」去重,保留第一筆關係決定顏色與標籤;依關係種類排序後均分角度、從正上方順時針;橢圓半徑 `Rx = W/2 − 150`、`Ry = H/2 − 55`(下限 60);相鄰數 > 16 時奇數位放內圈(半徑 × 0.68)且不畫邊上的關係文字;否則在邊的 55% 處畫關係短名。中心以墨色圓角矩形、白字。尺寸以 `ResizeObserver` 取得(jsdom 沒有時用預設 800×560)。相鄰概念是 `<g role="button" tabindex="0">`,`aria-label` 為「<關係短名>:<概念標籤>」,點擊或 Enter/空白鍵換中心。
- **邊的樣式**:顏色依關係種類;`extracted` 實線、`inferred` 虛線(`6 4`)、`ambiguous` 點線(`2 4`)。顏色不是唯一的區分:邊上有關係文字(或兩圈時 `<title>` 與卡片句子),信心有線型與卡片的「推論」「存疑」標記。
- **關係種類色**(與白底對比皆 ≥ 4.5:1,實測值見下;都不是強調色 `#2F5D7C`):

  | type | 短名 | 句型 | 色 | 對比 |
  | --- | --- | --- | --- | --- |
  | `treated_by` | 調理 | A 可用 B 調理 | `#2E7D5B` | 5.0 |
  | `manifests_as` | 表現 | A 表現為 B | `#A6561A` | 5.29 |
  | `causes` | 導致 | A 導致 B | `#B03A2E` | 6.02 |
  | `diagnosed_by` | 診察 | A 可由 B 診察 | `#6A4C93` | 6.85 |
  | `belongs_to` | 屬於 | A 屬於 B | `#1F6F8B` | 5.67 |
  | `contrasts_with` | 對比 | A 與 B 對比 | `#7A6A00` | 5.4 |
  | `references` | 提到 | A 提到 B | `#66737D` | 4.87 |
  | `conceptually_related_to` | 相關 | A 與 B 相關 | `#5D6D7E` | 5.31 |
  | `semantically_similar_to` | 相近 | A 與 B 相近 | `#127A6A` | 5.23 |
  | `rationale_for` | 說明 | A 說明了 B | `#8A4F7D` | 6.01 |
  | 其他 | 原字串 | A 與 B 有關(<type>) | `#66737D` | 4.87 |

  對比值由規格撰寫時以 WCAG 相對亮度公式計算(Python 一次性計算,非量測畫面);實作 MUST 以字面值寫進常數,測試以字面值比對。
- **右欄卡片**:二級標題=概念標籤;小字「<主題> ・ 首次出處:<出處>」(首次出處 = `refs[0]`,沒有就不顯示該段);說明(沒有 →「(沒有說明)」);依關係短名分組(組依種類字母序,標題「<短名>(n)」),每句「A <句型> B」,另一端概念是可點的按鈕(換中心),後接「推論」/「存疑」標籤(只在成立時)與該關係的出處連結;「所屬群組」列出含此概念的群組與其成員(成員可點)。
- **出處的呈現**(`refLink`、`refText`):對上的來源 → 連結,文字為「<項目標題> <mm:ss 或 h:mm:ss>」(錄音且有 `start_ms`)或「<項目標題> 第 a–b 行」(其他;a=b 時「第 a 行」);連結目標由既有 `sourceLink()` 產生(錄音 `t=start_ms/1000`、文件 D5 的 from/to;PDF 也走檢視頁,因為 `page` 為 null)。`stale` 時連結後接小字「原文已更新,位置可能有偏差」。對不上 → 純文字「<file> 第 a–b 行(這個分類找不到此來源)」,不是連結。
- **狀態**:載入中「載入中…」;沒有概念圖(404 且原因為「這個分類還沒有概念圖」)→「這個分類還沒有概念圖。」與連到 `/settings?tab=categories` 的「到設定匯入」;其他錯誤顯示後端原因;麵包屑一律在。
- 不新增 npm 依賴;SVG 直接以 Vue 模板產生(不用 `innerHTML`,標籤文字因此自動跳脫)。

### D10 轉換與切分工具:`backend/tools/kg/`

- **位置**:`backend/tools/kg/`(`__init__.py`、`split_rule.py`、`convert.py`、`__main__.py`),只用標準庫。放在 `backend/` 而不是 repo 根的 `scripts/kg/`:這樣 `uv run ruff check .`、`uv run mypy .`(strict)、`uv run pytest` 與 CI 的既有閘門直接涵蓋,不必改 workflow;PyInstaller 只打包 `__main__.py` 的 import 圖,`tools/` 不會進執行檔。工具 MUST NOT import `app`(格式與產品各自實作,第 4 組以整合測試交叉驗證)。
- **指令**(在 `backend/`):
  - `uv run python -m tools.kg split --sources <原檔資料夾> --names <names.json> --out <輸出資料夾> --title <標頭標題> [--limit 10000]`:產生切分小檔,內容為兩行標頭 `# <標頭標題> <短名> 第<i>段(共<n>段)` 與空行,再接該段原文;`--title 古中醫 體質自療師` 時與 `kg-split.py` 的輸出逐位元組相同(該腳本把標題寫死)。之後建圖改用這一份。
  - `uv run python -m tools.kg convert --graph <graph.json> --sources <原檔資料夾> --names <names.json> --out <輸出檔> [--limit 10000] [--title <標題>]`。
  - `names.json`:`{ "<短名>": "<原檔名中的關鍵字>" }`,語意同 `kg-split.py` 的 `names`;每個短名 MUST 恰好對到 `--sources` 第一層一個 `*.txt`,否則以非零碼結束並列出問題。
- **切分規則**(`split_rule.py`,純函式):`utf-8-sig` 解碼;以 `str.splitlines(keepends=True)` 分段累積(與 `kg-split.py` 一字不差,包括「目前段非空才切」與以字元數計長);每段記下起訖**字元位置**,再換算成 D5 的行號(只認 `\r\n`/`\r`/`\n`),所以原檔含 ` ` 等其他分行字元時,行號仍與產品一致。
- **轉換**:
  - `source_file` 以 `^(?P<short>.+)-(?P<n>\d{2,})\.txt$` 解析;短名不在 `names.json` → 錯誤結束;段號超出該檔段數 → 錯誤結束;`source_file` 不符樣式或為空 → 該筆沒有出處(`refs` 省略),計入摘要的警告數。
  - `sources`:每個用到的原檔一筆,`id` 依原檔名排序後編為 `s1`、`s2`…,`file` 是原檔名,`sha256` 是原檔位元組的 SHA-256。
  - 概念:`id`、`label` 照抄;`topic` = `community_name`(空則省略);`note` = `rationale`(空則省略);`aliases` 為空陣列;`refs` 一筆。關係:`from`=`source`、`to`=`target`、`type`=`relation`、`confidence` 轉小寫(不認得的值 → `extracted` 並計警告);自我迴圈與懸空端點的關係丟棄並計數。群組:讀頂層 `hyperedges`,沒有就讀 `graph.hyperedges`,依 `id` 去重;成員中不存在的概念移除,剩不到 2 個的群組丟棄並計數。
  - **定位行 `anchor_line`**:概念 → 段內第一個含該概念 `label`(原字串、區分大小寫)的行;關係 → 段內第一個同時含兩端 `label` 的行;找不到就省略。這只是「跳到最可能的那一行」的輔助,範圍仍是整段。
  - 輸出:`ensure_ascii=False`、UTF-8 無 BOM、`indent=None`、鍵順序固定;標準輸出印一行摘要(概念、關係、群組數,丟棄與警告數)。轉出的檔案 MUST 通過 D3 的驗證(第 4 組整合測試)。
- **為什麼重算而不是讓切分時順便輸出對照表**:既有 graph.json 是用舊腳本切的、沒有對照表;重算是唯一能救回它的路。日後改用 repo 內的 `split` 指令,規則只有一份。

### D11 打包版冒煙

在 `Test-PackagedServer` 既有的「文件匯入讀回」之後(沿用其分類 `$created` 與項目 `smoke-doc.txt`):

1. `PUT /categories/<id>/graph`(`Invoke-SmokeHttp`,ASCII 內容):兩個概念 `alpha`、`beta`,一條 `belongs_to` 關係,來源 `{"id":"s1","file":"smoke-doc.txt"}`,出處 `line_from=1,line_to=1`;再一個來源 `{"id":"s2","file":"missing.txt"}` 給 `beta`。期待 200、`concepts=2`、`relations=1`、`unmatched.concepts=1`、`unmatched.files=["missing.txt"]`。
2. `GET /categories/<id>/graph`:期待 `concepts` 兩筆、`sources` 中 `s1` 的 `item_id` 等於剛匯入的文件 id、`s2` 的 `item_id` 為 null。
3. `GET /categories/<id>`:`has_graph` 為 true。
4. 再 `PUT` 一次不帶 `replace` → 409。

失敗以碼 13、前綴 `[SMOKE-DATA]` 結束,訊息點名「概念圖」與可能原因(新路由沒進打包、kb_files 新原語在凍結環境寫不進去)。冒煙沒有金鑰,與概念圖無關。

### D12 平行分工與契約

- **A 線(轉換工具)**:只動 `backend/tools/kg/**`、`backend/tests/unit/test_kg_split_rule.py`、`backend/tests/unit/test_kg_convert.py`。
- **B 線(後端產品)**:只動 `backend/app/**`、`backend/tests/unit/`(A 線兩檔以外)、`scripts/smoke_windows.ps1`。
- **C 線(前端)**:只動 `frontend/src/**`、`frontend/tests/unit/**`。
- 契約以 D3(檔案格式)與 D6(API)為準;任何一線發現要改契約,停下回報主 session,不自行改。三線完成後第 4 組做交叉整合(轉換工具輸出 → 產品驗證;前端型別 ↔ 後端 schema 欄位逐一對照)。

## Risks / Trade-offs

- [寫入途中斷電留下 `.pkb-graph.json.pkb-tmp`] → 原檔因 `os.replace` 原子性不受影響;殘留暫存檔下次匯入會被覆寫;刪除分類時會被列為「其他檔案」,使用者可手動刪。不加入啟動回復(得不償失)。
- [出處只到「段」(約一萬字)的範圍] → 以 `anchor_line` 在段內找最可能的一行;找不到時從段首播放。同一詞在段內多次出現時取第一次,可能不是課程說明它的那一次。
- [錄音 `timed` 為假時不帶時間] → 連到播放頁開頭;這是規格既有的「不硬配時間」取捨。
- [來源被更新後行號偏移] → 以 `sha256` 偵測並標「原文已更新」,不嘗試自動修正。
- [讀取時每次重讀 TXT/SRT] → 一個分類的錄音數有限(試做 6 支);若日後變慢再加快取,不影響契約。
- [`CategoryRead` 新欄位是跨前後端契約] → 兩側全套與 `type-check` 都要跑;前端既有測試中手寫的 `Category` 物件要補欄位。
- [關係種類色是新色彩] → 只限概念圖頁的圖與卡片標記,以 `app-shell` 修改後的視覺基準明列;強調色仍不得出現在圖上。
- [真實畫面無法在 jsdom 驗證] → 由驗證者以真瀏覽器截圖補證(tasks 第 5 組),但版面細節(兩圈是否重疊、長標籤是否被裁)仍列為已知未驗風險。

## Migration Plan

- 不加資料表、不加 migration;舊版程式讀到含 `.pkb-graph.json` 的分類資料夾不受影響,只是刪除分類時會把它列為「其他檔案」擋下(與新版行為方向一致)。
- 回退:移除新路由與頁面即可;使用者資料夾中的 `.pkb-graph.json` 可手動刪除或保留。

## Open Questions

- 定位行的比對是否要做簡繁、全半形正規化:等真實資料轉檔後看 `anchor_line` 的命中率再決定;不影響格式(`anchor_line` 本來就可省略)與 API。
