# Design

## Context

- 動機見 proposal.md「Why」;行為契約見 `specs/`(`kb-library`、`kb-categories`、`recording-import`、`recording-player`)。
- 骨架現況(HEAD `2dee009`):後端只有範例資源 `items`(`id`、`name`、`created_at`;`POST/GET /api/v1/items/`)與 migration `0001_create_items`;前端是單頁 `App.vue`,沒有路由。`scripts/smoke_windows.ps1` 的 Server 階段與 `tests/unit/test_items_roundtrip.py` 都靠 `POST /api/v1/items/ {"name"}` 建立再讀回;`release.yml` 只呼叫冒煙腳本、不引用範例端點。
- `runtime_path()` 是可寫的執行期資料目錄(`PKB_DATA_DIR` 優先;凍結後在執行檔旁;原始碼模式在 `backend/`)。冒煙腳本把 `PKB_DATA_DIR` 指到丟棄式暫存目錄。
- 依賴版本(讀 `backend/uv.lock`):starlette 1.10.0、fastapi 0.166.0、SQLAlchemy 2.1.10、alembic 1.20.1。starlette 1.10.0 的 `FileResponse` 有 Range 處理(讀過 `.venv/Lib/site-packages/starlette/responses.py`:`headers.get("range")`、`_parse_range_header`)。
- VoiceTranscribe(`C:\vue\VoiceTranscribe` HEAD `075ffae`,只讀參考)讀過的部分與沿用程度:

  | 讀過的檔 | 內容 | 本 change 怎麼用 |
  | --- | --- | --- |
  | `backend/app/services/library/location.py` | 角色檔名表 `ROLE_SUFFIX`(`audio.mp3`、`polished.srt`、`polished.txt`、`txt`、`srt`、`manifest.json`、`edit.json`、`import.json`、`audio.mp3.part`…)、`.tmp` 暫存後綴、`is_shadowed`(前綴延伸的另一組) | 只取三個要複製的角色與判斷「延伸前綴」需要的身分檔／MP3 後綴;寫成本專案自己的角色表,不 import |
  | `backend/app/services/library/adopt.py` | `decode_transcript_bytes`(UTF-8 BOM → UTF-16 BOM → UTF-8 → cp950,含 NUL 判失敗)、`parse_srt`(時間行正規式接受 `,` 或 `.`,編號行可省、空區塊略過、結束早於開始改成開始)、`parse_txt` | 規則照抄成規格(`recording-import`「文字編碼判斷」「SRT 解析」);程式重寫 |
  | `backend/app/services/recordings/srt.py`、`library/txt.py` | 產生端:兩者都跳過去空白後為空的句子、句內換行換成空白、UTF-8 BOM＋CRLF | 對齊判準的依據:TXT 第 n 個非空行 = SRT 第 n 個非空區塊的文字 |
  | `backend/app/services/capture/manifest.py`、`session.py` | `to_json_dict` 寫出 `started_at`(`datetime.now().isoformat(timespec="seconds")`,**不帶時區的本地時間**)與 `total_duration_s`(四捨五入到 6 位小數) | 日期當本地時間存;長度直接用 |
  | `backend/app/services/library/rename.py` | 改名日誌(先寫日誌、fsync、再 `os.rename`)、目的檔存在一律拒絕、共用違規重試 5 次間隔 200 ms、失敗反向改回、啟動時往回滾 | 沿用骨幹;本專案多一個「已提交」階段(D8) |
  | `backend/app/routers/recordings.py:288-295` | `FileResponse(path, media_type="audio/mpeg")`,docstring 說帶 Range 回 206 | 沿用寫法;VoiceTranscribe 測試目錄找不到 206 的測試(grep `206`、`Range` 無相關結果),本專案自己補 |
  | `frontend/src/components/FolderPath.vue`、`SettingsPanel.vue` | 只顯示路徑、複製、開啟資料夾;錄音位置的設定是**文字框貼路徑** | 選來源資料夾採貼路徑(D10) |
  | `frontend/src/components/RecordingView.vue`、`TranscriptTab.vue`、`utils/transcript.ts` | `<audio controls preload="metadata">`+`timeupdate`;目前句是線性掃描「`start_s <= t + 0.05` 的最大索引」;點時間戳跳播 | 沿用目前句的**定義**與 50 ms 容差;改成 `requestAnimationFrame`＋二分搜尋 |

  VoiceTranscribe 在 `64c9b85` 加過 Windows 原生選資料夾視窗(comtypes `IFileOpenDialog`),在 `9fc5546` 移除,只留文字框(讀 commit 訊息與 `git show 64c9b85:backend/app/shell/folder_picker.py` 開頭)。

## Goals / Non-Goals

**Goals:**

- 錄音組複製進知識庫並可依分類瀏覽、播放、字幕同步。
- 所有動到多個檔案的作業可回滾,包含程式中途結束。
- 知識庫的寫檔呼叫集中在一個模組,並有掃描式守門與執行期的路徑檢查兩層。
- 資料模型為階段 3(段落表接 `items.id`)與階段 4(`kind = 'document'`)預留,不必再改既有欄位的意義。

**Non-Goals:**

- 索引、段落表、`.index\`(階段 3)。改標題(整組改名)不在本階段(F5 只有移動;`kb_files` 的改名原語已能支援,日後只加端點)。
- 設定頁與在畫面上改知識庫位置(階段 3);本 change 改位置不搬既有資料。
- 文件匯入、只有 TXT 的組(階段 4,見 D4)。
- 知識庫資料夾與資料庫的對帳(使用者在檔案總管自行刪檔、搬檔):只在讀到時回報找不到哪個檔。
- 匯入進度條、背景工作佇列。

## Decisions

### D1. 資料模型:`categories`、`items`、`item_files`;重用 `items` 這個名稱

```
categories   id PK | name String(100) | name_key String(100) UNIQUE(casefold)| created_at
items        id PK | kind String(20) CHECK IN ('recording','document')
             | category_id FK→categories.id ON DELETE RESTRICT
             | title String(200) | title_key String(200)(casefold) | UNIQUE(category_id, title_key)
             | recorded_at DateTime NULL(本地時間,無時區)| recorded_at_source String(10) NULL('manifest'|'mtime')
             | duration_s Float NULL | timed Boolean NOT NULL default false
             | source_dir Text NULL | source_prefix Text NULL | source_key Text NULL UNIQUE
             | source_changed Boolean NOT NULL default false
             | created_at | updated_at
item_files   id PK | item_id FK→items.id ON DELETE CASCADE | role String(30)
             | size_bytes Integer | sha256 String(64) | UNIQUE(item_id, role)
```

- `kind` 本 change 只寫 `recording`;`document` 預留給階段 4(`role` 屆時加 `original`)。階段 3 的段落表以 `item_id` 外鍵接上,不改這三張表。
- `title_key`、`name_key`、`source_key` 在應用層算 `casefold()`:SQLite 的 `NOCASE` 只處理 ASCII(VoiceTranscribe `location_key` 同一理由)。`source_key = casefold(正規化的來源資料夾絕對路徑) + "/" + casefold(前綴)`。
- 檔名不存:由「分類名稱＋標題＋角色後綴」推得(D5 的角色表是唯一來源),避免兩份真相。
- `item_files.sha256` 是**匯入或更新當下複製的那份位元組**的雜湊(複製時邊讀邊算,D7),同時就是「匯入時來源檔的雜湊」。
- `source_changed` 是「最近一次讀取來源資料夾時比對到差異」的持久化結果,讓資料頁能顯示標記(`recording-import`「已匯入與來源已更新」)。
- 替代方案:每個角色一個欄位放在 `items`(`audio_sha256`…)——階段 4 的文件只有一個原檔,欄位會大量空著;拆表較乾淨。

### D2. 骨架範例的處置與 migration `0002`

- `0002_library`:`drop_table("items")`(範例表)→ 建 `categories`、`items`、`item_files`。`downgrade` 反向(刪三表、重建範例 `items`)。範例表只存骨架「add」按鈕或冒煙寫的名稱,不是使用者資料;捨棄它而不是改名保留,因為新 `items` 的欄位與語意完全不同。
- 移除 `app/services/items.py` 的範例函式、`ItemCreate`、`POST /api/v1/items/`、`tests/unit/test_items_roundtrip.py`、前端 `stores/items.ts` 與 `App.vue` 的範例表單。`/api/v1/items` 改為知識庫項目(只能經匯入產生)。
- 🔴 冒煙(`scripts/smoke_windows.ps1` Server 階段)改成:`POST /api/v1/categories/ {"name":"smoke-test-category"}` → `GET /api/v1/categories/{id}` 名稱相符 → `GET /api/v1/categories/` 含該 id → 資料夾 `<data dir>\KnowledgeBase\smoke-test-category` 存在。四者任一失敗都是 `[SMOKE-DATA]`、退出碼 13(標籤與退出碼不變,`release.yml` 不必改)。資料夾檢查順便證明凍結後的知識庫預設位置可寫。腳本維持純 ASCII(分類名與預設資料夾名都是 ASCII)。
- 後端「建立再讀回」測試改成分類版(`test_categories_roundtrip.py`);`conftest.py` 的對照註解(拿掉 migration 這條測試 MUST 轉紅)照舊成立。
- 冒煙改完要在建好的執行檔上重證兩件事(tasks 第 8 組):跳過 migration 的 bundle 紅在 `[SMOKE-DATA]` 退出碼 13;正常 bundle 退出碼 0。

### D3. 知識庫位置:`PKB_KB_DIR`,預設 `runtime_path("KnowledgeBase")`

- `Settings.KB_DIR: str = ""`(維持「欄位一律 str」的骨架規則)。`app/services/library/kb_location.py` 的 `kb_root()` 每次呼叫時讀設定:空 → `runtime_path("KnowledgeBase")`;絕對路徑 → 它本身;其他 → 丟 `KbLocationError`(訊息含「完整路徑」與設定值),router 轉 503 加原因。
- 為什麼拒絕而不回落預設:回落會讓資料靜默寫到使用者沒預期的地方,是「畫面正常而資料走錯地方」的形態(`runtime_mode.py` 同一理由)。
- 為什麼預設放在執行期資料目錄下:打包版在執行檔旁、冒煙與測試跟著 `PKB_DATA_DIR` 走暫存目錄,開發模式落在 `backend/KnowledgeBase/`(加進 `.gitignore`)。資料夾名用 ASCII,冒煙腳本才能維持純 ASCII。
- 換位置不搬資料:既有項目的路徑由「目前的位置＋分類＋標題」推得,換了就找不到檔案(回 404 並說檔名)。設定頁與搬移在階段 3。

### D4. 只有 TXT 沒有 MP3 的組:本 change 不匯入,列出原因「沒有 MP3」

- 理由一:本階段唯一的檢視介面是播放頁,沒有 MP3 的項目匯進來無處可開。
- 理由二:階段 4 的文件匯入會決定文字項的檔名(`<原檔名>.txt`)、切段與出處(行號);現在以錄音組的檔名 `<標題>.polished.txt` 先匯,階段 4 要再搬一次或背兩套規則。
- 理由三:列出而不是隱藏,使用者知道它為什麼不在可匯入清單裡。
- 同理,有 MP3 沒有潤稿 TXT 的組也不匯入(TXT 是階段 3 索引的文字);有 MP3＋SRT 卻沒有 TXT 同樣歸「沒有潤稿 TXT」——VoiceTranscribe 兩者同時寫出,這種組代表檔案被手動動過。

### D5. 後端模組切分與「寫入集中」

```
app/services/library/
  roles.py          角色表(audio→".audio.mp3"、polished_srt、polished_txt)、延伸前綴判斷用的後綴、暫存後綴。純函式
  names.py          分類名稱規則、標題撞名加序號(純函式)
  transcripts.py    解碼、SRT 解析、TXT 解析、對齊判定、時間不遞減判定(純函式)
  kb_location.py    kb_root()、is_inside(path, root)(純函式＋讀設定)
  source_scan.py    讀來源資料夾:分組、可否匯入、manifest、雜湊(只讀)
  kb_files.py       🔴 知識庫唯一的寫檔模組:建/改名/刪分類資料夾、複製到暫存、批次改名＋日誌＋回滾、啟動回復
  categories.py / items.py / imports.py   資料庫＋協調(呼叫 kb_files 做檔案,自己不寫檔)
app/routers/ categories.py、items.py(改寫)、imports.py
```

- 掃描式守門與白名單見 D9。`kb_files.py` 的每個寫入原語進場先 `_require_inside(path, kb_root())`(解析成絕對路徑後必須在知識庫位置內),不符丟錯、不寫——這是規格「知識庫寫入不離開知識庫位置」的執行期那一層;掃描守門是結構那一層。
- 檔案 I/O 一律在 `asyncio.to_thread` 執行;知識庫的變更作業(匯入、更新、移動、刪除、分類的增改刪)以一把行程內 `asyncio.Lock` 串行化,避免兩個作業交錯動同一個資料夾。讀取(清單、音訊、字幕、讀取來源)不拿鎖。

### D6. 讀取來源資料夾(`source_scan`)

- 輸入:去頭尾空白與成對雙引號後的路徑。是檔案 → 以父資料夾為來源,並回傳該檔所屬前綴當預選。拒絕:不存在;在知識庫位置內;知識庫位置在它之內(兩個方向都用解析後的絕對路徑、`casefold` 比對)。
- 分組:只列第一層檔案。後綴 `.audio.mp3`、`.polished.srt`、`.polished.txt`(不分大小寫)決定候選前綴。延伸前綴排除:檔名 `X.polished.txt` 在「`X.polished` 有 `.audio.mp3`、`.manifest.json`、`.edit.json` 或 `.import.json`」時屬於 `X.polished`(那是它的未潤稿 `<前綴>.txt`),不算 `X` 的潤稿 TXT;`X.polished.srt` 同理。依據是 VoiceTranscribe `location.py` 的 `is_shadowed`。
- 每組狀態:`unavailable`(附原因,D4 與 `recording-import`「可否匯入的判定」)、`new`、`imported`、`source_updated`。後三者以 `source_key` 查資料庫:沒有紀錄 → `new`;有 → 比對角色組成,組成相同時逐檔比大小,大小都相同才算雜湊;任一不同 → `source_updated`(大小不同就不必算雜湊)。比對結果寫回 `items.source_changed`(相同 → false、不同 → true)。**只在使用者按「讀取」時做**,沒有任何排程或背景掃描。
- 新的組不在讀取時算雜湊(複製時邊讀邊算),讀取大資料夾的成本只落在已匯入的組。
- 日期:`<前綴>.manifest.json` 的 `started_at` 以 `datetime.fromisoformat` 解析;帶時區就換成本地時間再去掉時區;失敗 → 來源 MP3 的 `st_mtime` 轉本地時間。長度:manifest 的 `total_duration_s`(有限的非負數)→ SRT 可解析時最後一區塊的結束 → `None`。
- 讀 manifest、TXT、SRT 都用唯讀開檔;這個模組在寫入白名單之外(D9 會抓)。

### D7. 匯入與更新的複製

- 每組獨立:對每個角色,`kb_files.copy_to_temp(src, dst_temp)` 以 1 MiB 區塊讀來源、寫 `<目的檔名>.pkb-tmp`、邊寫邊算 SHA-256,`flush`+`fsync`,再把來源的修改時間套到暫存檔(`os.utime`)。全部暫存寫好後,一次以 D8 的批次改名把暫存檔換成正式檔,接著寫資料庫並提交。
- 標題:前綴;目標分類已有同 `title_key` 的項目,或資料夾內已有任何以 `<候選標題>.` 開頭且後綴是三個角色檔或其暫存後綴的檔案 → 依序試 `前綴 (2)`、`(3)`…(`names.py`)。
- 對齊:複製前用 `transcripts` 判定 `timed`;TXT 解碼失敗在讀取階段已判 `unavailable`,匯入時重驗一次(讀取與匯入之間來源可能變了)。
- 更新:同樣先寫暫存;批次改名的內容是「既有正式檔 → `.pkb-bak`」再「暫存 → 正式檔」;來源少了的角色只做「正式檔 → `.pkb-bak`」。資料庫提交後刪 `.pkb-bak`。任一步失敗 → 回滾成更新前。
- 替代方案:`shutil.copy2` 後再算雜湊——要讀兩次大檔,而且雜湊的是「複製後的檔」而不是「複製時讀到的位元組」,來源在兩次讀之間被改就對不上。

### D8. 搬檔／刪除的回滾:批次改名＋作業日誌(兩階段)

- 原語 `kb_files.apply_renames(op_id, pairs, created_temps)`:先把作業寫成日誌 `runtime_path("kb-journal")/<op_id>.json`(內容:各對的絕對路徑、要清掉的暫存檔、`phase: "renaming"`;寫暫存檔 → `fsync` → `os.replace`),再依序 `os.rename`。目的檔已存在一律拒絕(只差大小寫的同一個檔除外);Windows 共用違規(`PermissionError`、`winerror` 5/32/33)每對最多重試 5 次、間隔 200 ms(照 VoiceTranscribe `rename.py`)。任一對失敗 → 已完成的反向改回、刪暫存、刪日誌,丟出含檔名與原因的錯誤。
- 呼叫端(`items`、`imports` 服務)在改名成功後更新資料庫;**提交成功後**呼叫 `kb_files.mark_committed(op_id)`(日誌改成 `phase: "committed"`),再清 `.pkb-bak`/`.pkb-del`,最後刪日誌。資料庫提交失敗 → `kb_files.undo(op_id)` 反向改回。
- 各作業的改名內容:
  - 匯入:`<名>.pkb-tmp → <名>`。
  - 更新:`<名> → <名>.pkb-bak`、`<名>.pkb-tmp → <名>`。
  - 移動:`<舊分類>\<舊標題>.<角色> → <新分類>\<新標題>.<角色>`(同一個知識庫位置內,`os.rename` 即可;不會跨磁碟)。
  - 刪除:`<名> → <名>.pkb-del`。改名全部成功才刪資料庫紀錄;提交後刪 `.pkb-del`。任一個檔移不開(例如正被串流讀著)→ 全部改回,項目保留(`kb-library`「刪除項目」)。
- 啟動回復 `kb_files.recover()`:`__main__.serve()` 在 `upgrade_database_if_present()` 之後、`uvicorn.run` 之前呼叫。`renaming` 的日誌 → 往回滾(位於新名稱且舊名稱不存在的改回)、刪暫存;`committed` 的日誌 → 往前清(刪 `.pkb-bak`/`.pkb-del`)。無法處理的日誌保留並印到 stderr,不阻止啟動。
- 為什麼日誌放執行期資料目錄而不是知識庫資料夾:知識庫資料夾是使用者在檔案總管看、整包複製當備份的地方(VoiceTranscribe 也把日誌放資料根目錄而不是主題資料夾)。日誌記的是絕對路徑,換知識庫位置不影響回復。
- 為什麼要「已提交」階段(VoiceTranscribe 沒有):刪除與更新在資料庫提交後還有清理步驟;只會往回滾的日誌會把已刪除項目的檔案復活成沒有紀錄的孤兒。
- 分類資料夾改名是單一 `os.rename`(原子),失敗即不變;不需要日誌。資料庫提交失敗 → 改回。
- 刪除分類:有項目 → 409;沒有項目 → `os.rmdir`(只刪空資料夾);非空 → 409 並列出最多 5 個檔名;資料夾不存在 → 只刪紀錄。

### D9. 寫入集中的掃描式守門(`tests/unit/test_kb_write_gate.py`)

- 範圍:`backend/app/**/*.py` 與 `backend/__main__.py`,以 `ast` 解析(註解與字串天然不算)。
- 判為寫檔呼叫的形狀:
  - `os.` / `shutil.` 的 `rename`、`renames`、`replace`、`remove`、`unlink`、`rmdir`、`removedirs`、`mkdir`、`makedirs`、`utime`、`truncate`、`link`、`symlink`,以及 `shutil` 的任何函式(`copy*`、`move`、`rmtree`…);`from os import …`／`from shutil import …` 匯入這些名稱也算。
  - 方法呼叫 `.write_text`、`.write_bytes`、`.unlink`、`.rmdir`、`.mkdir`、`.touch`、`.rename`、`.symlink_to`、`.hardlink_to`;`.replace(...)` **只有一個位置參數**時(`Path.replace(target)`;`str.replace` 至少兩個參數)。
  - `open(...)` 與 `.open(...)`:mode 參數不是只含 `r`/`b`/`t` 的字串常數(含 `w`、`a`、`x`、`+`,或 mode 不是常數)。
- 白名單(檔案 → 理由):`app/services/library/kb_files.py`(知識庫唯一寫入點)、`app/db_snapshots.py`(資料庫快照,寫執行期資料目錄)、`app/startup_checks.py`(資料目錄可寫探針)。
- 錨點:守門先斷言「白名單的 `kb_files.py` 被掃到、且在其中找到至少一個 `.rename`/`os.rename` 與一個寫入模式的 `open`」,找不到就失敗——證明掃描真的看得到寫檔呼叫,再判斷白名單外有沒有。
- 失敗訊息列出 `檔案:行號 呼叫形狀`。
- 射程(寫在測試 docstring):看不到動態呼叫(`getattr(os, "re"+"name")`)、第三方函式庫內部的寫檔、經由別名變數再呼叫的函式(`r = os.rename; r(a, b)` 會被「匯入／屬性存取」規則抓到屬性那一步才算;純別名傳遞不算)。SQLite 寫入走資料庫驅動,不在範圍。
- 怎麼證明它會紅(tasks 1.6):① 先在 `kb_files.py` 還沒有寫檔呼叫時跑,錨點斷言紅;② 備份 `source_scan.py` 後注入 `Path(p).write_text("x")` → 紅,訊息指名 `source_scan.py:<行>`;③ 再注入 `shutil.copy2(a, b)` → 紅;④ 在白名單外檔案的**註解**寫 `os.rename(a, b)` → 仍綠(證明不是字串比對誤報);⑤ 注入 `"a".replace("b", "c")` → 仍綠(證明 `str.replace` 不誤報)。每次用備份覆寫還原,MUST NOT 用 `git checkout`。

### D10. 選來源資料夾:貼路徑

- 瀏覽器拿不到本機絕對路徑(`<input type="file" webkitdirectory>` 只給相對路徑與檔案內容,上傳整個資料夾也違背「複製一份、記來源路徑」);所以由使用者貼上路徑,後端讀。
- 沿用 VoiceTranscribe 現行做法(設定頁文字框貼路徑)。不做原生選資料夾視窗:VoiceTranscribe 做過(comtypes 手寫 COM vtable、專用 STA 執行緒、打包版探針)後又移除,對一個只在匯入時偶爾用一次的欄位,成本不成比例。
- 前端記住最近一次讀取成功的路徑(`localStorage`,經 `services/` 存取),下次打開匯入頁預填。檔案總管「複製路徑」帶的雙引號由後端去掉。

### D11. API 契約(前後端兩側同一份)

集合路徑結尾帶斜線(骨架規則:打包版的 SPA 靜態檔會先接走不帶斜線的路徑)。錯誤一律 `{"detail": "<中文原因>"}`;前端 `request()` 把 `detail` 當錯誤訊息丟出,畫面顯示它(`kb-library`「錯誤直接說原因」)。

| 方法與路徑 | 本體 / 參數 | 回應 |
| --- | --- | --- |
| `GET /api/v1/categories/` | — | `Category[]`:`{id, name, item_count}`,依名稱排序 |
| `POST /api/v1/categories/` | `{name}` | 201 `Category`;400 名稱不合格;409 重名;503 知識庫位置無效 |
| `GET /api/v1/categories/{id}` | — | `Category`;404 |
| `PATCH /api/v1/categories/{id}` | `{name}` | `Category`;400/409(含資料夾改名失敗原因) |
| `DELETE /api/v1/categories/{id}` | — | 204;409 有項目或資料夾非空 |
| `GET /api/v1/items/` | `?category_id=` 可省 | `Item[]`,依 `recorded_at` 新到舊 |
| `GET /api/v1/items/{id}` | — | `Item`;404 |
| `PATCH /api/v1/items/{id}` | `{category_id}` | `Item`(標題可能已加序號);404/409 |
| `DELETE /api/v1/items/{id}` | — | 204;409 檔案移不開 |
| `POST /api/v1/items/{id}/update-from-source` | — | `Item`;409 來源不可匯入或覆寫失敗 |
| `GET /api/v1/items/{id}/audio` | `Range` 可選 | `FileResponse`(`audio/mpeg`,200/206);404 |
| `GET /api/v1/items/{id}/transcript` | — | `{cues: Cue[] \| null, lines: string[]}`;`Cue = {start_ms, end_ms, text}` |
| `POST /api/v1/imports/scan` | `{path}` | `{source_dir, preselect: string \| null, groups: SourceGroup[]}`;400 路徑問題 |
| `POST /api/v1/imports/` | `{source_dir, prefixes[], category_id}` | `ImportResult[]`:`{prefix, item_id \| null, title \| null, error \| null}` |

`Item = {id, kind, category_id, title, recorded_at: string|null, duration_s: number|null, timed: boolean, source_changed: boolean}`;`SourceGroup = {prefix, status: 'new'|'imported'|'source_updated'|'unavailable', reason: string|null, item_id: number|null, has_srt: boolean}`。`recorded_at` 是不帶時區的本地時間 ISO 字串;前端只切字串取日期,不經 `Date` 轉時區。

### D12. 前端:路由、頁面與字幕同步

- 新增依賴 `vue-router`(Vue 3 對應的主版本;安裝當下版本記在 `package-lock.json`)。`createWebHistory`;打包版由後端 `SPAStaticFiles` 對 `Accept: text/html` 的非 API 路徑回 `index.html`,開發模式由 vite 處理。
- 路由:`/`(資料頁,`?category=<id>`,沒帶就是「全部」)、`/import`(匯入頁)、`/items/:id/play`(播放頁,`?t=<秒>`)。問答 `/ask` 與設定 `/settings` 留給階段 3。
- 資料頁:左欄分類(「全部」＋各分類＋新增;分類選單:改名、刪除),右欄項目(類型圖示、標題、日期、長度;標記只在成立時出現;項目選單:移到…、更新(只在來源已更新時)、刪除)。匯入按鈕只有「錄音」(文件匯入在階段 4)。
- 匯入頁:路徑框＋「讀取」;組清單(勾選框、前綴、只在需要時出現的狀態:「已匯入」「來源已更新」＋更新按鈕、不可匯入原因);分類下拉＋新分類輸入;「匯入」。
- 播放頁:標題(選單:分類、刪除)、`<audio controls preload="metadata">`、−5 秒、＋5 秒、速度下拉、字幕清單、「回到目前位置」(條件出現)、「沒有時間對應」(條件出現)。
- 確認:共用 `ConfirmDialog.vue`;刪除項目、刪除分類、覆寫更新三處 MUST 經它,取消時不呼叫 service。
- 字幕同步拆成可單測的純函式與一個 composable:
  - `utils/cues.ts`:`findCueIndex(cues, tMs)`——在 `start_ms` 上二分搜尋「`start_ms <= tMs + 50` 的最大索引」,沒有回 `null`。前提「`start_ms` 不遞減」由後端保證(`recording-player`「字幕資料」:不遞減才回 `cues`)。
  - `utils/playParams.ts`:解析 `t`(有限、非負才接受)。`utils/scroll.ts`:`isOutOfView(containerRect, elementRect)`。`utils/format.ts`:日期、長度。
  - `composables/useCueSync.ts`:參數注入「讀播放時間」「排程下一畫格」(預設 `requestAnimationFrame`)、`cues`;`play` 時開始畫格迴圈、`pause`/`ended` 停止、`seeked` 時算一次;只在 `findCueIndex` 結果改變時寫 `currentIndex`、呼叫 `onChange`(播放頁在 `onChange` 裡、自動跟隨時才 `scrollIntoView({block:'nearest'})`)。
  - 捲離判定:捲動事件中,若不是我們自己觸發的捲動(以旗標區分)且 `isOutOfView` 為真 → 停止跟隨、顯示按鈕。
- 為什麼不用 `timeupdate`:事件間隔約 250 ms(探索文件標「第三方來源,未查證」),反白會落後;畫格迴圈只在播放中跑,停播不耗電。

### D13. 測試分層與守門

- 純函式的規則(對齊、SRT 解析、解碼、名稱、撞名、`findCueIndex`、參數解析)放單元測試,預期值由測試作者從規則手算寫成字面值,不呼叫被測函式產生預期值。
- 檔案作業(`kb_files`)用 `tmp_path` 與注入的 `rename_fn`(在第 N 次呼叫丟 `OSError`)測回滾;日誌回復以手寫的日誌檔＋檔案現場測。
- API 層以 `httpx.ASGITransport` 打真實路由與 SQLite(骨架慣例);每個測試用自己的分類名與來源暫存資料夾,知識庫位置以 `monkeypatch` 指到 `tmp_path`。
- 「來源只讀」以快照比對測:對來源資料夾記下(檔名、大小、`st_mtime_ns`、SHA-256),跑完整流程後比對;測試內附對照——刻意改一個來源檔後,比對函式 MUST 回報差異。
- Range 206 以 API 測試證明(D11 的音訊端點),並以「把 `FileResponse` 暫時換成整檔 `Response`」的注入證明它會紅。
- 前端元件測試(jsdom)驗確認流程、狀態只在成立時出現、點句跳播設定 `currentTime`、±5 夾在範圍內、`t` 參數;jsdom 沒有版面,所以「捲離」以注入 `isOutOfView` 的結果測接線,幾何判斷在 `utils/scroll.ts` 單測。

## Risks / Trade-offs

- [正在播放的 MP3 被串流讀著時移動或刪除會被 Windows 擋下] → 共用違規重試 5×200 ms;仍失敗就整批回滾並說「檔案正被使用,停止播放後再試」。
- [讀取大量已匯入的組要重算雜湊,可能很慢(未量測)] → 大小不同就不算雜湊;只算已匯入的組;若實測太慢,階段 3 再考慮加 `mtime` 快取(會改「以內容判斷」的規則,需使用者同意)。
- [VoiceTranscribe 把一組從主題 A 搬到主題 B 後,從 B 讀取會被當成新的組(`source_key` 含資料夾)] → 接受;使用者看得到標題重複。用 manifest 的 `recording_id` 當身分可解,但 edit/import 類的組沒有 manifest,留待使用者遇到再議。
- [單一 HTTP 請求完成整批匯入,大檔多時請求很久、沒有進度] → 本機回圈請求不會逾時;按鈕在請求中停用並顯示進行中。進度條不在範圍。
- [換 `PKB_KB_DIR` 後舊項目找不到檔案] → 回 404 並說檔名;搬移在階段 3 的設定頁做。
- [`items` 範例表被丟掉] → 只影響骨架範例資料;若已有使用者在 v0.1.0 空殼上按過 add,那些名稱會消失(沒有用途的資料)。
- [jsdom 沒有版面與媒體播放] → 下列為已知未驗的風險(不派給使用者):真實瀏覽器裡 `requestAnimationFrame` 迴圈與 `<audio>` 的實際同步延遲、`scrollIntoView` 的實際捲動與「捲離」判定的幾何、瀏覽器的自動播放政策對 `?t=` 開啟的影響。沒驗的是接線在真實版面與媒體元素上的行為;壞了的樣子是反白延遲、捲動跳動、按鈕不出現或不消失、帶時間開啟時沒有自動播放。專案目前沒有 e2e 工具,加 Playwright 的成本不在本 change。
- [掃描式守門的射程有限(D9)] → 加上 `kb_files` 執行期的「目的地必須在知識庫內」檢查作第二層;來源只讀另有快照比對測試。

## Migration Plan

- 部署:新版啟動時 `upgrade_database()` 跑到 `0002`(丟範例表、建三表),接著 `kb_files.recover()`(第一次沒有日誌,不動任何東西)。知識庫資料夾在第一次新增分類時才建立。
- 回退:舊版(v0.1.x)不認得 `0002`;回退前以 `alembic downgrade 0001` 或還原升級前的資料庫快照(骨架 `db_snapshots` 只在 server 模式自動做)。知識庫資料夾與檔案不受回退影響。

## Open Questions

(無會改變規格、做法或 tasks 切分的待決事項。)
