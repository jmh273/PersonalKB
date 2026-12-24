# Tasks

## 0. 怎麼讀這份清單

- **禁止**:不推送、不打 tag、不建 Release、不手動觸發 workflow、不碰憑證;不動 `release/update.bat`、`release/update-select.ps1`、`scripts/build.bat`、`backend/app.spec`、`backend/app/services/documents/**`、`.claude/settings.json`;`KnowledgeBase` 只讀。講義 PDF、頁面圖、辨識全文、逐字稿 MUST NOT 進 repo,也不用來當測試資料。與 design 不符時停下回報主 session。
- 正式的 `pins.OCR_PIN` 在整份 change 內維持 `None`。填入正式值不在任務內(見文末)。
- **驗證分級**看動到的檔案:L0 文件;L1 單一純函式;L2 有下游的模組;L3 契約、端點、schema;LP 在建好的執行檔或真實子行程上量;**L4 只在 8.1 跑一次**。驗證後有補正時,補完重跑一次 L4。
- **指令**:後端在 `backend/`:單檔 `uv run pytest tests/unit/<檔>`(不加 `-n`)、`uv run mypy .`、`uv run ruff check .`。前端 🔴 工作目錄用大寫磁碟機代號(`cd /C/vue/PersonalKB/frontend`):`npx vitest run tests/unit/<檔>`、`npm run type-check`。元件在 `ocr-component/`:`uv run pytest`、`uv run mypy .`、`uv run ruff check .`。
- 🔴 **掃描式守門不在 import graph 上**:動到 `backend/app/**` 的寫檔碼要加跑 `test_kb_write_gate.py`;動到 `SettingsView.vue` 要加跑 `testids-preserved.test.ts` 與 `app-shell.test.ts`。
- 每道守門照 design D14 的方式先看它紅,附註寫紅在哪一行。改檔前備份到 scratchpad,用備份覆寫還原,MUST NOT 用 `git checkout`。不做變異測試。測試預期值寫字面值。
- 打包前確認 C 槽可用空間 > 3 GB;對照用的 bundle 驗完即刪。
- 第 1 組與第 2、3 組互不相依,可平行;第 4 組依賴第 3 組;第 5 組只依賴 3.6 的契約;第 7 組要全部完成。

## 1. 元件本體(`ocr-component/`)

- [x] 1.0 讀探針的完成版報告,把 design D15 的「待實測」逐項換成實測值;與設計衝突時停下回報。(L0:D15 已無「待實測」,仍未測的項目列在 D15 末段;`--threads` 預設值定在 D3,排除清單補在 D13)
- [x] 1.1 建立獨立 uv 專案:`pyproject.toml`(相依以 design D15 的版本 `==` 釘死)、`uv.lock`、`.python-version`、mypy strict 與 ruff 設定、`version.py`;根 `.gitignore` 補元件的產物與 `backend/ocr/`、`backend/ocr-work/`、`backend/ocr-old/`。(L2:`uv sync --locked` 成功;`git status` 看不到產物;`backend/` 的 `uv.lock` 無差異)
  - 附註:`uv sync --locked --all-groups` 退出碼 0(rapidocr 3.10.1 等照 D15 釘版);放探測檔後 `git status` 看不到 `backend/ocr*`;`backend/uv.lock`、`pyproject.toml` 無差異。
- [x] 1.2 `protocol.py`:D2 的訊息編解碼、大小上限、錯誤代碼。(L1:`tests/test_protocol.py`,含中文往返、壞 JSON、錯誤版本、超過上限)
  - 附註:改前紅:`tests/test_protocol.py` 收集失敗(`cannot import name 'protocol'`);改後 19 通過。
- [x] 1.3 `make_selftest_image.py` 與 `assets/selftest.png`:自編繁體中文兩行以上;另提供淡字圖給測試用。(L1:重跑產生程式後,圖仍可辨識出相同文字)
  - 附註:自測圖 900x260 兩行(`make_selftest_image.py`,微軟正黑體只用來畫圖)。淡字圖在 `tests/assets/faint.png`:第二行下半遮掉,信心約 0.48。
- [x] 1.4 `engine.py` 與 `netguard.py`:D3 的設定;啟動前檢查模型檔;位元組解碼;`None` 轉空清單;座標為原圖像素。(L2:`tests/test_engine.py`:自測圖文字相符、空白圖為空、淡字行仍回傳、非圖片回 `bad_image`、模型缺檔指名檔案、連線被擋且有對照組。紅的證明照 D14「離線」「低信心不丟」)
  - 附註:紅在:拿掉 `Global.text_score=0.0` → `test_engine.py:71`(只剩 1 行);清空 netguard 攔截事件 → `test_engine.py:138`(guarded 變成 connected)。離線對照(拿掉 `model_path` 加空模型資料夾)是常駐測試 `test_package_would_download_without_model_path`。
- [x] 1.5 `server.py`、`__main__.py`:讀取執行緒先於重套件啟動、fd 1 轉向、就緒前先辨識一次、`--serve`/`--threads`/`--self-test`/`--version`。(LP:`tests/test_server.py` 以真實子行程驗:就緒、連續三張、壞請求後仍可用、不支援的協定版本、stdin 關閉即結束、父行程被強制結束 5 秒內消失。紅的證明照 D14「協定不混字」「父行程死亡」)
  - 附註:紅在:拿掉 fd 1 轉向 → `test_server.py:54`(就緒行 JSONDecodeError);stdin EOF 不結束 → `:157`(5 秒未結束)與 `:255`(父行程死亡 idle、busy 兩例)。
  - 附註:fd 0 也搬走並改指空裝置:拿掉那行後元件啟動卡死(測試 100 秒逾時,退出碼 124),是 Windows 上讀取執行緒與原生 DLL 載入互卡。
  - 附註:元件全套 56 通過(約 28 秒);mypy、ruff 通過。`test_server.py` 以主程式自己的 `Worker` 對過協定。

## 2. 元件的打包、冒煙與發佈流程

- [x] 2.1 `ocr.spec` 與 `tools/build.py`:D13 的內容、`component.json`、授權檔收集(缺一即失敗)、zip 與 `.sha256`。(LP:實際建置一次,記錄 zip 與解壓大小、檔數;拿掉一份授權檔時建置失敗)
  - 附註:zip 93,382,791 bytes、解壓 211,157,933 bytes、199 檔。`onnxruntime.dll`、ffmpeg、PIL 三模組排除前後,7 張自製圖(含自測、淡字、旋轉、空白)的框、文字、分數完全相同,stderr 皆 0 bytes。
  - 附註:紅在:暫移 venv 的 pillow `LICENSE` → `[BUILD] no license file found for bundled package pillow`、退出碼 1、沒有 zip(已移回)。授權依實際收進的模組推得,對不到套件也失敗。
- [x] 2.2 `tools/smoke_packaged.py --zip <檔>`:只用標準函式庫;解到含中文與空白的暫存路徑、清空 PATH、工作目錄設在別處;檢查內容(全部在 `ocr/` 下、授權檔、無 ffmpeg、無測試工具、VC++ 執行階段 DLL)、`--self-test`、協定辨識一張、關閉 stdin 後 5 秒內結束。每段一個退出碼與標籤。(LP:對 2.1 的 zip 為 0;刪模型 → 紅在自測並指名檔案;未排除 ffmpeg 的 zip → 紅在內容)
  - 附註:對正式 zip 為 0(Python 3.12 與 3.15 各一次)。紅:未排除 ffmpeg 的 zip → 10,指名 `opencv_videoio_ffmpeg510_64.dll`;拿掉 rec 模型 → 11,指名 `PP-OCRv6_rec_small.onnx`;以假元件回錯字 → 12、關 stdin 不結束 → 13。
- [x] 2.3 `scripts/verify_release_assets.ps1` 加 `-OcrVersion <N>`:預期 `pkb-ocr-v<N>-windows-x64.zip` 與 `.sha256`,沿用退出碼 20 到 23;既有參數行為不變;只含 ASCII、CRLF。(LP:少檔 20、多檔 21、雜湊不符 22、完整 0;原有用法再跑一次完整與少檔)
  - 附註:改前 `-OcrVersion` 不是參數(退出碼 1);改後以自製小 zip 實跑:完整 0、少 .sha256 20、多檔 21、竄改 zip 22;`-OcrVersion v1` 或併用 `-Version` 為 2;原用法完整 0、少檔 20。雜湊檔名定為 `<zip 檔名>.sha256`。
- [x] 2.4 `.github/workflows/release-ocr.yml`(D13):三個 job;tag 與版本的檢查抽成可在本機跑的 `ocr-component/tools/check_tag.py`;摘要印出釘選值三項;建立後確認 latest。(L1:`check_tag.py` 對 `ocr-v1` 過、`ocr-v2`、`ocr-1`、`ocr-v01`、`v1.0.0` 紅)
  - 附註:`check_tag.py`:`ocr-v1` 為 0;`ocr-v2`(TAG-VERSION)、`ocr-1`、`ocr-v01`、`v1.0.0`(TAG-FORMAT)為 1。workflow 只做過 YAML 剖析,沒在 CI 跑過。
  - 附註:2.1、2.2 MUST 配合:`uv run python tools/build.py`(無參數)產出 `ocr-component/dist/pkb-ocr-v<N>-windows-x64.zip` 與 `.zip.sha256`;`python tools/smoke_packaged.py --zip <檔>` 只用標準函式庫;`uv sync --locked --all-groups` 後有 pytest。
- [x] 2.5 `backend/tests/unit/test_release_workflows.py`:D14 的「workflow 觸發互斥」「更新程式不選元件」;後者以 `powershell` 載入真正的 `update-select.ps1`,非 Windows 跳過。(L2:該檔通過;兩項各看過紅)
  - 附註:`test_release_workflows.py`。紅在:app 的 tags 改 `*v*` → :51;拿掉 `--latest=false` → :60;發佈步驟拿掉 `if` → :69。
  - 附註:D14 寫的對照「`^v` 放寬成 `v`」實測結果不變(`ocr-v1` 本來就缺次版號與修號,仍選到 `v0.4.2`);測試改用放寬成 `v[0-9]+` → `error 9`。

## 3. 主程式:管理與呼叫

- [x] 3.1 `services/ocr/protocol.py` 與 `worker.py`(D4、D6)。(LP:`test_ocr_worker.py` 以 `[sys.executable, fake_component.py]` 當指令,涵蓋 D14 列的每一種假元件行為;逾時值由測試縮短;每例結束後斷言沒有殘留子行程)
  - 附註:`test_ocr_worker.py` 20 通過。紅在:不清 `_PYI_*` → :64;不帶 `CREATE_NO_WINDOW` → :79;stdin 改在本執行緒寫 → :132(`crashed` 而非 `timeout`);`kill` 改為不做事 → :92、:98、:114。
- [x] 3.2 `services/components/pins.py`、`status.py`:D8、D11 的狀態判定與 `reason` 文案。(L2:`test_component_status.py`:五種狀態、太舊、太新、亂碼描述檔、只有資料夾、非 Windows、刪掉資料夾後立即變回未安裝)
  - 附註:`test_component_status.py` 16 通過(與 3.3 合計 51)。把 unsupported、未提供的 `action` 改成 `None` → `test_components_api.py:89、:99`。
  - 附註:描述檔欄位定為 `{"name":"ocr","component_version":<int>,"protocol":<int>,"engine":...}`;design 沒寫欄位名,2.1 的 `build.py` MUST 照此寫。
- [x] 3.3 `component_files.py`:三個資料夾、目的地檢查、安全解壓、換位與重試、移除、啟動回復;加入 `test_kb_write_gate.py` 白名單並比照 `vector_store` 補一條錨點。(L2:`test_component_files.py`:D14「安全解壓」每種惡意項目與正常 zip、換位第二步失敗會還原、D7 回復表四種組合、目的地在外時拒絕;加跑 `test_kb_write_gate.py`,並確認白名單拿掉該檔時會紅)
  - 附註:紅在:不查名稱 → `test_component_files.py:88` 6 例;略過壞項目 → 19 例;不計實際大小 → :119;換位失敗不還原 → :147/:176;不查目的地 → :234。
  - 附註:寫檔守門加入白名單前、以及拿掉該條後,皆紅在 `component_files.py` 各寫檔行(`test_kb_write_gate.py:198`)。
- [x] 3.4 `services/ocr/service.py`:`availability`、`recognize`、`maintenance`、閒置關閉。(L2:`test_ocr_service.py`:沒有元件時回 `not_installed` 且沒有連線與子行程、三次共用一個行程、當掉後可重啟、維護期間先等目前這張、閒置後行程消失)
  - 附註:`test_ocr_service.py` 12 通過。紅在:維護不等目前這張 → :124、:147;不做閒置關閉 → :156;排隊者繞過維護狀態 → :130。
  - 附註:原本鎖內另有一道維護檢查,注入後仍綠(`availability()` 已涵蓋),已刪。
- [x] 3.5 `installer.py`(D9、D10)。(L2:`test_component_installer.py` 以本機假伺服器涵蓋 D14 列的每一種回應;另驗取消不留檔也不算失敗、重複要求被拒、空間不足不連線、自測失敗不換位且舊版仍在、更新成功後版本改變、進度數字遞增到總數)
  - 附註:`test_component_installer.py` 27 通過。紅在:不比雜湊 → :111;不限大小 → :137;跳過自測 → :163;不查空間 → :154。
- [x] 3.6 `schemas/components.py`、`routers/components.py`、註冊路由;`__main__.serve()` 加啟動回復;`conftest.py` 的 `isolate_runtime_state` 補重設。(L3:`test_components_api.py` 驗 D11 每個端點與錯誤碼;後端全套、mypy、ruff)
  - 附註:`test_components_api.py` 18 通過(實作前 17 失敗)。全套 `pytest -n 4`:837 passed;mypy 187 檔無問題;ruff 通過。
  - 附註:路由註冊在 `app/routers/__init__.py`(本專案的註冊處),`main.py` 未改。
- [x] 3.7 `test_component_download_entry.py`:D14「只從頁籤下載」的後端掃描。(L1:通過;暫加一次違規呼叫時紅在該檔該行)
  - 附註:3 通過;在 `app/routers/documents.py` 暫加一次呼叫 → 紅在 `test_component_download_entry.py:62`,訊息 `app/routers/documents.py:72 start_download`;已以備份還原。

## 4. 發版守門與開發工具

- [x] 4.1 `backend/tools/check_component_pin.py`(D8):只用標準函式庫,錯誤全部列出後以非零結束。(L1:`test_check_component_pin.py`:空值、`"0"*64`、`"a"*64`、大寫雜湊、loopback 網址、大小 0、版本過低各紅在自己的代碼;形狀正確的值為 0。另直接執行一次,現況 MUST 以 `[PIN-EMPTY]` 失敗)
  - 附註:13 通過;拿掉網址比對 → `test_check_component_pin.py:63、:70`。現況直接執行:`[PIN-EMPTY]`,退出碼 1。
- [x] 4.2 `scripts/smoke_windows.ps1`:Version 段加「主程式不含元件」(退出碼 16 `[SMOKE-CONTENTS]`);Server 段開頭加「沒有元件」,結尾加亂碼描述檔為 `broken` 且文字文件匯入照常;新增 `-Stage Component`(退出碼 15 `[SMOKE-COMPONENT]`):在丟棄式資料夾 `PUT`、等到 `installed`、移除、確認資料夾消失;`All` 不含 Component。檔頭說明同步。(LP 併入第 7 組;本條先以 PowerShell 剖析器確認無語法錯誤、只含 ASCII)
  - 附註:PowerShell 5.1 剖析 0 錯誤、非 ASCII 0、全 CRLF(本機沒有 pwsh,未以 pwsh 剖析)。另以原始碼模式後端代替執行檔:Server 段 0;Component 段(假元件、本機伺服器)0;紅:雜湊改一字、未填釘選值、預先裝好、狀態不回 broken 皆 15;`_internal` 放 `cv2` 等或旁邊有 `ocr` 為 16。打包版仍待第 7 組。Server 段的元件狀態檢查用退出碼 15。
- [x] 4.3 `.github/workflows/release.yml`:`version` job 加取出原始碼與 `check_component_pin`;`windows` job 在 Server 段後加 `-Stage Component`。(L2:`test_release_workflows.py` 補斷言兩步都在、前者位於 `version` job;拿掉任一步時紅)
  - 附註:改前紅在 `test_release_workflows.py:78`、`:87`;改後再各拿掉一次仍紅在同兩行。
- [x] 4.4 `backend/tools/run_with_local_component.py --zip <檔>`:在行程內換釘選值、起 loopback 檔案伺服器、呼叫 `serve()`;拒絕在凍結環境執行。(LP:對 2.1 的 zip 走完下載、辨識就緒、移除一次)
  - 附註:原始碼模式後端、丟棄式 `PKB_DATA_DIR`、真的 zip:`not_installed` → PUT 202 → downloading、installing → installed 版本 1(5.6 秒)→ `service.recognize` 讀出自測圖兩行 → DELETE → `not_installed`、資料夾消失。`sys.frozen` 為真時退出碼 2。結束後沒有 `pkb-ocr.exe`。
- [x] 4.5 `test_update_keeps_component.py`:D14「更新保留元件」。(LP:Windows 上通過;改用加了 `/PURGE` 的那行時紅)
  - 附註:`test_update_keeps_component.py` 通過;同一行加 `/PURGE` → `ocr` 內容斷言紅(`:69`)。只對暫存資料夾執行那一行。

## 5. 設定頁的「元件」頁籤

- [x] 5.1 `services/components.ts` 與 `utils/format.ts` 的 `formatMegabytes`(1 MB = 1048576 位元組,四捨五入到整數)。(L1:`format.test.ts` 追加;`services-qa.test.ts` 同形的新測試檔驗方法與路徑)
  附註:紅在 `format.test.ts:37`(`formatMegabytes is not a function`);`components-service.test.ts` 改前因模組不存在整檔失敗。改後 8 與 5 條通過。
- [x] 5.2 `ComponentsPanel.vue`(D12)。(L2:`ComponentsPanel.test.ts`:元素表每一列的出現與不出現;停用狀態;下載中輪詢、結束後停止、卸載時清掉計時器;取消;確認框文字與取消;錯誤顯示在列內)
  附註:以空樣板元件取代實作重跑,24 紅 1 過(紅在 `ComponentsPanel.test.ts:99` 起的元素、呼叫斷言);過的那條(卸載後不再排程)補了呼叫次數錨點,另拿掉 `!alive` 紅在 `:198`。改後 25 條通過。輪詢讀取失敗時保留清單、下一秒再試。
- [x] 5.3 `SettingsView.vue` 加第五個頁籤 `components`/「元件」。既有測試只准改這些:`SettingsView.test.ts` 的 `TAB_IDS`、`TAB_LABELS`、`tabIndexes()` 的長度、左鍵繞回與 End 的目標由 `kb` 改 `components`;附註列出改前改後。`testids-preserved.test.ts` 只追加。(L2:`npx vitest related --run src/views/SettingsView.vue`、兩支掃描守門、`npm run type-check`;新斷言先對改動前跑一次看紅)
  附註:改前紅:`SettingsView.test.ts:320`、`:341`、`:405`(找不到 `tab-components`),`testids-preserved.test.ts:233`(缺 `panel-components`、沒有面板檔),`settings-components-tab.test.ts`(新檔)2 條。既有測試改動:`TAB_IDS`/`TAB_LABELS` 4 項 → 5 項(加 `components`/「元件」);兩處 `tabindex` 陣列 4 → 5 個;左鍵繞回、其後右鍵的起點、End 與 Home 的起點由 `kb` → `components`;測試名稱字串未改(「四個 tab」仍是舊字)。`testids-preserved` 只追加。改後 related 20 檔 407 條、掃描守門 3 檔 60 條、type-check 退出碼 0。
- [x] 5.4 前端掃描:`installComponent` 只有 `ComponentsPanel.vue` 匯入,附錨點。(L1:暫時在另一個檔匯入時紅)
  附註:`component-download-entry.test.ts`;在 `SettingsView.vue` 暫加具名匯入紅在 `:43`、整包匯入紅在 `:49`,以備份還原。看不到字串拼接與繞過服務層的 fetch。
- [x] 5.5 真實瀏覽器在 1280px 與 800px 各看一次五個頁籤與「元件」面板(未安裝、下載中、已安裝、失敗),確認無橫向捲軸、文字不重疊,截圖附在回報;後端以 4.4 的工具提供。(LP)
  - 附註:無頭 Edge 實看 19 張(1280、800;五個頁籤與未安裝、下載中、安裝中、已安裝、失敗、確認框)。元件面板無橫向捲軸、無重疊。800px 的「知識庫」頁籤在知識庫路徑很長時整頁溢出 27px,是既有區塊,本 change 沒有改它。

## 6. 文件

- [x] 6.1 `release/README.txt` 加「選用元件」:用途、從設定頁下載、手動下載位置與解壓位置、更新主程式會保留、移除方式;「更新程式不會動到」清單補 `ocr` 資料夾。`AGENTS.md` 的目錄與指令加 `ocr-component/`。(L0:路徑與檔名和 design 一致)

## 7. 打包版端到端(LP)

- [x] 7.1 以現況(`OCR_PIN = None`)執行 `scripts\build.bat`,跑 `smoke_windows.ps1` 的 Version 與 Server 段。紅的證明:`_internal\cv2` 放空資料夾 → 16;把 `not_installed` 的預期改錯 → 紅在 Server 段的元件檢查。(LP)
  - 附註:建置 0;Version 0、Server 0。紅:空的 `_internal\cv2` → 16、執行檔旁放 `ocr` → 16、預期改成 `installed` → 15。
- [x] 7.2 備份 `pins.py`,暫時改成 loopback 位置與 2.1 的 zip 的雜湊,建測試 bundle,起本機伺服器跑 `-Stage Component`:真的 exe 下載、解壓、啟動真的 `pkb-ocr.exe`、自測、移除。(LP:為 0;雜湊改一字的對照 → 15 且訊息為檔案不符;對這份 `pins.py` 跑 `check_component_pin` → `[PIN-URL]`)
  - 附註:真的 exe 對真的元件:Component 0(12 秒)。紅:伺服器給同長度、差一個位元組的檔 → 15「下載的檔案與預期不符」(改的是檔案,不是釘選的雜湊);該份 `pins.py` → `[PIN-URL]`、1。
- [x] 7.3 用 7.2 的 bundle:手動解壓 zip 到執行檔旁,不重啟即顯示已安裝;下載中以工作管理員同等方式強制結束主程式,重啟後無殘留;安裝自測進行中強制結束主程式,5 秒內沒有 `pkb-ocr.exe`;全程沒有主控台視窗(以列舉子行程的可見視窗判定,對照組為不帶 `CREATE_NO_WINDOW` 的啟動)。只結束自己啟動的 PID。(LP)
  - 附註:手動解壓後不重啟即為已安裝;下載中、解壓中、自測中強制結束後重啟皆無殘留;自測中結束主程式 0.03 秒後 `pkb-ocr.exe` 消失;安裝全程沒有新視窗,對照組(不帶 `CREATE_NO_WINDOW`)出現主控台視窗。只涵蓋自測,沒有涵蓋打包版辨識中(本版沒有端點會呼叫辨識)。
- [x] 7.4 以備份還原 `pins.py`,確認 `git diff` 中 `OCR_PIN = None` 且 `DOWNLOAD_BASE` 為官方值;刪除對照 bundle。(L0)
  - 附註:`pins.py` 雜湊與備份相同,`OCR_PIN = None`、官方位置;對照 bundle 已刪。

## 8. 結案驗證(由非實作者執行)

- [x] 8.1 L4,只跑一次:後端 `uv run pytest -n auto`、mypy、ruff;前端 `npm run test:unit:all`、`npm run type-check`、`npm run build`,新增了測試檔,另跑一輪全套亂序並記 seed;元件 `uv run pytest`、mypy、ruff;`openspec validate ocr-component --strict`。
  - 附註:補正後重跑全綠:後端 902 通過、2 略過(`-n 4`),前端 657,亂序 657(seed 9170423),元件 56;mypy、ruff、type-check、build、`validate --strict` 皆 0。前一次(844/652)因 `test_update_keeps_component.py` 不穩定而不採計;該檔這次單獨連跑 30 次失敗 0 次。
- [x] 8.2 自己重做 D14 中至少這幾項的紅:釘選值、主程式實際下載、父行程死亡、安全解壓、只從頁籤下載。逐條核對三份規格的情境都有會紅的測試或列入下方風險。
  - 附註:釘選值、實際下載、父行程死亡、安全解壓、只從頁籤下載(前後端)都重新看過紅;抽查換位不還原(`test_component_files.py:176`)、拿掉 `--latest=false`(`test_release_workflows.py:60`)皆紅。缺口見驗證回報。
  - 附註:補正後另重做六項紅:綁定前先回復(`test_second_start.py:108`、`:129`)、移除改原地刪(`test_component_files.py:345`)、換位後舊版原地刪(`:369`、`:392`)、獨占改 `SO_REUSEADDR`(`test_listen_socket.py:50`、`:59`、`:76`)、移除不等辨識(`test_component_installer.py:317`)、被拒訊息不清(`ComponentsPanel.test.ts` 3 條)。
- [x] 8.3 確認要提交的檔案沒有講義、辨識全文、模型檔、zip、`.claude/settings.json`。
  - 附註:未追蹤檔沒有模型、zip、PDF、逐字稿檔;兩張 PNG 看過,是自編文字。`.claude/settings.json` 仍是工作區的修改,提交時要排除。
  - 附註:補正後新增的檔案已再看過,沒有不該提交的內容。

## 9. 驗證後補正

獨立驗證不通過後新增。1、2 組與第 5 組其他部分不動;每條都先對現行程式看紅。做完重跑 8.1。

- [x] 9.1 `app/listen_socket.py`(D16):獨占綁定、多位址、短暫重試、不可繼承。(L2:`test_listen_socket.py`:第二次綁定失敗、`SO_REUSEADDR` 的對手也被拒、`127.0.0.1`/`::1`/`localhost`、無法解析的主機、部分失敗時已綁的有關閉、占用 0.3 秒後釋放可成功、`get_inheritable()` 為假。紅:照 D14「真的獨占」)
  - 附註:`test_listen_socket.py` 13 通過。紅:換成 `SO_REUSEADDR` → :50、:59、:76、:88(5 例);不重試、部分失敗不關、可繼承各紅在自己的斷言(:157、:136、:163)。
  - 附註:實測與 D16 一處不符:獨占 `127.0.0.1` 時,**不帶獨占旗標**的別的程式改綁 `0.0.0.0` 會成功;兩份本程式(都獨占)之間的組合全部被拒,保護目的不受影響。
- [x] 9.2 `__main__.py`:`serve()` 新順序、`run_server`、綁定失敗的四種行為。`test_entrypoint.py`、`test_components_api.py` 只改替換對象並在順序斷言前加 `bind`,附註列出改前改後。(L2:兩檔與 `test_ocr_service.py`;新增:綁定失敗時其後每一步都沒被呼叫、綁定後任一步丟例外時 socket 有關閉、`server.started` 為假時回非零、D14「重複啟動的畫面」四種占用者、server 模式與 `PKB_NO_BROWSER` 不等待)
  - 附註:`test_entrypoint.py` 改前 `monkeypatch.setattr(entry.uvicorn, "run", …)`、改後 `_fake_server`(替換 `open_listen_sockets` 與 `run_server`);順序字面值只在最前面加 `"bind"`。`test_components_api.py` 改前 `states == [(True, False)]`、改後 `[(False, True), (True, False)]`(第一項是綁定當下)。新增測試放 `test_serve_startup.py`(32 通過、2 略過)。
  - 附註:紅:綁定移到回復之後 → `test_serve_startup.py:90`;有回應就開 → :278(5 例);不關 socket → :91、:129;忽略 `started` → :162。主機名稱解析失敗不探測占用者(不是埠被占用)。中斷訊號實測改前改後相同(退出碼 3、完成 shutdown)。
- [x] 9.3 `test_second_start.py`:以真實子行程執行 `__main__.py`。(LP:D14「先綁定再動資料」與其對照;另啟動第一份並等到就緒,預放 `ocr-work\marker` 後啟動第二份 → 退出碼 3、marker 仍在、第一份仍回應;結束第一份後立刻重開成功。只結束自己啟動的 PID,用隨機埠與丟棄式資料目錄)
  - 附註:對修訂前的 `__main__.py`:`test_second_start.py:108`(目錄被清)、:129(`ocr-work\marker` 消失)紅;修後 3 通過。
- [x] 9.4 `component_files.py`:D7 的 `discard`、換位、移除與回復。(L2:`test_component_files.py`、`test_component_installer.py`、`test_kb_write_gate.py`;新增 D14「中斷點」的掃描與「換位後刪舊版中斷」一例。紅:對現行程式先跑,記下紅在哪個 N)
  - 附註:對修訂前程式,掃描紅在 `remove-True-False`、`remove-True-True` 的 N=3(剩 `b.bin`、`sub/c.bin`);修後全過。
- [x] 9.5 `test_component_installer.py` 補「辨識中移除」,經由 `installer.remove()` 與真正的 `service`。(L2:照 D14 看紅)
  - 附註:`installer.remove()` 拿掉 `maintenance()` → `test_remove` 與本條紅(`test_component_installer.py:316、:360`)。
- [x] 9.6 `ComponentsPanel.vue`:D12 的被拒訊息。(L2:`ComponentsPanel.test.ts` 追加 D14 三種與「重讀失敗時保留」「再操作時清掉」;`npm run type-check`。既有「移除被拒」一條的假服務要能回應重讀)
  - 附註:實作前 5 條全紅;修後 ComponentsPanel、SettingsView、settings-components-tab 共 67 通過,type-check 通過。
- [x] 9.7 測試本身的補正。(L1)
  - `test_update_keeps_component.py`:新舊的 `PersonalKB.exe` 與 `_version.txt` 都改成大小不同,錨點兩檔都驗。單獨連跑 30 次全過;紅:改成同大小並以 `os.utime` 設同一時間,固定紅在錨點;另重看一次 `/PURGE` 的紅。
  - `test_check_component_pin.py` 最後一條:照正式 `OCR_PIN` 判斷,`None` 時期望退出碼 1 與 `[PIN-EMPTY]`,有值時期望 0 且沒有任何 `[PIN-`;仍以 `-I -S` 執行。紅:在腳本加一個第三方匯入。
  - 暫時把 `OCR_PIN` 換成形狀正確的值,跑元件相關的後端測試,確認沒有其他測試依賴空值;以備份還原。
  - 附註:`test_update_keeps_component.py` 連跑 30 次,失敗 0 次;同大小同時間 3 次皆紅在錨點(:72);`/PURGE` 紅在 :75。腳本加 `import httpx` → `test_check_component_pin.py:84`。`OCR_PIN` 暫填值時抓到 `test_refusals` 依賴空值,已改為 fixture 顯式設 `None`,再跑 220 通過;`pins.py` 已還原。
- [x] 9.8 打包版重驗:先確認 C 槽 > 3 GB,備份 `pins.py`,依 7.2 建測試 bundle,`-Stage Component` 為 0。(LP)
  - 下載中、解壓中、自測中各啟動第二份一次,至少共 8 次:第二份退出碼 3,第一份每次都安裝成功。
  - 不設 `PKB_NO_BROWSER` 的第二份會開啟瀏覽器,打包版只驗設了它的情形;開啟行為由 9.2 驗。
  - 移除中途強制結束:輪詢到 `ocr` 消失而 `ocr-work\removed-*` 還在時結束主程式,重啟後為 `not_installed` 且三個資料夾都不存在;沒抓到中間狀態的那次不算數,要重試到抓到。
  - 換位中途強制結束(`ocr-old` 存在時),重啟後為已安裝且可再次自測。
  - 安裝後主程式結束,埠立即可重新綁定。
  - 附註:Component 0。下載中 3 次、安裝中 7 次各啟動第二份:10 次都退出碼 3,第一份 10 次都安裝成功(「安裝中」含解壓與自測,沒有逐次分辨)。移除中途強制結束抓到 2 次(殘留 191、199 檔),重啟為未安裝、三個資料夾都不在。換位中途抓到 3 次(`ocr` 不在、`ocr-old` 在),重啟都移回完整舊版且自測 0;舊版的描述檔事先改成太舊才按得到更新,所以狀態顯示需要更新。自測中結束主程式後 0.00 秒即可重新綁定。
- [x] 9.9 以還原後的 `pins.py` 重建正式形狀的 bundle,重跑 7.1 的 Version 與 Server 段;確認 `OCR_PIN = None`、對照 bundle 已刪。(LP)
  - 附註:建置 0,Version 0、Server 0;`OCR_PIN = None`、官方位置,對照 bundle 已刪。先建正式形狀、後建測試 bundle,兩者都由還原後的原始碼與各自的 `pins.py` 建出。

### 已知未驗的風險(不是任務)

- 同一個資料夾、不同埠的兩份程式沒有保護(design Risks)。
- 容器內的綁定只以非 Windows 分支的單元測試驗過,沒有實際建映像。

- 改過的 `release.yml` 沒有在 CI 跑過(`release-ocr.yml` 已於 2026-12-24 演練並正式發佈 `ocr-v1`)。壞了會在演練時發現,不會誤發版。
- 從 GitHub 實際下載已在本機驗過(2026-12-24,打包版 Component 段:下載、核對、自測、安裝、辨識五頁、移除,退出碼 0);CI 上的由主程式演練驗。
- 沒裝 VC++ 執行階段的乾淨 Windows、第三方防毒、公司 Proxy 沒有環境可驗。壞了元件裝不起來並顯示原因,主程式不受影響。
- NAS 容器版的畫面只以模擬平台的單元測試驗過。

## Workflow follow-up

以下每一步都**需使用者當次同意**,不屬於實作任務:

- 推送 `main`。
- 手動演練 `release-ocr.yml`,逐 job 讀結論。
- 打並推送 `ocr-v1`;確認 repo 的 latest 仍是主程式版本。
- 從正式 Release 重新下載 zip、自己算雜湊,與執行摘要相符後填入 `OCR_PIN` 並提交。
- 主程式 `release.yml` 演練(含 Component 段)全綠後,才打主程式的版本 tag。
- 歸檔本 change。
