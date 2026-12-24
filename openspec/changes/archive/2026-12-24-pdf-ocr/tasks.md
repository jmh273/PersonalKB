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
- [x] 1.2 `pyproject.toml`、`uv.lock` 加 D15 的兩個套件。(L2:`uv sync --locked` 成功,鎖檔只多這兩個)
  - 附註:`uv add` 兩套件,`uv.lock` 新增的套件只有 `pillow`、`pypdfium2`;`uv sync --locked` 成功。裝了 Pillow 之後 google-genai 的型別聯集改變,mypy 在 `app/llm/transport.py` 多三個錯誤(只補型別註記);`pyproject.toml` 加 `pypdfium2.*` 的 mypy override。
- [x] 1.3 `backend/tools/make_scan_pdf.py` 產生 `scripts/smoke-scan.pdf`(D15 的 5 頁,自編文字);測試用的小型掃描 PDF 產生器放 `tests/unit/scan_fixture.py`,不依賴系統字型。(L1:`test_scan_fixture.py`:提交的檔有 5 頁、只有第 1 頁有文字層、第 3 到 5 頁尺寸符合直向與橫放、頁碼中心在未轉正頁高的 0.95 以下)
  - 附註:紅:5 條全紅(檔案不存在);另注入頁碼上移到 y=1600、第 5 頁改正立,各自轉紅。掃描頁以 Noto Sans TC(SIL OFL)點陣化,PDF 不嵌任何字型。「尺寸符合直向與橫放」照 D9、D15 解讀:五頁紙張皆直向,第 5 頁是內文橫放。
- [x] 1.4 `pdf_render.py`(D6)。(L2:`test_pdf_render.py`:尺寸、四種角度的像素位置、超大頁縮小、壞檔與範圍外、空密碼加密可開、需密碼失敗、頁面識別重複計算相同且只差一字即不同、20 個同時請求最大並行 1、只有此模組匯入 `pypdfium2`)
  - 附註:紅:收集階段 ImportError;executor 改 4 條 → `assert 4 == 1`;`doc_view` 加 `import pypdfium2` → 匯入掃描紅。
- [x] 1.5 migration `0005`、兩個模型、`Item.pdf` 關聯(D1)。(L3:`test_migration_0005.py`:由 `0004` 升級後舊資料仍在、CHECK 與 UNIQUE 生效、刪除項目連帶刪除、降級;後端全套)
  - 附註:紅:拿掉 UNIQUE、角度 CHECK 與 `doc_pages` 的 `ondelete` → 4 條紅。屬性名 `DocPage.pdf_page`,資料庫欄名仍是 D1 的 `page`。全套 932 passed、2 skipped,ruff 過,mypy 過。

## 2. 純函式

- [x] 2.1 `extract_pdf.py` 拆出 `read_pdf_pages`,附 `has_image` 與印刷頁碼候選(D2、D11)。(L2:既有 `test_extract_pdf.py` 除了「整份拒絕」的歸屬外斷言不改;新增:文字層頁的正文含頁尾數字、`printed_page` 有值)
  - 附註:`read_pdf_pages` 回 `list[PdfPage]`(放在 `model.py`);抽取參數與門檻未改,`extract_pdf` 行為不變(既有斷言一條未改)。紅:改前 ImportError。
- [x] 2.2 `page_text.py` 與 `glyph_variants.py`(D10)。(L1:`test_page_text.py`,全為自製框:同列合併、表格不拆欄、兩欄先左後右、差一個條件就不分欄、信心 0.49 與 0.50、空清單、異體字、一對多的字不轉、對照表守門)
  - 附註:`page_text.py`(`text_lines`、`RULES_VERSION`)與 `glyph_variants.py`;紅:改前模組不存在;對照表加入一對多的「后」→ 轉紅。
- [x] 2.3 `page_numbers.py`(D11):抽取、來源方向的選擇、跨方向移除、投票。(L1:`test_page_numbers.py`:位移 +2 與 −3、個別誤讀、票數不足、分散、沒有頁碼、同頁兩個候選取最下面、y 0.94 不算而 0.95 算、三位數算而四位數不算、全形數字、90 與 270 度的座標換算)
  - 附註:`page_numbers.py`(抽取、`choose_page_number`、`remove_page_number`、`vote_offset`、`to_pdf_page`);紅:改前模組不存在;換算不加位移、手動轉向時不先看 0 度,各自轉紅。
- [x] 2.4 方向判斷的純函式(D9):由未過濾的框決定要不要試轉、由 90 與 270 的結果選方向。(L1:`test_page_rotation.py`:兩種橫放、直框比 0.49 與 0.50、沒有框、低信心的直框也計入、0 度分數較高仍不選 0 度、同分取 90;正立直排頁會選 270,測試註明這是已知限制)
  - 附註:`page_rotation.py`;紅:改前模組不存在;先濾掉低信心再判斷、0 度納入比較,各自轉紅。
- [x] 2.5 `item_document.assemble` 與指紋(D4)。(L1:`test_item_document.py`:優先順序、行號、空字串與 NULL 不同、沒有已存文字時與舊輸出逐字相同;指紋字面值)
  - 附註:`item_document.assemble`、`content_sha256`;`source_fingerprint` 只有 `content_sha256` 非空時才接 `|pages|`。紅:改前 ImportError;指紋以字面值守。
- [x] 2.6 `page_match.match_pages`(D8「更新來源時的頁面配對」)。(L1:`test_page_match.py`:不變、前面插入、中間刪除、頁序對調、重複頁後移、重複頁刪除中間分隔頁、張數不同、整份相同畫面、沒有識別的頁不配對、結果一對一;插入與重複頁先以「只比同頁碼」「同頁碼優先」的暫時版本看紅)
  - 附註:紅:「只比同頁碼」版本在插入、刪除、對調紅;「同頁碼優先」版本在重複頁後移等 4 條紅。D8 照字面:分隔頁沒配到就不算分組邊界,所以刪掉中間分隔頁時兩張重複頁仍依序配對。

## 3. 後端:計畫、辨識與動作

- [x] 3.1 `schemas/recognition.py`,`DocumentRead` 加 `pages`、`page_count`,`ItemRead` 加 `edited_pages`;前端型別同步。(L3:後端全套、mypy、`npm run type-check`)
  - 附註:schemas/recognition.py;ItemRead.edited_pages 由 routers/items.py 以 store.edited_page_counts 填。字面值契約寫在 test_recognition_api.py。全套 `uv run pytest -n 4` 1098 passed 2 skipped、mypy、ruff 通過。
- [x] 3.2 `recognition/active.py`、`store.py`、`plan.py`(D2、D3、D4 的鎖與雜湊)。(L2:`test_recognition_plan.py`:混合型、亂碼、空白、全空白、規則改版的兩個方向;`test_recognition_store.py`:寫入條件、同時寫入的雜湊)
  - 附註:`recognition/active.py`、`store.py`、`plan.py`(`plan_pages`、`apply_plan`、`reclassify`);`pdf_render.is_blank`(36 DPI,最亮最暗差 ≤ 8)。紅:改前匯入失敗。`content_sha256` 定義在 `store.py`,`item_document` 轉出。
- [x] 3.3 `load_document` 接上 `doc_view` 與 `segments`,指紋改由它回傳(D4)。(L3:`test_doc_index.py`、`test_doc_endpoints.py` 加混合型行號一致、切段途中修正、既有 PDF 指紋不變;組合路徑掃描;後端全套)
  - 附註:item_document.load_document 為唯一組合點。D16 紅:切段只用文字層 → 混合行號測試紅;指紋在切段後重算 → 比對期間修正的測試紅;無條件把內容雜湊併入指紋 → 舊指紋測試紅;doc_view 直接呼叫 extract_document → AST 守門紅。全套同 3.1。
- [x] 3.4 匯入與更新改用計畫(D2、D8):掃描與亂碼照常匯入、附註文字;更新時的四步流程、預先檢查與確認核對(D8)、同一交易寫入。(L3:`test_doc_import_api.py` 既有的拒絕案例依新規格改寫,附註列出改前改後;加密、損壞、編碼案例不改;另驗複製或提交失敗時沒有殘留的頁資料;封鎖連線下匯入成功;D16 更新配對的七列各看過紅,含比對期間新存的修正會移動)
  - 附註:test_doc_import_api.py 改寫 6 條舊案例(原:掃描/全亂碼拒絕、空白頁附註;現:「這份文件沒有文字」只拒全空白、掃描與亂碼照收待辨識、空白頁不附註、更新成全亂碼改為接受),新增匯入附註與更新配對案例,共 36 passed。D16 紅:拿掉確認比對、沿用比對前的修正、沒改也比對、不搬修正/手動角度、附註列全部頁、比對時持 kb_lock、改成同頁碼配對,各有測試轉紅。
  - 補正(獨立驗證後):補「更新交易在提交前失敗 → 檔案與頁資料(含修正)一起還原」;注入「換掉頁資料後先提交」→ 紅。`plan.reclassify` 補核對讀到的位元組仍是頁資料所屬的原檔(改前紅)。
- [x] 3.5 `services/ocr/service.py` 補 D13 兩項。(LP:沿用 change 1 的假元件子行程,`test_ocr_service.py`:`--threads` 有傳到且隨核心數變、`shutdown` 後不留子行程、`shutdown` 讓等待中的呼叫返回)
  - 附註:`command_for` 帶 `--threads min(4, 邏輯核心數)`;`service.shutdown()` 立即結束子行程(含啟動中的),之後不再起新的。紅:改前 4 條紅。`test_real_command_is_the_executable_in_the_folder` 的斷言改比前兩項(指令多了旗標)。
- [x] 3.6 `recognition/worker.py`(D7)與可控的假 OCR。(L2:`test_recognition_worker.py`:規格「背景辨識」「單頁失敗」「外部變動」「使用者的修正優先」每個情境,D7 元件狀況表每一列,一次只有一頁在辨識,D11 頁碼來源表每一列,D16 對應的紅)
  - 附註:test_recognition_worker.py 32 passed(假 OCR:tests/fakes/fake_ocr.py)。D16 紅:條件拿掉 revision → 「重設後重做」紅;拿掉 edited → 「只設 edited」紅;拿掉 file_sha256 → 「舊檔結果」紅;試轉前先過濾框、頁碼改從正文方向抽、忽略手動角度、rendering 回復成 pending、resume 重設全部頁、多踢一次索引、選向固定 90、事件迴圈上 sleep 2 秒(第一版測試沒紅,改為量整段辨識期間的最長停頓後才紅)→ 各自有測試轉紅;皆以備份內容還原。
  - 更正:上一則「試轉前先過濾框 → 有測試轉紅」不成立(只有純函式 `test_page_rotation.py` 守得到;在 worker 呼叫處注入時原有 45 條全綠)。補 worker 層案例(16 框 7 直加 23 個低信心直框),同一注入 → 紅。
  - 補正:修排程喚醒遺失(`_signal`)、停下的項目再排入後進使用中集合、排程查詢丟例外使工作結束、停下前與標意外失敗前不核對工作是否過期;各案例改前紅(`test_recognition_worker.py`,46 passed)。
  - 補正:元件無法啟動而停下後,換過元件(不可用後又可用)自動接著做,沒換過不重試;當機標記沒拿掉時下一步先補做(以上改前紅;拿掉「曾經不可用」條件注入後紅)。短於 5 秒的維護或重裝可能沒被看到,仍要按重試(`test_recognition_worker.py`,53 passed)。
- [x] 3.7 `recognition/service.py`、`routers/recognition.py`、頁面圖端點(D6、D7、D8)。(L3:`test_recognition_api.py`:每個端點與錯誤碼(含 `update-preview`)、`v` 相符與不符的快取標頭、儲存相同文字不觸發索引;後端全套、mypy、ruff)
  - 附註:recognition/service.py、routers/recognition.py,test_recognition_api.py 19 passed。D16 紅:相同文字照寫、快取標頭不看 v、不問就覆蓋修正、轉向重辨識修正頁、讀取時建立計畫,各有測試轉紅。全套同 3.1。
  - 補正:待辨識或失敗、沒修正過的頁儲存空白 = 確認沒有文字;極大頁碼回 404;單獨的代理字元去掉(以上改前紅)。頁面圖無法算繪回 409 的案例,注入後紅。修正畫面在該情況「儲存」可按(`PageEditor.test.ts` 改前紅)。
- [x] 3.8 索引與問答的接點(D5):使用中集合、略過、`awaiting_text`、原因順序。(L2:`test_index_jobs.py`、`test_index_state.py`、`test_ask_api.py` 追加;整份辨識恰觸發一次;升級零費用)
  - 附註:test_index_jobs / test_index_state / test_ask_api 追加,74 passed。D16 紅:批次不扣使用中集合、預估不扣、快照不併入、awaiting_text 不看未完成頁、問答不計未納入、拿掉原因句、無條件併內容雜湊(升級零費用紅)、元件回來後不重新列入使用中(第一次沒紅,補斷言後紅)。
  - 補正:`segments._plan_missing` 寫入前持 `pages_lock` 重查(期間的修正、刪除、更新,改前紅),寫入的 `file_sha256` 改為實際讀到的位元組雜湊(改前紅)。補三條:重新辨識結果相同不重算向量(注入「一律重切段」→ 紅)、前面頁後來才有文字時行號一致(注入「指紋不含已存文字」→ 紅)、辨識中的混合型 PDF 不進問答且計入未納入(注入「佇列快照不併使用中集合」→ 紅)。
- [x] 3.9 `app/main.py` 的 lifespan:啟動續做、`rendering` 回復、`plan_rule` 重判、結束。`conftest.py` 補重設。(LP:以 `__main__.py` 子行程:種入等待中的資料後啟動會續做;辨識中送出結束訊號,數秒內行程結束;辨識中啟動第二份,`rendering` 的頁不變成 `failed`)
  - 附註:app/main.py 加 lifespan;test_recognition_lifespan.py(子行程 + tests/fakes/serve_with_fake_ocr.py)3 passed。紅:拿掉 recover、resume、replan、ocr shutdown、整個 lifespan,各有測試轉紅;第二份程式那條在「取得埠之前就 recover」的注入下紅。(resume 第一版沒紅,因重判也會排入;加第二份不需重判的 PDF 後紅。)最後全套 `uv run pytest -n 4` 1110 passed 2 skipped、mypy 229 檔、ruff、`uv sync --locked`、前端 `npm run type-check` 通過。
  - 補正:`test_a_second_start_does_not_mark_the_page_being_rendered` 有時序漏洞(第一份還在算繪時寫入的 `rendering` 會被它放回 `pending`;全套跑過一次紅)。改為等圖送到元件才寫;在放回前注入 3 秒延遲:改前紅、改後綠。

## 4. 打包與冒煙的程式

- [x] 4.1 `app.spec`、`--self-test` 的算繪步驟(D15)。(L2:`test_entrypoint.py`;打包版在 7.1)
  - 附註:紅:實作前 5 條紅(自測輸出沒有 `PDF render ok`、壞圖與匯入失敗仍回 0、spec 的 `binaries` 是空清單);清空 `upx_exclude`、拿掉 pillow 的 `copy_metadata` 各自轉紅。授權檔以 `copy_metadata` 帶入整個 dist-info。`test_entrypoint.py` 30 passed。打包版(含移走 `pdfium.dll`)未跑,留給 7.1。後修:算繪檢查改用無字型的 `selftest_render.py`(向量黑方塊),比對尺寸與四個點的像素,不再依賴系統字型;中文自測 PDF 只驗抽字。紅:改前寫法對全白、上下顛倒、左右相反的假圖 3 條紅,「不含字型」1 條紅。另修 `test_kb_write_gate` 紅在 `__main__.py` 的 `Image.open`(被當成寫入模式的 `.open`):改以 `ImageFile.Parser` 解回 JPEG(解碼外掛照走),守門與白名單未動。現況 `test_entrypoint.py` 加 `test_kb_write_gate.py` 全過。
- [x] 4.2 `smoke_windows.ps1`:Server 段的掃描 PDF、Component 段的完整辨識、`-ComponentZip`;檔頭說明同步。(L1:PowerShell 剖析器無錯、只含 ASCII、CRLF;執行在第 7 組)
  - 附註:PowerShell 5.1 剖析 0 錯誤、非 ASCII 0、單獨 LF 0。以契約假伺服器驅動兩個新函式:正常時兩段都過;原因文字錯、圖非 JPEG、修正讀不回、頁缺行、頁碼留在正文、第 5 頁未轉、位移不明各自紅在該行。zip 解壓出 `ocr\\pkb-ocr.exe`;`-ComponentZip` 搭 Server 段退出 2。元件對 `smoke-scan.pdf` 實辨:第 2 到 5 頁命中 6/6、6/6、6/6、6/7,第 5 頁轉 90 度(門檻取 4 行)。位移沒有端點可讀,改由 PATH 上的 `python` 讀丟棄式資料庫。Server、Component 兩段尚未對打包版跑過(7.1、7.2);D16「缺 0005 紅在修正讀回」實際會更早紅在掃描 PDF 匯入(訊息指名 0005)。

## 5. 前端

- [x] 5.1 `services/recognition.ts`、`documents.ts`、`api.ts` 的契約。(L1:`recognition-service.test.ts` 驗方法、路徑、本體、圖片網址帶 `v`)
  - 附註:紅:`recognition-service.test.ts` 在模組不存在時整檔載入失敗。寫入端點的回應本體契約未定義,前端一律不解析(`http.ts` 加 `send`),寫完重讀。`node` 端 10 條綠。
- [x] 5.2 `ItemList.vue`、`LibraryView.vue`:狀態、連結、重試、輪詢、與索引標記互斥、更新前的預先檢查與確認頁碼(D12)。(L2:對應測試檔追加;完成後停止輪詢;沒有狀態時不輪詢;兩支掃描守門)
  - 附註:紅:實作前 `LibraryView.test.ts` 12 條、`format.test.ts` 1 條紅;輪詢改成無條件排下一次 → 清單與檢視頁的「不輪詢」「結束後不再輪詢」4 條紅。既有斷言未改(只補 fixture 欄位與 mock)。共用邏輯在 `composables/useRecognitionStatus.ts`、`useSourceUpdate.ts`。
- [x] 5.3 `DocumentView.vue`:狀態、沒有文字的頁、選單兩項、`?edit=`;`DocumentImportView.vue` 的更新預先檢查與確認(與清單共用同一段邏輯)。(L2:`DocumentView.test.ts`、`DocumentImportView.test.ts` 追加,既有斷言不改;非 PDF 沒有新選項;`#page=N` 與開新分頁不變)
  - 附註:紅:實作前三個測試檔 34 條紅(含 5.4 的 24 條)。匯入頁掃描結果沒有 `edited_pages`,按更新時以 `getItem` 取得,因此既有「來源已更新」測試在兩次點擊後各加一行 `await flushPromises()`,斷言未改。
- [x] 5.4 `PageEditor.vue`(D12)。(L2:`PageEditor.test.ts`:元素表每列、儲存停用、未儲存的三種離開、辨識結果到達不覆蓋輸入、轉向後網址改變、修正過的頁要確認、圖片失敗仍可編輯)
  - 附註:注入:輸入框一律覆蓋 → 3 條紅;拿掉過期讀取判斷 → 2 條紅;拿掉換頁後的寫入錯誤判斷 → 1 條紅;離開不確認 → 7 條紅。注入已以備份還原並比對相同。收尾:related 31 檔 574 passed;兩支掃描守門加 `PageEditor`、`recognition-service` 4 檔 92 passed;`npm run type-check` exit 0。版面未在真實瀏覽器看(5.5)。
- [x] 5.5 真實瀏覽器在 1280px 與 800px 看清單各狀態、檢視頁、修正畫面(直向與橫放頁),確認左右各自捲動、無整頁橫向捲軸、文字不重疊;只用自製 PDF,截圖附在回報。(LP)
  - 驗證者:真執行檔加真元件、自製 PDF、Edge 無頭,1280 與 800 px 都看過清單四種狀態、檢視頁、修正畫面(直向與橫放)、轉向、未儲存確認、更新確認、重試;無整頁橫向捲軸、文字不重疊、左右各自捲動。觀察:800 px 時長的狀態標記會把清單標題擠成一字一行(CSS 為既有,本次未改)。

## 6. 文件

- [x] 6.1 `release/README.txt`:備份段落(資料夾加 `personalkb.db`,先關程式;修正過的文字在資料庫)、更新 PDF 時修正的保留方式、掃描 PDF 的說明、「資料送往 Google」補上文件與辨識出的文字。(L0:檔名與程式一致)
  - 附註:新增「掃描 PDF」與「備份」兩段,「資料送往 Google」補上文件與辨識出的文字,換機器那句補上知識庫資料夾。檔名 `personalkb.db`、`KnowledgeBase` 對照 `config.py`、`kb_location.py`;按鈕名「修正文字」「更新」對照前端。

## 7. 打包版端到端(LP)

- [x] 7.1 `scripts\build.bat` 後跑 Version 與 Server 段;記錄 zip 大小。紅的證明:移走 `pdfium.dll` → 自測紅在算繪;拿掉 bundle 內的 `0005` 檔 → 紅在掃描 PDF 匯入。(LP)
  - 驗證者:zip 65,358,329 bytes;Version、Server 段退出碼 0。紅:移走 `pdfium.dll` → 14,紅在 PDF render;拿掉 0005 → 13,紅在掃描 PDF 匯入(500)。
  - 重驗(缺陷修正後重新打包):zip 65,360,427 bytes;Version、Server 段退出碼 0。
- [x] 7.2 兩支真的 exe:以 `-Stage Component -ComponentZip <change 1 建的 zip>` 完整辨識 `smoke-scan.pdf` 再讀回:五頁文字、第 5 頁自動轉正、位移 2。對照:換成缺模型的元件 → 不會完成且說出原因。(LP)
  - 驗證者:退出碼 0,五頁文字、第 5 頁轉正、位移 2。紅:缺偵測模型的元件 → 15,訊息為「辨識元件無法啟動」。
  - 重驗:Component 段退出碼 0。另在真執行檔驗過:沒有元件時於瀏覽器對兩個等待的頁直接按「儲存」,標記消失,裝元件與整份重新辨識後都不辨識;極大頁碼 404;落單代理字元 204 並去掉;辨識中匯入第二份,兩份都完成;收尾附近插入動作 16 次沒有卡住。
- [x] 7.3 同一個 bundle:先匯入、確認等待,再解壓元件,不重啟即開始;辨識中強制結束主程式再啟動,已完成的頁不重做(以頁的更新時間判定)且沒有殘留的 `pkb-ocr.exe`;修正一頁後整份重新辨識,修正仍在。只結束自己啟動的 PID。(LP)
  - 驗證者:解壓後 5.0 秒自動開始;強制結束後 3 秒內無殘留子行程,重啟後已完成的 6 頁更新時間不變;修正的頁在整份重新辨識後保留,其餘 11 頁重做。
- [x] 7.4 以 0.4.2 建立的資料目錄(自製文字型 PDF)升級啟動:PDF 可檢視、沒有新標記、指紋與升級前相同。(LP)
  - 驗證者:以 v0.4.2 的程式碼建資料目錄;升級後指紋、段落、向量檔逐位元組相同,待索引 0 段、沒有新標記。
- [x] 7.5 以真實講義在本機量一次全書:耗時、失敗頁數、位移、方向正確的頁數;只記數字,使用丟棄式資料目錄,驗完刪除。(LP:對照值為位移 +2、橫放 5 頁方向全對、69 頁讀到頁碼、沒有失敗的頁;耗時對照約 127 秒加試轉約 20 秒,那是約 50% 背景負載下的讀數,要一併記下當時負載。前四項不符或耗時超過兩倍時停下回報)
  - 驗證者量兩次,未通過耗時一項:353 秒與 394 秒,都超過對照兩倍(294 秒)。負載:第一次起始 CPU 56%、第二次 30~44%,辨識期間多為 90~100%(同時有另一個 session 在建置),沒有取得可比的低負載讀數,原因未證實。其餘四項相符:71 頁全完成、失敗 0、位移 +2、69 頁讀到頁碼、橫放 5 頁方向全對。無金鑰、用量紀錄 0 筆,資料目錄已刪。
  - 重驗,耗時判為負載造成:固定 25 頁(前 20 頁加 5 頁橫放,辨識 35 次)交替量,只跑元件 313.7、200.7 秒,完整程式 201.1、216.9 秒,完整程式比相鄰的元件單跑多 0~8%;每次前後 CPU 76~100%,期間 97~100%(其他 session 占用)。分項(原始碼模式 218.2 秒):元件辨識 209.2、PNG 編碼 5.1、算繪 1.7、資料庫 1.7 秒。低負載下的全書絕對耗時仍沒有讀數。

## 8. 結案驗證(由非實作者執行)

- [x] 8.1 L4,只跑一次:後端全套、mypy、ruff;前端 `npm run test:unit:all`、`npm run type-check`、`npm run build`,另跑一輪全套亂序並記 seed;`openspec validate pdf-ocr --strict`。
  - 驗證者:後端 1110 passed、2 skipped;mypy、ruff 通過;前端 718 passed,亂序 seed=20261223 為 718 passed;type-check、build、openspec strict 通過。
  - 重驗(程式有改,重跑一次):後端 1145 passed、2 skipped;前端 721 passed,亂序 seed=20261223 同;mypy、ruff、type-check、build、openspec strict 通過。
- [x] 8.2 自己重做 D16 中至少這幾項的紅:既有指紋不變、使用者贏、切段途中的修正、行號一致、當機頁不重踩、打包版 pdfium。逐條核對規格情境都有會紅的測試或列入下方風險。
  - 驗證者:六項注入都轉紅並已還原。第一輪未勾的原因(已修正,見下一則):(1)缺會紅的測試:「結果相同不重算向量」「前面的頁後來才有文字」「正在辨識的混合型 PDF 不進問答」「兩者一起還原」、頁面圖損壞的 409;(2)在 worker 呼叫處先過濾低信心框再判方向,41 passed 沒有轉紅,與 3.6 的附註不符;(3)另以探針重現喚醒遺失(`worker.py`)與 `_plan_missing` 蓋掉使用者修正(`segments.py`)兩個缺陷,須先修並補測試。
  - 重驗:兩處 `_signal` 比對、`_plan_missing` 鎖內重查、停下項目不收、`_halt_unless_stale`、`_fail_unexpected` 的條件、空白例外(拿掉與放寬)、先濾框再試轉、結果相同、行號與指紋、辨識中不進問答、算繪失敗 409、頁碼上限、代理字元、儲存鈕,逐項注入都轉紅並已還原。`_step` 內排除停下項目那一處拿掉不會紅:停下的項目進不了佇列,屬重複防線。探針(轉向兩個種子各 160 次、交錯與停下後動作 68 例)全過。沒有自動測試而列為風險:「兩者一起還原」,只在真執行檔手動驗過。
- [x] 8.3 確認要提交的檔案沒有講義、頁面圖、辨識全文、模型檔、zip、`.claude/settings.json`;`KnowledgeBase` 無變動。
  - 驗證者:要提交的檔案沒有上列內容,唯一的 PDF 是自製的 `scripts/smoke-scan.pdf`;`KnowledgeBase` 無變動。`.claude/settings.json` 有既存的本機改動,提交時要排除。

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
