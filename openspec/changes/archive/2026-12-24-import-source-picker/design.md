# Design:匯入來源的選擇視窗與辨識元件說明

## Context

- 動機見 proposal.md。本文「實測」指 2026-12-24 在這台 Windows 11 上的探針讀數,探針跑在另一個不顯示的桌面;「讀碼」指讀目前程式確認。
- 目前(讀碼):兩頁各有一個路徑框,`POST /imports/scan`、`POST /imports/documents/scan` 收 `path: str`,回 `preselect: str | null`。來源身分 `source_key` 由完整路徑算出,更新與「來源已更新」都靠它。
- 主程式沒有登入;desktop 模式沒有 Host 檢查;CORS 允許清單預設只有 `http://localhost:5173`。
- 結束流程(讀碼 uvicorn 0.56):先等所有進行中的請求做完,才跑 lifespan 的收尾。一個等使用者選檔的請求會讓 Ctrl+C 卡住,而且在 lifespan 裡關視窗已經太晚。
- 元件狀態由 `components.status.detect()` 決定;`ocr.availability()` 多一個 `maintenance`。匯入結果的附註由 `doc_imports._component_note` 組成純文字。

## Goals / Non-Goals

**Goals:** 視窗只在使用者看得到的那台電腦跳出;任何情況下都有路可以匯入;不留下沒人等的視窗;前端不靠比對字串決定連結;測試永遠不會在開發者的桌面跳視窗。

**Non-Goals:** 不做網頁版的檔案瀏覽器(NAS 用輸入框);不處理使用者在視窗裡的改名、刪除;不把選到的檔案排到清單最前面。

## Decisions

### D1 對話框:在主程式內以 ctypes 呼叫 `IFileOpenDialog`

| 做法 | 取捨 |
| --- | --- |
| **ctypes + `IFileOpenDialog`(採用)** | 檔案與資料夾同一個 API、同一種外觀;多選逐項取路徑,沒有緩衝區長度問題;不加套件;行程結束視窗就消失。代價是手寫 vtable 索引 |
| comdlg32 `GetOpenFileNameW` | 多選要自己配緩衝區並拆字串;選資料夾要另用 `SHBrowseForFolder` 的舊介面 |
| tkinter | 打包要多收 Tcl/Tk;與執行緒綁定;高 DPI 模糊 |
| PowerShell 子行程 | 每次多等啟動時間;受執行原則與防毒影響;主程式結束要另外收拾 |
| 另起一份自己的 exe | 殼層擴充當掉不會拖垮主程式;但每次多等凍結程式的啟動,還要管子行程的生命週期。先不做(見 Risks) |

`services/source_picker/dialog.py` 是唯一碰 Win32 的檔案,`IS_WINDOWS` 分支照 `llm/secrets.py`。對外只有:

- `run(spec) -> list[str] | None`:在呼叫的執行緒開視窗,阻塞到結束;取消回 `None`,失敗丟 `DialogError`(只含 HRESULT 與步驟,進 log)。
- `bring_to_front(thread_id) -> bool`、`dismiss(thread_id) -> None`:由別的執行緒操作該執行緒的視窗。
- `check() -> None`:兩種模式各建立一次物件、設好選項與篩選後釋放,**不呼叫 `Show`**;給 `--self-test` 用。`run` 與 `check` MUST 共用同一段建立與設定的程式,否則自測驗的是另一條路。

細節(除標明外皆實測可行):

- 每次開一條新的 daemon 執行緒:`SetThreadDpiAwarenessContext(-4)` → `CoInitializeEx(STA | DISABLE_OLE1DDE)` → 建立 → `Show(NULL)` → 取結果 → 依序 `Release` → `CoUninitialize`。視窗的訊息迴圈由 `Show` 自己跑。所有 `argtypes`、`restype` 都要宣告,指標在 64 位元才不會被截斷。
- 選項:`FORCEFILESYSTEM | NOCHANGEDIR | PATHMUSTEXIST`;檔案加 `FILEMUSTEXIST | ALLOWMULTISELECT`,資料夾加 `PICKFOLDERS`。以 `GetOptions` 取回後再併入。
- 取消是 `0x800704C7`。結果以 `GetResults` 逐項 `GetDisplayName(SIGDN_FILESYSPATH)`,字串以 `CoTaskMemFree` 釋放。
- 篩選:文件 `*.pdf;*.docx;*.txt;*.md`(由 `SUPPORTED_EXTENSIONS` 產生);錄音 `*.audio.mp3;*.polished.srt;*.polished.txt`(由 `ROLE_SUFFIX` 產生)。不放「所有檔案」。
- 標題:「選擇要匯入的文件」「選擇文件所在的資料夾」「選擇要匯入的錄音」「選擇錄音所在的資料夾」。

實測:建立並設定約 50~165 毫秒,視窗出現約 1.2~2 秒(含 Python 啟動);多選兩個檔(含中文與空白檔名)取回完整路徑;工作目錄不變。

### D2 服務層:一次一個、會收尾

`services/source_picker/service.py`,不碰 FastAPI:

```
async def pick(kind, mode, initial, disconnected: Callable[[], Awaitable[bool]]) -> list[str]
def set_exit_probe(probe: Callable[[], bool]) -> None
def reset() -> None   # 測試用
```

- 忙碌旗標在開執行緒之前取得,**由對話框執行緒自己在 `finally` 放掉**。請求被取消、逾時或斷線都不會提早放掉,所以不可能同時有兩個視窗。
- 協程每 0.1 秒看一次:執行緒結束了沒、`disconnected()`、結束探針。後兩者成立時對該執行緒的每個對話框送 `IDCANCEL`,並重複送到執行緒結束。重複是必要的:視窗可能還沒建立(實測「一開就取消」要 3.4 秒才收掉),也可能疊著「找不到檔案」的訊息框(實測 0.4 秒收掉兩層)。
- Win32 呼叫都走 `asyncio.to_thread`,事件迴圈 MUST NOT 等對話框執行緒。
- 結束探針:`__main__.run_server` 建立 `server` 後呼叫 `set_exit_probe(lambda: server.should_exit)`。不改 `timeout_graceful_shutdown`,那會連進行中的匯入一起砍掉。實測:旗標設下後 0.22 秒內行程的伺服器結束。
- 回傳空清單 = 取消。例外:`PickerBusyError`、`PickerFailedError`。
- 沒有時間上限:使用者可以慢慢選。瀏覽器自己逾時(Firefox 約 5 分鐘)等同斷線,視窗關閉。

### D3 不藏在瀏覽器後面

背景行程不能任意搶前景。對策依序:視窗出現後 `SetWindowPos(HWND_TOPMOST)` 並維持到關閉;嘗試 `SetForegroundWindow`;沒成功就 `FlashWindowEx`。不設擁有者視窗,所以工作列有按鈕可找。

- 不用瀏覽器視窗當擁有者:跨行程的擁有者會停用瀏覽器視窗並把兩邊的輸入佇列綁在一起,主程式當掉時瀏覽器就點不動了。
- 不用模擬按鍵或 `AttachThreadInput` 搶焦點。
- 限制:看得到,但鍵盤焦點可能仍在瀏覽器,要用滑鼠點一下。實測只證明 `TOPMOST` 旗標有設上;真實桌面上的疊放沒有驗(見 Risks)。畫面文字「沒看到時請看工作列」是這個限制的補救。

### D4 什麼時候可以開

`access.refusal(mode, platform, client, server, host_header) -> "server" | "remote" | "unsupported" | None`,純函式,只收字串:

1. server 模式 → `server`。
2. 不是 `win32` → `unsupported`。
3. 來源 IP 不是 loopback,也不等於這條連線的本地位址 → `remote`。後半句是為了 `PKB_HOST` 設成區網 IP 時的本機使用者。IPv4 對映的 IPv6 先還原再比。
4. `Host` 的主機名不是 `localhost` 或 IP 字面值 → `remote`。擋 DNS 重新綁定:被綁定的一定是網域名稱。

缺任何一項資訊都當成不可用。來源 IP 來自連線,不自己讀 `X-Forwarded-For`;uvicorn 預設只信 loopback 對端帶的該標頭,所以同機反向代理有帶標頭時會正確判成遠端。

端點(`routers/source_picker.py`):

| 端點 | 回應 |
| --- | --- |
| `GET /source-picker/` | `{available, reason}`,`reason` 為上列三值或 `null`;不開視窗 |
| `PUT /source-picker/`,本體 `{kind: documents\|recordings, mode: files\|folder, initial: str}` | `{paths: [...]}`,取消為 `[]`;403 不可用;409 已開著;500 開啟失敗 |

- 用 `PUT`:不是瀏覽器的簡單請求,跨來源一定先預檢,而 CORS 允許清單擋下。與元件下載端點同一個理由。
- `PUT` 自己也要跑一次 `refusal`,不能只靠前端先問過。
- `initial` 先照讀取端點的規則去掉頭尾空白與成對雙引號(`source_scan.clean_path`,共用),之後只在是絕對路徑時才用;是檔案就取父資料夾。不存在或解析失敗就不設,由 Windows 決定。檢查與解析在對話框執行緒做,斷線的網路磁碟只會讓視窗晚幾秒出現,不會卡住其他請求。不往上層找:斷線的網路磁碟會每層各等一次。

### D5 讀取端點改收 `paths`,`preselect` 改清單

- 請求 `{paths: list[str]}`,回應 `preselect: list[str]`(沒有為 `[]`)。兩頁一起改,不留舊欄位:唯一的用戶是本專案的前端與冒煙腳本。舊本體得到 422,不會被默默忽略。
- `source_scan.normalize_inputs(paths)`:一個資料夾,或同一資料夾的 N 個檔案。以 `realpath` 加 `casefold` 比較父資料夾。混入資料夾 →「一次只能選一個資料夾」;不同資料夾 →「一次只能選同一個資料夾裡的檔案」(在視窗的搜尋結果裡多選就會發生);空清單或空字串 →「請填入來源資料夾或檔案的路徑」;任一個不存在 → 既有的「找不到路徑」。
- 文件:任一檔格式不支援就整個拒絕(沿用單檔規則)。`preselect` 依清單順序,不重複。
- 錄音:`find_preselect(groups, filenames)` 回每個檔所屬的組,同組只留一個;不屬於任何組的檔略過。
- 後端回所有選到的,前端再濾掉不可匯入的(現行分工)。

### D6 前端

共用元件 `components/SourcePicker.vue`:屬性 `kind`、`last`(起始位置與輸入框預填)、`source`(目前清單的資料夾)、`disabled`(頁面的 `locked`);事件 `pick(paths: string[])`、`waiting(boolean)`。取消不發 `pick`。

| 元素 | testid | 何時出現 |
| --- | --- | --- |
| 選擇檔案、選擇資料夾 | `pick-files`、`pick-folder` | 視窗可用;問到答案之前先以停用狀態顯示,避免版面跳動 |
| 請在跳出的視窗選擇;沒看到時請看工作列 | `pick-waiting` | 視窗開著 |
| 目前清單的資料夾 | `source-dir` | 有清單且用按鈕時(輸入框自己就看得到路徑) |
| 路徑輸入框、讀取 | `path-input`、`read-btn` | 視窗不可用、查詢失敗,或本頁遇到 403、500 之後 |
| 輸入框說明 | `path-note` | 與輸入框同時 |
| 選擇視窗的錯誤 | `pick-error` | 開啟被拒或失敗 |

- 兩顆按鈕是一般樣式,不用強調色(`app-shell`「視覺基準」只給「匯入」)。
- 離開頁面以 `AbortController` 中止請求,後端看到斷線就關視窗。實測直連與經 vite 代理都收得到斷線。
- `http.ts` 的錯誤改丟 `HttpError extends Error`(多一個 `status`,`message` 不變)。403、500 → 改用輸入框;409 → 顯示原句,按鈕恢復;沒有狀態碼的錯誤(連線中斷)→「選擇視窗已中斷,請再試一次」。
- 互斥:換來源(等選檔、讀取清單)、匯入、更新都以一次重新讀取收尾,同時進行會讓後完成的蓋掉剛選的來源。每個匯入頁用一個 `locked` 判斷(`picking || reading || busy || updating`,加上更新確認框與比對中),同時決定「匯入」、「更新」與 `SourcePicker` 的 `disabled`(按鈕與「讀取」停用,輸入框的 Enter 也不送)。`picking` 來自 `SourcePicker` 的事件 `waiting(boolean)`;`reading` 包住使用者指定來源的那次讀取,`?path=` 進頁時初值即為真。
- 停用的一般按鈕:`App.vue` 加全站 `button:disabled`(透明度 0.5、游標 `not-allowed`),與 `button.primary:disabled`、各元件既有的停用樣式同值。
- 記住的位置:讀取成功後,`paths` 只有一個就記它,多個就記 `source_dir`。`?path=` 與輸入框的行為因此不變。
- 匯入或更新後的重新讀取改用 `[scan.source_dir]`,不用當初選的檔:其中一個檔被移走時不該整份清單消失。
- `?path=` 進來直接以 `[path]` 讀取,不等可用性的答案,也不開視窗。
- 清單為空時顯示「這個資料夾裡沒有可匯入的文件(不含子資料夾)」或「這個資料夾裡沒有錄音(不含子資料夾)」(`empty-note`)。

testid:`path-input`、`read-btn` 從兩個匯入頁搬到 `SourcePicker.vue`,沒有消失。`testids-preserved.test.ts` 兩頁的條目各拿掉這兩個,新增 `SourcePicker.vue` 一條。其餘都不動。

### D7 元件說明:後端給事實,前端組句子

`DocImportResult` 新增 `needs_recognition`(沒有話要說時為 `null`),`warning` 不再含元件附註:

```
needs_recognition: { pages: list[int]; whole: bool;
                     component: "not_installed" | "incompatible" | "broken" | "unsupported";
                     action: "install" | "update" | null } | null
```

- 欄位名與 `ComponentRead` 的 `state`、`action` 同值。「太舊」與「比程式新」都是 `incompatible`,靠 `action` 是不是 `update` 區分,所以 `ocr.Availability` 加 `action`(由 `detect()` 帶出)。
- `whole` 沿用現行判準:待辨識頁數等於總頁數。`maintenance` 不附,同現行。
- 句子集中在純函式 `utils/ocrNotice.ts`,回 `{ text, link }`,`link` 為連結文字或 `null`;型別在該檔自己宣告,不匯入 services。連結一律是 `/settings?tab=components`。
- 匯入前用 `GET /components/` 的 `ocr` 那一列,每次讀取來源時重問一次;有 `job` 時不顯示;失敗時不顯示、不報錯。只看狀態為 `new` 或 `source_updated` 的 PDF。

匯入前(`ocr-notice`、連結 `ocr-notice-link`,放在匯入按鈕那一列的正下方):

| 狀態 | 文字 | 連結 |
| --- | --- | --- |
| 未安裝 | 掃描的 PDF 要安裝「PDF 文字辨識」元件(約 89 MB)才能搜尋與問答;可以先匯入,裝好後自動辨識。 | 前往安裝 |
| 太舊 | 掃描的 PDF 要更新「PDF 文字辨識」元件(約 89 MB)才能搜尋與問答;可以先匯入,更新後自動辨識。 | 前往更新 |
| 比程式新 | 「PDF 文字辨識」元件比程式新,要先更新程式,掃描的 PDF 才能搜尋與問答;可以先匯入,更新程式後自動辨識。 | 無 |
| 損壞 | 「PDF 文字辨識」元件檔案不完整,重新下載(約 89 MB)後,掃描的 PDF 才能搜尋與問答;可以先匯入,重新下載後自動辨識。 | 前往重新下載 |
| 不支援 | 這個環境不能辨識掃描的 PDF:可以匯入,但掃描的頁不能搜尋與問答。 | 無 |

名稱取 `name`,大小取 `download_bytes` 經 `formatMegabytes`;為 `null` 時整個括號不寫。

匯入結果(`result-recognition`、連結 `result-recognition-link`):`已匯入。` + `第 3、5 頁` 或 `整份都` + `是掃描圖片或文字無法讀取,` + 下表。

| 狀態 | 後半句 | 連結 |
| --- | --- | --- |
| 未安裝 | 安裝元件後會自動辨識 | 前往安裝 |
| 太舊 | 更新元件後會自動辨識 | 前往更新 |
| 比程式新 | 更新程式後會自動辨識 | 無 |
| 損壞 | 重新下載元件後會自動辨識 | 前往重新下載 |
| 不支援 | 這個環境不能辨識,這些內容搜尋不到 | 無 |

頁碼用既有的 `formatPageList`。清單與檢視頁的短句(`UNAVAILABLE_REASONS`)不動。

### D8 測試與驗證怎麼不碰使用者的桌面

- `conftest.py` 加 autouse:`dialog.run` 一律換成丟 `AssertionError`,同「測試不打真 Gemini」。要驗服務的測試自己換上假對話框。
- `tools/check_source_picker.py`(LP):以 `CreateDesktopW` 建一個不顯示的桌面,用 `STARTUPINFO.lpDesktop` 把**整個主程式**啟動在那個桌面,再以 HTTP 送要求、從那個桌面找視窗並操作。`--exe <路徑>` 測打包版,不給就測原始碼。🔴 工具 MUST 先證明子行程真的在那個桌面(在該桌面找得到對話框之前不送任何操作;建立桌面失敗就結束,不得退回一般桌面)。資料目錄用暫存資料夾,設 `PKB_NO_BROWSER=1`。
  - 案例:多選兩檔取回路徑;資料夾;取消得 `[]`;第二個要求得 409 且視窗仍只有一個;中斷連線後視窗消失、可再開;視窗開著時 `/version` 在 1 秒內回;視窗有 `TOPMOST`;送 Ctrl+Break 後行程數秒內結束。
  - 探針得知的坑:在資料夾模式的輸入框填「目前資料夾自己的完整路徑」再按確定,視窗只會導覽、不會關閉。選資料夾要用起始位置加空白輸入。
- `--self-test` 加 `source picker` 一步,只呼叫 `dialog.check()`。CI 的冒煙已經會跑自測。
- 冒煙 Server 段加 `GET /source-picker/`,預期 `available` 為真;MUST NOT 送 `PUT`。

### D9 守門與「怎麼證明會紅」

| 守門 | 證明會紅的方式 |
| --- | --- |
| 測試不開真視窗 | 在測試裡直接呼叫 `dialog.run` 要得到 `AssertionError`;拿掉替換前先確認替換真的生效 |
| 只有 `PUT` 能開視窗 | 掃 `app.routes`:路徑為 `/source-picker/` 的方法集合恰為 `GET`、`PUT`,先斷言這兩條存在;把端點改成 `POST` → 紅 |
| 跨來源預檢不過 | 以 `Origin: https://evil.example` 送 `OPTIONS`,沒有 `access-control-allow-origin`;對照:允許清單內的來源有。把 `*` 加進清單 → 紅 |
| 遠端與重新綁定被拒 | 直接送 `PUT`,假對話框的呼叫次數為 0;拿掉端點裡的檢查 → 紅 |
| 一次一個 | 假對話框停住,第二個要求得 409;改成請求結束就放旗標 → 「斷線後立刻再開」那條紅 |
| 斷線與結束會收尾 | 假對話框只在收到 `dismiss` 時結束;拿掉輪詢 → 逾時紅 |
| 不卡事件迴圈 | 假對話框以執行緒事件停住,同時 `/version` 要在 1 秒內回;改成在協程裡直接呼叫 → 逾時紅 |
| 同組只算一組 | 選同組三個檔,`preselect` 恰為一個;不去重 → 紅 |
| 不支援的環境不叫人安裝 | `ocrNotice` 對 `unsupported` 的句子不含「安裝」且 `link` 為 `null`;對照 `not_installed` 含「安裝」 |
| 大小不寫死 | 以 `download_bytes` 為 12 MB 的假資料,句子為「約 12 MB」;為 `null` 時沒有括號 |
| 連結不靠比對字串 | 只改 `warning` 的內容,連結的有無不變 |
| 元件只從頁籤下載 | 既有的兩道掃描(前後端)照跑,本次新檔都在掃描範圍內 |

## Risks / Trade-offs

- [殼層擴充(雲端硬碟、壓縮軟體等)會載入主程式的行程,當掉會帶走主程式] → 匯入與辨識本來就能在中斷後復原。真的發生再改成獨立行程,`dialog.py` 的介面不必變。
- [對話框執行緒卡死] → 之後的要求都得到 409,要重新啟動主程式。視窗是 daemon 執行緒,不擋結束。
- [已知未驗:真實桌面上視窗是否在最前面、是否取得鍵盤焦點] → 量不到:自動驗證跑在不顯示的桌面,沒有瀏覽器可以蓋住它,而在使用者桌面上跳視窗不可接受。壞了的話,使用者要從工作列點開視窗。
- [已知未驗:GitHub 執行機能否建立對話框物件] → 沒有在那裡跑過。不能的話,發版流程會在自測那一步失敗並指名 `source picker`,不會發出壞的版本。
- [同機反向代理不帶 `X-Forwarded-For`] → 遠端會被當成本機,按下時視窗跳在主機上。視窗只會讓主機前的人選檔,不洩漏檔案;專案沒有支援這種部署。
- [以電腦名稱(如 `http://mypc:8761`)開啟] → 判成不可用,顯示輸入框。改用 `localhost` 即可。
- [資料夾檔案很多時,選到的檔要往下捲才看得到] → 已勾選,可直接匯入;排序不變,與現行一致。
- [從說明的連結去安裝後再回來,清單要重選] → 視窗會從上次的位置開始。

## Migration Plan

沒有資料庫變更。前後端同一個發行包,契約一起換。回退到舊版不需處理;瀏覽器存的上次路徑格式不變。
