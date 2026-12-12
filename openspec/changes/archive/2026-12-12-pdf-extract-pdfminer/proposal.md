# Proposal

## Why

change `import-documents` 的 tasks 1.8(真實檔試抽,主 session 2026-12-12)發現:現行 `extract_pdf` 用 `pypdf` 的 `page.extract_text()`,對內政部的美編刊物(97 頁)有 92 頁抽成亂碼(字元落在天城文、敘利亞文等區段),但每頁字數正常,所以**不報錯、匯入「成功」、亂碼進索引**——使用者看不出來,只會覺得「怎麼搜不到」。同一份檔以 `pdfminer.six` 抽,每頁字數相同、0 頁亂碼、內容正確(已在瀏覽器目視確認)。另一份公文型 PDF 抽出 41 個 CJK 相容表意字(U+F90A 金、U+F9BE 料…),外觀同一般字、碼位不同,以一般字搜尋對不上。使用者已決定改用 `pdfminer.six`,並同意一併處理相容表意字。

## What Changes

- **PDF 抽取函式庫改為 `pdfminer.six`**(釘死版本):以 `extract_pages` 逐頁做版面分析,每個文字行一行、記得所屬頁碼;空白頁與極少字頁的門檻(`MIN_PAGE_CHARS = 10`)與現行規則相同;加密、損毀、掃描檔的原因文字不變。
- **相容表意字還原(只對 PDF)**:抽出文字中的 CJK 相容表意字(U+F900–FAFF、U+2F800–2FA1F)與康熙部首(U+2F00–2FDF)逐字換成對應的一般漢字;**不對全文做 NFKC**(全形英數、標點、全形空白、連字不變);換字不改變行數與每行字數。`.docx`/`.txt`/`.md` 不做(理由見 design D3)。
- **亂碼守門**:PDF 某頁抽出的文字中「非預期字元」(不屬於中日韓、拉丁、希臘、常用標點與符號,以及無法對應字元的 `(cid:N)`)達到比例與最少個數 → 該頁判為抽取失敗:不進檢視資料與索引,匯入結果列出頁碼並說明;所有頁都沒有文字或無法辨識(且至少一頁是後者)→ 整份不匯入並說原因。
- **版本與既有 PDF**:PDF 切段器版本 `pdf/2` → `pdf/3`。升級後既有 PDF 顯示「索引過期」、不參與問答,使用者按「重算索引」(先看預估)後以新抽取重切段;檢視頁一律以新抽取顯示。沒有 migration、不需重新匯入。
- **依賴**:`uv add pdfminer.six==<版本>`(釘死,升級要升切段器版本);`pypdf` 從執行期依賴移到 dev 群組(只剩測試夾具與對照組用)。
- **打包**:`app.spec` 明寫收 `pdfminer` 的資料檔(CMap);`--self-test` 的 PDF 項改用需要 CMap 資料檔的預定義 CMap 中文 PDF;冒煙 Server 段加一筆同一份 PDF 的匯入與讀回。`release.yml` 不必改。
- 真實檔驗證:由獨立驗證者在主 session 取得使用者同意後下載內政部刊物到 Temp 隔離資料夾,在開發模式與建好的執行檔上各驗一次,用完刪除;檔案不進 repo。

## Capabilities

### New Capabilities

(無)

### Modified Capabilities

兩個 capability 的需求目前寫在**尚未歸檔**的 change 裡:`document-import` 在 `import-documents`、`kb-index` 在 `index-and-qa`(並由 `import-documents` 追加文件需求),`openspec/specs/` 還沒有它們的主規格。本 change 沿用 `import-documents` 的做法,**只以 ADDED 追加需求**,不改寫既有需求;歸檔順序 MUST 為 `index-and-qa` → `import-documents` → 本 change。

- `document-import`:PDF 抽出亂碼的頁不收(含整份拒絕的原因)、PDF 相容表意字還原、空密碼可開啟的加密 PDF 照常抽取。
- `kb-index`:文字抽取規則改版視同切段規則改版(既有文件過期、不參與檢索、重算後頁碼與檢視頁一致)。

## Impact

- 後端修改:`app/services/documents/extract_pdf.py`(改寫)、新增 `app/services/documents/pdf_text.py`(相容表意字還原、非預期字元計數、頁的判定;純函式)、`app/services/index/doc_segmenter.py`(`PDF_SEGMENTER = "pdf/3"`)、`app/services/documents/selftest_pdf.py`(換常數)、`__main__.py`(自測 ④ 說明與內容)、`app.spec`(`collect_data_files("pdfminer")`)、`pyproject.toml`/`uv.lock`。
- 測試:`tests/unit/pdf_fixture.py` 擴充(CNS1 無 ToUnicode、無 ToUnicode 的 Identity、AES 加密)、`test_extract_pdf.py` 改寫、新增 `test_pdf_text.py`、`test_pdf_fixture.py`、`test_doc_index.py`、`test_doc_segmenter.py`、`test_doc_import_api.py`、`test_entrypoint.py` 跟著改。
- 腳本:`scripts/smoke_windows.ps1` Server 段加 PDF 匯入讀回(標籤與退出碼不變);`.github/workflows/release.yml` 不改。
- 前端:不改(警告文字經既有的 `warning` 欄位顯示)。
- 資料:沒有 migration;既有 PDF 項目在升級後索引過期,使用者重算後更新。
- 不動 `import-documents` 的規劃文件(它的 D5 寫的是 `pypdf`、D13 寫的是 `pypdf` 自測,以本 change 為準)。
