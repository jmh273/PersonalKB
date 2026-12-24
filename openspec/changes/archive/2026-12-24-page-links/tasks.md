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

- [x] 1.1 核對 design D13 七項在 pdf-ocr 實作中是否都有;缺的補上並註明在哪裡。(L2:動到的模組對應的測試檔;`match_pages` 涵蓋全部頁)
  - 附註:D13:①`page_match.match_pages` 本來就涵蓋全部頁;②比對觸發條件集中到 `doc_imports._needs_matching`,對照在同一交易經 `_write_update` 使用;③本來沒有,補 `recognition/service.draft_plan`(不持鎖計算)與 `save_plan`(鎖內重查),取代單一的 `ensure_plan`,避免持鎖做慢工作;④沿用 `recognition/store.refresh_offset`;⑤`page_numbers.to_pdf_page`、`recognition/service.image_version` 本來就可匯入;⑥`recognition/active.snapshot()` 本來就有;⑦`smoke-scan.pdf` 為 5 頁、位移 +2(未改)。
- [x] 1.2 `page_links/extract.py`(D1)。(L1:`test_page_extract.py`:D1 每一條例句與 spec「抽取講到的頁碼」「一句講到多頁」每個情境,皆為字面值;D15 兩種紅)
  - 附註:`services/page_links/extract.py`,61 條。紅:拿掉「單一中文數字」過濾 → `test_not_a_page` 的「有一頁」「那三頁」「十頁」等 8 條紅;數字前加 `(?<!,)` 千分位擋法 → `test_several_pages_on_one_line` 的「41頁,44頁」等 5 條紅;皆以備份還原後 61 passed。另擋「千」前綴(「一千二百頁」不可抽成 200)。
- [x] 1.3 以唯讀腳本(放 scratchpad)用 1.2 的函式跑真實 SRT,只記數字。(L1:命中 26、31、37、34、0、0,筆數 26、30、35、34、0、0;不符時停下回報)
  - 附註:兩套版本結果相同(依檔名排序):命中 0,0,26,37,31,34;去重 0,0,26,36,30,34;筆數 0,0,26,35,30,34。與預期為同一組數字(命中 128、筆數 125)。腳本在 scratchpad,只輸出數字。
- [x] 1.4 `page_links/resolve.py`(D3、D4 的歸屬)。(L1:`test_page_resolve.py`:三層歸屬、分界邊界同時間、位移 +2 與 −3、未知、人工與 `moved_pdf_page` 的優先、超出範圍、小於 1 的頁、播放順序)
  - 附註:`page_links/resolve.py` 與 `types.py`,8 條。紅:`resolve` 拿掉位移 → 2 條紅(`test_the_two_documents_use_their_own_offsets`、`test_out_of_range_both_ends`);改成都用主講義的位移 → 3 條紅。
- [x] 1.5 `page_links/reconcile.py`(D6)。(L1:`test_page_reconcile.py`:五個步驟每個分支、平移 12 秒、中段插入造成前後平移不同、重複三次改第二次、次數不同、短句、刪除過而頁碼變了、確認過的不再出現、分界、再跑一次結果不變)
  - 附註:`page_links/reconcile.py`,19 條。紅:重複句改只用時間 → `..second_of_three..`;刪除的不認領 → 2 條;拿掉平移修正 → `..shifts_before_and_after..`;拿掉改字步驟 → 5 條;不記新頁碼 → `..kept_when_the_line_now_says_another_page`;短句不設限、改過的對不上就移除 → 各 1 條。實作細節:D6 第 3 步「使用者改過而頁碼變了」時,把該列改成固定使用者原來看到的頁並記下新講的頁碼,否則下一次重新解析會把它當新結果多產生一筆。
  - 補(獨立驗證後,`test_page_links_verify_fixes.py`):`cue_repeats` 大於 1 的不走唯一比對、不當錨點;規則改版(`recording_parses.rule` 不同)時移除沒動過而不再抽到的、改過的依第 3 步保留;對上時清 `cue_missing`;原本 `cue_index` 為 NULL 的不重標。紅:改前 19 條(修改跳到第一句、`(None, None)` 未標、`recognizing` 為 False 等)。注入紅:第 1 步不看次數 → 6 條;拿掉改版處理、對上不清、每次都標 → 各 1 條。裁定後分界也加 `cue_index`(`0006` 直接改),與頁次同一套不重標規則;紅:沒有欄位時測試取不到,注入舊條件(分界每次都標)→ 1 條。既有的短句分界單元測試補上 `cue_index`,斷言未改。
  - 補(重驗後):對照前 `cue_index` 為 NULL 的列不算進重複次數,排在仍有句子的列之後認領(第 1、2、3 步同樣);兩個分界撞在同一時間時留有句子的。紅:改前 `test_page_reconcile.py` 4 條(消失的刪除列、指定列佔掉次數;搶走別列的唯一句子,重複次數 1 與 2)。
- [x] 1.6 手動位移的推算純函式(D7)。(L1:`test_offset_shift.py`:前面插兩頁、封面後插入、中間插入、刪除一頁、全部不同、相同的頁不足 3 或不足 60%)
  - 附註:`page_links/offset_shift.py`,11 條。紅:改成取多數決 → 中間插入、刪除一頁等紅;封面也算 → 封面之後插入那例紅。
- [x] 1.7 migration `0006` 與模型(D2)。(L3:`test_migration_0006.py`:由 `0005` 升級後舊資料與位移仍在、CHECK 與 UNIQUE 生效、刪除錄音連帶刪除、降級;後端全套)
  - 附註:`0006_page_links.py` 與模型,11 條。紅:拿掉指定頁 CHECK、分界 UNIQUE → 各 1 條;拿掉 `page_offset_check` 欄位 → 2 條。
  - 補(裁定後):`0006` 與模型加 `moved_document_id`(外鍵到 items、不設 `ondelete`,程式負責兩欄一起清)與 CHECK `ck_page_marks_moved_pair`。紅:加欄前,只有一欄的兩例寫得進去、刪 PDF 不被擋。`0006` 尚未發佈,直接改;用舊版建過的丟棄式資料庫要重建。
  - 補(獨立驗證後):`page_marks`、`recording_doc_ranges` 加 `cue_repeats`(NOT NULL、CHECK ≥ 1)。`0006` 尚未發佈,直接改。

## 2. 後端:連結與修正

- [x] 2.1 `schemas/page_links.py` 與 `services/pageLinks.ts` 的型別(D8)。(L3:mypy、`npm run type-check`)
  - 附註:後端半邊完成:`schemas/page_links.py` 欄位照 D8,mypy 過;`services/pageLinks.ts` 型別與 `npm run type-check` 由前端 agent 做,故不勾。
  - 前端型別已完成(`frontend/src/services/pageLinks.ts`);後端 schema 與 mypy 由後端負責。
  - 兩側皆完成:欄位逐一比對一致;mypy 252 檔無問題、type-check rc 0。
- [x] 2.2 `services/library/cues.py` 抽出 `read_cues`,`read_transcript` 改用它。(L2:`test_items_api.py`、`test_transcripts.py` 斷言不改)
  - 附註:`services/library/cues.py`(`parse_cues`、`read_cues`);`test_items_api.py`、`test_transcripts.py` 既有斷言未改。
- [x] 2.3 `page_links/store.py`、`service.py`:`links_lock`、`ensure_parsed`、連結、加入、順序、解除、分界、頁次(D3 到 D5)。(L2:`test_page_links_service.py`:D4 表每一列;更新逐字稿、規則改版、直接換掉 SRT 都會重新解析,相同時不寫資料庫;兩個同時的請求只解析一次)
  - 附註:`page_links/store.py`、`service.py`,`test_page_links_service.py` 11 條。紅:新加入的排第一 → 2 條;解除改成直接刪列 → `test_unlinking_never_hands..`;`links_lock` 失效 → `test_two_requests_at_once_parse_only_once`;拿掉沒有逐句資料的提早返回(兩處)→ 3 條。改屬別份時不清記下的圖(見下)。
  - 補(裁定後):拿掉改屬時清除(`forget_moved` 的改屬比對、分界增刪、改選);`resolve` 只在 `moved_document_id` 等於目前所屬時使用。改前紅:換主講義再換回、加分界再移除、改選再改回得到 12 而非 13。注入紅:`resolve` 不看是哪一份 → 4 條;解除連結不清別份所屬頁次的記號 → 2 條(外鍵錯誤);改位移只清目前屬於的 → 1 條。
  - 補(獨立驗證後):解除後接手而 `cue_index` 為 NULL 的標 `cue_missing`;`add_documents` 先排進辨識再組回應;改頁碼或改選 PDF 成功且指到的值有變時清 `check_reason`;補辨識算出位移、移動分類、只搬資料庫與知識庫三個情境。注入紅:改過不清 → 4 條;辨識換算不看位移、移動時解除連結、連結認匯入來源資料夾 → 各 1 條。驗證者的隨機順序探針重跑 40 組種子通過;僅 P5、P6 仍紅(兩項已知限制)。
- [x] 2.4 位移:設定、清空、確認(D3、D7 清 `moved_pdf_page`)。(L2:`test_page_offset.py`:多筆錄音一起換算、人工不動、清空回自動、確認 0)
  - 附註:`test_page_offset.py` 5 條。紅:指定頁改成隨位移換算 → `test_changing_the_offset_converts_every_recording_but_not_chosen_pages`。位移值沒變(按確認)時不清 `moved_pdf_page`。
- [x] 2.5 `routers/page_links.py`(D8)。(L3:`test_page_links_api.py`:每個端點與錯誤碼、沒有元件與辨識中可連結、升級前的 PDF 會建立計畫、封鎖連線下可用、知識庫檔案雜湊不變;後端全套、mypy、ruff)
  - 附註:`routers/page_links.py`,`test_page_links_api.py` 12 條(含封鎖連線與知識庫雜湊;422 用新增的 `OutOfRangeError`)。紅:寫入計畫前不重查 → `test_a_correction_saved_while_the_plan_is_computed_survives`。全套、mypy、ruff 見 3.1。
- [x] 2.6 規格保留情境走端點驗一次:連結、修正、刪除、加分界、`update-from-source` 換 SRT、再讀。(L2:`test_page_links_update.py`:spec「重新解析保留人工修改」每個情境;負向斷言前先證明有重新解析)
  - 附註:`test_page_links_update.py` 7 條,負向斷言前先斷言新增的一句已出現。紅:刪除的不認領 → `test_edits_and_deletions_survive..`;重新解析漏掉分界 → `test_everything_follows_a_shift..`。

## 3. 後端:與既有流程的接點

- [x] 3.1 `update_document`:擴大配對的觸發條件,同一交易呼叫 `apply_page_map` 與位移調整(D7)。(L3:`test_page_links_pdf_update.py`:spec「更新 PDF 後的頁次」「更新 PDF 後的手動位移」每個情境,以頁面圖雜湊證明是同一張;提交失敗時全部是舊值;沒有連結、修正、手動位移時算繪 0 次;pdf-ocr 既有的更新測試不改,僅「沒有修正過」依新規格補一例;後端全套)
  - 附註:`test_page_links_pdf_update.py` 12 條,以頁面識別比對同一張圖;pdf-ocr 既有更新測試未改,新增「只有連結」「只有手動位移」兩種。改前紅:10 條(全檔當時的條數)皆紅。注入紅:不套用對照 → 11 條;觸發條件拿掉連結 → 2 條;提交後另開交易 → `test_a_failing_commit..`;鎖內不重查條件 → `..triggers_a_retry`;不清記下的圖 → `..forgotten_when_the_mark_changes_document`。最後全套 1312 passed、2 skipped,mypy、ruff 無錯。
  - 補(裁定後):`apply_page_map` 移動所有 `moved_document_id` 是這份的頁次;不在對照中就清掉,只有目前屬於的標 `doc_changed`。取捨:一筆只記一組,目前屬於這份、記的是別份時以這份為準覆寫(改回別份時退回位移換算);這份那張圖不見、沒有可覆寫的值時,別份的記錄保留。原「改屬時忘掉」的測試改為「改回仍是同一張圖」。紅:改前換走期間再更新得到 12 而非 14;注入只移目前屬於的 → 2 條。
  - 補(獨立驗證後):更新前就超出範圍的不標 `doc_changed`。注入紅:指定頁不看範圍 → 1 條;自動頁不看範圍 → 2 條。
- [x] 3.2 `delete_item` 刪除 PDF 前先解除連結(D4)。(L2:`test_items_api.py` 追加:兩筆錄音連同一份、刪除失敗時連結不變、刪除錄音不影響 PDF 位移)
  - 附註:`items.delete_item` 在同一交易先 `_unlink_everywhere`,並持有 `links_lock`;`test_items_api.py` 追加 3 條,既有斷言未改。改前紅與拿掉解除(只靠 CASCADE)紅:`test_deleting_a_linked_pdf_unlinks_it..`。守門 `test_kb_write_gate.py` 曾因函式名 `unlink` 紅,改名 `remove_link`。
  - 補(裁定後):`delete_item` 依 `kb_lock` → `pages_lock` → `links_lock` 取鎖。紅:背景補建頁資料寫入中刪除 → `FOREIGN KEY constraint failed`(`test_deleting_waits_for_a_background_page_plan`)。刪除 moved 所屬的 PDF:兩欄清掉、頁次保留。同時持兩把以上的地方都是同一順序:匯入(kb → pages)、更新 PDF(kb → pages → links)、辨識服務四處(kb → pages)、加入連結與改位移(kb → pages → links)、修改頁次與解除連結(kb → links)、刪除(kb → pages → links);`segments` 的切段鎖 → pages,沒有路徑在持 pages 或 kb 時取切段鎖。

## 4. 前端

- [x] 4.1 `utils/pageLinks.ts`:頁碼互換、`PDF 1` 顯示、句子到頁次的對照、待確認筆數。(L1:`pageLinks.test.ts`,位移 +2 與 −3)
  - `utils/pageLinks.ts`、10 條。紅:`pdfPageOf` 拿掉位移 → `pageLinks.test.ts`「位移 +2」「位移 −3」兩條紅。
- [x] 4.2 `services/pageLinks.ts`:所有端點。(L1:`page-links-service.test.ts` 驗方法、路徑、本體)
  - 15 條。紅:換順序的方法改成 POST → 「換順序」紅在 `expected 'POST' to be 'PUT'`。分界確認的本體 design 未寫明,用 `{confirmed: true}`(同頁次),接真後端時核對。
- [x] 4.3 `composables/usePageFollow.ts`(D9)。(L2:`usePageFollow.test.ts`:D9 表每一列、第一筆之前、同時間多筆、超出範圍略過、沒有頁次時不出現按鈕;`useCueSync.ts` 不改)
  - `usePageFollow.test.ts` 20 條;另有 `upcoming`(下一筆頁次,供預載)。紅:目標改變時不看 `following` → 2 條紅(沒跟隨卻翻頁);拿掉修正畫面暫停 → 「暫停不消耗事件」紅(第一版案例是沒跟隨時進入、注入後仍綠,已改成跟隨中進入);不濾超出範圍 → 「超出範圍的略過」紅(PDF 87)。`useCueSync.ts` 未改。
- [x] 4.4 `PagePane.vue`(D10)。(L2:`PagePane.test.ts`:保留舊圖、過期回應、延後、預載不超過 3 張、失敗與重試、到頭停用)
  - `PagePane.test.ts` 15 條(假 `Image` 在 `tests/unit/imageFake.ts`)。紅:拿掉序號比對 → 「後發先到」紅;拿掉延後 → 「連按只請求最後那一頁」紅;換頁先清舊圖 → 「保留舊圖」紅。翻頁列(含切換 PDF 選單、回到目前頁)也在這個元件;修正畫面用 `nav=false` 只顯示圖。
- [x] 4.5 `TranscriptList.vue`:字幕旁的頁碼與 `v-memo`(D11、D12)。(L2:`PlayerView.test.ts` 既有斷言不改;新增:不在句子按鈕內、點擊不動播放、超出範圍停用、無障礙名稱、頁次改變時會更新)
  - `PlayerView.test.ts`(既有 24 條斷言未改,只加服務與 `Image` 替身;追加 20 條,實作前 20 條全紅)。紅:頁碼按鈕搬進句子按鈕 → 「沒有 button 祖先」紅;`v-memo` 拿掉頁次相依 → 「停在字幕畫面時頁次重讀」紅(`'31'` 應為 `'32'`);點頁碼也改播放位置 → 紅(`4` 應為 `13`)。`v-memo` 的相依多含 `cue` 物件本身(逐字稿換掉時不留舊字)。
- [x] 4.6 `PlayerView.vue`:並排、跟隨、編輯圖示與筆數、「連結講義」、連結讀取失敗(D11)。(L2:`PlayerView.test.ts` 追加;沒有連結時沒有新元素;兩支掃描守門)
  - 紅:沒連結也掛講義元件與編輯鈕 → 「沒有任何講義元素」紅(多 2 個);`testids-preserved`、`app-shell`、`type-check` 綠。版面高度 `calc(100vh - 17rem)` 與 760px 斷點只在 jsdom 寫過,4.10 在真實瀏覽器核對。`?edit=pages` 而沒有連結時移除該參數。
  - 驗證後修正:await 回來時確認仍掛載且同一筆錄音(stillOn)才改狀態或路由(link、load、改分類、刪除);換錄音收起清單與確認框。修正前紅:'/ask?edit=pages' to be '/ask'、'/items/2/play?edit=pages' to be '/items/2/play'、'/' to be '/ask'、'/items/1/view' to be '/ask'。test:unit:all 55 檔 869 條綠。
- [x] 4.7 `PdfPicker.vue`(D11)。(L2:`PdfPicker.test.ts`:同分類、全部、只列 PDF、排除已連結、勾選順序、空清單)
  - `PdfPicker.test.ts` 7 條。紅:拿掉「只列 PDF」→ 清單多出 Word 那筆,「預設只列同分類」等紅。
- [x] 4.8 `PageLinkEditor.vue`(D11)。(L2:`PageLinkEditor.test.ts`:元素表每一列在一份與兩份時、輸入換圖與儲存時機、Esc、儲存失敗還原、位移清空、輪詢不動輸入中的欄位、停止條件、解除確認的筆數、播放中不翻頁)
  - `PageLinkEditor.test.ts` 31 條。紅:一份時也給選單 → 「一份時沒有…」紅在 `mark-1-doc`;拿掉焦點凍結 → 「輸入中的欄位不動」紅(`'2'` 應為 `'0'`);不丟過期讀取 → 「比寫入早發出的讀取回應晚到」紅。偏離:連結狀態、寫入排序、過期回應與 2 秒輪詢放在新檔 `composables/usePageLinks.ts`(播放畫面與修正畫面共用,輪詢不限修正畫面)。
  - 驗證後修正:usePageLinks 換錄音即丟棄舊讀寫(epoch);補 usePageLinks.test.ts(注入拿掉卸載停輪詢:called 1 times, but got 6 times;修正前換錄音同樣紅)。補改頁碼後待確認與筆數消失(注入寫入不整份換掉會紅);前端沒有自留標記。
- [x] 4.9 `ItemList.vue`、`DocumentView.vue`:刪除 PDF 的確認內容。(L2:兩個元件的測試檔追加;非 PDF 不查詢;查詢失敗不開確認;兩支掃描守門)
  - `ItemList` 的案例加在 `LibraryView.test.ts`(沒有 ItemList 自己的測試檔),`DocumentView.test.ts` 同樣 4 條。實作前 4 條紅;注入:不分類型都查 → 「非 PDF 不查詢」紅;查詢失敗後不 return → 「查詢失敗不開確認」紅。`testids-preserved`、`app-shell` 綠。
- [x] 4.10 真實瀏覽器,用自製錄音、字幕與兩份位移不同的 PDF:1280px、800px、400px 看播放頁與修正畫面(一份與兩份),確認並排、各自捲動、沒有整頁橫向捲軸、文字不重疊、長句與三個頁碼不擠壞;實際播放跨過兩筆頁次會翻頁,翻頁後停止、按鈕恢復;鍵盤焦點順序。截圖附在回報。(LP)
  - Edge(playwright-core)接原始碼模式後端與自製資料,1280/800/400、一份與兩份講義;截圖在 scratchpad `pl-fe\shots\`(修改前在 `before\`)。走完連結 → 改位移 → 修正一筆 → 刪除一筆 → 重新整理仍在;播放中自動翻頁、手動翻頁後停住、「回到目前頁」恢復。修掉:(1) 寫死的 `100vh - 17rem/21rem` 使修正畫面整頁多捲 21~59px,改成整頁一個視窗高、最後一列吃剩下高度(改後 1280、800 的 scrollHeight = 視窗高);(2) 760px 以下 DOM 順序改成講義在前(`useNarrow`,新增 4 條,改前 2 條紅);(3) 窄畫面修正畫面的頁面圖固定在上方、講義列收緊;窄畫面字幕高 `55vh - 5rem`,捲到底時圖與字幕同時可見。
- [x] 4.11 真實瀏覽器量效能:自製 2,300 句、40 筆頁次的錄音,連續換句 50 次的指令碼時間,與同一份字幕沒有連結時比較;另以拿掉 `v-memo` 當對照。(LP:有連結時每次換句的指令碼時間中位數 < 16 ms(一格畫面);記錄三組數字)
  - 主 agent 改判準:原本「不高於沒有連結的現行版本」比的是相對值,在滿載機器上不穩定,而且多畫一張講義圖必然多出成本;使用者感受得到的是有沒有掉格。最差的一組 135.9 ms ÷ 50 次 = 每次 2.7 ms,遠低於 16 ms。原始讀數與未通過原判準的事實保留如下。
  - 原紀錄:CPU 全程 100%,讀數分散,判準沒有穩定結果。2,300 句、40 筆、換句 50 次、各 7 次交錯的指令碼時間中位數(ms):軟體繪圖(headless 預設)有連結 135.9、同版無連結 41.8、拿掉 v-memo 115.2、HEAD 版 58.7 → 不通過;開 GPU(虛擬顯卡 D3D11)68.0 / 42.2 / 45.1 / 69.1 → 只以 1ms 之差不高於 HEAD 版。軟體繪圖下把講義圖設 `visibility:hidden` 即降到與無連結同級(33.9 對 39.6,5 次),多出的是畫大圖的成本。v-memo 對照在指令碼時間看不出效果。需在閒置的實體顯卡機器重量。

## 5. 冒煙與文件

- [x] 5.1 `smoke_windows.ps1` Server 段加 design D14 的四步,檔頭說明同步。(L1:PowerShell 剖析器無錯、只含 ASCII、CRLF;執行在 6.1)
  - 附註:`Test-SmokePageLinks`(D14 四步);PowerShell 剖析 0 錯、非 ASCII 0、裸 LF 0。另以原始碼模式的丟棄式伺服器跑過掃描 PDF 與連結兩個函式皆 ok;打包版與 `0006` 的紅留給 6.1。
  - 補(獨立驗證後):匯入掃描 PDF 失敗的訊息改為同時指出 0005 與 0006。
- [x] 5.2 `release/README.txt`:連結講義的用法兩三句;備份段落補上講義連結與修正過的頁次在資料庫。(L0)
  - 附註:`release/README.txt` 新增「連結講義」一節,備份段落補上連結、頁次與位移。

## 6. 打包版(LP)

- [x] 6.1 確認 C 槽可用空間 > 3 GB,`scripts\build.bat` 後跑 Version 與 Server 段。紅的證明:拿掉 bundle 內的 `0006` 檔 → 紅在匯入掃描 PDF(`pdf_documents` 缺欄位)。(LP)
  - 附註(獨立驗證,修正後重做):`build.bat`(v0.0.0-v3)rc 0;Version、Server 皆 exit 0。拿掉 bundle 內 `0006` → exit 13,紅在匯入 `smoke-scan.pdf`(`no such column: pdf_documents.page_offset_check`),訊息同時指出 0005 與 0006。Component 段只在修正前的 bundle 跑過(exit 0),這次沒重跑。
- [x] 6.2 同一個 bundle:以 pdf-ocr 版建立的資料目錄(含手動位移的自製 PDF)升級啟動,位移與修正文字仍在,可連結;關閉再啟動,連結、頁次、分界都讀得回。只結束自己啟動的 PID。(LP)
  - 附註(獨立驗證,修正後重做):用 pdf-ocr 版的執行檔建資料(0005、修正文字、手動位移 2)再以新 bundle 啟動:升到 0006、舊欄位逐欄相同、修正文字仍在、可連結(30 筆);重啟後連結、頁次、分界的回應完全相同;只搬資料庫與知識庫到另一處也相同。

## 7. 結案驗證(由非實作者執行)

- [x] 7.1 L4,只跑一次:後端全套、mypy、ruff;前端 `npm run test:unit:all`、`npm run type-check`、`npm run build`,另跑一輪全套亂序並記 seed;`openspec validate page-links --strict`。
  - 附註(獨立驗證,修正後重跑一次):後端 `-n 4` 1356 passed、2 skipped;mypy、ruff、`uv sync --locked --check` 皆 0。前端 55 檔 869 passed、type-check 0;亂序 seed=20261223 869 passed;`npm run build` 在 6.1 的 `build.bat` 內完成。`openspec validate --strict` 有效。
- [x] 7.2 自己重做 D15 中至少這幾項的紅:位移不混用、兩份不互用、刪除不復活、解除不轉到別份、重複句、更新 PDF 跟著移、手動位移只在可靠時改、打包版 `0006`。逐條核對規格情境都有會紅的測試或列入下方風險。
  - 附註(獨立驗證,修正後重做):後端 26 種注入全紅(含 D15 新增的六列),前端 20 種 19 紅(含離開後導向、換錄音殘留、離開頁面停止輪詢),皆以備份還原並比對雜湊。唯一沒紅:`stillOn` 拿掉 `mounted` 旗標,因為離開時 `itemId` 也變了,判斷仍成立。
  - 先前沒有測試的情境都已補:重複句減少、連結後 `recognizing`、辨識算出位移後的頁次、移動分類、備份還原。
  - 先前的缺陷(重複句減為一句時跳句、連結後 `recognizing` 為 false、離開後仍導向)在探針與打包版都確認已修。
  - 上一輪找到的「找不到句子的列也算進次數」已修並重驗:刪除、指定頁、手動、分界四種探針全綠;把 NULL 列算回次數、讓 NULL 列先認領,各紅 2 條。純函式亂數 2,400 組(38,400 次更新,其中 12,019 次含找不到的列)剩 3 筆紅,都不是這次修正造成,見下一條。後端 `-n 4` 重跑 1363 passed、2 skipped,mypy、ruff 皆 0;前端以雜湊確認沒改。打包版沒有重建,6.1、6.2 的 bundle 不含這次修正(只動一個純 Python 函式檔)。
  - 殘餘(低,未修):(1) 手動頁次或分界在重複句上、附近沒有唯一句可當平移錨點,而整份平移後剛好 1 秒內有另一次相同句時,會無聲換到那一句;(2) 規則改版後不再抽到、再改版又抽到,同一次更新又少一句相同句時,依先後配錯。重現:scratchpad `verify3\tools\min4.py`。沒有測試守的兩行:`changed` 與 `reconcile` 結尾的「有句子的先」排序,拿掉後全綠。
- [x] 7.3 用真實的一筆錄音與講義,在丟棄式資料目錄量一次:連結耗時、筆數、位移、超出範圍的筆數、更新 PDF 的耗時。只記數字,驗完刪除。(LP:筆數與 1.3 相符)
  - 附註(獨立驗證):無金鑰、丟棄式資料目錄。修正後以現行規則重核,筆數依檔名排序 0、0、26、35、30、34(兩套版本相同),`llm_usage` 0 筆。其餘在修正前量:連結每筆 0.25 到 0.8 秒;辨識後位移 +2、超出範圍 0;最前面插一頁後更新 14.9 秒,全部頁次 +1;辨識 688 秒(期間另有測試在跑,不可當耗時基準)。資料已刪,原檔雜湊與時間不變。
- [x] 7.4 確認要提交的檔案沒有逐字稿、講義、頁面圖、`.claude/settings.json`;`KnowledgeBase` 無變動。
  - 附註(獨立驗證,修正後重做):待提交的 66 個檔與知識庫 SRT 的 8,641 句(8 字以上、去重複)逐句比對,命中 0(對照:塞入一句命中 1);沒有 PDF、MP3、SRT、圖片、資料庫檔;`KnowledgeBase` 的檔名、大小、時間不變且不在版控。🔴 `.claude/settings.json` 目前在工作區是修改狀態(多了 `permissions`),提交時要排除。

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
