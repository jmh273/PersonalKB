# Tasks

## 0. 怎麼讀這份清單

- **前提**:`ocr-component` 的實作完成並通過驗證。1.1 到 1.5 不依賴它,可先做。
- **禁止**:不推送、不打 tag、不建 Release、不碰憑證;不動 `ocr-component/**`、`services/components/**`、`release/update.bat`、`release/update-select.ps1`、`.claude/settings.json`;`KnowledgeBase` 只讀。講義 PDF、頁面圖、辨識全文、逐字稿 MUST NOT 進 repo、測試、註解或回報;量測只記數字。與 design 不符時停下回報主 session。
- MUST NOT 改 `LAPARAMS`、`classify_page` 與它的門檻、`PDF_SEGMENTER`:改了會讓使用者整庫重算。
- 測試資料的頁碼位移 MUST NOT 是 0。
- **驗證分級**看動到的檔案:L0 文件;L1 單一純函式;L2 有下游的模組;L3 契約、端點、資料表;LP 在建好的執行檔、真實子行程或真實瀏覽器上量;**L4 只在 8.1 跑一次**,驗證後有補正才再跑一次。
- **指令**:後端在 `backend/`:單檔 `uv run pytest tests/unit/<檔>`(不加 `-n`)、全套 `uv run pytest -n auto`、`uv run mypy .`、`uv run ruff check .`。前端 🔴 工作目錄用大寫磁碟機代號(`cd /C/vue/PersonalKB/frontend`):`npx vitest run tests/unit/<檔>`、`npm run type-check`。
- 🔴 **掃描式守門不在 import graph 上**:動到 `backend/app/**` 要加跑 `test_kb_write_gate.py`;動到 `DocumentView.vue`、`LibraryView.vue`、`ItemList.vue`、`DocumentImportView.vue` 要加跑 `testids-preserved.test.ts` 與 `app-shell.test.ts`。
- 每道守門照 design D16 先看它紅,附註寫紅在哪一行。改檔前備份到 scratchpad,用備份覆寫還原,MUST NOT 用 `git checkout`。不做變異測試。預期值寫字面值。
- 可平行:第 2 組的純函式、第 5 組(依 3.1 的契約)。打包前確認 C 槽可用空間 > 3 GB,對照 bundle 驗完即刪。

## 1. 定案與地基

- [x] 1.1 依探針完成版報告定案 D14。(L0:D14 每一項都有採用值與依據;分欄與分列、投票門檻、文字型 PDF 的頁尾範圍沒有真實讀數,已在 D10、D11、D14 標明)
- [ ] 1.2 `pyproject.toml`、`uv.lock` 加 D15 的兩個套件。(L2:`uv sync --locked` 成功,鎖檔只多這兩個)
- [ ] 1.3 `backend/tools/make_scan_pdf.py` 產生 `scripts/smoke-scan.pdf`(D15 的 5 頁,自編文字);測試用的小型掃描 PDF 產生器放 `tests/unit/scan_fixture.py`,不依賴系統字型。(L1:`test_scan_fixture.py`:提交的檔有 5 頁、只有第 1 頁有文字層、第 3 到 5 頁尺寸符合直向與橫放、頁碼中心在未轉正頁高的 0.95 以下)
- [ ] 1.4 `pdf_render.py`(D6)。(L2:`test_pdf_render.py`:尺寸、四種角度的像素位置、超大頁縮小、壞檔與範圍外、空密碼加密可開、需密碼失敗、頁面識別重複計算相同且只差一字即不同、20 個同時請求最大並行 1、只有此模組匯入 `pypdfium2`)
- [ ] 1.5 migration `0005`、兩個模型、`Item.pdf` 關聯(D1)。(L3:`test_migration_0005.py`:由 `0004` 升級後舊資料仍在、CHECK 與 UNIQUE 生效、刪除項目連帶刪除、降級;後端全套)

## 2. 純函式

- [ ] 2.1 `extract_pdf.py` 拆出 `read_pdf_pages`,附 `has_image` 與印刷頁碼候選(D2、D11)。(L2:既有 `test_extract_pdf.py` 除了「整份拒絕」的歸屬外斷言不改;新增:文字層頁的正文含頁尾數字、`printed_page` 有值)
- [ ] 2.2 `page_text.py` 與 `glyph_variants.py`(D10)。(L1:`test_page_text.py`,全為自製框:同列合併、表格不拆欄、兩欄先左後右、差一個條件就不分欄、信心 0.49 與 0.50、空清單、異體字、一對多的字不轉、對照表守門)
- [ ] 2.3 `page_numbers.py`(D11):抽取、來源方向的選擇、跨方向移除、投票。(L1:`test_page_numbers.py`:位移 +2 與 −3、個別誤讀、票數不足、分散、沒有頁碼、同頁兩個候選取最下面、y 0.94 不算而 0.95 算、三位數算而四位數不算、全形數字、90 與 270 度的座標換算)
- [ ] 2.4 方向判斷的純函式(D9):由未過濾的框決定要不要試轉、由 90 與 270 的結果選方向。(L1:`test_page_rotation.py`:兩種橫放、直框比 0.49 與 0.50、沒有框、低信心的直框也計入、0 度分數較高仍不選 0 度、同分取 90;正立直排頁會選 270,測試註明這是已知限制)
- [ ] 2.5 `item_document.assemble` 與指紋(D4)。(L1:`test_item_document.py`:優先順序、行號、空字串與 NULL 不同、沒有已存文字時與舊輸出逐字相同;指紋字面值)
- [ ] 2.6 `page_match.match_pages`(D8「更新來源時的頁面配對」)。(L1:`test_page_match.py`:不變、前面插入、中間刪除、頁序對調、重複頁後移、重複頁刪除中間分隔頁、張數不同、整份相同畫面、沒有識別的頁不配對、結果一對一;插入與重複頁先以「只比同頁碼」「同頁碼優先」的暫時版本看紅)

## 3. 後端:計畫、辨識與動作

- [ ] 3.1 `schemas/recognition.py`,`DocumentRead` 加 `pages`、`page_count`,`ItemRead` 加 `edited_pages`;前端型別同步。(L3:後端全套、mypy、`npm run type-check`)
- [ ] 3.2 `recognition/active.py`、`store.py`、`plan.py`(D2、D3、D4 的鎖與雜湊)。(L2:`test_recognition_plan.py`:混合型、亂碼、空白、全空白、規則改版的兩個方向;`test_recognition_store.py`:寫入條件、同時寫入的雜湊)
- [ ] 3.3 `load_document` 接上 `doc_view` 與 `segments`,指紋改由它回傳(D4)。(L3:`test_doc_index.py`、`test_doc_endpoints.py` 加混合型行號一致、切段途中修正、既有 PDF 指紋不變;組合路徑掃描;後端全套)
- [ ] 3.4 匯入與更新改用計畫(D2、D8):掃描與亂碼照常匯入、附註文字;更新時的四步流程、預先檢查與確認核對(D8)、同一交易寫入。(L3:`test_doc_import_api.py` 既有的拒絕案例依新規格改寫,附註列出改前改後;加密、損壞、編碼案例不改;另驗複製或提交失敗時沒有殘留的頁資料;封鎖連線下匯入成功;D16 更新配對的七列各看過紅,含比對期間新存的修正會移動)
- [ ] 3.5 `services/ocr/service.py` 補 D13 兩項。(LP:沿用 change 1 的假元件子行程,`test_ocr_service.py`:`--threads` 有傳到且隨核心數變、`shutdown` 後不留子行程、`shutdown` 讓等待中的呼叫返回)
- [ ] 3.6 `recognition/worker.py`(D7)與可控的假 OCR。(L2:`test_recognition_worker.py`:規格「背景辨識」「單頁失敗」「外部變動」「使用者的修正優先」每個情境,D7 元件狀況表每一列,一次只有一頁在辨識,D11 頁碼來源表每一列,D16 對應的紅)
- [ ] 3.7 `recognition/service.py`、`routers/recognition.py`、頁面圖端點(D6、D7、D8)。(L3:`test_recognition_api.py`:每個端點與錯誤碼(含 `update-preview`)、`v` 相符與不符的快取標頭、儲存相同文字不觸發索引;後端全套、mypy、ruff)
- [ ] 3.8 索引與問答的接點(D5):使用中集合、略過、`awaiting_text`、原因順序。(L2:`test_index_jobs.py`、`test_index_state.py`、`test_ask_api.py` 追加;整份辨識恰觸發一次;升級零費用)
- [ ] 3.9 `app/main.py` 的 lifespan:啟動續做、`rendering` 回復、`plan_rule` 重判、結束。`conftest.py` 補重設。(LP:以 `__main__.py` 子行程:種入等待中的資料後啟動會續做;辨識中送出結束訊號,數秒內行程結束;辨識中啟動第二份,`rendering` 的頁不變成 `failed`)

## 4. 打包與冒煙的程式

- [ ] 4.1 `app.spec`、`--self-test` 的算繪步驟(D15)。(L2:`test_entrypoint.py`;打包版在 7.1)
- [ ] 4.2 `smoke_windows.ps1`:Server 段的掃描 PDF、Component 段的完整辨識、`-ComponentZip`;檔頭說明同步。(L1:PowerShell 剖析器無錯、只含 ASCII、CRLF;執行在第 7 組)

## 5. 前端

- [ ] 5.1 `services/recognition.ts`、`documents.ts`、`api.ts` 的契約。(L1:`recognition-service.test.ts` 驗方法、路徑、本體、圖片網址帶 `v`)
- [ ] 5.2 `ItemList.vue`、`LibraryView.vue`:狀態、連結、重試、輪詢、與索引標記互斥、更新前的預先檢查與確認頁碼(D12)。(L2:對應測試檔追加;完成後停止輪詢;沒有狀態時不輪詢;兩支掃描守門)
- [ ] 5.3 `DocumentView.vue`:狀態、沒有文字的頁、選單兩項、`?edit=`;`DocumentImportView.vue` 的更新預先檢查與確認(與清單共用同一段邏輯)。(L2:`DocumentView.test.ts`、`DocumentImportView.test.ts` 追加,既有斷言不改;非 PDF 沒有新選項;`#page=N` 與開新分頁不變)
- [ ] 5.4 `PageEditor.vue`(D12)。(L2:`PageEditor.test.ts`:元素表每列、儲存停用、未儲存的三種離開、辨識結果到達不覆蓋輸入、轉向後網址改變、修正過的頁要確認、圖片失敗仍可編輯)
- [ ] 5.5 真實瀏覽器在 1280px 與 800px 看清單各狀態、檢視頁、修正畫面(直向與橫放頁),確認左右各自捲動、無整頁橫向捲軸、文字不重疊;只用自製 PDF,截圖附在回報。(LP)

## 6. 文件

- [ ] 6.1 `release/README.txt`:備份段落(資料夾加 `personalkb.db`,先關程式;修正過的文字在資料庫)、更新 PDF 時修正的保留方式、掃描 PDF 的說明、「資料送往 Google」補上文件與辨識出的文字。(L0:檔名與程式一致)

## 7. 打包版端到端(LP)

- [ ] 7.1 `scripts\build.bat` 後跑 Version 與 Server 段;記錄 zip 大小。紅的證明:移走 `pdfium.dll` → 自測紅在算繪;拿掉 bundle 內的 `0005` 檔 → 紅在修正讀回。(LP)
- [ ] 7.2 兩支真的 exe:以 `-Stage Component -ComponentZip <change 1 建的 zip>` 完整辨識 `smoke-scan.pdf` 再讀回:五頁文字、第 5 頁自動轉正、位移 2。對照:換成缺模型的元件 → 不會完成且說出原因。(LP)
- [ ] 7.3 同一個 bundle:先匯入、確認等待,再解壓元件,不重啟即開始;辨識中強制結束主程式再啟動,已完成的頁不重做(以頁的更新時間判定)且沒有殘留的 `pkb-ocr.exe`;修正一頁後整份重新辨識,修正仍在。只結束自己啟動的 PID。(LP)
- [ ] 7.4 以 0.4.2 建立的資料目錄(自製文字型 PDF)升級啟動:PDF 可檢視、沒有新標記、指紋與升級前相同。(LP)
- [ ] 7.5 以真實講義在本機量一次全書:耗時、失敗頁數、位移、方向正確的頁數;只記數字,使用丟棄式資料目錄,驗完刪除。(LP:對照值為位移 +2、橫放 5 頁方向全對、69 頁讀到頁碼、沒有失敗的頁;耗時對照約 127 秒加試轉約 20 秒,那是約 50% 背景負載下的讀數,要一併記下當時負載。前四項不符或耗時超過兩倍時停下回報)

## 8. 結案驗證(由非實作者執行)

- [ ] 8.1 L4,只跑一次:後端全套、mypy、ruff;前端 `npm run test:unit:all`、`npm run type-check`、`npm run build`,另跑一輪全套亂序並記 seed;`openspec validate pdf-ocr --strict`。
- [ ] 8.2 自己重做 D16 中至少這幾項的紅:既有指紋不變、使用者贏、切段途中的修正、行號一致、當機頁不重踩、打包版 pdfium。逐條核對規格情境都有會紅的測試或列入下方風險。
- [ ] 8.3 確認要提交的檔案沒有講義、頁面圖、辨識全文、模型檔、zip、`.claude/settings.json`;`KnowledgeBase` 無變動。

### 已知未驗的風險(不是任務)

- 改過的 Component 段沒有在 CI 跑過,要先推送;壞了會在演練時擋下,不會誤發版。
- NAS 容器版只以模擬平台驗;壞了是狀態文字不對,不影響其他功能。
- 門檻只以一本書與自製檔校準;其他版面的掃描檔可能順序不佳,可手動修正。
- 真的會讓 PDFium 當掉的檔沒有樣本,只驗標記與回復;沒擋到時程式會在處理那一頁時結束一次。

## Workflow follow-up

以下每一步都**需使用者當次同意**,不屬於實作任務:

- 推送 `main`。
- 主程式 `release.yml` 演練與版本 tag(前提是 change 1 的元件已發佈並填入釘選值)。
- 歸檔本 change(在 `ocr-component` 之後)。
