# 匯入來源改用選擇視窗,辨識元件的說明講清楚

## Why

「匯入文件」與「匯入錄音」要使用者自己貼路徑,說明不明確。匯入 PDF 時,「需要辨識元件」一句也沒說是什麼、要去哪裡裝、現在能不能先匯入。

使用者原話(2026-12-24):「匯入文件,請改為選擇目錄或檔案,直接輸入路徑說明不明確,匯入PDF需要OCR 元件說明要更清楚」。同日裁定:兩個匯入頁一起改;元件說明在匯入前與匯入結果都出現。

## What Changes

- 兩個匯入頁的路徑輸入框與「讀取」換成「選擇檔案」「選擇資料夾」,按下後開 Windows 的選擇視窗,選完直接列出清單。檔案可一次選多個,全部預先勾選。
- 選擇視窗由本機的主程式開啟,因為瀏覽器的選檔拿不到完整路徑,而「來源已更新」靠完整路徑比對。
- 開不了視窗的情況(NAS 容器、從別台電腦連進來、非 Windows、視窗開啟失敗)改顯示路徑輸入框,並寫明要填哪一台電腦上的路徑。
- 匯入文件頁:清單有 PDF 而元件不能用時,匯入按鈕旁說明要安裝什麼、多大、可以先匯入,並連到「元件」頁籤。更新、重新下載、環境不支援各有自己的說法。
- 匯入結果:寫出哪幾頁讀不到文字、下一步是什麼,並附同一個連結。
- 選到的資料夾沒有可匯入的檔案時說出來,不再是一片空白。
- **BREAKING**(只影響本專案自己的前端與冒煙腳本):兩個讀取端點的請求由 `path` 改為 `paths`,回應的 `preselect` 由單一值改為清單;文件匯入結果新增 `needs_recognition`,`warning` 不再含元件的附註。

不在範圍:拖放檔案、遞迴子資料夾、設定頁的知識庫位置、匯入知識圖譜頁、從匯入頁直接下載元件(維持只能在「元件」頁籤下載)。推送、打 tag、發版另取得使用者同意。

## Capabilities

### New Capabilities

- `source-picker`:開啟選擇視窗的條件、防止其他網站觸發、一次一個、取消與中斷、起始位置、失敗與路徑輸入框後備。

### Modified Capabilities

- `document-import`:來源可由選擇視窗指定且可多檔;匯入前與匯入結果的辨識元件說明。
- `recording-import`:來源可由選擇視窗指定且可多檔,同一組的多個檔合成一組。
- `app-shell`:兩個匯入頁的說明句;版面需求中關於路徑輸入框與「讀取」的部分。

`component-manager` 與 `pdf-recognition` 的需求不變:下載仍只在「元件」頁籤,清單與檢視頁的短句照舊。

## Impact

- 後端新增:`app/services/source_picker/`(`access.py`、`dialog.py`、`service.py`)、`app/routers/source_picker.py`、`app/schemas/source_picker.py`、`tools/check_source_picker.py` 與測試。
- 後端修改:`services/library/{source_scan,imports}.py`、`services/documents/{doc_scan,doc_imports}.py`、`services/ocr/service.py`(`Availability.action`)、`schemas/{documents,library}.py`、`routers/{__init__,imports,documents}.py`、`__main__.py`(自測、結束時關視窗)、`tests/conftest.py`。
- 前端新增:`components/SourcePicker.vue`、`services/sourcePicker.ts`、`utils/ocrNotice.ts`;修改:兩個匯入頁、`services/{api,documents,http}.ts` 與測試。
- `scripts/smoke_windows.ps1`:讀取端點的請求本體,加一項選擇視窗可用性的檢查。
- 不新增套件、不動資料庫。
