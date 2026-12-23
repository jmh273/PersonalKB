# 頁次連結:播放時講到某頁,旁邊的講義自動翻到那一頁

## Why

上課錄音常說「看 31 頁」,使用者得自己開講義、自己換算頁碼(書上印的 31 頁不是 PDF 的第 31 頁)。change 2(`pdf-ocr`)已備好頁面圖與每份 PDF 的頁碼位移;這份 change 把錄音連到講義,讓播放位置與講義頁同步。

來源:`C:\vue\NewProjectExplore\explore\2026-12-23-personalkb-pdf-ocr-page-link.md` 第 4、5、6、8、9 節(2026-12-23 使用者裁定)。

## What Changes

- 一筆錄音可連多份 PDF(有順序,第一份是主講義),同一份 PDF 可連多筆錄音。
- 連結時立即從逐字稿找出**講出頁碼**的句子;不用 LLM,沒有費用。沒講頁碼的句子不連,可手動新增。
- 印刷頁碼以存在 PDF 上的位移換算成 PDF 頁;位移可手動改,清空回到自動。
- 修正畫面:改頁碼、改 PDF、刪除、新增、「這句之後都用這份」、確認「待確認」。
- 更新逐字稿或 PDF 後,人工修改都保留;對不回去的標「待確認」,不默默刪除。
- 播放頁左右並排:左字幕、右講義頁面圖,講到哪頁翻到哪頁;自己翻頁後停止跟隨,按「回到目前頁」恢復。沒有連結的錄音維持現在的單欄。
- 更新 PDF 時,有頁次連結的 PDF 也做頁面配對,連結跟著移到新頁碼;手動位移只在能可靠推得時調整,推不出就標「待確認」。
- 刪除 PDF 前的確認寫明有幾筆錄音連到它。
- 新增 migration `0006`。

不在範圍:以內容比對猜頁碼、一本書多個位移、跨句拼頁碼、問答使用頁次連結、頁面縮放。推送、打 tag、發版另取得使用者同意。

## Capabilities

### New Capabilities

- `recording-page-links`:頁碼抽取、連結多份 PDF、位移、修正、重新解析與來源更新後的保留、修正畫面。

### Modified Capabilities

- `recording-player`:已連結講義時的並排版面、翻頁跟隨與字幕旁的頁碼。
- `kb-library`:刪除 PDF 的確認內容;頁次連結的備份。
- `pdf-recognition`:更新來源時,有頁次連結的 PDF 也做配對;手動位移的調整。

## Impact

- 依賴 `pdf-ocr` 先完成(頁面圖、`pdf_documents`、位移、頁面配對);對它的要求見 design D13。歸檔也必須在它之後,`pdf-recognition` 的修改才有對象。不依賴 OCR 元件:沒裝也能連結,位移手動填。
- 新增後端:`backend/app/services/page_links/**`、`backend/app/routers/page_links.py`、`backend/app/schemas/page_links.py`、`backend/alembic/versions/0006_page_links.py` 與測試。
- 新增前端:`frontend/src/services/pageLinks.ts`、`composables/usePageFollow.ts`、`utils/pageLinks.ts`、`components/{PagePane,PageLinkEditor,PdfPicker}.vue` 與測試。
- 修改:`models/__init__.py`、`services/library/items.py`(抽出讀逐句的函式、刪除 PDF)、`services/documents/doc_imports.py` 與 `recognition/**`(更新時的配對觸發與位移)、`frontend/src/views/{PlayerView,DocumentView}.vue`、`components/{TranscriptList,ItemList}.vue`、`scripts/smoke_windows.ps1`、`release/README.txt`。
- 沒有新套件。
