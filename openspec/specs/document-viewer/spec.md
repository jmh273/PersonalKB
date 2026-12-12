# document-viewer Specification

## Purpose

讓文件項目能被打開來看:PDF 交給瀏覽器內建檢視器並開到指定頁,`.docx`、`.txt`、`.md` 以檢視頁顯示抽出的文字,並能反白、捲到問答出處指到的那幾行。

## Requirements

### Requirement: PDF 原檔以內建檢視器開啟
系統 SHALL 提供文件項目的 PDF 原檔,以內嵌方式(不是下載)回應、內容類型為 PDF,並支援 HTTP Range。非 PDF 的文件與錄音項目 SHALL 回「找不到」並說明這筆沒有可開啟的 PDF 原檔;原檔不在知識庫內時 SHALL 回「找不到」並說明檔名。開啟 PDF 的連結 SHALL 在新分頁開啟,要指到某頁時 SHALL 在網址加上 `#page=<頁碼>`。

#### Scenario: 開啟原檔
- **WHEN** 瀏覽器請求一筆 PDF 文件的原檔
- **THEN** 回應的內容類型為 PDF、處置方式為內嵌,本體與知識庫內的檔逐位元組相同

#### Scenario: Range
- **WHEN** 請求帶 `Range: bytes=0-99`
- **THEN** 回應 206,本體為檔案前 100 位元組

#### Scenario: 不是 PDF
- **WHEN** 請求一筆 `.docx` 文件的原檔
- **THEN** 回「找不到」,原因說明這筆沒有可開啟的 PDF 原檔

### Requirement: 文件檢視頁
文件項目 SHALL 有檢視頁,逐行顯示抽出的文字(保留空行,行的順序與編號與切段時相同);標題行與一般行有區別;PDF 在換頁處標示頁碼,並提供開啟原檔的連結。從資料頁點文件標題 SHALL 開啟檢視頁;以錄音項目開啟檢視頁時 SHALL 轉到播放頁,以文件項目開啟播放頁時 SHALL 轉到檢視頁。原檔無法抽出文字時,檢視頁 SHALL 顯示原因。

#### Scenario: 點文件標題
- **WHEN** 使用者在資料頁點一筆 `.docx` 文件的標題
- **THEN** 開啟這筆的檢視頁,顯示抽出的段落與表格列

#### Scenario: PDF 頁碼分隔
- **WHEN** 開啟一份三頁 PDF 的檢視頁
- **THEN** 第 2、3 頁的文字之前各有頁碼標示,並有開啟原檔的連結

#### Scenario: 播放頁收到文件
- **WHEN** 使用者以文件項目的編號開啟播放頁
- **THEN** 轉到這筆的檢視頁

### Requirement: 檢視頁反白指定行
檢視頁 SHALL 接受起訖行號參數;參數合法(正整數、起不大於訖、起不超過總行數)時 SHALL 反白這些行並捲到第一行;不合法或缺少時 SHALL 不反白、停在頂端,MUST NOT 顯示錯誤。

#### Scenario: 帶行號開啟
- **WHEN** 以起 12、訖 18 開啟一份 40 行的 `.txt` 的檢視頁
- **THEN** 第 12～18 行反白,畫面捲到第 12 行

#### Scenario: 不合法的行號
- **WHEN** 以起 `abc` 開啟檢視頁
- **THEN** 沒有反白、停在頂端,沒有錯誤訊息
