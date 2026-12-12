# Design

## Context

- 動機見 proposal.md「Why」;行為契約見 `specs/`(對 `document-import`、`kb-index` 追加的需求)。
- 本 change 建立在兩個**尚未歸檔**的 change 上,以它們的 design 為準:`import-documents`(D5 文字抽取、D7 切段器版本規則、D12 夾具、D13 打包與自測)、`index-and-qa`(D3「改規則 MUST 把版本加一,讓既有項目顯示過期」、D6 索引工作、`state.py` 的 usable 判定)。
- 撰寫時(2026-12-12,基準 commit `75a6a96`)讀過的實際程式:
  - `app/services/documents/extract_pdf.py`:`pypdf.PdfReader` → `is_encrypted` 時 `decrypt("")`(`DependencyError` 或失敗 →「這份 PDF 有密碼保護,目前不支援」)→ 逐頁 `extract_text()`、以 `\n` 拆行、只有空白的行不收;每頁非空白字數 < `MIN_PAGE_CHARS = 10` 的頁整頁丟掉並警告;全部頁都丟 →「這份 PDF 沒有文字(可能是掃描檔),目前不支援」;其他任何例外 →「無法讀取這份 PDF:<原因>」。
  - `app/services/documents/model.py`:`Line(no, text, page, heading_level)`、`ExtractedDoc(doc_type, lines, warnings)`、`ExtractError(reason)`。
  - `app/services/documents/extract.py`:`extract_document` 依格式分派;匯入(`doc_imports.py`)、更新、檢視頁(`doc_view.read_document`,**每次開啟都從知識庫原檔重抽**)、切段(`index/segments._draft_document`)四處共用。
  - `app/services/index/doc_segmenter.py`:**目前已是 `PDF_SEGMENTER = "pdf/2"`**(`import-documents` 驗證後修正 G1 由 `pdf/1` 升版),所以本 change 升為 `pdf/3`(使用者交辦寫的「pdf/1→pdf/2」是舉例,以實際程式為準)。
  - `app/services/index/segments.py`:`needs_resegment` = 沒有 `item_index` 列,或 `segmenter != segmenter_of(item)`,或來源指紋不同;文件指紋 `sha256("doc|{原檔 sha256}")` 不含切段器版本。`state.py`:`outdated` 的項目 `usable = False`(段落不參與檢索),狀態 `stale`「索引過期,需重算」。`jobs.py`:只有匯入、更新、移動、分類改名、金鑰設定後會 `kick`;**啟動時不自動 kick**;「重算索引」先預估再確認。
  - `__main__.py --self-test` ④:抽 `selftest_pdf.SELFTEST_PDF`(`cjk_identity_pdf("會議紀錄在週三審查預算")`,Identity-H＋ToUnicode)——這種 PDF **不需要任何 CMap 資料檔**,換成 pdfminer 後證明不了資料檔有被打包。
  - `app.spec`:`datas` 已有 `collect_data_files("docx")`;`hiddenimports` 有 `collect_submodules("app")`。
  - `scripts/smoke_windows.ps1`:Version 段跑 `--self-test`(失敗退出 14)與 `--health-check`;Server 段建立分類、設定、`.txt` 文件再讀回(失敗退出 13)。`release.yml` 以 `uv sync --locked --all-groups` 安裝、`scripts\build.bat` 建置、再分別跑 Version 與 Server 段。
  - `uv.lock`:`cryptography` 51.0.1(由 `google-auth`、`fastapi` 等帶入)、`charset-normalizer` 3.5.3 已在鎖檔中。
- 🔴 **加密 PDF 的現況(撰寫者 2026-12-12 在開發模式實測)**:以 `pypdf.PdfWriter.encrypt` 產生的 AES-256、AES-128、RC4-128 **空使用者密碼** PDF,現行 `extract_pdf` 都**成功抽出文字**(`cryptography` 已安裝,`DependencyError` 分支實際上走不到);使用者密碼 `pw` 的 AES-256 →「這份 PDF 有密碼保護,目前不支援」。`import-documents` design 的 Risks 寫「AES 空密碼在沒有 `cryptography` 時會被拒絕」是撰寫當時的假設,與現況不同。本 change 以**實測現況**為「既有行為」(空密碼可開 → 照常抽取;需要密碼 → 原因不變),見 D6 與「待決」第 1 項。
- 依賴授權:`pdfminer.six` 20260107 MIT(`import-documents` design Context,主 session 2026-12-10 查 PyPI);它依賴 `charset-normalizer`(MIT)與 `cryptography`(Apache-2.0/BSD 雙授權),兩者已在鎖檔中。實作 1.1 以套件 metadata 重讀並記下。
- 1.8 試抽的觀察(`import-documents` tasks 1.8 附註)是本 change 的唯一真實資料:亂碼頁「佔比 >20%」是當時一次性腳本的判定方式,**不是逐頁比例的量測分布**;pdfminer 的斷行「依區塊分段,直排標題一字一行、欄位順序與 pypdf 不同」。

## Goals / Non-Goals

**Goals:**

- 美編刊物這一類 `pypdf` 抽成亂碼的 PDF 能抽出正確中文;既有能抽的 PDF(公文、表格)行為不退步。
- 亂碼不再以「匯入成功」的樣子進索引:抽出亂碼的頁不收,使用者看得到是哪幾頁、為什麼。
- PDF 抽出的相容表意字還原成一般字,以一般字搜尋找得到。
- 已匯入的 PDF 在升級後有明確、不需重新匯入的更新路徑;檢視頁與問答出處的頁碼不會因新舊抽取混用而錯位。
- 打包版帶齊 pdfminer 的資料檔,且有在建好的執行檔上會紅的自測與冒煙。

**Non-Goals:**

- OCR、掃描檔支援(維持拒絕)。
- 改善 pdfminer 的版面順序(多欄、直排、表格)——只記錄現象,不調版面分析(D2)。
- `.docx`/`.txt`/`.md` 的相容表意字還原與亂碼守門(D3、D4)。
- 檢視頁與切段的抽取結果快取(效能先量測,D10)。
- 支援白名單外文字(西里爾、阿拉伯、希伯來、泰文、印度諸文字等)為主的 PDF:這類頁會被判成亂碼(D4 已知誤判)。
- 改 `import-documents`、`index-and-qa` 的規劃文件。

## Decisions

### D1. 函式庫與 API:`pdfminer.high_level.extract_pages`,逐頁走版面物件

- `extract_pages(io.BytesIO(data), password="", laparams=LAPARAMS)` 逐頁產生 `LTPage`;頁碼＝產生順序 `enumerate(…, start=1)`(頁面樹順序,與 `pypdf.reader.pages` 及瀏覽器 `#page=N` 的頁序相同;`LTPage.pageid` 是物件編號,MUST NOT 當頁碼用)。
- 每頁**遞迴**走版面物件,依出現順序收集每個 `LTTextLine`(`LTTextLineHorizontal`/`LTTextLineVertical`),進入 `LTTextBox` 與 `LTFigure`;一個 `LTTextLine` 的 `get_text()` 去掉結尾的 `\n` 就是一行。只有空白的行不收(與現行相同)。
- 為什麼不用 `extract_text(page_numbers=[i])`:每頁要重新解析整份檔(N 頁就解析 N 次),且拿到的是整頁字串,`LTFigure` 裡的字沒有行結構(`TextConverter` 直接接著寫)。
- 為什麼不用 `pypdf` 加修補:亂碼的成因在 1.8 沒有查明(D8 的假設),修補需要先懂 pypdf 內部的字型解碼;pdfminer 在真實檔上已目視正確。
- 讀 pdfminer 原始碼確認(實作 1.1,結果寫附註):`extract_pages` 的參數名與預設、`PDFPage.get_pages` 的 `check_extractable` 預設(MUST 為不檢查,見 D6)、`cryptography` 與 `charset_normalizer` 在哪裡 import(模組頂層或延遲)、CMap 資料檔位置(預期 `pdfminer/cmap/*.pickle.gz`)、是否有 `py.typed`。任一項與本 design 假設不同,停下回報。

### D2. `LAParams`:預設值,只開 `all_texts=True`

```
LAPARAMS = LAParams(all_texts=True)   # 其餘照 pdfminer 預設:line_overlap 0.5、char_margin 2.0、line_margin 0.5、
                                      # word_margin 0.1、boxes_flow 0.5、detect_vertical False
```

- 預設值是 1.8 試抽(以 pdfminer 預設抽出、目視正確)的條件;改任何參數都會改斷行與順序,而本 change 沒有資料可以比較。
- `all_texts=True`:讓 Form XObject(`LTFigure`)裡的字也做版面分析、分成行。美編軟體輸出的 PDF 常把文字放在 Form XObject 裡;`all_texts=False` 時這些字不會被組成 `LTTextLine`,D1 的走法會整段漏掉。驗證(tasks 4.5)以「每頁非空白字數與 `pdfminer.high_level.extract_text` 的同頁結果相同」當對照:漏字會讓數字變少。
- `detect_vertical` 維持 `False`:直排標題會一字一行(1.8 已見)。開啟它能把直排合成一行,但對字距緊的橫排中文是否誤判沒有資料;一字一行只讓切段的段落較碎、檢視頁多幾行,不影響頁碼與搜尋。列入 Risks,不在本 change 調。
- `LAPARAMS` 是模組常數;改它 MUST 升 `PDF_SEGMENTER`(D7)。

### D3. 相容表意字還原:只換三個區段、逐字 NFKC、只對 PDF

- 純函式 `fold_compat_ideographs(text) -> str`(`app/services/documents/pdf_text.py`):逐字檢查,碼位落在下列區段的字以 `unicodedata.normalize("NFKC", ch)` 取代,其他字原樣保留:
  - U+F900–U+FAFF CJK 相容表意字(例:U+F90A → 金 U+91D1、U+F9BE → 料 U+6599);
  - U+2F800–U+2FA1F CJK 相容表意字補充(例:U+2F800 → 丽 U+4E3D);
  - U+2F00–U+2FDF 康熙部首(例:U+2F08 ⼈ → 人 U+4EBA)。
- 康熙部首**納入**:它和相容表意字是同一類問題——PDF 字型的 ToUnicode 把一般漢字的字形對到部首碼位(常見於部分中文字型與轉檔工具),外觀相同、搜尋對不上;一般文件本文幾乎不會刻意寫康熙部首。U+2E80–U+2EFF「部首補充」NFKC 只對 U+2E9F、U+2EF3 有對應,其餘無對應,不納入(納入也不變)。
- 這三個區段的 NFKC 結果都是**單一碼位**(U+FA0E 等 12 個「相容區內的統一表意字」沒有分解,NFKC 後不變),所以每行字數、行數、行號都不變;單元測試對三個區段的每個碼位斷言「結果長度為 1」(手算出的事實,不是呼叫被測函式求預期值)。
- MUST NOT 對全文做 NFKC:會把全形英數與標點(`ＡＢ１２，`)、全形空白、連字 `ﬁ`、圈號數字 `①` 等改掉,影響顯示,也讓檢視頁的文字與原檔外觀不同。
- 順序:每行先把 `(cid:N)` 換成 U+FFFD(D4)、再還原相容表意字,之後才算字數與亂碼判定。
- **只對 PDF,`.docx`/`.txt`/`.md` 不做**:
  1. 成因不同:PDF 的相容表意字是字型 ToUnicode 對應造成的「抽取產物」——作者存的是一般字,抽取才變成相容碼位,還原是在恢復作者原意。`.docx`/`.txt`/`.md` 裡的碼位就是作者存下的資料本身。
  2. 檢視頁的承諾:`.txt`/`.md` 的檢視頁顯示「原檔的行」(行號＝原檔行號);改字會讓檢視頁與使用者在編輯器裡看到的檔不同。
  3. 成本:要做就得升 `docx/1`、`text/1`、`markdown/1`,所有非 PDF 文件都會索引過期、要重算向量(重切段會換掉段落 id,向量全部重算),而 1.8 的兩份 docx 沒有觀察到相容字——付全部重算的錢去防一個沒觀察到的問題,不划算。
  - 反方的理由(列入「待決」第 3 項):以 Big5 轉檔工具產生的 `.txt` 可能含相容字,搜尋同樣對不上。若使用者要,另開 change 一次升三個版本。
- 問題端(使用者輸入的提問)不正規化:輸入法產生的是一般字。

### D4. 亂碼守門:逐頁判定,亂碼頁不收(頁的失敗),全部不能用才整份拒絕

**判定(純函式,`pdf_text.py`)**

- 每頁:`n` ＝非空白字數(與 `MIN_PAGE_CHARS` 同一個算法:去掉 `str.split()` 認得的所有 Unicode 空白後的 `len`,在 D3 的替換之後算);`u` ＝其中**非預期字元**的個數。
- 頁的分類(依序取第一個成立的):
  1. `n < MIN_PAGE_CHARS`(10)→ `empty`(現行規則,不變);
  2. `u >= GARBLED_MIN_CHARS`(10)且 `u >= GARBLED_RATIO × n`(0.3)→ `garbled`;
  3. 其他 → `ok`。
- **預期字元**(白名單,常數 `EXPECTED_RANGES`,閉區間):

| 區段 | 內容 |
| --- | --- |
| U+0020–U+007E、U+00A0–U+036F | 可列印 ASCII、Latin-1、拉丁擴充 A/B、IPA、修飾符號、組合附加符號 |
| U+0370–U+03FF | 希臘字母(數學文件) |
| U+1100–U+11FF、U+AC00–U+D7AF | 韓文字母、韓文音節 |
| U+1E00–U+1EFF | 拉丁擴充附加 |
| U+2000–U+2BFF | 一般標點、上下標、貨幣、字母式符號、數字形式、箭頭、數學運算子、技術符號、圈號英數、框線、方塊、幾何、雜項符號、裝飾符號、補充箭頭與數學符號 |
| U+2E80–U+2FDF、U+2FF0–U+2FFF | 部首補充、康熙部首、漢字結構描述字元 |
| U+3000–U+4DBF | CJK 標點、假名、注音、韓文相容字母、漢文訓讀、筆畫、圈號 CJK、CJK 相容、擴充 A |
| U+4E00–U+9FFF | CJK 統一表意字 |
| U+F900–U+FAFF | CJK 相容表意字(D3 已還原,保險起見列入) |
| U+FB00–U+FB06 | 拉丁連字(`ﬁ`、`ﬂ`:英文 PDF 常見) |
| U+FE10–U+FE1F、U+FE30–U+FE6F | 直排標點、CJK 相容形式、小型標點 |
| U+FF01–U+FFEF | 全形與半形形式 |
| U+1D400–U+1D7FF | 數學英數符號(LaTeX 產生的 PDF) |
| U+1F100–U+1F1FF、U+1F300–U+1FAFF | 圈號英數補充、表情與圖形符號 |
| U+20000–U+3FFFF | CJK 擴充 B 以後、相容表意字補充 |

  不在表內的都算非預期,包含:控制字元(U+0000–U+001F 中的非空白、U+007F–U+009F)、U+FFFD、私用區(U+E000–U+F8FF、第 15、16 平面)、以及白名單外的文字(西里爾、亞美尼亞、希伯來、阿拉伯、敘利亞、天城文等印度諸文字、泰文…)。
- **`(cid:N)`**:pdfminer 遇到對不到 Unicode 的字碼時輸出字面的 `(cid:123)`(全是 ASCII,白名單抓不到)。抽取時每個符合 `\(cid:\d+\)` 的片段換成**一個** U+FFFD:檢視頁看得到「這裡有字沒抽出來」,計數時算一個非預期字元,也不會讓「(cid:123)」的 9 個 ASCII 字灌高 `n`。

**處理**

- `garbled` 頁與 `empty` 頁一樣**整頁丟掉**(行不進 `lines`,所以不進檢視資料、不進切段與索引),結果附警告:「第 4、6 頁抽出的文字無法辨識(可能是字型編碼問題),這幾頁不會被搜尋到」(頁碼列法沿用 `_page_list`:最多 10 頁,其餘「等共 N 頁」)。與「沒有文字」的警告分成兩句,各自只在有頁時出現。
- 沒有任何 `ok` 頁:至少一頁 `garbled` →「這份 PDF 抽出的文字無法辨識(可能是字型編碼問題),目前不支援」;否則(全部 `empty`,含 0 頁)→ 現行「這份 PDF 沒有文字(可能是掃描檔),目前不支援」。
- 行號:丟頁之後全文件連續編號(現行規則)。

**為什麼是「頁的失敗」,不是警告、也不是整份失敗**

- 不是「照收＋警告」:亂碼進索引就是 1.8 要防的事——汙染 BM25 與向量檢索、浪費嵌入費用、問答可能引用亂碼段落;警告說了「不會被搜尋到」就必須成立(與 `import-documents` G1 對低於門檻頁的處理同一個理由)。
- 不是「任一頁亂碼就整份拒絕」:一份 100 頁的講義只有附錄一頁用了怪字型,整份拒絕會讓 99 頁好內容都進不來;`MIN_PAGE_CHARS` 已經確立「部分頁不能用 → 照常匯入並列出頁碼」的慣例,亂碼頁沿用。
- 92/97 頁亂碼這種情況(若換了函式庫仍發生)會匯入 5 頁並警告「等共 92 頁」——使用者看得到,可自行刪除。是否改成「超過半數頁亂碼就整份拒絕」列入「待決」第 2 項。

**門檻與誤判**

- `GARBLED_RATIO = 0.3`、`GARBLED_MIN_CHARS = 10`:🟡 起點,未量測。依據:① 1.8 以「非中文字元 >20%」判出 92 頁,真實亂碼頁的實際比例沒有分布資料;② 若亂碼成因是 D8 的假設(CNS1 的 CID 被當成 Unicode 碼位),常用字的 CID(撰寫者推論約 600～5400,未查證)落在 U+0258–U+1518,其中八成以上在白名單外,亂碼頁比例應遠高於 0.3;③ 0.3 比 1.8 的 0.2 高,降低數學、符號字型(私用區)頁的誤判。tasks 4.5 以真實檔量測校準(見該條的判讀規則),調了 MUST 升 `PDF_SEGMENTER`。
- 最少個數 10 的理由:短頁(例如 15 字的頁)只要有 5 個私用區的項目符號(Wingdings 類字型常對到私用區)比例就 0.33,沒有最少個數會誤判;10 與 `MIN_PAGE_CHARS` 同值,一頁真的整頁亂碼時至少有 10 字,抓得到。
- 對照組(單元測試,預期值手算):純中文、純英文、日文、韓文、數學(`∑ x² ≤ 𝑓(𝑥) α β`)、連字、全形英數與標點 → `u = 0`;天城文、敘利亞文、`(cid:N)`、私用區 → 計入。
- **已知誤判**:白名單外文字為主的頁(俄文、阿拉伯文、泰文等)會被判 `garbled`;大量私用區符號的頁(MathType 方程式、特殊符號字型)比例過 0.3 時也會。使用者看得到被丟的頁碼與原因;以測試把「泰文頁被判 garbled」寫成明文的已知限制(不是 bug),擴充白名單是改常數＋升版本。
- 範圍只限 PDF:`.docx`/`.txt`/`.md` 的文字是作者存的 Unicode,解碼失敗已由「文字編碼無法辨識」處理,沒有字型對應這一層。

### D5. 抽取流程(`extract_pdf.py` 改寫;介面不變)

```
extract_pdf(data: bytes) -> ExtractedDoc     # 簽名、回傳型別、ExtractError 的原因文字與現行相同(新增一個原因)
  1. 開檔與逐頁版面分析(D1、D6);任何非預期例外 →「無法讀取這份 PDF:<原因>」
  2. 每頁:收集行 → (cid:N)→U+FFFD → fold_compat_ideographs → 去掉只有空白的行
  3. 每頁分類 empty / garbled / ok(D4);只收 ok 頁的行,行號連續編
  4. 沒有 ok 頁 → ExtractError(REASON_GARBLED 或 REASON_NO_TEXT)
  5. warnings:沒有文字的頁一句、無法辨識的頁一句(各自有才出現)
```

- 常數:`MIN_PAGE_CHARS = 10`(不變)、`MAX_LISTED_PAGES = 10`(不變)、`REASON_NO_TEXT`、`REASON_ENCRYPTED`(不變)、新增 `REASON_GARBLED`、`LAPARAMS`、`PDFMINER_VERSION`(D9)。
- pdfminer 會以 `logging` 大量輸出警告(缺 CropBox、字型寬度等):模組載入時把 `logging.getLogger("pdfminer")` 設為 `ERROR`,避免伺服器主控台被灌滿。
- `extract.py`、`doc_imports.py`、`doc_view.py`、`segments.py` 不改:它們只認 `extract_document` 的介面。

### D6. 加密、損毀、掃描檔:原因文字不變,pdfminer 下的偵測

| 情形 | pdfminer 下的偵測 | 原因(與現行逐字相同) |
| --- | --- | --- |
| 需要使用者密碼(空密碼打不開) | `PDFPasswordIncorrect` | 「這份 PDF 有密碼保護,目前不支援」 |
| 不支援的加密處理器(憑證式等) | `PDFEncryptionError`(及實作 1.1 讀原始碼確認的同類例外) | 同上(對使用者而言就是「打不開的保護」) |
| 空使用者密碼的加密(RC4、AES-128、AES-256;常見於只限制列印/複製) | `password=""` 可解密 | **照常抽取**(現況即如此,見 Context) |
| 有「禁止複製」權限旗標 | `check_extractable=False`(不檢查) | 照常抽取(現行 pypdf 也不看權限旗標) |
| 損毀、不是 PDF | `PDFSyntaxError`、`PSEOF` 等,或開得起來但目錄沒有 `/Pages` | 「無法讀取這份 PDF:<原因>」 |
| 0 頁、每頁都少於門檻(掃描檔) | D4 的 `empty` | 「這份 PDF 沒有文字(可能是掃描檔),目前不支援」 |

- 「開得起來但沒有頁面樹」:pdfminer 對嚴重損毀的檔有時不丟例外、只是沒有頁;為了讓 `b"%PDF-1.4\n garbage"` 維持「無法讀取」(現有測試),開檔後先確認文件目錄有 `/Pages`,沒有 → `ExtractError("無法讀取這份 PDF:找不到頁面")`。實作以現有測試為準;若 pdfminer 對該位元組直接丟例外,這個檢查仍保留(防其他形態)。
- AES 需要 `cryptography`:已在鎖檔(且 pdfminer 本身依賴它)。凍結後是否可用由 D11 的自測涵蓋(條件見 D11)。

### D7. 版本:`pdf/2` → `pdf/3`,既有 PDF 的更新路徑與一致性

- `PDF_SEGMENTER = "pdf/3"`(註解:抽取改 pdfminer、`LAParams(all_texts=True)`、相容表意字還原、亂碼頁丟掉)。依 `import-documents` D7 與 `index-and-qa` D3:「改規則或常數 MUST 把版本加一」——抽取規則決定了 PDF 的行與頁,等同切段規則的一部分。`docx/1`、`text/1`、`markdown/1` 不變(它們的抽取沒改)。
- **何時、如何重新抽取與重建索引**:
  - 升級後第一次啟動:不做任何事。既有 PDF 的 `item_index.segmenter` 仍是 `pdf/2`(或更舊)→ `needs_resegment` 為真 → 資料頁顯示「索引過期」、`usable = False`,**段落不參與問答**;問答回答附註「有 N 筆項目未納入」。
  - 使用者在設定頁按「重算索引」→ 預估(只含過期 PDF 的段落)→ 確認 → 工作對每筆 PDF 從知識庫原檔以新規則重抽、重切段、算向量;完成後 `segmenter = "pdf/3"`、狀態 ready。這就是 `index-and-qa` 既有的流程,本 change 不新增按鈕或端點。
  - 某筆 PDF 被移動、更新、或其分類改名時,`kick` 也會順帶以新規則重切段(既有行為)。
  - 某筆既有 PDF 在新規則下抽取失敗(例如整份被判亂碼):重切段時記 `source_unreadable` 與原因,資料頁顯示「索引失敗:<原因>」;檢視頁回 409 同一原因。項目與原檔保留,使用者可刪除。
- **為什麼不在啟動時自動重切段**:重切段會換掉段落 id,向量要重算——那是要花錢的 Gemini 呼叫;`index-and-qa` 的原則是「使用者沒預期的花費不自動發生」(換模型時自動工作也不算向量),切段器改版沿用同一原則。是否改成自動列入「待決」第 4 項。
- **檢視頁與問答出處的一致性**:
  - 檢視頁每次開啟都以**目前**的抽取器從原檔重抽(`doc_view.read_document`,不存結果),升級後立刻顯示新文字。
  - 問答只引用 `usable` 的段落,也就是 `segmenter == "pdf/3"` 的段落——它們的 `page`/`line_*` 正是目前抽取器的結果。舊的 `pdf/2` 段落在重算前不參與檢索,所以**不會有「出處是舊行號、檢視頁是新文字」的組合**。
  - PDF 出處連結只用頁碼(`/items/{id}/original#page=N`),頁碼是頁面樹順序,兩個函式庫相同;`line_from`/`line_to` 對 PDF 只供內部使用、不出現在連結。
- **不需要 alembic migration**:沒有欄位變動;`item_index.segmenter` 是字串,版本比對在程式裡。也不需要重新匯入(原檔、雜湊、來源欄位都不變)。
- 回退(新版 → 舊版):舊版看到 `pdf/3` 也會判過期,重算後回到 pypdf 的結果;不會損壞資料。

### D8. 測試夾具:能否重現「pypdf 亂碼、pdfminer 正確」

- **假設**(撰寫者推論,未查證):1.8 的亂碼字元落在天城文(U+0900–U+097F)、敘利亞文(U+0700–U+074F)等區段,這與 Adobe-CNS1 常用字的 CID 值域(撰寫者推論約 600～5400 = U+0258–U+1518,未查證)吻合。推測刊物的字型是 `Type0`＋`Identity-H`、`CIDSystemInfo` 為 `Adobe-CNS1`、**沒有可用的 ToUnicode**;pypdf 把 CID 直接當 Unicode 碼位輸出,pdfminer 則依 `CIDSystemInfo` 查 `to-unicode-Adobe-CNS1` 對照表得到正確字。
- 夾具 `cns1_identity_pdf(text)`(`tests/unit/pdf_fixture.py`):Type0、`/Encoding /Identity-H`、後代字型 `CIDSystemInfo << /Registry (Adobe) /Ordering (CNS1) /Supplement 0 >>`、沒有 ToUnicode、字型不內嵌;內容串流的字碼是各字在 Adobe-CNS1 的 CID。CID 由夾具作者寫成字面值表(`_CNS1_CID = {"預": …, …}`,只收測試用到的字),表的來源寫在註解(Adobe-CNS1 的 cid→Unicode 對照,實作時取自 pdfminer 套件內的 `to-unicode-Adobe-CNS1` 資料;這份資料是 Adobe 公開表的複製)。
  - 循環風險:CID 表與被測的 pdfminer 同源,表若錯,兩邊一致錯、測試仍綠。補位:真實檔驗證(tasks 4.5)與瀏覽器目視(1.8 已做)。
- 測試以它證明兩件事:① `extract_pdf` 抽出正確字(去空白後相等);② `pypdf`(dev 依賴)抽出的字**不等於**原字,且 `unexpected_chars` / `GARBLED_RATIO` 判定它為 `garbled`——亂碼守門對「pypdf 那種亂碼」有效的對照組。
- **做不到時**:若 pypdf 對這個夾具抽出正確字(假設不成立),實作者最多再試兩種形態(`beginbfrange` 陣列形式的 ToUnicode;1 位元組與 2 位元組混合的 `codespacerange`),限時;仍不成立就停止嘗試,夾具保留為「CNS1 無 ToUnicode 也能抽」的正向測試,②改為附註「無法以合成夾具重現,以真實檔驗證補位」,不放寬其他斷言、不標 xfail。真實檔驗證(tasks 4.5)另記錄亂碼頁的字型結構(Subtype、Encoding、CIDSystemInfo、有無 ToUnicode;不記內容),供日後補夾具。
- 其他夾具(都用既有的 `cjk_identity_pages_pdf`,它對任意字元建 ToUnicode,任何抽取器都會得到同一串字):
  - 亂碼頁:ToUnicode 對到天城文字元的頁(模擬「抽出來就是亂碼」,守門的單元層證據不依賴函式庫差異);
  - 相容表意字:ToUnicode 對到 U+F90A、U+F9BE、U+2F08 等的頁;
  - `identity_no_tounicode_pdf(n)`(新增):Identity-H、`CIDSystemInfo` 為 `Adobe-Identity`、沒有 ToUnicode → pdfminer 輸出 `(cid:N)`;
  - `aes_encrypted_pdf(user_password, algorithm)`(新增):以 `pypdf.PdfWriter.encrypt` 產生(dev 依賴)。
- `cjk_predefined_pdf`(預定義 `UniCNS-UCS2-H`、`CIDSystemInfo` CNS1、沒有 ToUnicode)既有,pdfminer 需要 `UniCNS-UCS2-H` 與 `to-unicode-Adobe-CNS1` 兩個 CMap 資料檔才抽得出——它是打包自測的材料(D11)。

### D9. 依賴:釘死 pdfminer.six,pypdf 移到 dev

- `uv add "pdfminer.six==<實作當下 PyPI 最新版>"`(撰寫時已知 20260107;實作 1.1 查當下最新並記下)。**釘死(`==`)而不是下界**:抽取結果(斷行、順序、字元對應)就是 `pdf/3` 的內容;函式庫升級可能悄悄改變它,卻不會升切段器版本。`pyproject.toml` 該行旁加註解:「升級 MUST 同時升 `PDF_SEGMENTER` 與 `extract_pdf.PDFMINER_VERSION`」。
- 守門:`extract_pdf.PDFMINER_VERSION` 常數＝釘的版本;測試斷言 `importlib.metadata.version("pdfminer.six") == PDFMINER_VERSION`。有人升級套件而沒改常數 → 測試紅,提醒升版本。先證明會紅:把常數改成別的字串。
- `pypdf`:執行期程式升級後不再 import 它(`extract_pdf.py` 是唯一使用處,`__main__.py` 經 `extract_pdf`)。移到 dev 群組(`uv remove pypdf` 再 `uv add --dev "pypdf>=7.3.1"`),因為測試仍用它:夾具自我檢查(`PdfReader` 開得起來、頁數)、加密夾具(`PdfWriter.encrypt`)、D8 的對照組、真實檔驗證的對照組。CI 以 `--all-groups` 安裝,但沒有程式 import 它,PyInstaller 不會收進打包版;tasks 4.3 以 zip 清單確認沒有 `_internal\pypdf`。
- 授權:實作 1.1 從套件 metadata 讀 `pdfminer.six`、`charset-normalizer`、`cryptography` 的授權寫進附註;不是寬鬆授權就停下回報。

### D10. 效能:先量測,不先做快取

- pdfminer 的版面分析是純 Python,一般認為比 pypdf 慢(🟡 未量測)。檢視頁每次開啟都重抽,大檔可能明顯變慢。
- tasks 4.5 在真實檔(97 頁)量測 `extract_pdf` 的耗時(開發模式,同一份位元組連跑 3 次,記錄每次與中位數,並記下機器負載狀況;第一次含 CMap 載入)。中位數超過 15 秒(🟡 起點,是「使用者會以為壞了」的猜測值)→ 回報主 session,另開 change 做以 `item_files.sha256` 為鍵的行程內快取(`import-documents` Risks 已預告)。本 change 不做快取。

### D11. 打包:資料檔、自測、冒煙

- `app.spec` 的 `datas` 加 `+ collect_data_files("pdfminer")`,註解:「pdfminer 的 CMap 資料檔(`cmap/*.pickle.gz`),預定義 CMap 與 CID→Unicode 對照要用,靜態分析看不見;守門:`--self-test` 的 PDF 項與冒煙 Server 段的 PDF 讀回」。pyinstaller-hooks-contrib 是否已有 pdfminer 的 hook 未查證(實作 1.1 查並記下);不論有無都明寫,理由同 `docx`。
- `--self-test` ④ 改用**需要 CMap 資料檔**的 PDF:`selftest_pdf.SELFTEST_PDF` 改為 `cjk_predefined_pdf(SELFTEST_TEXT)`,`SELFTEST_TEXT = "預算審查會議紀錄在週三舉行"`(13 字,過門檻;夾具既有測試已用這串字)。少了 CMap 資料檔 → pdfminer 抽出 `(cid:N)` 或丟例外 → ④ 失敗、退出 1 →冒煙 14。輸出字樣維持 `PDF extraction ok`。
- 延遲 import 的依賴:若實作 1.1 讀原始碼發現 `cryptography` 或 `charset_normalizer` 在 pdfminer 裡是**延遲 import**(只在加密檔或特定路徑才載入),④ 另外明確 import 並呼叫一次(`cryptography`:以 AES 解一個區塊;`charset_normalizer`:`from_bytes(b"abc")`),失敗訊息指名套件。若都在模組頂層 import,④ 抽字本身就涵蓋,不另加。
- 冒煙 Server 段(既有 `.txt` 文件讀回之後):腳本內嵌 `SELFTEST_PDF` 的 base64(純 ASCII)→ 寫到丟棄式資料夾的 `smoke-cmap.pdf` → `POST /imports/documents/scan` → 匯入到冒煙分類 → `GET /items/{id}/document`:所有行去空白後串接 MUST 等於以碼位組出的 `預算審查會議紀錄在週三舉行`(腳本以 `[char]0x9810` 等組字串,維持純 ASCII);每行 `page` 為 1。失敗 → `[SMOKE-DATA]` 退出 13。這是「建立資料再讀回」:走完匯入的寫檔、資料庫、檢視頁重抽,證明打包版的整條 PDF 路徑可用。
  - base64 與常數同源:新增測試讀 `scripts/smoke_windows.ps1` 的文字,取出 base64 解碼後 MUST 等於 `SELFTEST_PDF`(防兩份漂移)。
- `release.yml` **不改**:依賴經 `uv.lock` 由既有的 `uv sync --locked --all-groups` 安裝;資料檔由 `app.spec` 收;新的檢查都在既有兩個步驟(Version 段的自測、Server 段的冒煙)裡跑。

### D12. 測試分層與守門(每道先證明會紅)

| 守門 | 層 | 先證明會紅的注入 |
| --- | --- | --- |
| 相容表意字只換三區段 | 單元 `test_pdf_text.py` | `fold` 暫時改成全文 NFKC → 「全形英數與連字不變」紅 |
| 亂碼判定(比例＋最少個數) | 單元 `test_pdf_text.py` | 暫時拿掉最少個數 → 「15 字頁含 5 個私用區不判亂碼」紅;暫時把天城文加進白名單 → 「天城文頁判亂碼」紅 |
| pdfminer 抽取(CNS1、相容字、亂碼頁、cid、加密) | 單元 `test_extract_pdf.py` | 新測試先對**現行 pypdf 實作**跑:CNS1(若 D8 假設成立)、相容字、亂碼頁、`(cid:N)` 那幾條紅 |
| 版本釘死 | 單元 | `PDFMINER_VERSION` 改成別的字串 → 紅 |
| 升級後既有 PDF 過期 | 單元 `test_doc_index.py` | `PDF_SEGMENTER` 留在 `pdf/2` → 「pdf/2 的列判過期」紅 |
| 亂碼頁經 API 的結果 | API `test_doc_import_api.py` | 暫時讓分類永不回 `garbled` → 警告與整份拒絕兩條紅 |
| 自測 ④ 需要 CMap | 單元 `test_entrypoint.py`＋執行檔 | 單元:`monkeypatch` 讓 CMap 載入丟錯 → `FAILED at PDF`;執行檔:刪 `_internal\pdfminer\cmap` → 冒煙 14 |
| 冒煙 PDF 讀回 | 腳本＋執行檔 | 腳本複本把預期字串改錯一個碼位 → 13;執行檔刪 CMap → Server 段 13 |
| base64 與常數同源 | 單元 | 暫時改常數一個位元組 → 紅 |

- 預期值手算寫成字面值;合成 PDF 的字由測試作者寫死。
- 寫入守門 `test_kb_write_gate.py` 不需擴充(本 change 不新增寫檔);每條動到 `backend/app/**` 或 `backend/__main__.py` 的 task 照例加跑。

## 與 `import-documents` 的關係與衝突

| `import-documents` 的內容 | 本 change | 處理 |
| --- | --- | --- |
| D5「PDF(`pypdf`)」、「函式庫選擇:預設 pypdf」 | 改 pdfminer.six | 以本 change 為準;不改 `import-documents` 文件(它的 tasks 1.8 附註已記下「改 pdfminer」的結論) |
| D5 加密:「`DependencyError` → 有密碼保護」 | 偵測改 `PDFPasswordIncorrect` 等;空密碼 AES 照常抽取 | 原因文字不變;空密碼 AES 的「拒絕」是 Risks 裡的假設,現況(Context 實測)是抽得出,本 change 維持現況 |
| D7 切段器版本 | `pdf/2` → `pdf/3` | 照它的規則 |
| D12 夾具 | 擴充;`pypdf` 留作 dev | 既有夾具不改位元組(`selftest_pdf` 換成另一個既有夾具的輸出) |
| D13 打包:`uv add pypdf`、自測 ④(pypdf) | pdfminer 資料檔、④ 換預定義 CMap PDF、冒煙加 PDF | 以本 change 為準 |
| 主規格 `document-import`「文字抽取規則」PDF:「逐頁抽出,每行記得所屬頁碼」 | 仍成立 | 不改寫;以 ADDED 追加三條需求 |

- delta 針對的規格:`document-import`(目前只在 `import-documents/specs/document-import/spec.md`)與 `kb-index`(在 `index-and-qa/specs/kb-index/spec.md`,`import-documents` 追加)。三者皆未歸檔、`openspec/specs/` 沒有它們。本 change 只用 ADDED,歸檔順序 `index-and-qa` → `import-documents` → 本 change。
- **建議**:`import-documents` 的 tasks 已全勾、1.8 與 5.4 已有附註,可以先歸檔——但它依賴 `index-and-qa` 先歸檔,而 `index-and-qa` 還有 7.4(真金鑰冒煙)未做。本 change 的實作**不需要**等任何歸檔(ADDED 不依賴主規格存在);只有歸檔本 change 時要等前兩者。見「待決」第 6 項。

## Risks / Trade-offs

- [D8 的亂碼成因假設不成立,單元層無法重現 pypdf 亂碼] → 真實檔驗證補位(tasks 4.5,含字型結構記錄);守門的單元層證據不依賴它(天城文 ToUnicode 夾具)。
- [`GARBLED_RATIO = 0.3` 沒有分布資料] → 真實檔量測校準;調整要升版本。壞了的樣子:亂碼頁照收(門檻太高),或正常頁被丟並出現「無法辨識」警告(太低)。
- [白名單外文字的 PDF 被判亂碼] → 已知限制,測試明文化;使用者看得到頁碼與原因。
- [pdfminer 版面順序與 pypdf 不同:多欄錯序、直排一字一行、表格欄位順序] → 不影響頁碼與可搜尋性;段落文字較不漂亮。觀察到嚴重影響問答時另開 change 調 `LAParams`(要升版本)。
- [pdfminer 較慢,檢視頁每次重抽] → D10 量測,超過起點值另開快取 change。
- [升級後到使用者按「重算索引」之前,所有 PDF 不參與問答] → 問答附註未納入筆數、資料頁顯示「索引過期」,與換嵌入模型時的體驗相同;待決第 4 項。
- [既有 PDF 在新規則下被判整份亂碼或無法讀取] → 重算時記為索引失敗並顯示原因,不刪項目。
- [pdfminer 的 CMap 快取是類別層級的字典,匯入、檢視頁、索引工作可能同時在不同執行緒抽取] → 最壞是同一份資料檔載入兩次(字典指派在 CPython 是原子的),不會得到錯誤結果;不加鎖。
- [打包漏收 CMap 資料檔:開發模式與單元測試完全正常] → `app.spec` 明寫＋自測 ④ 換成需要資料檔的 PDF＋冒煙 PDF 讀回,三道都在建好的執行檔上跑,並以刪資料檔證明會紅。
- [`(cid:N)` 換成 U+FFFD 後,真的寫著「(cid:12)」字樣的文件會被改] → 機率極低,接受。

## Migration Plan

- 部署:沒有 migration。新版啟動照常 `upgrade_database()`;既有 PDF 顯示「索引過期」,使用者在設定頁按「重算索引」(預估只含 PDF 段落)後恢復。`.docx`/`.txt`/`.md` 與錄音不受影響。
- 回退:回到舊版(pypdf)後 `pdf/3` 的列被判過期,重算即回到舊結果;資料不損壞。

## 待決(需要使用者或主 session 決定;括號內為建議預設)

1. **空密碼 AES 加密 PDF 的行為**:交辦寫「加密 PDF(含 AES 空密碼)的既有行為 MUST 保持」;實測現況是**照常抽取**(不是拒絕),`import-documents` design 的 Risks 則以為會被拒絕。(建議:維持實測現況——照常抽取,符合 `document-import` 主規格「無法以空密碼開啟才拒絕」;需要密碼的維持原因文字。)
2. **亂碼守門的粒度**:頁的失敗(丟頁＋警告,全部不能用才整份拒絕)或「超過半數頁亂碼就整份拒絕」。(建議:頁的失敗,與 `MIN_PAGE_CHARS` 的慣例一致。)
3. **相容表意字還原是否擴及 `.docx`/`.txt`/`.md`**。(建議:不擴及,理由見 D3;要做另開 change,一次升三個版本。)
4. **既有 PDF 重新抽取的觸發**:使用者按「重算索引」(現行流程,會先看預估)或升級後啟動時自動重切段並補算(會自動花嵌入費用)。(建議:使用者按「重算索引」。)
5. **是否另外下載 1.8 的「個人資料檔案清冊」(202 頁)驗證相容表意字還原**:交辦只授權下載刊物;刊物是否含相容表意字未知。(建議:不下載,以單元夾具驗證;若主 session 想要真實檔證據,另取得使用者同意並提供網址。)
6. **歸檔順序**:`index-and-qa`(7.4 未做)→ `import-documents` → 本 change。(建議:本 change 實作不等歸檔;`index-and-qa` 7.4 完成後依序歸檔前兩者,再歸檔本 change。)
7. **門檻常數**:`GARBLED_RATIO = 0.3`、`GARBLED_MIN_CHARS = 10`、效能起點 15 秒。(建議:照起點值實作,依 tasks 4.5 的量測回報再定;改門檻要升 `PDF_SEGMENTER`。)
