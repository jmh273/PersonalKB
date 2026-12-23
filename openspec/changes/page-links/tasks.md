# Tasks

## 0. 怎麼讀這份清單

- **前提**:`pdf-ocr` 的實作完成並通過驗證。第 1 組的 1.2 到 1.5 與 4.1 不依賴它,可先做。
- **禁止**:不推送、不打 tag、不建 Release、不碰憑證;不動 `ocr-component/**`、`services/components/**`、`services/ocr/**`、`.claude/settings.json`;`KnowledgeBase` 只讀。逐字稿、講義、頁面圖、辨識全文 MUST NOT 進 repo、測試、註解或回報,例句一律自編。與 design 不符時停下回報主 session。
- 不用 LLM;不以內容比對改頁碼。
- 🔴 測試資料的位移 MUST NOT 是 0;兩份 PDF 的位移 MUST 不同(固定用 +2 與 −3)。
- **驗證分級**看動到的檔案:L0 文件;L1 單一純函式;L2 有下游的模組;L3 契約、端點、資料表;LP 在建好的執行檔或真實瀏覽器上量;**L4 只在 7.1 跑一次**,驗證後有補正才再跑一次。
- **指令**:後端在 `backend/`:單檔 `uv run pytest tests/unit/<檔>`(不加 `-n`)、全套 `uv run pytest -n auto`、`uv run mypy .`、`uv run ruff check .`。前端 🔴 工作目錄用大寫磁碟機代號(`cd /C/vue/PersonalKB/frontend`):`npx vitest run tests/unit/<檔>`、`npm run type-check`。
- 🔴 **掃描式守門不在 import graph 上**:動到 `backend/app/**` 要加跑 `test_kb_write_gate.py`;動到 `PlayerView.vue`、`DocumentView.vue`、`ItemList.vue`、`TranscriptList.vue` 要加跑 `testids-preserved.test.ts` 與 `app-shell.test.ts`。
- 每道守門照 design D15 先看它紅,附註寫紅在哪一行。改檔前備份到 scratchpad,用備份覆寫還原,MUST NOT 用 `git checkout`。不做變異測試。預期值寫字面值。
- 可平行:第 1 組的純函式彼此之間;第 4 組在 2.1 的契約定下後可與第 2、3 組平行。

## 1. 地基與純函式

- [ ] 1.1 核對 design D13 七項在 pdf-ocr 實作中是否都有;缺的補上並註明在哪裡。(L2:動到的模組對應的測試檔;`match_pages` 涵蓋全部頁)
- [ ] 1.2 `page_links/extract.py`(D1)。(L1:`test_page_extract.py`:D1 每一條例句與 spec「抽取講到的頁碼」「一句講到多頁」每個情境,皆為字面值;D15 兩種紅)
- [ ] 1.3 以唯讀腳本(放 scratchpad)用 1.2 的函式跑真實 SRT,只記數字。(L1:命中 26、31、37、34、0、0,筆數 26、30、35、34、0、0;不符時停下回報)
- [ ] 1.4 `page_links/resolve.py`(D3、D4 的歸屬)。(L1:`test_page_resolve.py`:三層歸屬、分界邊界同時間、位移 +2 與 −3、未知、人工與 `moved_pdf_page` 的優先、超出範圍、小於 1 的頁、播放順序)
- [ ] 1.5 `page_links/reconcile.py`(D6)。(L1:`test_page_reconcile.py`:五個步驟每個分支、平移 12 秒、中段插入造成前後平移不同、重複三次改第二次、次數不同、短句、刪除過而頁碼變了、確認過的不再出現、分界、再跑一次結果不變)
- [ ] 1.6 手動位移的推算純函式(D7)。(L1:`test_offset_shift.py`:前面插兩頁、封面後插入、中間插入、刪除一頁、全部不同、相同的頁不足 3 或不足 60%)
- [ ] 1.7 migration `0006` 與模型(D2)。(L3:`test_migration_0006.py`:由 `0005` 升級後舊資料與位移仍在、CHECK 與 UNIQUE 生效、刪除錄音連帶刪除、降級;後端全套)

## 2. 後端:連結與修正

- [ ] 2.1 `schemas/page_links.py` 與 `services/pageLinks.ts` 的型別(D8)。(L3:mypy、`npm run type-check`)
- [ ] 2.2 `services/library/cues.py` 抽出 `read_cues`,`read_transcript` 改用它。(L2:`test_items_api.py`、`test_transcripts.py` 斷言不改)
- [ ] 2.3 `page_links/store.py`、`service.py`:`links_lock`、`ensure_parsed`、連結、加入、順序、解除、分界、頁次(D3 到 D5)。(L2:`test_page_links_service.py`:D4 表每一列;更新逐字稿、規則改版、直接換掉 SRT 都會重新解析,相同時不寫資料庫;兩個同時的請求只解析一次)
- [ ] 2.4 位移:設定、清空、確認(D3、D7 清 `moved_pdf_page`)。(L2:`test_page_offset.py`:多筆錄音一起換算、人工不動、清空回自動、確認 0)
- [ ] 2.5 `routers/page_links.py`(D8)。(L3:`test_page_links_api.py`:每個端點與錯誤碼、沒有元件與辨識中可連結、升級前的 PDF 會建立計畫、封鎖連線下可用、知識庫檔案雜湊不變;後端全套、mypy、ruff)
- [ ] 2.6 規格保留情境走端點驗一次:連結、修正、刪除、加分界、`update-from-source` 換 SRT、再讀。(L2:`test_page_links_update.py`:spec「重新解析保留人工修改」每個情境;負向斷言前先證明有重新解析)

## 3. 後端:與既有流程的接點

- [ ] 3.1 `update_document`:擴大配對的觸發條件,同一交易呼叫 `apply_page_map` 與位移調整(D7)。(L3:`test_page_links_pdf_update.py`:spec「更新 PDF 後的頁次」「更新 PDF 後的手動位移」每個情境,以頁面圖雜湊證明是同一張;提交失敗時全部是舊值;沒有連結、修正、手動位移時算繪 0 次;pdf-ocr 既有的更新測試不改,僅「沒有修正過」依新規格補一例;後端全套)
- [ ] 3.2 `delete_item` 刪除 PDF 前先解除連結(D4)。(L2:`test_items_api.py` 追加:兩筆錄音連同一份、刪除失敗時連結不變、刪除錄音不影響 PDF 位移)

## 4. 前端

- [ ] 4.1 `utils/pageLinks.ts`:頁碼互換、`PDF 1` 顯示、句子到頁次的對照、待確認筆數。(L1:`pageLinks.test.ts`,位移 +2 與 −3)
- [ ] 4.2 `services/pageLinks.ts`:所有端點。(L1:`page-links-service.test.ts` 驗方法、路徑、本體)
- [ ] 4.3 `composables/usePageFollow.ts`(D9)。(L2:`usePageFollow.test.ts`:D9 表每一列、第一筆之前、同時間多筆、超出範圍略過、沒有頁次時不出現按鈕;`useCueSync.ts` 不改)
- [ ] 4.4 `PagePane.vue`(D10)。(L2:`PagePane.test.ts`:保留舊圖、過期回應、延後、預載不超過 3 張、失敗與重試、到頭停用)
- [ ] 4.5 `TranscriptList.vue`:字幕旁的頁碼與 `v-memo`(D11、D12)。(L2:`PlayerView.test.ts` 既有斷言不改;新增:不在句子按鈕內、點擊不動播放、超出範圍停用、無障礙名稱、頁次改變時會更新)
- [ ] 4.6 `PlayerView.vue`:並排、跟隨、編輯圖示與筆數、「連結講義」、連結讀取失敗(D11)。(L2:`PlayerView.test.ts` 追加;沒有連結時沒有新元素;兩支掃描守門)
- [ ] 4.7 `PdfPicker.vue`(D11)。(L2:`PdfPicker.test.ts`:同分類、全部、只列 PDF、排除已連結、勾選順序、空清單)
- [ ] 4.8 `PageLinkEditor.vue`(D11)。(L2:`PageLinkEditor.test.ts`:元素表每一列在一份與兩份時、輸入換圖與儲存時機、Esc、儲存失敗還原、位移清空、輪詢不動輸入中的欄位、停止條件、解除確認的筆數、播放中不翻頁)
- [ ] 4.9 `ItemList.vue`、`DocumentView.vue`:刪除 PDF 的確認內容。(L2:兩個元件的測試檔追加;非 PDF 不查詢;查詢失敗不開確認;兩支掃描守門)
- [ ] 4.10 真實瀏覽器,用自製錄音、字幕與兩份位移不同的 PDF:1280px、800px、400px 看播放頁與修正畫面(一份與兩份),確認並排、各自捲動、沒有整頁橫向捲軸、文字不重疊、長句與三個頁碼不擠壞;實際播放跨過兩筆頁次會翻頁,翻頁後停止、按鈕恢復;鍵盤焦點順序。截圖附在回報。(LP)
- [ ] 4.11 真實瀏覽器量效能:自製 2,300 句、40 筆頁次的錄音,連續換句 50 次的指令碼時間,與同一份字幕沒有連結時比較;另以拿掉 `v-memo` 當對照。(LP:有連結時不高於沒有連結的現行版本;記錄三組數字)

## 5. 冒煙與文件

- [ ] 5.1 `smoke_windows.ps1` Server 段加 design D14 的四步,檔頭說明同步。(L1:PowerShell 剖析器無錯、只含 ASCII、CRLF;執行在 6.1)
- [ ] 5.2 `release/README.txt`:連結講義的用法兩三句;備份段落補上講義連結與修正過的頁次在資料庫。(L0)

## 6. 打包版(LP)

- [ ] 6.1 確認 C 槽可用空間 > 3 GB,`scripts\build.bat` 後跑 Version 與 Server 段。紅的證明:拿掉 bundle 內的 `0006` 檔 → 紅在連結步驟。(LP)
- [ ] 6.2 同一個 bundle:以 pdf-ocr 版建立的資料目錄(含手動位移的自製 PDF)升級啟動,位移與修正文字仍在,可連結;關閉再啟動,連結、頁次、分界都讀得回。只結束自己啟動的 PID。(LP)

## 7. 結案驗證(由非實作者執行)

- [ ] 7.1 L4,只跑一次:後端全套、mypy、ruff;前端 `npm run test:unit:all`、`npm run type-check`、`npm run build`,另跑一輪全套亂序並記 seed;`openspec validate page-links --strict`。
- [ ] 7.2 自己重做 D15 中至少這幾項的紅:位移不混用、兩份不互用、刪除不復活、解除不轉到別份、重複句、更新 PDF 跟著移、手動位移只在可靠時改、打包版 `0006`。逐條核對規格情境都有會紅的測試或列入下方風險。
- [ ] 7.3 用真實的一筆錄音與講義,在丟棄式資料目錄量一次:連結耗時、筆數、位移、超出範圍的筆數、更新 PDF 的耗時。只記數字,驗完刪除。(LP:筆數與 1.3 相符)
- [ ] 7.4 確認要提交的檔案沒有逐字稿、講義、頁面圖、`.claude/settings.json`;`KnowledgeBase` 無變動。

### 已知未驗的風險(不是任務)

- 頁次對不對只看文字判斷,沒有聽錄音;壞了會翻到錯的頁,使用者可改。
- 一筆錄音連多份 PDF 沒有真實資料;壞了可能是操作順序不順手。
- 其他講者的說法;壞了會漏抓或誤抓。
- 真實逐字稿更新時,有頁次的句子從沒改過字;改字與平移的對照只用自編資料驗過,壞了會多出「待確認」或修改對到鄰句。

## Workflow follow-up

以下每一步都**需使用者當次同意**,不屬於實作任務:

- 推送 `main`。
- `release.yml` 演練與版本 tag(在 `pdf-ocr` 可發版之後)。
- 歸檔本 change(必須在 `pdf-ocr` 之後;它歸檔前,`pdf-recognition` 的修改沒有對象)。
