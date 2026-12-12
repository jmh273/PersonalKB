# Design

## Context

- 動機見 proposal.md「Why」;行為契約見 `specs/`(`document-import`、`document-viewer`,以及對 `kb-library`、`kb-index`、`kb-qa` 追加的需求)。
- 本 change 建立在兩個尚未歸檔的 change 上,以它們的 design 為準:
  - 階段 2 `import-recordings-and-player`:資料模型 D1(`items.kind` 的 CHECK 已含 `'document'`、`item_files(role, size_bytes, sha256)`、`source_key` UNIQUE)、模組切分與寫入集中 D5／D9(`kb_files.py` 是知識庫唯一寫檔模組)、複製 D7(`copy_to_temp` 邊讀邊算 SHA-256、套來源 mtime)、回滾 D8(`apply_renames`＋日誌＋`recover`)、貼路徑 D10、API 契約 D11、前端路由 D12、只有 TXT 的組不匯入 D4(「留給階段 4」)。
  - 階段 3 `index-and-qa`:段落表 D1 已預留 `page`、`heading_path`(JSON 字串陣列)、`line_from`/`line_to`(1 起算)、切段器名稱 `item_index.segmenter`、來源指紋 `item_index.source_sha256`;切段介面 D3(`segments.py` 依 `items.kind` 選切段器、`SegmentDraft` 含全部位置欄位);嵌入前綴 D4;索引工作 `jobs.kick` D6;依據帳 D9;`Source` 與前端 `sourceLink` D11／D15;寫入守門擴充 D13;`--self-test` 與冒煙退出碼 14 D16。
- 撰寫時(2026-12-10)階段 2 已大致實作(工作樹未提交),讀過的實際程式與本 change 的關係:
  - `app/services/library/roles.py`:`ROLE_SUFFIX` 只有三個錄音角色;`split_role`/`title_of_file` 以它判斷「錄音角色檔」,`source_scan` 用它分組。**文件角色不能放進 `ROLE_SUFFIX`**,否則來源資料夾裡的任何 `.pdf`/`.txt` 都會被當成錄音組的檔(D2)。
  - `app/services/library/layout.py`:`item_file_path(category, title, role)` 以 `ROLE_SUFFIX[role]` 推檔名;`titles_in_folder` 回傳資料夾內錄音角色檔占用的標題。
  - `app/services/library/items.py`:`_tracked_paths` 依 `ROLES`(三個錄音角色)過濾 `item.files` → 移動與刪除目前**看不到文件角色的檔**(D2 要改);`role_path` 遇到 `kind != "recording"` 已拒絕,所以音訊與字幕端點對文件已會回錯。
  - `app/services/library/names.py`:`unique_title(base, taken_keys)`(「 (2)」序號、casefold)、`FORBIDDEN_CHARS`、`RESERVED_DEVICE_NAMES`。
  - starlette 1.10.0 `FileResponse.__init__` 有 `content_disposition_type: str = "attachment"` 參數,帶 `filename` 時非 ASCII 檔名寫成 `filename*=utf-8''…`(讀 `.venv/Lib/site-packages/starlette/responses.py` 第 305～330 行)。
- 依賴授權(主 session 2026-12-10 查 PyPI):`pypdf` 7.3.1 BSD-3-Clause、`pdfplumber` 0.11.11 MIT、`pdfminer.six` 20260107 MIT、`python-docx` 1.2.0 MIT。PyMuPDF 是 AGPL,不用。`python-docx` 依賴 `lxml`(C 擴充;授權本文未查證,實作 1.1 時記下)。

## Goals / Non-Goals

**Goals:**

- 文字型 PDF、`.docx`、`.txt`、`.md` 能以貼路徑匯入到分類,與錄音共用分類、清單、移動、刪除、回滾、去重與更新。
- 文件段落帶頁碼／標題路徑／行號,問答出處能開到那一頁或那一段。
- 掃描型 PDF、加密、損毀、沒有文字的檔案在匯入時就被拒絕並說原因,不會匯進一筆「看起來成功但永遠搜不到」的項目。
- 不新增 migration、不新增寫檔模組:資料模型與寫入路徑都沿用階段 2/3 預留的位置。

**Non-Goals:**

- OCR(探索文件 §1.2;使用者可翻案)、`.doc`、`.rtf`、PPT、Excel、網頁(第二版)。
- `.docx` 的頁首頁尾、註腳、文字方塊、巢狀表格、圖片說明文字;`.md` 的 Setext 標題(底線式)與 HTML 區塊的特殊處理(當一般文字)。
- 在檢視頁渲染 Markdown 或 Word 版面(檢視頁顯示抽出的純文字,行號才對得上)。
- 檢視頁內嵌 PDF(PDF 一律交給瀏覽器內建檢視器,D9)。
- 遞迴讀取子資料夾、一次貼多個路徑、瀏覽器上傳檔案(D1)。
- 改階段 2/3 的規劃文件。需要它們提供而沒有的,列在「對階段 2/3 的依賴」。

## Decisions

### D1. 選文件的方式:貼路徑,檔案或資料夾(第一層,可勾多個)

- 沿用階段 2 D10 的理由:瀏覽器拿不到本機絕對路徑;`<input type="file">` 上傳只給內容,沒有來源路徑就做不到裁定的「記來源路徑、內容不同標來源已更新」。
- 貼**檔案** → 以它的資料夾為來源列出清單,並預先勾選該檔(與階段 2 的「檔案路徑 → 預選該組」一致)。貼**資料夾** → 列出第一層的支援檔案,使用者勾選多個。「一次多檔」由資料夾清單達成,不另做多路徑輸入框。
- 不遞迴:資料夾結構可能很深(下載資料夾、整個專案資料夾),遞迴會把一大堆無關檔案列出來;使用者要匯入子資料夾就再貼一次。與階段 2 相同(只看第一層)。
- 清單只列支援的副檔名(`.pdf`、`.docx`、`.txt`、`.md`,不分大小寫);其他檔不列(資料夾裡常有大量無關檔,列出來是雜訊)。貼的是**單一檔案**而格式不支援 → 拒絕並說「不支援 .doc;目前支援 PDF、.docx、.txt、.md」(使用者明確指名了它,要說原因)。
- 排除:`~$` 開頭(Word 開檔時的擁有者鎖定檔,不是文件)、本專案暫存後綴(`.pkb-tmp` 等)。
- 前端記住最近一次讀取成功的文件來源路徑(`prefs`,與錄音的分開存,兩者常在不同資料夾)。

### D2. 文件角色與檔名推導:另一張角色表,不進 `ROLE_SUFFIX`

- `roles.py` 加 `DOC_ROLE_SUFFIX = {"original_pdf": ".pdf", "original_docx": ".docx", "original_txt": ".txt", "original_md": ".md"}`、`DOC_ROLES`、`ALL_ROLE_SUFFIX`(兩表合併)、`doc_type_of(role)`。一筆文件項目在 `item_files` 恰有一列,角色決定格式。
- 檔名仍不存資料庫(階段 2 D1「檔名由分類＋標題＋角色推得」):`<標題><副檔名小寫>`。
- 要改的階段 2 程式(本 change tasks 2.1):`layout.item_file_path` 改查 `ALL_ROLE_SUFFIX`;`items._tracked_paths` 改為依 `item.files` 的角色(查 `ALL_ROLE_SUFFIX`)而不是只看 `ROLES`,移動與刪除才會帶上文件原檔。`split_role`、`title_of_file`、`source_scan` **不改**(它們的語意就是「錄音角色檔」)。
- 為什麼不加欄位(例如 `items.doc_type`、`item_files.ext`):角色已能表達格式,也沿用了「角色表是檔名唯一來源」;不加欄位就不需要 migration。
- 替代方案:把文件角色直接加進 `ROLE_SUFFIX` —— 會讓 `source_scan` 把來源資料夾的 `報告.txt` 當成錄音組「報告」的檔,破壞階段 2 的分組。

### D3. 標題、檔名的非法字元與撞名

- 標題基底＝原檔名去掉最後一個副檔名(`週會.polished.txt` → `週會.polished`;`2026.Q4 報告.pdf` → `2026.Q4 報告`)。
- 清理(純函式 `doc_title_base(filename)`):
  1. `FORBIDDEN_CHARS` 與控制字元(U+0000～U+001F、U+007F)換成 `_`。
  2. 去頭尾空白,再去結尾的 `.` 與空白(Windows 會默默去掉結尾句點,檔名就對不上標題)。
  3. 長度超過 `MAX_TITLE_CHARS = 100` → 截到 100 字(與分類名上限一致;🟡 起點,未量測)。
  4. 結果為空 → `未命名`;第一個 `.` 之前的部分(去右側空白、轉大寫)是保留裝置名(`CON`、`COM1`…)→ 前面加 `_`。
  - 以 `.` 開頭的標題允許(`.notes.md` → `.notes`):分類資料夾內不會和 `.index`(在知識庫根目錄)衝突,階段 2 只禁止**分類名稱**以 `.` 開頭。
  - 來源在 NTFS 上時大部分規則不會觸發;仍要做是因為來源可能在 NAS/SMB 共用(可能帶 Windows 不接受的名稱對映字元)、檔名可能含控制字元,且規則是純函式、測試便宜。清理後檔名與原檔名不同時,匯入結果附註原檔名(`warning`)。
- 撞名:占用集合＝目標分類在資料庫的全部標題(`title_key`,含錄音與文件;`UNIQUE(category_id, title_key)` 本來就要求)∪ 資料夾內錄音角色檔占用的標題(`layout.titles_in_folder`)∪ 資料夾內所有檔名去掉副檔名後、副檔名等於本檔副檔名者(含 `.pkb-tmp` 暫存)。以 `unique_title` 取第一個不衝突的「 (2)」「 (3)」…。例:分類已有錄音「週會」(`週會.polished.txt` 存在),匯入文件 `週會.polished.txt` → 標題 `週會.polished`,但 `週會.polished.txt` 檔已存在 → `週會.polished (2)`、檔名 `週會.polished (2).txt`。
- 反方向(文件先在、錄音後到)由階段 2 既有的 `titles_in_folder`＋資料庫標題處理:文件 `週會.polished.txt` 占用錄音標題「週會」,錄音會變「週會 (2)」。本 change 以測試確認這條既有行為(tasks 2.3)。
- 路徑長度:目的完整路徑超過 259 字元 → 該檔拒絕,原因「知識庫內的路徑會超過 Windows 260 字元上限,請把檔名改短後再匯入」。Python 是否能寫長路徑取決於系統登錄的 LongPathsEnabled,不假設它開著。

### D4. 讀取來源(`doc_scan.py`,只讀)

- 輸入正規化、知識庫內外檢查沿用階段 2 `source_scan.normalize_input`、`check_not_knowledge_base`(直接呼叫,不複製)。
- 每個列出的檔案狀態:`new`、`imported`、`source_updated`、`unavailable`(附原因)。身分 `source_key = "document:" + casefold(來源資料夾絕對路徑) + "/" + casefold(檔名)`;加 `document:` 前綴,與錄音的 `casefold(資料夾)/casefold(前綴)` 在同一個 UNIQUE 欄位上永不相撞。`items.source_dir`＝資料夾、`source_prefix`＝檔名。
- 已匯入的檔:先比大小、大小相同才算 SHA-256(同階段 2 D6);結果寫回 `items.source_changed`。
- 不可匯入的原因(依序判定,取第一個):
  1. 屬於錄音組:檔名是 `<P>.polished.txt` 或 `<P>.txt`,且同資料夾有 `<P>.audio.mp3` →「屬於錄音組,請用「匯入錄音」」。
  2. 未潤稿版:檔名是 `<P>.txt`,且同資料夾有 `<P>.polished.txt` →「這是未潤稿的逐字稿,不匯入」(探索文件 §1.2)。
  3. 內容與既有文件相同:新檔的大小等於某筆既有文件原檔的大小時才算 SHA-256;相同 →「內容與「<分類>/<標題>」相同」。只對大小撞上的檔算雜湊,讀取大資料夾的成本不變。
  - 「沒有文字層」「加密」「損毀」「編碼無法辨識」**不在讀取時判定**:那要完整解析每個檔(數百頁 PDF 可能要數秒,未量測),讀取一個資料夾不該付這個成本;在匯入時判定並逐檔回報(D6)。
- 只有 TXT 的錄音組(`<P>.polished.txt`,同資料夾沒有 `<P>.audio.mp3`)→ `new`,當一般 `.txt` 文件。日期:同前綴有 `<P>.manifest.json` 且 `started_at` 可解析 → 用它(呼叫階段 2 `source_scan` 的 manifest 解析函式);否則來源檔的修改時間。其他文件的日期一律是來源檔修改時間(`items.recorded_at`,`recorded_at_source = 'mtime'`;欄位名沿用階段 2,語意是「清單排序用的日期」)。
- 讀取不寫檔;模組在寫入守門白名單外(階段 2 D9 會抓)。

### D5. 文字抽取(`app/services/documents/extract.py` 等,純函式:位元組 → `ExtractedDoc`)

統一輸出,切段器與檢視頁吃同一份,行號才對得上:

```
ExtractedDoc = {doc_type: 'pdf'|'docx'|'txt'|'md',
                lines: [Line{no: int(1 起), text: str, page: int|None, heading_level: int|None}]}
```

- **PDF**(`extract_pdf.py`,`pypdf`):逐頁 `page.extract_text()`,以 `\n` 拆行;每行帶 `page`(1 起)。行號全文件連續編。
  - 文字層判定:每頁「非空白字元數」(去掉所有 Unicode 空白後的 `len`);`MIN_PAGE_CHARS = 10`(🟡 起點,未量測)。**每一頁都少於門檻 → 拒絕**:「這份 PDF 沒有文字(可能是掃描檔),目前不支援」;部分頁少於門檻 → 照常匯入,**這些頁的行在抽取時整頁丟掉**(不進檢視資料、不進切段,主 session 2026-12-10 裁定),結果附「第 3、5 頁沒有文字,這幾頁不會被搜尋到」(最多列 10 頁,其餘寫「等 N 頁」)。
  - 為什麼不是「總字數為 0 才拒絕」:掃描器常在影像上疊頁碼或機器序號的文字層,總字數不為 0,卻沒有可搜尋的內容;為什麼不用更高門檻:短講義一頁可能只有一句標題。10 字是兩者之間的起點,真實 PDF 試抽(tasks 1.7)後再調,調了不影響規格(規格寫「門檻」不寫數字)。
  - 加密:`reader.is_encrypted` 時先 `decrypt("")`;失敗,或 pypdf 因缺 AES 套件丟 `DependencyError` →「這份 PDF 有密碼保護,目前不支援」。損毀(`PdfReadError` 等)→「無法讀取這份 PDF:<原因>」。0 頁 → 同「沒有文字」。
  - 函式庫選擇:**預設 `pypdf`**(純 Python、不需資料檔,凍結風險最低)。抽取介面只有 `extract_pdf(data: bytes) -> ExtractedDoc`,換成 `pdfminer.six`/`pdfplumber` 只改這個模組。決定點:tasks 1.3 的合成中文 PDF 與 1.7 的真實 PDF 試抽;若 `pypdf` 在預定義 CMap(無 ToUnicode)的中文 PDF 或真實檔上抽不出正確文字,停下回報,由主 session 決定是否改用 `pdfminer.six`(它帶 CMap 資料檔,打包時要 `collect_data_files`,自測要涵蓋)。
- **docx**(`extract_docx.py`,`python-docx`):依文件本體順序走段落與表格(`Document.iter_inner_content()`;🟡 python-docx 1.2.0 是否有此 API 實作時讀原始碼確認,沒有則以 `document.element.body` 的子元素順序走 `w:p`/`w:tbl`)。
  - 每個段落一行(段內換行 `\n` 換成空白,維持「一段一行」);空段落保留成空行(行號穩定)。
  - 表格每列一行:各儲存格文字(格內換行換空白、去頭尾空白)以 ` | ` 連接;合併儲存格在同一列重複出現的同一個 cell 只取一次(以 cell 的 `_tc` 物件身分判斷)。巢狀表格不展開。
  - 標題層級:段落樣式名稱符合 `Heading N`/`標題 N`(不分大小寫、`N` 為 1～9),或段落/其樣式的 `w:outlineLvl` 值為 `N-1`。🟡 中文版 Word 存的內建樣式名稱是英文還是中文、`outlineLvl` 是否常見,本文未查證,所以兩種都認;真實 docx 試抽(tasks 1.7)看實際情形。
  - 損毀或不是 Office Open XML(例如改了副檔名的 `.doc`)→「無法讀取這份 .docx(檔案損毀,或是舊版 .doc 格式)」。
- **txt/md**(`extract_text.py`):以階段 2 `transcripts` 的解碼器(UTF-8 有無 BOM → 有 BOM 的 UTF-16 → cp950;NUL 視為失敗)解碼;失敗 →「文字編碼無法辨識」。去掉 BOM 後以 `splitlines()` 拆行,行號＝原檔行號(含空行)。
  - md 的標題:行首 `#`～`######` 後接空白或行尾(ATX);在 ``` 或 `~~~` 圍住的程式碼區塊內的不算。Setext 標題不認(Non-Goals)。
- **沒有文字**:任何格式的全部行去掉空白後都是空的 →「這份文件沒有文字」(PDF 走上面的文字層規則)。
- 為什麼抽取不存結果:抽取是由知識庫內的原檔決定的純函式;階段 3 的重切段(切段器改版)與檢視頁都從原檔重抽,不需要一份會過期的副本。代價是檢視頁與重切段要重新解析(大 PDF 數秒,未量測;Risks)。

### D6. 匯入與更新的流程

- 匯入(每檔獨立,與階段 2 D7 同一骨架):拿階段 2 的知識庫變更鎖 → 讀來源位元組並抽取(`asyncio.to_thread`)→ 抽取失敗:該檔回 `error`,不寫任何檔 → 算標題與目的路徑(D3)→ `kb_files.copy_to_temp` → `apply_renames([(tmp, 正式檔)])` → 寫 `items`(`kind='document'`、`timed=false`、`duration_s=NULL`、日期、來源欄位)與 `item_files`(一列,`sha256` 是複製當下的雜湊)→ 提交 → `mark_committed`/`finish` → `jobs.kick([item_id])`(階段 3)。
- 抽取在複製**之前**做,且用讀進記憶體的同一份位元組;為避免讀兩次,`copy_to_temp` 之後再比對它回傳的雜湊與抽取時那份位元組的雜湊,不同(兩次讀之間來源被改)→ 該檔失敗「讀取時來源檔正在變動,請再試一次」並回滾。
- 為什麼抽取失敗就不匯入(而不是匯入後標「索引失敗」):沒有文字的文件在知識庫裡毫無用途,使用者也看不出為何搜不到;匯入當下說清楚原因(探索文件 §10「退回要說原因」)。
- 結果:`{name, item_id|null, title|null, error|null, warning|null}`;`warning` 收「部分頁沒有文字」與「檔名已調整,原檔名為…」。
- 內容重複:與資料庫既有文件**或同一批已匯入成功的檔**的 SHA-256 相同 → 以「內容與「分類/標題」相同」擋下(驗證後修正,主 session 2026-12-10 裁定)。
- 更新(`POST /items/{id}/update-from-source` 依 `kind` 分派):重新讀來源 → 抽取;失敗 → 409 並說原因,知識庫檔與紀錄不變 → 階段 2 D7/D8 的更新改名(`正式 → .pkb-bak`、`.pkb-tmp → 正式`)→ 更新 `item_files.sha256`/大小、日期、`source_changed=false` → 提交 → kick。來源檔不存在 → 409「來源檔不存在:<路徑>」。來源副檔名變了不會發生(身分含檔名)。
- 只有 TXT 的錄音組被當文件匯入後,若使用者之後在 VoiceTranscribe 補回 MP3:錄音匯入會把它當新的錄音組(`source_key` 格式不同),文件那筆不受影響;兩筆標題相同時錄音得到「 (2)」。接受(Risks)。

### D7. 文件切段(`app/services/index/doc_segmenter.py`,純函式)

- 輸入 `ExtractedDoc`,輸出階段 3 的 `SegmentDraft[]`。共同規則:
  1. **節**:PDF 以頁為節;docx/md 以標題為節(標題行是新節的第一個單位,`heading_path` 是從最上層到這個標題的標題文字陣列——md 去掉 `#` 與空白;第一個標題之前的內容 `heading_path = []`);txt 全文一節。段落 MUST NOT 跨節。只有標題行的節(緊接著下一層標題)不產生段落:它的文字已在子節的 `heading_path` 裡,單獨成段只是雜訊。
  2. **單位**:txt/md 是「連續非空行」組成的段落(md 的標題行單獨一個單位;程式碼區塊整塊一個單位);docx 是每個非空行(段落或表格列);PDF 是每個非空行。txt/md 的段落單位字數超過目標段長時,拆成它的各行為單位(VoiceTranscribe 的潤稿 TXT 一句一行、沒有空行,整份會是一個段落,不拆就成了一段)。
  3. **累積**:同一節內從某單位開始依序加入下一個單位,直到字數(單位文字 `len` 的和)達到 `TARGET_CHARS` 或節結束;單一單位超過目標自成一段;單位不切斷。段落文字＝各單位以 `\n` 連接(單位內部的行也以 `\n` 連接)。
  4. **不重疊**(`overlap = 0`):文件的段落與標題是作者給的語意邊界,錄音逐句稿沒有這種邊界才需要重疊;不重疊也讓「行號範圍」與檢視頁的反白一一對應。🟡 起點,未量測;問答實測若邊界問題明顯再加。
  5. **位置**:PDF `page`(＋`line_from`/`line_to` 為抽出文字的行號,供檢視頁用,不顯示);docx `heading_path`＋`line_from`/`line_to`(抽出文字的行號);txt `line_from`/`line_to`(＝原檔行號);md `line_from`/`line_to`＋`heading_path`。錄音欄位(`start_ms`、`sentence_*`)為空。
- 常數:`TARGET_CHARS` 沿用階段 3 的值(500,起點、未量測);切段器名稱 `pdf/2`(驗證後修正:低於門檻的頁整頁丟掉,由 `pdf/1` 升版)、`docx/1`、`text/1`、`markdown/1`;改規則或常數 MUST 把版本加一(與階段 3 D3 同規則)。
- 來源指紋:`source_sha256 = sha256("doc|{原檔 sha256}")`。
- `line_*` 的語意:階段 3 D1 寫的是「原檔行號範圍(txt/md)」;本 change 把它擴充為「`ExtractedDoc` 的行號」——txt/md 兩者相同,PDF/docx 沒有「原檔行號」,用抽出文字的行號讓檢視頁能反白。見「對階段 2/3 的依賴」。

### D8. 文件出處(依據帳、`Source`、前端連結)

- 依據帳(階段 3 D9)每段的位置文字:PDF「第 N 頁」;docx「章節:A > B」(路徑空則省略);txt「第 a–b 行」;md「章節:A > B,第 a–b 行」。
- `Source` 加欄位(階段 3 D11 的型別上擴充,錄音的值為 `null`):`kind`、`doc_type`、`page`、`heading_path: string[] | null`、`line_from`、`line_to`。
- 前端 `sourceLink(source)` 的回傳改成可區分兩種:`{type: 'route', to}`(錄音、docx、txt、md)或 `{type: 'href', href}`(PDF)。
  - 錄音:照階段 3。
  - PDF:`href = /api/v1/items/{id}/original#page={page}`,以 `<a target="_blank" rel="noopener">` 開新分頁。
  - docx/txt/md:`to = {path: '/items/{id}/view', query: {from: line_from, to: line_to}}`。
- 出處清單顯示:PDF「第 N 頁」;docx 標題路徑以「 > 」連接(空就不顯示);txt「第 a–b 行」(單行「第 a 行」);md 標題路徑＋行號。

### D9. 原檔與檢視頁

- `GET /api/v1/items/{id}/original`:只對 `original_pdf` 提供;`FileResponse(path, media_type="application/pdf", filename=<檔名>, content_disposition_type="inline")`(starlette 1.10.0 有此參數,見 Context)。內建檢視器需要 Range 時由 `FileResponse` 處理(階段 2 已驗 206)。非 PDF 文件、錄音 → 404「這筆沒有可開啟的 PDF 原檔」;檔案不在 → 404 並說檔名。
  - 為什麼只提供 PDF:`.docx` 送給瀏覽器只會下載(多一份副本到「下載」資料夾),`.txt`/`.md` 的內容檢視頁已完整顯示。
  - 為什麼 PDF 不在檢視頁內嵌(`<iframe>`/`<embed>`):內建檢視器在新分頁直接開最單純;內嵌時 `#page=N` 是否生效、iframe 大小與捲動都要另驗。
  - 🟡 **`#page=N` 未查證**:探索文件 §7 標「Chromium 行為,第三方來源,未查證」。本 change 的自動化測試只能證明「我們產生的網址帶 `#page=N`、後端回 inline 的 PDF」,證明不了瀏覽器真的跳到那一頁。安排 tasks 5.4 由主 session 在真實瀏覽器(Windows 預設瀏覽器;Edge 與 Chrome 各一次)驗。若不生效,退路是出處改開檢視頁的 `?page=N`(檢視頁捲到該頁的抽出文字),只改前端 `sourceLink` 一處。
- `GET /api/v1/items/{id}/document` → `{doc_type, title, lines: [{no, text, page, heading_level}]}`(D5 的 `ExtractedDoc`);錄音 → 404「這筆不是文件」;抽取失敗(原檔被換掉或損毀)→ 409 並說原因。
- 檢視頁 `/items/:id/view?from=&to=`(`DocumentView.vue`):逐行顯示(保留空行;等寬不必要)、標題行加粗、PDF 在換頁處顯示「第 N 頁」分隔;`from`/`to` 合法(正整數、`from ≤ to`、`from` 不超過行數)時反白這些行並在渲染後 `scrollIntoView({block: 'start'})` 第一行;不合法或缺 → 不反白、停在頂端,不顯示錯誤。PDF 項目另有「開啟原檔」連結(同 D8 的 href,不帶頁碼)。標題選單:分類、刪除(沿用階段 2 播放頁的元件與確認)。
- 播放頁收到 `kind='document'` 的項目 → `router.replace('/items/:id/view')`;檢視頁收到錄音 → 轉播放頁。資料頁點標題:錄音 → 播放頁、文件 → 檢視頁。

### D10. API 契約(增量;沿用階段 2 D11 規則:集合路徑結尾帶斜線、錯誤 `{"detail"}`)

- 錄音掃描的 `SourceGroup` 加 `has_polished_txt: bool`;前端只在原因為「沒有 MP3」且此欄為 true 時顯示「改用文件匯入」(驗證後修正,主 session 2026-12-10 裁定)。

| 方法與路徑 | 本體 / 參數 | 回應 |
| --- | --- | --- |
| `POST /api/v1/imports/documents/scan` | `{path}` | `{source_dir, preselect: string \| null, files: DocSourceFile[]}`;400 路徑問題或單一檔格式不支援 |
| `POST /api/v1/imports/documents/` | `{source_dir, names: string[], category_id}` | `DocImportResult[]`;404 分類不存在 |
| `POST /api/v1/items/{id}/update-from-source` | — | 既有端點;文件依 D6 處理 |
| `GET /api/v1/items/{id}/original` | `Range` 可選 | `FileResponse` inline PDF(200/206);404 |
| `GET /api/v1/items/{id}/document` | — | `DocumentRead`;404/409 |

```
DocSourceFile   = {name, doc_type: 'pdf'|'docx'|'txt'|'md',
                   status: 'new'|'imported'|'source_updated'|'unavailable', reason: string|null, item_id: number|null}
DocImportResult = {name, item_id: number|null, title: string|null, error: string|null, warning: string|null}
DocumentRead    = {doc_type, title, lines: {no, text, page: number|null, heading_level: number|null}[]}
Item            += {doc_type: 'pdf'|'docx'|'txt'|'md'|null}   ← 錄音為 null
```

- 匯入路由放 `app/routers/documents.py`,掛在 `/imports/documents` 與 `/items/{id}/original|document`;`/imports/documents/scan` 比階段 2 的 `/imports/scan` 多一層,不衝突。

### D11. 前端

- 路由加 `/import/documents`(`DocumentImportView.vue`)、`/items/:id/view`(`DocumentView.vue`)。
- `DocumentImportView.vue`:路徑框(預填 `prefs` 的文件路徑)＋「讀取」;檔案清單(勾選框、檔名、格式、只在需要時出現的狀態);分類下拉＋新分類;「匯入」;結果逐檔顯示 `error`/`warning`。`?path=` 帶入時預填並自動讀取一次(錄音匯入頁「改用文件匯入」的入口用)。元件結構照階段 2 的 `ImportView.vue`,能共用的子元件(分類選擇)就共用。
- 資料頁:「匯入文件」按鈕;類型圖示依 `kind`;「沒有時間對應」改成只在 `kind === 'recording' && !timed` 時出現(階段 2 是 `!timed`,文件的 `timed` 一律 false);文件沒有長度(`duration_s = null`,階段 2 已不顯示)。
- 錄音匯入頁:`unavailable` 且原因為「沒有 MP3」的組,旁邊加「改用文件匯入」連結 → `/import/documents?path=<source_dir>\<prefix>.polished.txt`。理由:不改階段 2 的原因文字與規格,只加入口。
- 問答頁出處:依 D8 顯示位置、依 `sourceLink` 的兩種回傳渲染 `RouterLink` 或 `<a target="_blank">`。

### D12. 測試分層與守門

- 抽取、檔名、切段是純函式:單元測試,預期值由規則手算寫成字面值。
- 測試用 PDF **在測試內手工組出**(`tests/unit/pdf_fixture.py`,寫 PDF 物件與 xref 的位元組):① ASCII 多頁(Helvetica、`Tj`);② 中文 Type0 字型、`Identity-H` 編碼＋`ToUnicode` CMap(Word「另存 PDF」類的常見形態;字型不內嵌,抽取只依賴 ToUnicode);③ 中文 Type0、預定義 CMap `UniCNS-UCS2-H`、沒有 ToUnicode(舊式 PDF 的形態,是 `pypdf` 與 `pdfminer.six` 可能分歧的地方);④ 空白頁(沒有內容串流);⑤ 每頁只有 5 個字;⑥ 加密(`pypdf.PdfWriter.encrypt` 產生,使用者密碼非空)。
  - 為什麼不用 reportlab 產生:授權本文未查證、要加開發依賴;手工組的 PDF 完全確定,知道裡面的字是什麼,預期值獨立於被測的抽取器。代價是比真實 PDF 乾淨——所以另有真實檔試抽(tasks 1.7)。
  - 夾具自我檢查:每個合成 PDF 先以 `pypdf.PdfReader` 打開、頁數正確(證明夾具本身是合法 PDF,紅了不會誤判成抽取器的錯)。
- docx 夾具以 `python-docx` 在測試內產生(`add_heading`、`add_table`、合併儲存格);`outlineLvl` 與自訂樣式名「標題 1」以操作 XML 加入。
- API 層照階段 2:`httpx.ASGITransport`、真實 SQLite、知識庫位置 `monkeypatch` 到 `tmp_path`。
- 守門與「先證明會紅」:文字層門檻(暫時實作改成「總字數為 0 才拒絕」→「每頁 5 字」那條紅)、段不跨頁(暫時實作不分頁累積 → 紅)、inline(換成 `attachment` → 紅)、來源只讀(注入 `os.utime(src)` → 紅)、移動帶上文件原檔(暫時把 `_tracked_paths` 改回只看 `ROLES` → 紅)、自測(打包時排除 `docx` → 退出碼 14)。
- 寫入守門(階段 2 D9、階段 3 D13)不需要擴充:本 change 沒有新的寫檔模組,寫檔一律經 `kb_files`;每條動到 `backend/app/**` 的 task 照例加跑守門。

### D13. 打包與自測

- `uv add pypdf python-docx`(版本記在 `uv.lock`)。
- `--self-test`(階段 3 D16)加兩項:④ 以內建常數位元組(`app/services/documents/selftest_pdf.py`,由 tasks 1.2 的夾具產生器產生一次、貼成常數;內容是夾具②的中文 Identity-H＋ToUnicode 單頁 PDF)抽字,結果 MUST 等於預期字串;⑤ `python-docx` 在 `BytesIO` 寫一份含標題與表格的 docx 再讀回,段落與表格列文字相符(證明 `lxml` 與 `python-docx` 的範本資料檔 `default.docx` 在凍結後都在)。不碰網路、資料庫與知識庫。
  - 🟡 `python-docx` 的 `Document()` 會讀套件內的 `templates/default.docx`;PyInstaller 是否自動帶上未查證——自測⑤就是為這件事。若缺,`app.spec` 加 `collect_data_files("docx")`。
- 冒煙 Server 段(階段 2 分類讀回、階段 3 設定讀回之後):腳本在丟棄式暫存資料夾寫一個 ASCII 的 `smoke-doc.txt`(兩段文字)→ `POST /imports/documents/scan` → `POST /imports/documents/` 到冒煙分類 → `GET /items/{id}/document` 的行數與第一行相符。失敗歸 `[SMOKE-DATA]` 退出碼 13。維持純 ASCII。

## 對階段 2/3 的依賴

本 change **不修改**階段 2/3 的規劃文件。下表是本 change 依賴的產物,以及要在它們的程式上加的東西(由本 change 的 tasks 做,階段 3 驗收後才動)。

| 依賴的產物 | 本 change 怎麼用 | 需要而它們沒有的(本 change 補) |
| --- | --- | --- |
| 階段 2 D1:`items.kind` CHECK 含 `document`、`item_files`、`source_key` UNIQUE、`recorded_at`/`recorded_at_source` | 文件項目的紀錄;日期存 `recorded_at` | 無 migration |
| 階段 2 `roles.py`、`layout.item_file_path`、`items._tracked_paths` | 檔名推導、移動、刪除 | `DOC_ROLE_SUFFIX`/`ALL_ROLE_SUFFIX`;`item_file_path` 與 `_tracked_paths` 改查合併表(D2)。實際程式與 Context 所述不同時停下回報 |
| 階段 2 `names.unique_title`、`FORBIDDEN_CHARS`、`RESERVED_DEVICE_NAMES` | 文件標題清理與撞名 | 純函式 `doc_title_base`(放 `app/services/documents/doc_names.py`,不改 `names.py`) |
| 階段 2 `source_scan.normalize_input`、`check_not_knowledge_base`、manifest 解析、`hash_file` | 讀取來源 | 若 manifest 解析是私有函式(`_manifest_started_at`),改成公開名稱(只改名,不改行為) |
| 階段 2 `transcripts` 解碼器 | txt/md 解碼 | — |
| 階段 2 `kb_files.copy_to_temp`/`apply_renames`/`mark_committed`/`finish`/`undo`、知識庫變更鎖 | 匯入與更新的寫檔與回滾 | — |
| 階段 2 `update-from-source` 端點、`ItemRead` | 文件更新、`doc_type` | 端點依 `kind` 分派;`ItemRead` 加 `doc_type` |
| 階段 2 前端 `ImportView.vue`、`ItemList.vue`/`LibraryView.vue`、`PlayerView.vue`、`ConfirmDialog.vue`、`prefs.ts` | 入口、清單、轉頁、確認 | 「改用文件匯入」連結;`timed` 標記加 `kind` 條件;播放頁遇文件轉頁;`prefs` 加文件路徑鍵 |
| 階段 3 D1 `segments` 的 `page`、`heading_path`、`line_from`/`line_to`;`item_index.segmenter`/`source_sha256` | 文件段落位置與過期判定 | `line_*` 的語意擴充為「`ExtractedDoc` 的行號」(D7;txt/md 與原定義相同) |
| 階段 3 D3 `segments.py` 依 `kind` 選切段器、`SegmentDraft` | 接文件切段器 | 若 `segments.py` 寫死錄音,加分派;文件的來源指紋公式(D7) |
| 階段 3 D4 嵌入前綴、D6 `jobs.kick` | 文件段落向量、匯入/更新後補算 | 文件匯入與更新成功後呼叫 `kick` |
| 階段 3 D9 依據帳、D11 `Source`、D15 `sourceLink`/`SourceList.vue` | 文件出處 | 依據帳的位置文字;`Source` 加欄位;`sourceLink` 回傳改為 route/href 兩種(D8),階段 3 既有測試要跟著改 |
| 階段 3 D16 `--self-test`、冒煙退出碼 14、Server 段 | 自測與冒煙 | 自測④⑤;Server 段文件讀回(D13) |
| 階段 2 D9/階段 3 D13 寫入守門 | 不擴充;照例加跑 | — |

## Risks / Trade-offs

- [中文 PDF 抽取品質未量測] → 合成 PDF 三種字型形態(tasks 1.3)＋使用者 2～3 份真實 PDF 試抽(tasks 1.7,需使用者提供檔案,主 session 執行);抽取模組可整個換成 `pdfminer.six`。真實檔常見問題(欄位順序錯亂、全形空白、斷行在字中間)只會讓段落文字不漂亮,不影響「出處頁碼正確」。
- [`#page=N` 在使用者的瀏覽器不生效(未查證)] → tasks 5.4 真實瀏覽器驗;退路改開檢視頁(D9)。壞了的樣子:點 PDF 出處永遠停在第 1 頁。
- [AES 加密但使用者密碼為空的 PDF(只限制列印/複製的常見形態)在沒有 `cryptography` 時會被拒絕] → 先拒絕並說「有密碼保護」;真實 PDF 試抽若遇到,再評估加 `cryptography`(授權未查證)。
- [大 PDF 匯入時抽取在單一請求內完成,數百頁可能要數秒到數十秒(未量測)] → 本機請求不逾時;按鈕在請求中停用並顯示進行中。檢視頁每次開啟都重新抽取,大檔會慢;若實測不可接受,再加行程內快取(以 `item_files.sha256` 當鍵)。
- [`MIN_PAGE_CHARS = 10` 誤判:只有一句短標題的 PDF 被拒絕;疊了少量文字層的掃描檔被接受] → 門檻是常數,試抽後調;被接受的掃描檔頁會列在「沒有文字」警告或成為很短的段落,不會偽裝成有內容。
- [docx 標題辨識依樣式名稱與 `outlineLvl`,自訂樣式的標題認不出來] → 認不出時只是 `heading_path` 為空、段落仍正常累積;試抽時觀察。
- [只有 TXT 的錄音組被當文件匯入後補回 MP3,會出現同內容的錄音與文件兩筆] → 錄音標題加「 (2)」,使用者看得到;刪掉文件那筆即可。不做自動合併。
- [`line_*` 對 PDF/docx 是「抽出文字的行號」,抽取器改版後行號會變] → 切段器版本加一 → 項目過期 → 重切段,段落的行號與檢視頁一起更新;舊的問答出處連結(不保存)不受影響。
- [jsdom 沒有版面與 PDF 檢視器] → 已知未驗(不派給使用者,5.4 除外):檢視頁 `scrollIntoView` 在真實版面的位置、新分頁開 PDF 的行為。壞了的樣子:反白的行不在畫面內、PDF 在原分頁開啟。

## Migration Plan

- 部署:沒有 migration;新版啟動照常 `upgrade_database()`、`kb_files.recover()`、`vector_store.recover()`。既有錄音項目不受影響(`doc_type = null`)。
- 回退:舊版(階段 3)不認得 `original_*` 角色:清單照常列出文件(`kind='document'` 已在 CHECK 內),但移動與刪除會漏掉原檔、索引會因沒有文件切段器而失敗。回退前先在新版刪除所有文件項目,或接受回退後文件項目只能看不能動。
