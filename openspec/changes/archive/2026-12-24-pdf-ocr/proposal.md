# PDF 辨識:掃描頁以本機 OCR 辨識、可對照原圖修正

## Why

掃描 PDF 目前整份拒絕匯入,混合型 PDF 的掃描頁則默默不能搜尋。change 1(`ocr-component`)已經讓主程式叫得動本機 OCR;這份 change 把它接到匯入、檢視、搜尋與問答,並讓使用者能對照原圖改錯字,因為辨識一定會有看不出來的錯(例如數量讀成形近字)。

來源:`C:\vue\NewProjectExplore\explore\2026-12-23-personalkb-pdf-ocr-page-link.md` 第 3、5、6、7 節(2026-12-23 使用者裁定)。

## What Changes

- 掃描 PDF 與抽出亂碼的 PDF 改為**照常匯入**;只有沒有正常文字層的頁才辨識,有文字層的頁照舊。
- 新增背景辨識:一頁存一次,關掉程式後下次接著做,不影響操作;整份辨識完才更新一次索引。
- 沒有安裝辨識元件時,該筆顯示「需要辨識元件」並連到設定的「元件」頁籤;裝好後自動開始。匯入與辨識都不會觸發下載。
- 新增頁面圖端點,以及檢視頁的「修正文字」:左邊原圖、右邊文字,一次一頁;可轉正、可單頁重新辨識。
- 使用者改過的頁不會被辨識結果或整份重新辨識覆蓋,只有在該頁明確確認後才會。
- 清單顯示「辨識中 12/71」、失敗原因與重試;完成後不顯示。
- 每頁記下頁尾的印刷頁碼,並算出整份 PDF 的頁碼位移存在 PDF 上,供 change 3 使用;這次沒有畫面。
- 新增 migration `0005`(兩個表),主程式新增 `pypdfium2` 與 `pillow`。
- 既有的 PDF 升級後內容與索引都不變,不會重算向量。
- 說明檔補上:修正過的文字存在資料庫,備份要連資料庫檔一起。

不在範圍:錄音與 PDF 的連結、逐字稿頁次抽取、播放頁並排、位移的顯示與修改(change 3,它需要的表這次不建)。推送、打 tag、發版另取得使用者同意。

## Capabilities

### New Capabilities

- `pdf-recognition`:逐頁分流、背景辨識與續做、狀態與失敗、方向與文字整理、修正與重新辨識、印刷頁碼與位移。

### Modified Capabilities

- `document-import`:掃描型與亂碼 PDF 由拒絕改為匯入;更新成掃描檔時照常更新。
- `document-viewer`:檢視頁標示沒有文字的頁;新增頁面圖與修正畫面。
- `kb-index`:文件內容除了原檔還包含辨識與修正的文字;辨識中不索引;升級不讓既有 PDF 過期。
- `kb-qa`:辨識中或等待辨識的 PDF 計入「未納入」並有對應的原因。
- `kb-library`:備份範圍加上資料庫檔。

## Impact

- 依賴 `ocr-component` 先完成(`services/ocr/service.py`)。該 change 的介面需要的補充見 design D13。
- 新增:`backend/app/services/documents/recognition/**`、`pdf_render.py`、`page_text.py`、`glyph_variants.py`、`page_numbers.py`、`item_document.py`、`backend/app/routers/recognition.py`、`backend/app/schemas/recognition.py`、`backend/alembic/versions/0005_doc_pages.py`、`backend/tools/make_scan_pdf.py`、`scripts/smoke-scan.pdf`(自製)、`frontend/src/services/recognition.ts`、`frontend/src/components/PageEditor.vue` 與測試。
- 修改:`backend/app/models/__init__.py`、`services/documents/{extract_pdf,doc_imports,doc_view}.py`、`services/index/{segments,jobs,state}.py`、`services/qa/ask.py`、`services/ocr/service.py`(執行緒數與正式關閉)、`app/main.py`(啟動續做與結束)、`__main__.py`(自測)、`app.spec`、`pyproject.toml`、`uv.lock`、`schemas/{documents,library}.py`、`frontend/src/views/{DocumentView,DocumentImportView,LibraryView}.vue`、`components/ItemList.vue`、`services/{api,documents}.ts`、`scripts/smoke_windows.ps1`、`release/README.txt`。
- 主程式 zip 會變大(探索文件估約 11 MB),實際值在打包時記錄。
- 辨識在本機進行;辨識出的文字和其他文件一樣,會在索引與問答時送到 Gemini。
