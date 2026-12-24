# OCR 元件:獨立執行檔、發佈流程與設定頁的「元件」頁籤

## Why

掃描 PDF 要用本機 OCR 才讀得到文字,但 OCR 的套件與模型會讓主程式的下載檔變成兩倍以上,而多數文件用不到。把 OCR 做成另外下載的元件,需要的人才裝;這份 change 先走通「做得出來、發得出去、裝得起來、叫得動」這條路,之後的 PDF 辨識(change 2)才有東西可用。

來源:`C:\vue\NewProjectExplore\explore\2026-12-23-personalkb-pdf-ocr-page-link.md` 第 6、7、9 節(2026-12-23 使用者裁定)。

## What Changes

- 新增獨立執行檔 `pkb-ocr.exe`:收一張頁面圖,回傳文字框、文字與信心值;模型隨附、不連網;有自測旗標。原始碼與相依在 repo 根的 `ocr-component/`,有自己的鎖檔,不混入 `backend/` 的環境。
- 主程式與元件以帶格式版本的 JSON 協定溝通;版本不相容時不使用該元件並說明。
- 新增發佈 workflow `release-ocr.yml`:由 `ocr-v<整數>` tag 觸發,建立另一種 Release,不搶走主程式的「Latest」。
- 設定頁新增第五個頁籤「元件」(`/settings?tab=components`):大小、下載、進度、取消、失敗原因、已安裝版本、更新、移除。手動下載解壓到同一位置也認得。
- 元件**只**從這個頁籤下載;主程式內寫死版本、檔名、大小與 SHA-256,不符就刪掉並說明。
- 主程式新增不碰 FastAPI 的服務:回答「元件可不可用、為什麼」,以及「辨識一張頁面圖」。本 change 沒有畫面會呼叫辨識,供 change 2 使用。
- 發佈閘門:主程式的釘選值是空的、格式不對、網址不是官方位置,或實際下載裝不起來時,主程式不能發版。

不在範圍:匯入行為與背景辨識(change 2)、頁次連結(change 3)。推送、打 tag、發佈 `ocr-v1`、填入正式釘選值之後的主程式發版,都要另外取得使用者同意。

## Capabilities

### New Capabilities

- `ocr-component`:元件本體:辨識一張圖、離線、協定與格式版本、自測、發佈內容與發佈方式。
- `component-manager`:主程式對元件的管理:狀態、下載、驗證、安裝、更新、移除、殘留清理、手動安裝,以及對內的呼叫介面與子行程生命週期。

- `app-startup`:啟動時先獨占監聽埠再動任何資料;重複啟動時開啟既有的畫面(獨立驗證發現:安裝途中再啟動一次會讓安裝失敗)。

### Modified Capabilities

- `settings-layout`:頁籤由四個變五個(順序、網址值、鍵盤繞回、Tab 順序);元件的失敗原因顯示在「元件」頁籤內。
- `app-shell`:兩個情境寫死「四個」「其他三個」頁籤,改為五個與四個。

## Impact

- 新增:`ocr-component/**`、`backend/app/listen_socket.py`、`.github/workflows/release-ocr.yml`、`backend/app/services/components/**`、`backend/app/services/ocr/**`、`backend/app/routers/components.py`、`backend/app/schemas/components.py`、`backend/tools/check_component_pin.py`、`backend/tools/run_with_local_component.py`、`frontend/src/components/ComponentsPanel.vue`、`frontend/src/services/components.ts`,以及對應測試。
- 修改:`backend/__main__.py`(先綁定監聽埠再升級、復原與清殘留)、`backend/tests/unit/test_entrypoint.py`(配合新的啟動函式)、`backend/app/routers/__init__.py`、`backend/tests/unit/test_kb_write_gate.py`(白名單加一個檔)、`frontend/src/views/SettingsView.vue`、`frontend/src/utils/format.ts`、`scripts/smoke_windows.ps1`、`scripts/verify_release_assets.ps1`、`.github/workflows/release.yml`、`release/README.txt`、`.gitignore`、`AGENTS.md`(目錄與指令)。
- 主程式不新增第三方相依(下載用既有的 `httpx`)、不新增 migration、不改既有端點。
- 不動:`release/update.bat`、`release/update-select.ps1`、`scripts/build.bat`、`backend/app.spec`。
