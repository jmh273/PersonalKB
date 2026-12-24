# Design:OCR 元件

## Context

- 動機見 proposal.md。本文「實測」指 2026-12-23 的 OCR 探針(8 核 VM、Windows 11、Python 3.12.10、`rapidocr` 3.10.1),數字列在 D15。
- 發版現況:`release.yml` 只由 `tags: ["v*"]` 觸發;`update-select.ps1` 只收 `^v[0-9]+\.[0-9]+\.[0-9]+…` 的 tag、區分大小寫、不讀 `releases/latest`;`build.bat` 取版號用 `git describe --match "v[0-9]*"`。三處都不會誤認 `ocr-v1`。repo 內沒有任何地方讀 `releases/latest`。
- `runtime_path()` 決定執行期資料位置:打包版在執行檔旁,開發模式在 `backend/`,設了 `PKB_DATA_DIR` 時在該處。
- `test_kb_write_gate.py` 掃描 `backend/app/**` 的寫檔呼叫,只准白名單檔案。
- `SettingsView.vue` 的四個面板用 `v-show`,掛載一次;頁籤清單是 `TABS` 常數。
- `release.yml` **逐段**呼叫 `smoke_windows.ps1`(`-Stage Version`、`-Stage Server`),不走 `All`:新增的段不改 workflow 就不會跑。
- repo 的 immutable releases 是關的:已發佈的附檔可以被換掉,所以主程式釘 SHA-256 是必要的。

## Goals / Non-Goals

**Goals:** 元件從建置、發佈、下載到叫得動的整條路,每一段都在建好的執行檔上驗過;開發期間不發版也能走完整條下載流程;正式版沒有任何執行期開關能改下載位置。

**Non-Goals:** 不做續傳、不做差異更新、不做背景檢查新版、不做一般化的外掛系統(只有一個元件,程式不為第二個元件預留抽象);不處理 PDF 算繪與轉正(算繪在主程式,change 2 把轉好的圖交給元件);不決定平行數與閱讀順序(change 2)。

## Decisions

### D1 元件原始碼:repo 根的 `ocr-component/`,獨立的 uv 專案

```
ocr-component/
  pyproject.toml  uv.lock  .python-version(3.12)
  __main__.py               進入點;第一個敘述 multiprocessing.freeze_support()
  ocr.spec                  PyInstaller onedir
  pkb_ocr/ version.py  protocol.py  engine.py  server.py  selftest.py  netguard.py
  pkb_ocr/assets/selftest.png
  tools/ build.py  smoke_packaged.py  make_selftest_image.py
  tests/
```

- 相依全部用 `==` 釘版並提交 `uv.lock`;CI 用 `uv sync --locked`。版本以探針用過的那組為起點(D15)。
- 不放 `backend/` 之下:那裡的 `uv sync`、mypy、ruff、`collect_submodules("app")` 都會碰到它,主程式也可能誤收 OpenCV。
- 不含 `pypdfium2`:元件只收圖片。
- `COMPONENT_VERSION`、`PROTOCOL_VERSION`(整數)與 `ENGINE_ID` 寫在 `version.py`,是元件版本的單一來源;tag 必須與它一致(D11)。

替代:併入主程式的 extras。否決,打包與鎖檔會互相牽動。

### D2 執行方式:常駐子行程,stdin/stdout 逐行 JSON

`pkb-ocr.exe --serve [--threads N]`、`--self-test`、`--version`;沒有旗標時印用法、退出碼 2。

- 常駐而非一張一個行程:每次啟動約 2 秒(D15),71 頁就多兩分多鐘。
- 不用本機 HTTP:多一個埠、防火牆提示,以及任何本機網頁都打得到的端點。
- 圖片以 base64 放在訊息裡,不傳檔案路徑:沒有暫存檔要清,也避開 OpenCV `imread` 在 Windows 讀不了非 ASCII 路徑的問題(元件以 `cv2.imdecode` 解位元組)。
- `--threads` 在第一版就留:主程式(change 2)要能依電腦核心數指定,事後才加就要使用者重抓一次元件。

協定版本 1,每則一行 UTF-8、以 `\n` 結尾:

```
元件→主程式  {"protocol":1,"type":"ready","component_version":1,"engine":"..."}
主程式→元件  {"protocol":1,"id":7,"op":"recognize","image":"<base64>"}
主程式→元件  {"protocol":1,"id":8,"op":"self_test"}
元件→主程式  {"protocol":1,"id":7,"type":"result","width":1654,"height":2339,
              "boxes":[{"points":[[x,y],[x,y],[x,y],[x,y]],"text":"…","score":0.98}],"elapsed_ms":3200}
元件→主程式  {"protocol":1,"id":8,"type":"result","ok":true}
元件→主程式  {"protocol":1,"id":7,"type":"error","code":"bad_image|bad_request|unsupported_protocol|self_test_failed|internal","message":"<英文技術訊息>"}
```

- 讀寫一律用 `sys.stdin.buffer` / `sys.stdout.buffer` 自行編解碼,不靠 `PYTHONUTF8`(凍結後不生效)或主控台碼頁。
- 啟動第一件事:把 fd 1 複製一份給協定用,再把 fd 1 指到 fd 2。第三方套件(含原生碼)印到 stdout 的字因此不會混進協定。
- 單則請求上限 64 MiB,超過回 `bad_request`。
- 無法解析的行回 `id: null` 的 `bad_request`,繼續服務。

### D3 引擎設定(依實測)

- PP-OCRv6 small 的偵測與辨識,`use_cls=False`,`ocr_version`/`model_type` 以 enum 明寫,不靠套件預設。
- 🔴 MUST 明給 `Det.model_path` 與 `Rec.model_path`:沒給時,模型缺檔**或雜湊不符會自動連 modelscope 下載**(實測)。啟動時先自行檢查兩個檔存在,缺檔訊息指名檔案。
- `Global.text_score=0.0`:預設 0.5 會默默丟掉低信心的行(實測)。取捨交給主程式,門檻不必為了調整而重發元件。空白圖仍須回空清單,由自測守。
- `--threads` 預設 `min(4, 邏輯核心數)`,作為 `intra_op_num_threads`;`inter_op_num_threads` 固定 1(實測調高反而慢)。單頁 1、2、4 執行緒約 4.6、2.9、2.0 秒。
- 不在單次呼叫傳參數:傳入值會留在引擎上影響後續呼叫(讀套件原始碼)。
- `max_side_len` 維持套件預設 2000:文件的字錯率是在這個設定附近量的。
- 空白頁套件回 `boxes=None`,轉成空清單。
- 模型在第一次辨識才載入,所以送出 `ready` 前先辨識一次自測圖:`ready` 的意思是「真的能辨識」,載入失敗也在啟動時就暴露。
- `netguard`:以 `sys.addaudithook` 擋 `socket.connect`、`socket.getaddrinfo` 等事件並拋例外,`--serve` 與 `--self-test` 都裝。射程:只看得到 Python 層的 socket,原生碼自行連線看不到。

### D4 父行程結束,元件跟著結束

元件以一條執行緒專門讀 stdin,在匯入重套件**之前**就啟動;讀到 EOF 立刻 `os._exit(0)`,不等當下的辨識。父行程不論怎麼死,管道都由作業系統關閉。

- 不用 Windows Job Object:要在主程式寫 ctypes,而 EOF 已涵蓋正常結束、強制結束與當機。
- 前提是子行程的 stdin 寫入端沒有被別的行程繼承;`subprocess.Popen` 預設 `close_fds=True` 只傳三個標準 handle。以實際強制結束父行程驗(D14)。
- 主動關閉:主程式關 stdin,等 5 秒,沒結束就 `kill()`。

### D5 主程式的模組

```
backend/app/services/components/
  pins.py             釘選值(只用標準函式庫,閘門腳本可單獨匯入)
  component_files.py  唯一的寫檔點:暫存、解壓、換位、移除、回復
  status.py           讀描述檔、判定狀態
  installer.py        單一工作:下載→驗證→解壓→自測→換位;取消;移除
backend/app/services/ocr/
  protocol.py         編解碼與型別(純函式)
  worker.py           一個子行程的生命週期(同步,跑在執行緒)
  service.py          對內介面(change 2 用)
```

對內介面:

```python
def availability() -> Availability                 # available: bool, code, reason
async def recognize(image: bytes) -> OcrPage       # width, height, boxes, engine
class OcrUnavailableError(Exception): code         # not_installed|incompatible|broken|unsupported|maintenance
class OcrFailedError(Exception): code              # start_failed|timeout|crashed|bad_reply|bad_image|internal
```

- 皆不碰 FastAPI。`availability()` 每次讀磁碟(一個小 JSON 加一次存在檢查),手動安裝因此不需重啟。
- 本 change 只開一個子行程,`recognize` 依序處理;change 2 依實測也維持一個(見 pdf-ocr design D14)。
- change 2 還需要「裝好後通知」,由它自己加:本 change 沒有接收者,不先寫空的掛勾。

### D6 子行程的啟動(只有打包版會壞的地方)

- 用同步的 `subprocess.Popen` 加讀取執行緒,由 `asyncio.to_thread` 呼叫,不用 `asyncio.create_subprocess_exec`:後者要求 Proactor 事件迴圈,是否成立取決於 uvicorn 的啟動方式。
- `creationflags=CREATE_NO_WINDOW`;`cwd` 設為元件資料夾;指令是絕對路徑的清單,不經 shell。
- 🔴 主程式本身是 PyInstaller 程式:啟動前從子行程環境移除 `_PYI_*` 與 `_MEIPASS2`,並設 `PYINSTALLER_RESET_ENVIRONMENT=1`,避免子程式把主程式的 `_internal` 當成自己的。原始碼模式看不到這個問題,MUST 在兩支都打包後驗(D14)。
- stderr 由另一條執行緒持續讀走,只留最後 4 KB 供記錄;不讀走的話管道塞滿會讓元件卡死。
- 逾時:就緒 60 秒、單頁 120 秒、自測 120 秒。這是「不正常」的上限,不是效能目標;實測就緒約 1 到 4 秒、單頁約 2 到 3 秒(D15)。逾時就 `kill()`,回 `timeout`。
- 子行程結束或回傳無法解讀 → 丟棄該子行程、回 `crashed` 或 `bad_reply`,不自動重試;下一次呼叫重新啟動。
- 閒置 60 秒後關閉。

### D7 安裝位置與資料夾

| 資料夾 | 用途 |
| --- | --- |
| `runtime_path("ocr")` | 正式位置;打包版即 `PersonalKB.exe` 旁的 `ocr\` |
| `runtime_path("ocr-work")` | `download.zip`、`unpacked\` 與待刪的 `removed-*`;同一磁碟,改名才是原子的 |
| `runtime_path("ocr-old")` | 只在換位時暫放完整的舊版 |

- 開發模式落在 `backend/ocr*`,`.gitignore` 加這三個。設了 `PKB_DATA_DIR` 時跟著走,冒煙因此天生是「沒有元件」。
- `component_files.py` 加入寫檔守門白名單;檔內每個目的地都先檢查在上述三個資料夾內,做法同 `vector_store.py`。

🔴 不變式:**`ocr-old` 只會是不存在或完整的**,所以啟動時看到它就能放心移回。做法是不在原地刪:要丟掉任何正式或舊的資料夾,一律先改名到 `ocr-work\removed-<亂數>`,再刪。改名是原子的,刪到一半的殘骸只會出現在 `ocr-work`,而啟動時一律清 `ocr-work`。不需要標記檔。

`discard(x)` = 確保 `ocr-work` 存在 → `x` 改名為 `ocr-work\removed-<亂數>` → 盡量刪(刪不掉的留給下次啟動)。改名失敗就丟錯,`x` 維持完整。用亂數名稱,避免撞到上次沒刪乾淨的殘骸。

換位:

1. `ocr` 存在時:若有殘留的 `ocr-old` 先 `discard`,再 `ocr`→`ocr-old`。`ocr` 不存在時不動 `ocr-old`(它可能是唯一一份完整的舊版)。
2. `ocr-work\unpacked\ocr`→`ocr`;失敗且步驟 1 移開過就把 `ocr-old` 移回。
3. `ocr-old` 存在就 `discard`。這一步失敗只記錄,不算安裝失敗。
4. 刪 `ocr-work`。

移除:有殘留的 `ocr-old` 先 `discard`,再 `discard(ocr)`。任一次改名失敗就回報被占用,`ocr` 原封不動。先處理 `ocr-old` 是必要的:反過來的話,`ocr` 已移除而完整的 `ocr-old` 還在,下次啟動會把舊版移回來。

改名遇到占用時每 0.5 秒重試,最多 10 次(防毒掃描剛解壓的檔很常見)。

啟動回復(在取得監聽埠之後,見 D16;失敗只印 stderr):`ocr` 不存在而 `ocr-old` 存在 → 移回;兩者都在 → `discard(ocr-old)`;最後一律刪 `ocr-work`。

每個中斷點重啟後的結果:

| 中斷在 | `ocr` | `ocr-old` | 重啟後 |
| --- | --- | --- | --- |
| 換位 1 的 `discard` 途中 | 舊,完整 | 完整或不存在 | 舊版 |
| 換位 1、2 之間 | 無 | 完整 | 舊版移回 |
| 換位 2、3 之間 | 新,完整 | 完整 | 新版,舊的丟掉 |
| 換位 3 刪到一半 | 新,完整 | 不存在(殘骸在 `ocr-work`) | 新版 |
| 移除,`ocr` 改名之前 | 完整 | 完整或不存在 | 仍為已安裝 |
| 移除,刪到一半 | 無 | 不存在 | 未安裝 |

修訂前是在原地刪 `ocr-old`,會出現兩個錯誤:移除刪到一半,殘骸被移回並顯示已安裝;換位後舊版沒刪乾淨,之後 `ocr` 被移除,殘缺的舊版被移回。

剩下的已知情形:換位 3 失敗留下完整的 `ocr-old`,使用者又在檔案總管手動刪掉 `ocr`,重啟會出現完整的舊版。可用、可再移除,不處理。

### D8 釘選值與雞生蛋問題

`pins.py`:

```python
DOWNLOAD_BASE = "https://github.com/jmh273/PersonalKB/releases/download"
MIN_COMPONENT_VERSION = 1
SUPPORTED_PROTOCOLS = frozenset({1})

@dataclass(frozen=True)
class ComponentPin:
    component_version: int
    sha256: str
    zip_bytes: int
    # tag、檔名、網址都由 component_version 推導,不是欄位,沒有地方可以填錯網址

OCR_PIN: ComponentPin | None = None
```

順序:

1. 本 change 實作與驗證全程 `OCR_PIN = None`。頁籤顯示「尚未提供下載」、按鈕停用;手動安裝仍可用。
2. **使用者同意後**,主 agent 推送並先手動演練 `release-ocr.yml`(dry_run),再打 `ocr-v1`。
3. workflow 在執行摘要印出三個釘選值。主 agent 從**正式 Release** 重新下載一次、自己算雜湊,與摘要一致才填入 `OCR_PIN`,commit。不用本機建置的雜湊:PyInstaller 產物不保證逐位元組相同。
4. 主程式 `release.yml` 先 dry_run,再經同意打 `v*`。

擋住空值或假值的守門,都在主程式的 `release.yml`:

| 守門 | 位置 | 擋什麼 |
| --- | --- | --- |
| `tools/check_component_pin.py` | `version` job,最先 | 空值 `[PIN-EMPTY]`;雜湊不是 64 位小寫十六進位、或相異字元少於 8 種 `[PIN-SHA]`;`DOWNLOAD_BASE` 不等於腳本自己寫的官方字面值 `[PIN-URL]`;大小不合理 `[PIN-SIZE]`;版本低於 `MIN_COMPONENT_VERSION` `[PIN-VERSION]` |
| `smoke_windows.ps1 -Stage Component` | `windows` job,Server 段之後 | 格式正確的假雜湊、檔案不存在、裝不起來、協定不合:用建好的主程式真的下載、安裝、自測 |

後果要知道:這份 change 合併後、`ocr-v1` 發佈前,主程式不能發版(dry_run 也會紅)。這是刻意的,否則會發出一版按鈕永遠停用的「元件」頁籤。

不留執行期接縫:沒有環境變數、設定鍵或命令列旗標能改網址或雜湊。測試與開發的走法:

- 單元測試以 monkeypatch 換掉 `pins` 的值,指到測試內的本機伺服器。
- 開發者手動走一遍:`uv run python -m tools.run_with_local_component --zip <檔>`,在行程內換掉 `pins` 後呼叫 `serve()`。`tools/` 不在 `collect_submodules("app")` 內,不會進打包版。
- 打包版:在暫時改過 `pins.py` 的工作區建一份測試 bundle(D14),驗完還原。這份改過的 `pins.py` 同時就是 `[PIN-URL]` 守門的真實違規樣本。

替代:仿 `UPDATE_API_BASE` 留一個只收 loopback 的環境變數。否決:它必須連雜湊一起換才有用,等於讓環境變數決定執行哪個程式。

### D9 下載與驗證

- `httpx.AsyncClient`,跟隨轉址(GitHub 會轉到另一個網域),連線逾時 15 秒、讀取停頓逾時 30 秒,不設總時限。完整性只靠 SHA-256,不限制轉址網域。
- 開始前:平台是 Windows、有釘選值、沒有工作在跑、可用空間 ≥ `zip_bytes` + 解壓上限。
- 邊寫邊算雜湊;累計超過 `zip_bytes` 立即停止。結束後大小與雜湊都要相符,否則刪檔。
- 解壓上限:總大小 600 MB、2000 個項目(實測解壓約 211 MB,見 D15),以實際寫出的位元組計,不信標頭。
- 項目名稱規則見 spec「安全解壓」;另拒絕冒號(替代資料流)、反斜線、結尾空白或句點,重複以不分大小寫判定;解析後的目的地還要再確認在 `unpacked\` 內。雜湊已先驗過,這是第二層。
- 解壓後:描述檔的名稱、版本與釘選值一致、協定支援、執行檔存在 → 以 `worker.py` 從暫存位置啟動並送 `self_test` → 關閉並等它結束 → 換位。用正式的呼叫路徑自測,而不是另跑 `--self-test`,同時驗了協定與「打包版啟動打包版」。

取消:下載中取消工作;解壓中在項目之間檢查旗標;自測中結束子行程;換位開始後不再接受(只有幾次改名)。

### D10 單一工作與「使用中」

- `installer.py` 用模組層級的單一 `asyncio.Task`,形態同 `index/jobs.py`,`reset()` 供測試。狀態不存資料庫;程式關閉等於取消,殘留由啟動回復清掉。
- 階段:`downloading` → `installing`(驗證、解壓、自測、換位合併顯示)。
- 換位與移除前呼叫 `ocr.service.maintenance()`:擋下新的辨識(`OcrUnavailableError(code="maintenance")`),等目前這張完成,關閉子行程,做完再放行。不採「使用中就拒絕」:change 2 的整本辨識要好幾分鐘,使用者會一直按不下去。
- 失敗原因留在記憶體,到下次開始、成功或移除時清掉。

### D11 HTTP 端點

| 方法與路徑 | 作用 | 錯誤 |
| --- | --- | --- |
| `GET /api/v1/components/` | 清單 | |
| `PUT /api/v1/components/ocr` | 開始下載或更新,202 | 409:已有工作、已安裝且相容、不支援、尚未提供 |
| `DELETE /api/v1/components/ocr/job` | 取消;沒有工作時不變 | 409:已在換位 |
| `DELETE /api/v1/components/ocr` | 移除 | 409:有工作在跑、檔案被占用;404:沒有安裝 |

全部回傳同一個形狀(清單回陣列):

```json
{"id":"ocr","name":"PDF 文字辨識","state":"not_installed","installed_version":null,
 "action":"install","available":true,"download_bytes":110519214,"reason":null,"error":null,
 "job":{"phase":"downloading","done_bytes":1048576,"total_bytes":110519214}}
```

- `state`:`unsupported`/`not_installed`/`installed`/`incompatible`/`broken`;`action`:`install`/`update`/`null`,由後端決定;`available`:按下去會不會被受理;`reason`:狀態的說明;`error`:上次工作失敗的原因。
- 開始用 `PUT`、其餘用 `DELETE`,不用無本體的 `POST`:後者屬瀏覽器的簡單請求,使用者開著的任何網頁都能不經預檢就觸發下載,違反「只從元件頁籤下載」。

### D12 畫面

新元件 `ComponentsPanel.vue`,由 `SettingsView` 放進第五個面板,掛載時讀一次;只有工作進行中才每秒輪詢。失敗顯示在該列,不用 `SettingsView` 的共用錯誤列。

| 元素 | 平常顯示嗎 | 何時出現 | 拿掉會怎樣 |
| --- | --- | --- | --- |
| 元件名稱、大小 | 是 | 每列;沒有釘選值時不顯示大小 | 不知道要下載什麼、多大 |
| 「下載」 | 是 | 還沒安裝或不完整;不支援、尚未提供時停用 | 沒有入口 |
| 進度與「取消」 | 否 | 下載中:進度條加「42 / 105 MB」;安裝階段:「安裝中」 | 不知道還要多久 |
| 已安裝的版本 | 否 | 已安裝:「版本 1」 | 看不出裝好了沒 |
| 「更新」 | 否 | 主程式需要較新的元件 | 舊元件不相容時無法處理 |
| 移除(圖示,要確認) | 否 | 資料夾存在且沒有工作;`aria-label="移除"` | 不能釋放空間 |
| 失敗原因 | 否 | 下載或檢查失敗、狀態需要說明時 | 不知道怎麼處理 |

工作進行中,進度取代「下載」/「更新」的位置。確認框 `target`:「PDF 文字辨識(版本 1)」,按鈕「移除」。圖示沿用 `ConversationList.vue` 的垃圾桶 SVG。不放說明句;手動安裝寫在 `README.txt`。

操作被拒(409 等)的訊息:記下**按下當時畫面上**該元件的 `state` 與 `job.phase`,被拒後立即重讀清單。之後每次拿到新資料(重讀、輪詢、其他操作)就比對,任一不同就清掉;再按任何操作時也清掉。基準取按下當時而不是重讀的結果:畫面過時才被拒時,更新後的畫面本身就是答案(例如已顯示版本 1),訊息留著反而矛盾。重讀失敗時訊息保留,下次讀到再比。

原因文案(後端產生,字面值供測試):

| 情況 | 文字 |
| --- | --- |
| 不支援 | 只支援 Windows 版 |
| 尚未提供 | 尚未提供下載 |
| 不完整 | 元件檔案不完整,請重新下載 |
| 太舊 | 這個版本的程式需要較新的元件,請按「更新」 |
| 太新 | 元件比程式新,請先更新程式 |
| 連不上 | 連不上下載位置,請檢查網路後再試 |
| 逾時 | 下載停住太久,請再試一次 |
| 404 等 HTTP 錯誤 | 下載位置沒有回應正確的檔案,請稍後再試 |
| 大小或雜湊不符 | 下載的檔案與預期不符,已刪除,請再試一次 |
| 空間不足 | 磁碟空間不足,需要約 N MB |
| 占用 | 元件檔案正被其他程式使用,請稍後再試 |
| 自測失敗 | 元件無法在這台電腦執行 |
| 其他 | 安裝失敗,請再試一次 |

技術細節只印到 stderr。

### D13 打包、授權與發佈

- `ocr.spec`:onedir、`upx=False`(壓縮原生 DLL 容易被防毒擋)、`console=True`;模型、`config.yaml`、`default_models.yaml`、自測圖以資料檔明列;排除 `opencv_videoio_ffmpeg*.dll`、用不到的 cls 模型、`onnxruntime/capi/onnxruntime.dll`(22.7 MB,沒有被匯入),以及 `PIL` 的 `_avif`、`_webp`、`_imagingtk`。實測排除前後四頁輸出相同。`onnxruntime_providers_shared.dll` 要留:拿掉仍可辨識,但 stderr 會多出訊息。
- `tools/build.py`:跑 PyInstaller → 收授權檔到 `ocr/licenses/<套件>/` → 寫 `ocr/component.json` → 以 `zipfile` 產生 `pkb-ocr-v<N>-windows-x64.zip` 與同名 `.sha256`。授權檔 PyInstaller 不會自動帶(實測);任何隨附套件找不到授權檔就讓建置失敗。含 Python 本身的授權與 `MODEL_LICENSES.md`。
- 自測圖由 `make_selftest_image.py` 以 Pillow 畫出自編文字,提交 PNG 與產生程式;不取材自講義。
- `release-ocr.yml`:觸發只有 `tags: ["ocr-v*"]` 與 `workflow_dispatch`(dry_run)。`version` job 擋非演練的手動觸發、驗 `^ocr-v[1-9][0-9]*$` 且等於 `COMPONENT_VERSION`;`build` job 測試、建置、**對 zip 解開後的執行檔**跑 `smoke_packaged.py`;`publish` job 驗附檔(`verify_release_assets.ps1 -OcrVersion N`),只在 push 時 `gh release create --verify-tag --latest=false`,之後查 `releases/latest` 的 tag 仍以 `v` 開頭,不是就失敗。只有 `publish` 有 `contents: write`。
- 已發佈的 `ocr-vN` 不覆寫、不重傳:換附檔會讓已發出的主程式全部驗證失敗。有錯就發 `ocr-v(N+1)`。
- `release.yml` 的 `--generate-notes` 可能把 `ocr-v1` 當成前一版而少列幾筆變更,只影響說明文字,不處理。

### D14 守門與「怎麼證明會紅」

| 守門 | 證明會紅的方式 |
| --- | --- |
| 元件自測 | 從 bundle 刪掉 `PP-OCRv6_rec_small.onnx` → 失敗並指名該檔,`netguard` 沒有連線紀錄 |
| 離線 | 對照:同一行程內 `socket.create_connection` 必須被擋;再拿掉 `model_path` 加空的模型資料夾,看到連線嘗試被擋 |
| 低信心不丟 | 改回 `text_score` 預設,同一張淡字圖少一行 |
| 協定不混字 | 拿掉 fd 1 轉向,在引擎載入時印一行 → 就緒訊息解析失敗 |
| 父行程死亡 | 用一支中間 Python 啟動元件並開始辨識,`kill` 中間行程,5 秒內元件 PID 消失;對照:拿掉 EOF 即結束的那行,元件仍在 |
| 元件包內容 | 不排除 ffmpeg 建一次 → 指名該檔;漏掉一份授權 → 建置失敗 |
| tag 與版本 | 本機以 `ocr-v2` 對版本 1 執行檢查 → 失敗 |
| 更新程式不選元件 | 對真正的 `Select-WindowsRelease` 餵含 `ocr-v1`(排第一)的清單 → `v0.4.2`;對照:把樣式放寬成 `v[0-9]+`,更新程式以錯誤 9 結束(只拿掉 `^` 無效:實測仍選 `v0.4.2`) |
| workflow 觸發互斥 | 測試讀兩份 workflow 去掉註解後的 `tags`,以 `ocr-v1`、`v0.5.0` 各比對一次;錨點:兩個樣式都必須讀得到;把 `--latest=false` 拿掉也要紅 |
| 釘選值 | 空值、`"0"*64`、`"a"*64`、loopback 網址各跑一次,各紅在自己的代碼;能綠用一個形狀正確的值 |
| 主程式實際下載 | 測試 bundle 的雜湊改一個字 → Component 段紅在雜湊不符,不是啟動或連線 |
| 只從頁籤下載 | AST 掃 `app/**`:啟動下載的函式只有 `routers/components.py` 呼叫;錨點是該呼叫必須被掃到;在 `documents.py` 暫加一次呼叫 → 紅。前端同法掃 `installComponent` 的匯入者。射程:看不到動態呼叫 |
| 安全解壓 | 每種惡意項目各一份現場組的 zip,斷言整份拒絕且外部無新檔;能綠:正常 zip 通過 |
| 更新保留元件 | 取 `update.bat` 真正的 robocopy 那一行,對暫存資料夾執行,`ocr\` 不變;加 `/PURGE` → 紅。測試資料新舊檔 MUST 大小不同:robocopy 會略過大小與時間都相同的檔;把兩邊改成同大小、同時間 → 固定紅在「真的複製了」的錨點。不跑整支 `update.bat`:它會 `taskkill` 使用者正在用的程式 |
| 先綁定再動資料 | 測試行程以獨占方式占住埠且不 `listen`,以子行程執行真正的 `__main__.py`(丟棄式資料目錄,預放 `ocr-work`、`ocr-old` 與資料庫檔)→ 退出碼 3,目錄內容逐位元組不變;把綁定移到回復之後 → 紅在 `ocr-work` 消失。對照:埠是空的時同一目錄的 `ocr-work` 會被清掉,證明這個目錄有鑑別力 |
| 真的獨占 | 以 `SO_REUSEADDR` 綁定的占用者與本程式互試都被拒;把選項換成 `SO_REUSEADDR` → 紅在「第二次綁定應失敗」 |
| 重複啟動的畫面 | 占用者分別為:會回本程式格式的假伺服器、回其他內容的伺服器、先不 `listen` 稍後才服務、始終不回應;斷言開啟次數與退出碼;改回「有回應就開」→ 紅在第二種 |
| 中斷點 | 讓檔案操作的第 N 步起全部失敗(行程已死,之後的還原也不會執行),刪除在刪掉一個檔後才中斷;N 從 1 掃到做完,每次之後執行 `recover()`,斷言 `ocr` 不存在或逐檔等於舊版或新版、其餘兩個資料夾不存在;移除在改名之後中斷 MUST 為不存在。修訂前的程式紅在「移除刪到一半」。另一例:換位後刪舊版中斷 → 重啟 → 移除 → 重啟,MUST 未安裝 |
| 辨識中移除 | 假元件辨識一張要 1 秒,期間呼叫真正的 `remove()`:辨識未完前資料夾仍在、新要求得到 `maintenance`、結果正常、之後資料夾消失;拿掉 `remove()` 的 `maintenance()` → 紅 |
| 被拒訊息 | 重讀後狀態不同 → 清掉;相同 → 保留;輪詢到階段改變 → 清掉。修訂前紅在第一、三種 |
| 主程式不含元件 | Version 段檢查 `_internal` 沒有 `onnxruntime`、`cv2`、`rapidocr`,執行檔旁沒有 `ocr\`;放一個空的 `_internal\cv2` 進去 → 紅 |
| 沒有元件 | Server 段先斷言 `GET /components/` 為 `not_installed`,再跑既有的匯入讀回;`ocr` 放亂碼描述檔時為 `broken` 且匯入照常 |

假服務與真實的差距:單元測試用假元件(Python 腳本)與假下載伺服器。假元件要做出:遲遲不就緒、啟動即結束、辨識中當掉、不回應、回非 JSON、協定版本不同、大量 stderr、回錯誤;假伺服器要做出:轉址、404、中途斷線、停住、內容過長、同長度不同內容。真的 exe 對真的 exe 由打包版驗證補(tasks 第 7 節)。

### D15 實測值

| 項目 | 值 | 狀態 |
| --- | --- | --- |
| 相依版本 | rapidocr 3.10.1、onnxruntime 1.32.0、opencv-python-headless 5.1.0.95、numpy 2.5.5、pillow 13.0.0、shapely 2.2.0、pyclipper 1.4.0、omegaconf 2.4.0、pyinstaller 6.22.3 | 實測 |
| 元件大小 | zip 93.3 MB、解壓 210.9 MB、182 檔(照 D13 排除、含 18 個套件的授權檔;單位 10^6 bytes) | 實測 |
| 啟動 | 剛解壓第一次 3.2 到 3.7 秒、之後 1.7 到 1.9 秒(含一次小圖);就緒約 0.9 秒 | 實測(2 執行緒) |
| 單頁 | 4 執行緒 1.8 到 2.0 秒、2 執行緒 2.5 到 3.4 秒;首次多 1 到 1.5 秒 | 實測 |
| 全書 71 頁 | 1 行程 × 4 執行緒 127 秒 | 實測 |
| 記憶體 | 全書尖峰 706 MB;只跑一般頁約 165 MB | 實測 |
| `text_score=0.0` | 第 1 到 66 頁合計比 0.5 多 17 行;白頁、加雜訊與有灰邊的空白頁仍為空 | 實測 |
| 離線 | 給 `model_path` 時 0 次連線;缺檔 `FileNotFoundError` | 實測 |
| 獨立執行 | 無 Python、PATH 清空、中文與空白路徑下成功 | 實測 |

以上為探針完成版的讀數。耗時在 8 核開發機、約 50% 背景 CPU 負載下量得,閒置時應更快。

- 解壓上限 600 MB、2000 個項目與就緒 60 秒、單頁 120 秒的逾時都仍有餘裕。
- 釘選值以正式發佈檔為準,不用這裡的大小。Python 本身的授權探針沒收,由 `build.py` 收(D13),正式的大小與檔數會略有不同。
- 辨識品質只目視過兩頁,與探索文件相符;字錯率沒有用 3.10.1 重算。
- 尚未測:乾淨的 Windows、少於 8 核、閒置時的耗時、長時間常駐的記憶體、其他書、由凍結的主程式呼叫元件。最後一項由 tasks 第 7 節的打包版驗證補。

### D16 啟動順序:先獨占監聽埠

獨立驗證發現:安裝途中再啟動一次,第二份在綁定埠之前就清掉 `ocr-work`,第一份的安裝 8 次失敗 8 次。資料庫升級、快照、`kb_files.recover`、`vector_store.recover` 都在同一個順序上;uvicorn 自己綁定也晚於 lifespan。所以由 `serve()` 先綁定,綁定本身就是「只有一份在動資料」的鎖。

`serve()` 的順序:解析模式 → 前置檢查 → 非 loopback 警告 → **綁定** → 快照(server)→ 升級 → 載入知識庫位置 → 三個回復 → 排程開瀏覽器 → 執行伺服器。綁定之後的步驟包在 `try/finally`,任何例外都關閉 socket。

`app/listen_socket.py`:`open_listen_sockets(host, port) -> list[socket]`

- Windows 用 `SO_EXCLUSIVEADDRUSE`。實測:兩份都用 `SO_REUSEADDR` 時第二次綁定會成功;用獨占時,對方綁同一位址不論帶不帶選項都被拒,綁了還沒 `listen` 也一樣;兩份本程式一份綁 `127.0.0.1`、一份綁 `0.0.0.0` 也互斥。不帶獨占旗標的**其他**程式仍可綁 `0.0.0.0`(實作時實測),不影響本程式的互斥。🔴 MUST NOT 用 `uvicorn.Config.bind_socket()`:它寫死 `SO_REUSEADDR`。
- 其他平台用 `SO_REUSEADDR`(那裡只放行 TIME_WAIT,不允許重複監聽);兩份都還沒 `listen` 時可能都綁得到(推論,未驗),所以非 Windows 上這道鎖不完整,容器一次只跑一份,不處理,與目前 asyncio 的預設相同,容器重啟行為不變。
- 位址照 `getaddrinfo` 的結果逐一綁定,IPv6 設 `IPV6_V6ONLY`,本機沒有的位址略過、全部略過才算失敗;與目前 `create_server(host, port)` 的行為一致(`localhost` 會同時綁 IPv4 與 IPv6)。任一位址被占用就關閉已綁的並失敗。主機名稱解析失敗也走同一條失敗路徑。
- 被占用時每 0.2 秒重試,共 1 秒:實測強制結束舊行程後約 0.2 秒內仍可能回 10048,與是否獨占無關;`update.bat` 或使用者立刻重開不該因此失敗。TIME_WAIT 不影響重新綁定(實測)。
- socket 維持不可繼承:否則 `pkb-ocr.exe` 會在主程式結束後繼續占住埠。

交給 uvicorn:`uvicorn.run()` 沒有 `sockets` 參數,改用 `uvicorn.Server(uvicorn.Config("app.main:app", host=host, port=port)).run(sockets=socks)`(實測 0.56.0:Proactor 迴圈、請求正常、結束時由 uvicorn 關閉 socket)。包成 `run_server(sockets, host, port) -> int`,補上 `uvicorn.run` 原本做的事:接住 `KeyboardInterrupt`;`server.started` 為假時回非零。給 `sockets` 時 uvicorn 不印「running on」那行,由本程式印網址。

綁定到 `listen` 之間的連線會被拒絕,和現在「還沒綁定」時相同;實測 Windows 上每次約 2 秒才回報拒絕,既有的探測逾時是 1 秒,照常重試。不提早 `listen`:那會讓連線掛在佇列裡,看起來像當掉。

綁定失敗:

| 情況 | 行為 |
| --- | --- |
| server 模式或設了 `PKB_NO_BROWSER` | 印原因,退出碼 3,不等待 |
| 桌面模式 | 先印一行,再以 `GET /api/v1/mode` 判斷占用者:JSON 物件同時有 `mode` 與 `version` 就是本程式 → 開瀏覽器,退出碼 3 |
| 有回應但不是本程式 | 印埠被其他程式占用、可用 `PKB_PORT` 改埠,退出碼 3,不開瀏覽器 |
| 沒有回應 | 第一份可能還在升級資料庫:沿用 60 次、間隔 0.5 秒的探測;仍無回應就印原因,退出碼 3 |

- 現況是探測到「有任何回應」就開瀏覽器,第二份因此通常會開出第一份的畫面;這個行為保留,但不再開出別的程式的頁面。
- 等待與開啟在主執行緒做完才結束:現在用的背景執行緒會隨行程一起消失。
- 退出碼 2 仍是設定不成立,3 是取不到埠。訊息用英文 ASCII,與其他啟動訊息一致。
- 不另做鎖檔:鎖檔能擋「同資料夾、不同埠」,但要處理殘留與容器的網路磁碟,而那種用法要使用者自己改設定才會出現。

既有測試的配合:`test_entrypoint.py` 與 `test_components_api.py` 目前替換 `entry.uvicorn.run`,改為替換 `entry.run_server`,並替換綁定,讓單元測試不碰真的埠(使用者可能正開著程式,`-n` 平行時也會互撞)。順序斷言在最前面加上 `bind`,其餘順序的字面值不變。

## Risks / Trade-offs

- [同一個資料夾、不同埠的兩份程式] → 不在保護範圍,仍會互相清理與升級;要手動改 `PKB_PORT` 或 `.env` 才會發生。
- [埠被別的程式占用時主控台視窗一閃即關] → 與現況相同;說明在 `README.txt` 的監聽埠一節。

- [乾淨的 Windows 可能缺 VC++ 執行階段] → `smoke_packaged.py` 檢查 bundle 內有 `vcruntime140.dll`、`vcruntime140_1.dll`、`msvcp140.dll`。沒有乾淨機器可驗,列為已知未驗;壞了會顯示「元件無法在這台電腦執行」,主程式不受影響。
- [執行檔沒有簽章,防毒可能隔離] → 安裝前自測會失敗並說明,或之後顯示不完整;不能預防。
- [公司網路攔截 TLS 或需要系統 Proxy] → `httpx` 只認環境變數的 Proxy;顯示連不上,改用手動安裝。
- [手動安裝不驗雜湊] → 主程式不知道使用者解壓的來源;能寫入該資料夾的人本來就能換掉 `PersonalKB.exe`。
- [合併後到 `ocr-v1` 發佈前主程式不能發版] → D8;急需修正時把這份 change 的守門步驟暫緩要由使用者決定。
- [workflow 的發佈步驟只在真的推 tag 時走到] → 先 dry_run 走完其他部分;發佈步驟在 `ocr-v1` 是第一次跑,失敗時沒有 Release 或只有元件的 Release,不影響主程式。
- [C 槽空間] → 探針當下約 7 GB。每次建置前確認可用空間 > 3 GB,對照 bundle 驗完即刪。

## Migration Plan

合併後不需資料遷移。回退:還原 commit 即可;使用者電腦上的 `ocr\` 資料夾留著無害。發佈順序見 D8,每一步對外動作都要使用者當次同意。
