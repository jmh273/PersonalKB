# Tasks

## 0. 怎麼讀這份清單

- **禁止**:不 commit、不推送、不打 tag、不碰憑證與 `.env`;不動 `ocr-component/**`、`services/components/**`、`release/**`、`.github/**`、`.claude/settings.json`。與 design 不符時停下回報主 session。
- 🔴 **不得在使用者的桌面跳出選擇視窗**:不手動按、不對一般桌面上的程式送 `PUT /source-picker/`。真視窗只經由 `tools/check_source_picker.py` 的隱藏桌面。
- **驗證分級**看動到的檔案:L0 文件;L1 單一純函式;L2 有下游的模組;L3 契約、端點;LP 真實子行程或建好的執行檔;**L4 只在 4.3 跑一次**。
- **指令**:後端在 `backend/`:單檔 `uv run pytest tests/unit/<檔>`(不加 `-n`)、全套 `uv run pytest -n auto`、`uv run mypy .`、`uv run ruff check .`。前端 🔴 工作目錄用大寫磁碟機代號(`cd /C/vue/PersonalKB/frontend`):`npx vitest run tests/unit/<檔>`、`npm run type-check`。
- 🔴 **掃描式守門不在 import graph 上**:動到 `backend/app/**` 加跑 `test_kb_write_gate.py`、`test_component_download_entry.py`;動到兩個匯入頁或新增前端檔案加跑 `testids-preserved.test.ts`、`app-shell.test.ts`、`component-download-entry.test.ts`。
- 每道守門照 design D9 先看它紅,附註寫紅在哪一行。改檔前備份到 scratchpad,用備份覆寫還原,MUST NOT 用 `git checkout`。不做變異測試。預期值寫字面值。
- 1.1~1.4 與 3.1~3.2 可平行;3.3 之後依 2.x 的契約。

## 1. 後端:選擇視窗

- [x] 1.1 `services/source_picker/access.py` 的 `refusal`(D4)。(L1:`test_source_picker_access.py`:desktop 本機可用;server、非 Windows、遠端 IP、連線本地位址等於來源、`::1`、IPv4 對映的 IPv6、`Host` 為網域名稱、`localhost.evil.example`、帶埠與不帶埠、缺來源或缺 `Host`)
  - `uv run pytest tests/unit/test_source_picker_access.py`(與 1.2 的檔一起跑,共 36 通過;本條 30 列字面值)。
- [x] 1.2 `services/source_picker/dialog.py`(D1、D3)與 `conftest.py` 禁止真視窗的替換(D8)。(L2:`test_source_picker_dialog.py`:替換生效的對照;`check()` 在 Windows 通過且沒有呼叫 `Show`;起始位置不存在、是檔案、是相對路徑;篩選字串等於字面值;`uv run mypy .`)
  - `uv run pytest tests/unit/test_source_picker_dialog.py` 7 通過(含在上述 36);`uv run mypy .` 無錯。本檔另以 autouse 把 `_show` 換成丟例外,任何路徑都不會 `Show`。
  - 守門紅(改完以備份覆寫還原):conftest 的替換改成回 `[]` → `test_source_picker_dialog.py:31` DID NOT RAISE;`check` 改成呼叫(已替換的)`_show` → `:25` 不得呼叫 Show;拿掉 `_set_folder` → `:118` 起始資料夾變成 Documents(兩列都紅)。
  - 篩選的顯示名稱(design 未寫,Win32 一定要有):「支援的文件」「錄音檔」。
- [x] 1.3 `services/source_picker/service.py`(D2)。(L2:`test_source_picker_service.py`,全用假對話框:選到、取消、失敗、同時兩個、斷線、結束探針、視窗還沒出現就要關、關閉後可再開、不卡事件迴圈;D9 對應各列先看紅)
  - `uv run pytest tests/unit/test_source_picker_service.py` 10 通過(假對話框在 `tests/unit/source_picker_helpers.py`)。
  - 守門紅:旗標改成請求結束才放 → `test_a_cancelled_request_keeps_the_flag...` 紅(`:115` 預期 PickerBusyError,得 TimeoutError);拿掉輪詢的 dismiss → 斷線(`:82`)、結束探針(`:94`)、重複送(`:101`)、取消 4 條紅;改成在協程裡直接呼叫 → 9 條紅,含 `test_the_event_loop_stays_responsive...`。
- [x] 1.4 `schemas/source_picker.py`、`routers/source_picker.py`、`__main__.run_server` 設結束探針(D2、D4)。(L3:`test_source_picker_api.py`:`GET` 三種原因與可用、`PUT` 的 200/403/409/500、路由方法守門、跨來源預檢與對照;`test_serve_startup.py` 的 `run_server` 案例補「探針已設」;後端全套、mypy、ruff)
  - `test_source_picker_api.py` 16 通過、`test_serve_startup.py` 33 通過 2 略過;後端全套當時 1428 通過 2 略過,mypy、ruff 無錯。
  - 守門紅:`PUT` 改 `POST` → `test_source_picker_api.py:130`;拿掉 `PUT` 裡的檢查 → `:95` 四列(假對話框被呼叫 1 次);CORS 加 `*` → `:145`;拿掉 `set_exit_probe` → `test_serve_startup.py:185`。
  - 方法守門用 `fastapi.routing.iter_route_contexts`(FastAPI 0.166 的 `app.routes` 不直接攤平子路由)。403 與 500 的 detail 用同一句「選擇視窗打不開,請改用輸入路徑」(design 未寫 403 的文字)。
- [x] 1.5 `__main__.py` 自測加 `source picker` 一步(D8)。(L2:`test_entrypoint.py`:通過時印出該步;`check` 丟例外時退出 1 並指名這一步)
  - `test_entrypoint.py` 35 通過。守門紅:自測步驟表拿掉 `source picker` → `test_entrypoint.py:413`、`:426`。
- [x] 1.6 `tools/check_source_picker.py`(D8)。(LP:對原始碼模式跑完全部案例;先以「不送 `IDCANCEL`」的暫時版本看「斷線後視窗消失」那條紅;建立桌面失敗時非零退出且沒有啟動主程式)
  - `uv run python tools/check_source_picker.py`(原始碼模式)8/8 通過。
  - 守門紅:`dialog.dismiss` 暫時不做事 → 「中斷連線」8 秒內視窗沒有關閉(退出碼 1,6/8;Ctrl+Break 也因視窗占住而失敗),已還原。
  - 建立桌面失敗(以 scratchpad 腳本把桌面名改成不合法的值)→ `CreateDesktopW 失敗(Win32 錯誤 161);沒有啟動主程式`,退出碼 2,啟動函式呼叫 0 次。
  - 實作要點:`subprocess.STARTUPINFO` 沒有 `lpDesktop`(會被忽略而跳在使用者桌面),改用 ctypes `CreateProcessW`,啟動主程式前先以小行程證明桌面;行程放進 job,只結束自己啟動的。
  - 觀察:視窗消失後對話框執行緒還要收尾,這段時間的新要求仍得 409(實測 0.2 秒間隔重試被拒 1~2 次)。

## 2. 契約:兩側一起改

- [x] 2.1 讀取端點改 `paths`、`preselect` 改清單(D5):`source_scan.normalize_inputs`、`find_preselect`、`doc_scan`、兩個 `imports` 服務、`schemas/{library,documents}.py`、兩個 router;同一步改前端 `services/{api,documents}.ts` 的型別與函式,兩頁先以 `[path]` 呼叫。(L3:`test_source_scan.py`、`test_doc_scan.py`、`test_imports_api.py`、`test_doc_import_api.py` 補多檔、同組去重、不同資料夾、混入資料夾、空清單、不支援格式、舊本體 `{path}` 得 422;`api.test.ts`、`documents-service.test.ts`;後端全套、mypy、`npm run type-check`)
  - 後端全套 1448 通過 2 略過、mypy、ruff 無錯;`npx vitest run` 的 `api.test.ts` 10、`documents-service.test.ts` 7 通過;`npm run type-check` 無錯(在 3.x 完成後跑)。
  - 有一則與本次無關的警告:全套某次跑出 `app/services/ocr/service.py` `_close_if_idle` 的 `release unlocked lock`(測試間 `reset()` 換鎖的既有競態;本次只在該檔加 `action` 欄位)。最後一輪沒有出現。
- [x] 2.2 `needs_recognition` 取代 `warning` 裡的元件附註(D7):`ocr.Availability.action`、`doc_imports`、`schemas/documents.py`、`services/documents.ts`。(L3:`test_doc_import_api.py` 改寫 `_component_note` 相關兩條,補整份與部分頁、四種狀態、太舊與比程式新的 `action`、維護中與可用為 `null`、檔名調整的 `warning` 仍在;後端全套、mypy、`npm run type-check`)
  - 同 2.1 的全套;`test_doc_import_api.py` 原 `_component_note` 的兩條改驗 `needs_recognition`,參數含未安裝、太舊、比程式新、損壞、不支援、維護中、可用,另加改名附註仍在一條。`test_ocr_service.py` 一條期望值補 `action="install"`。
- [x] 2.3 `smoke_windows.ps1`:四處讀取端點的本體改 `paths = @(...)`,Server 段加 `GET /source-picker/`(D8),檔頭說明同步。(L1:PowerShell 剖析器無錯、只含 ASCII、CRLF;執行在 4.1)
  - PowerShell 剖析器 0 錯;非 ASCII 0、裸 LF 0(CRLF 946 行);舊本體 `@{ path = ` 0 處;`test_smoke_pdf_payload.py` 2 通過、`test_release_workflows.py` 6 通過。執行結果見 4.1。

## 3. 前端

- [x] 3.1 `services/http.ts` 的 `HttpError`、`services/sourcePicker.ts`(D6)。(L2:`api.test.ts` 既有錯誤訊息斷言不改;`source-picker-service.test.ts` 驗方法、路徑、本體、中止訊號)
  - `api.test.ts` 10(既有錯誤訊息斷言沒改)、`source-picker-service.test.ts` 3 通過。`HttpError` 不能用建構子參數屬性(`erasableSyntaxOnly`),改一般欄位。
- [x] 3.2 `utils/ocrNotice.ts`(D7)。(L1:`ocrNotice.test.ts`:兩張表每一列的全文字面值與連結、大小為 `null`、有 `job`、元件可用、超過 10 頁;D9 對應兩列先看紅)
  - `ocrNotice.test.ts` 15 通過。
  - 守門紅:不支援改成叫人安裝 → 「不支援」與 `ocrNotice.test.ts:57` 紅;大小寫死 89 MB → `:64` 紅。
- [x] 3.3 `components/SourcePicker.vue`(D6)。(L2:`SourcePicker.test.ts`:元素表每一列的出現與不出現、查詢中停用、取消不發事件、403 與 500 改輸入框、409 不改、連線中斷的句子、卸載時中止、NAS 與其他環境的說明、按鈕沒有 `primary`)
  - `SourcePicker.test.ts` 16 通過。
- [x] 3.4 匯入文件頁改用 `SourcePicker`,加匯入前說明、結果說明、空清單說明與說明句(D6、D7)。(L2:`DocumentImportView.test.ts` 的 `read` 輔助函式改走選擇視窗;補多檔預選、已匯入的不勾、取消後清單與勾選及結果不變、記住的位置、重新讀取用 `source_dir`、`?path=` 在可用與不可用兩種情況、說明出現與消失、連結目的地、改 `warning` 不影響連結、讀不到元件資訊時不顯示也不報錯)
  - `DocumentImportView.test.ts` 38 通過。
  - 守門紅:連結改成看 `warning` 文字 → 「連結只看 needs_recognition」2 列紅(`DocumentImportView.test.ts:549`),已還原。
- [x] 3.5 匯入錄音頁改用 `SourcePicker`、空清單說明與說明句(D6)。(L2:`ImportView.test.ts` 同上的共用部分,另補兩組檔案都預選、「改用文件匯入」的連結不變)
  - `ImportView.test.ts` 24 通過。
- [x] 3.6 更新 `testids-preserved.test.ts`(D6:只搬 `path-input`、`read-btn`,註解寫明)。(L2:三個掃描式守門加兩頁與 `SourcePicker` 的測試、`npm run type-check`;暫時從 `SourcePicker.vue` 拿掉 `read-btn` 看它紅)
  - 三個掃描式守門加兩頁與 `SourcePicker` 的測試共 139 通過;`npm run type-check` 無錯。守門紅:`SourcePicker.vue` 拿掉 `read-btn` → `testids-preserved.test.ts:231`,已還原。

## 4. 收尾

- [x] 4.1 打包版驗證:`scripts/build.bat` 建置後跑 `smoke_windows.ps1` 的 Version 與 Server 段。(LP:自測印出 `source picker` 一步;冒煙含「建立再讀回」且選擇視窗回報可用;對照:以 2.3 改之前的冒煙腳本對新的執行檔跑,紅在讀取端點)
  - `VERSION=0.5.0-picker scripts\build.bat` 退出 0(另給版號,免得產物看起來像已發佈的 v0.5.0;`backend/_version.txt` 事後還原)。建置會刪掉重建 `dist\PersonalKB`,事前確認裡面只有建置產物。
  - `smoke_windows.ps1 -Stage Version` 與 `-Stage Server` 皆退出 0:自測印出 `source picker ok`;Server 段印出「the file dialog is reported as available」與各項建立再讀回。
  - 對照:改之前的冒煙腳本(scratchpad 複本)對同一執行檔 → 退出 13,紅在讀取端點 `(422) Unprocessable Content`。
- [x] 4.2 `tools/check_source_picker.py --exe` 對建好的執行檔跑完全部案例。(LP:附各案例的結果與耗時)
  - `uv run python tools/check_source_picker.py --exe ..\dist\PersonalKB\PersonalKB.exe` 8/8 通過,退出 0。案例耗時(秒):多選兩檔 1.99、資料夾 1.57、取消 2.96、第二個要求 3.47、/version 3.09(回應 25 毫秒)、TOPMOST 3.36、中斷連線 7.10(0.31 秒視窗消失,3.99 秒再開出,409 一次)、Ctrl+Break 3.58(0.94 秒正常結束)。
- [x] 4.3 品質閘:後端全套、mypy、ruff;前端 `npm run test:unit:all`、`npm run type-check`、`npm run build`;`openspec validate import-source-picker --strict`。(L4,只跑這一次;新增了測試檔,前端與後端各跑一輪亂序並記 seed,專案沒有亂序工具的一側寫明未跑)
  - 後端 `uv run pytest -n auto` 1448 通過 2 略過;`mypy .` 264 檔無錯;`ruff check .` 通過。
  - 前端 `npm run test:unit:all` 58 檔 930 通過;`npm run type-check`、`npm run build` 成功;`openspec validate import-source-picker --strict` 通過。
  - 亂序:前端 `npx vitest run --sequence.shuffle --sequence.seed=20261224` 930 通過。後端沒有亂序工具,未跑。
- [x] 4.4 對照 specs 逐條 scenario 列出由哪個測試守;守不到的寫成「沒驗什麼、為什麼、壞了會怎樣」。(L0:design 的兩項已知未驗風險照列,不寫成已驗)
  - 對照表見本檔第 5 節。

## 5. scenario 與守它的測試(4.4)

簡稱:`api`=`test_source_picker_api.py`、`svc`=`test_source_picker_service.py`、`工具`=`tools/check_source_picker.py`、`DocView`/`RecView`=兩個匯入頁測試、`SP`=`SourcePicker.test.ts`。

| spec / scenario | 守它的測試 |
| --- | --- |
| source-picker 選多個檔案、選資料夾 | DocView「選多個檔案」、`test_imports_api` 多檔與資料夾 `preselect` 空、工具前兩案 |
| 本機使用、用自己的區網位址 | `test_source_picker_access`、`api` GET 可用、冒煙 Server 段 |
| 從別台電腦連進來、DNS 重新綁定、NAS 容器 | `api` GET 原因與 PUT 403(假對話框 0 次)、SP 各原因的輸入框 |
| 跨來源請求 | `api` 預檢與對照、路由方法守門 |
| 視窗開著、其他功能照常 | SP「等待中」、`svc` 事件迴圈、工具 /version 與 TOPMOST |
| 兩個分頁 | `api` 409、SP 409、工具第二個要求 |
| 取消 | DocView、RecView「取消」逐字比對畫面、工具取消 |
| 關掉分頁、結束主程式 | `svc` 斷線與探針、SP 卸載中止、工具中斷連線與 Ctrl+Break、`test_serve_startup` |
| 再次選擇、資料夾已刪除 | 兩頁「記住的位置」、`test_source_picker_dialog` 起始位置 |
| 開啟失敗、NAS 上輸入路徑 | `api` 500、SP 403/500 與 server 說明、DocView「開不了視窗」 |
| document-import 指定來源各條 | `test_doc_scan`、`test_doc_import_api`(多檔、不同資料夾、不支援、舊本體)、DocView(已匯入不勾、空清單) |
| 只有 TXT 的組、只有字幕、從錄音匯入頁轉過來 | 既有 `test_doc_*`、RecView「改用文件匯入」、DocView `?path=` 三條 |
| 文字抽取的前提、亂碼頁各條 | 既有 `test_extract_*`、`test_doc_import_api`;附註部分改由 `needs_recognition` 案例 |
| 匯入前說明各條 | `ocrNotice.test.ts` 第一張表、DocView「匯入前的辨識說明」 |
| 匯入結果各條(部分頁、整份、四種狀態、同時改名) | `ocrNotice.test.ts` 第二張表、`test_doc_import_api` 參數列與改名條、DocView「匯入結果」 |
| recording-import 各條 | `test_source_scan`、`test_imports_api`(同組一次、兩組、舊本體)、RecView(兩組預選、沒有錄音) |
| app-shell 說明句、testid、匯入行為不變 | 兩頁「說明句」、`testids-preserved`、兩頁既有匯入案例 |

沒驗什麼、為什麼、壞了會怎樣:

- 真實桌面上視窗是否在最前面、有沒有鍵盤焦點(design 已知未驗):自動驗證在不顯示的桌面,只證明 `TOPMOST` 旗標。壞了要從工作列點開視窗。
- GitHub 執行機能否建立對話框物件(design 已知未驗):沒在那裡跑。不能的話發版在自測 `source picker` 失敗。
- 真瀏覽器的整條操作(按鈕到清單)沒有跑:按下去會在使用者桌面開視窗。前端以替身測、後端以 HTTP 測;兩側契約對不上的風險由冒煙(讀取端點)與型別宣告分別守,`PUT /source-picker/` 與匯入結果的 `needs_recognition` 沒有跨端實跑。
- 真的關分頁或重新整理、經 vite 代理的斷線、主控台 Ctrl+C:工具用的是直接關 socket 與 Ctrl+Break。壞了會留下視窗,之後得到 409。
- 第二台電腦、區網位址監聽、NAS 容器:只以假的來源 IP 與模式測。壞了會顯示錯的輸入方式,或視窗開在主機上。
- 起始資料夾不存在時的真 `Show`:只驗到 `initial_folder` 回 None(不呼叫 `SetFolder`)。
- 版面(兩顆按鈕靠左、輸入框寬度上限、說明位置的視覺)沒有在瀏覽器看。

## 6. 獨立驗證後的三個修正

- [x] 6.1 等待選檔期間停用「匯入」與清單上的「更新」;匯入、更新(含比對與確認框)中不能開選擇視窗;輸入框模式匯入中「讀取」停用且 Enter 不送(L2:兩個匯入頁測試)。
  - 先紅:`DocumentImportView.test.ts:575`(等待中)、`:596`(更新中仍可選檔)、`:619`(Enter 仍讀取);`ImportView.test.ts:399`、`:418`、`:443`。「匯入進行中不能開選擇視窗」改之前就成立,只補測試。
  - 後綠:兩檔 42 與 28 通過。
- [x] 6.2 `initial_folder` 與讀取端點共用 `source_scan.clean_path` 去空白與成對雙引號(L2:`test_source_picker_dialog.py`)。
  - 先紅:帶引號與前後空白 4 列,`test_source_picker_dialog.py:64`。後綠:11 通過;`test_source_scan.py` 21、`test_kb_write_gate.py` 與 `test_component_download_entry.py` 12 通過。
- [x] 6.3 `App.vue` 全站 `button:disabled` 變淡、游標 `not-allowed`(L2:`app-shell.test.ts`)。
  - 先紅:`app-shell.test.ts:271`。後綠:34 通過。讀碼:既有停用樣式(`ConversationList` `.icon-btn`、`PageEditor`、`PageLinkEditor`、`PagePane`、`TranscriptList` `.page-ref`、`PlayerView` `.edit-pages`)同為 0.5 與 `not-allowed`,不會疊加變淡;概念圖「返回」只是跟著變淡。沒有在瀏覽器看。
- [x] 6.4 重跑驗證(L4、LP)。
  - 前端 `test:unit:all` 58 檔 939 通過(含三個掃描式守門)、`type-check`、`build` 成功;後端 `pytest -n auto` 1452 通過 2 略過、`mypy .` 264 檔、`ruff check .` 無錯;`openspec validate --strict` 通過。
  - 重建前 `dist\PersonalKB` 沒有資料庫、`KnowledgeBase`、`.env`、`ocr`。`VERSION=0.5.0-picker` 重建成功;冒煙 Version、Server 退出 0;`check_source_picker.py` 原始碼與 `--exe` 各 8/8。
- [x] 6.5 讀取來源清單期間(選檔後、輸入框「讀取」、`?path=` 自動讀取)停用「匯入」、「更新」與選檔元件;原本分散的條件併成每頁一個 `locked`(L2:兩個匯入頁測試;L4:前端全套)。
  - 先紅:13 條(`DocumentImportView.test.ts` 8、`ImportView.test.ts` 5),紅在 `:655`、`:665`、`:676`、`:688`、`:704`、`:711` 與 `:479`、`:489`、`:505`、`:518`。
  - 後綠:兩檔 50 與 33 通過;三個掃描式守門 62;`test:unit:all` 58 檔 952 通過;`type-check`、`build` 成功;`openspec validate --strict` 通過。後端沒動,沒有重跑後端測試。
  - 併成一個判斷的附帶效果:匯入中「更新」、更新中「匯入」也停用(有測試)。

