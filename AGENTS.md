# 個人知識庫

Vue 3 + Vite + Pinia 前端、FastAPI + uv 後端的個人專案。單機 Windows 打包版(PyInstaller onedir)為主,可選部署到 NAS 的容器。

## 目錄

- `frontend/`:`src/services/` 是唯一與後端說話的一層;`src/utils/` 只放純函式、MUST NOT import services;`tests/unit/` 平鋪。
- `backend/`:`app/routers/` 只做 HTTP、`app/services/` 不碰 HTTP(判準:能不能在沒有 request 物件時呼叫它);`alembic/versions/` 是 migration。
- `ocr-component/`:選用元件 `pkb-ocr.exe`(PDF 文字辨識)的獨立 uv 專案,有自己的鎖檔,不混入 `backend/` 的環境;以 `ocr-v<整數>` tag 單獨發佈(`.github/workflows/release-ocr.yml`)。
- 版號的單一來源是 git tag:打包與映像建置時寫進 `backend/_version.txt`,程式只讀它(`app/version.py`)。

## 指令

- 後端(在 `backend/`):`uv sync`、`uv run pytest -n auto`(單檔 MUST NOT 加 `-n`)、`uv run ruff check .`、`uv run mypy .`、`uv run python __main__.py`。
- 前端(在 `frontend/`):`npm ci`、`npm run test:unit:all`、`npm run type-check`、`npm run build`、`npm run dev`(proxy 到後端的預設埠)。
- 元件(在 `ocr-component/`):`uv sync`、`uv run pytest`、`uv run ruff check .`、`uv run mypy .`、`uv run python tools/build.py`(建置 zip)。
- 根目錄 `start.bat` / `stop.bat` 是給使用者雙擊試用的測試環境(後端埠 = 骨架預設埠、前端埠 = 後端埠 + 1);agent 自己的驗證走自動化測試,MUST NOT 以「請使用者跑 start.bat 看看」代替;agent 執行它時設 `PKB_NO_BROWSER=1`(不開瀏覽器、不 `pause`)。
- 環境變數前綴與鍵名見 `backend/.env.example`;真正的 `.env` 帶金鑰,MUST NOT 進版控。

## 硬約束

- 🔴 開發模式正常、只有打包版壞的那一類缺陷(凍結後的路徑、字串 import、不跑 migration、`.env` BOM):驗證 MUST 在建好的執行檔上做,不是在原始碼模式。
- 🔴 冒煙 MUST 「建立資料再讀回」:健康檢查端點會吞資料庫例外仍回 ok。
- 🔴 跨前後端的契約(欄位名、型別)改一邊就要改另一邊,並跑兩側的全套與 `type-check`。
- 發版走 tag 觸發的 workflow;打 tag 前後的檢查見 `judgment` plugin 的 `release-checklist`(若已安裝)。

## 工作慣例

- 驗證分級看「這條改動動到的檔案集合」,不看難易感覺;L4 品質閘每份 change 只在最後跑一次。
- 每道守門先證明會紅、能綠、對真實違規有效,再拿它的綠燈當證據。

## 推送與發版

- 一人專案:除非有必要(例如大型實驗性改動需要隔離),直接在 `main` 上 commit 與推送,不開功能分支與 PR;tag 一樣打在 `main`。推送與發版仍要先取得使用者同意(見「派工」)。
- 發版前只跑**必要的自動化測試**:依「這次發版涵蓋的改動檔案集合」挑對應的測試(上一節的分級),加上 CI 本身的閘門;MUST NOT 把全套測試重跑當成發版儀式。
- 使用者自己操作就會發現的問題(畫面、按了沒反應等)MUST NOT 列為發版前的動作,也不要求使用者先手動冒煙。CI 與腳本裡的自動冒煙(上面的「建立資料再讀回」)照跑,不在此列。

## 派工(配合 OpenSpec 流程)

- 主 agent 監工,不親手做規格、實作與驗證的本體工作;需求討論、派工、轉述,以及對外動作(建 repo、push、發版)的同意都留在主 session。
- 規格(proposal、design、delta specs、tasks)用最強推理的 subagent;實作用中階 subagent;驗證用**另一個**最強推理的 subagent(MUST NOT 是實作者)。
- 驗證者 MUST 自己重跑指令、自己注入違規;MUST NOT 以 tasks 的勾選或實作者的回報當證據。
- 派工時寫明範圍與禁止事項(不 commit、不 push、不碰憑證、不做變異測試);收到回報先轉述給使用者;與 design 不符時停下回報,不自行決定。
- 小修可以由主 agent 直接做,不必走完整的規格、實作、驗證流程:文件與註解的措辭、錯字、過時說法的更正,證據與 tasks 附註的補寫,版號遞增,commit 等收尾動作。
  程式碼與腳本的邏輯、workflow 等發版與部署行為、規格需求的增減、守門規則都不算小修,照完整流程派工;做小修時仍要跑檢查並說明這是主 agent 直接做的,拿不準時當成不算。
- subagent 被安全檢查擋下的動作,主 agent MUST NOT 代為執行,回報使用者決定。
