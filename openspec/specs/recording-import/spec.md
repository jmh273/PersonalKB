# recording-import Specification

## Purpose

把 VoiceTranscribe 產出的錄音組(MP3＋潤稿 SRT/TXT)以「複製一份」的方式匯入知識庫,並在匯入時驗證文字與時間的對應、記下來源與雜湊,讓重新潤稿後的來源能由使用者決定是否更新;VoiceTranscribe 的錄音位置永遠只讀。

## Requirements

### Requirement: 讀取來源路徑
使用者 SHALL 以選擇視窗指定來源:主題資料夾,或同一個資料夾中的一個或多個檔案(此時以檔案所在資料夾為來源,並預先勾選這些檔案所屬、可匯入的每一組;同一組的多個檔案只算一組);選擇視窗不可用時 SHALL 以路徑輸入框指定一個檔案或資料夾(見 `source-picker`)。輸入的路徑前後的空白與成對的雙引號 SHALL 被去除。路徑不存在、不是資料夾或檔案、位於知識庫位置之內、包含知識庫位置,或檔案分屬不同資料夾時,SHALL 拒絕並說明原因。資料夾裡沒有任何錄音組時 SHALL 說明。

#### Scenario: 貼上帶引號的資料夾路徑
- **WHEN** 使用者貼上 `"D:\錄音\會議"`
- **THEN** 系統讀取資料夾 `D:\錄音\會議` 並列出錄音組

#### Scenario: 貼上檔案路徑
- **WHEN** 使用者貼上 `D:\錄音\會議\週會.polished.txt`
- **THEN** 系統列出 `D:\錄音\會議` 的錄音組,且「週會」預先勾選

#### Scenario: 來源在知識庫內
- **WHEN** 使用者貼上知識庫位置下的某個分類資料夾
- **THEN** 系統拒絕,原因指出不能從知識庫本身匯入

#### Scenario: 選同一組的多個檔案
- **WHEN** 使用者在選擇視窗選了 `週會.audio.mp3`、`週會.polished.srt`、`週會.polished.txt`
- **THEN** 清單上「週會」是一組且已勾選,匯入時只匯入一次

#### Scenario: 選兩組的檔案
- **WHEN** 使用者選了 `週會.audio.mp3` 與 `訪談.polished.txt`,兩組都可匯入
- **THEN** 「週會」與「訪談」都預先勾選,同資料夾的其他組沒有勾選

#### Scenario: 資料夾裡沒有錄音
- **WHEN** 使用者選了沒有任何錄音組的資料夾
- **THEN** 顯示「這個資料夾裡沒有錄音(不含子資料夾)」

### Requirement: 辨識錄音組
系統 SHALL 只看來源資料夾第一層(不遞迴),以檔名後綴 `.audio.mp3`、`.polished.srt`、`.polished.txt` 把同前綴的檔案歸成一組(比對不分大小寫)。未潤稿的 `<前綴>.srt`、`<前綴>.txt` 與 `transcript.*.json` 等其他檔案 MUST NOT 被匯入。前綴延伸出的另一組(例:前綴 `X.polished` 有自己的 MP3 或身分檔 `X.polished.manifest.json`、`.edit.json`、`.import.json`)的檔案 MUST NOT 被歸給 `X`。

#### Scenario: 只看潤稿版
- **WHEN** 資料夾有 `週會.audio.mp3`、`週會.srt`、`週會.txt`、`週會.polished.srt`、`週會.polished.txt`、`週會.transcript.raw.json`
- **THEN** 「週會」這組只包含 MP3、潤稿 SRT、潤稿 TXT

#### Scenario: 前綴延伸的另一組
- **WHEN** 資料夾有 `X.audio.mp3`、`X.polished.audio.mp3`、`X.polished.txt`(後者是前綴 `X.polished` 的未潤稿 TXT)
- **THEN** `X.polished.txt` 不被當成 `X` 的潤稿 TXT

### Requirement: 可否匯入的判定
一組 SHALL 在有 MP3 且有可解碼的潤稿 TXT 時才可匯入;SRT 可有可無。不可匯入的組 SHALL 仍列出並以短句說明原因:只有文字沒有 MP3 →「沒有 MP3」(留給文件匯入);有 MP3 沒有潤稿 TXT →「沒有潤稿 TXT」;同前綴有 `.audio.mp3.part` 或這三個角色檔的 `.tmp` →「VoiceTranscribe 還在處理」;TXT 無法解碼 →「潤稿 TXT 的文字編碼無法辨識」。

#### Scenario: 只有 MP3 與 TXT
- **WHEN** 一組只有 `.audio.mp3` 與 `.polished.txt`
- **THEN** 這組可匯入,匯入後標「沒有時間對應」

#### Scenario: 只有 TXT
- **WHEN** 一組只有 `.polished.txt`
- **THEN** 這組列為不可匯入,原因是「沒有 MP3」

#### Scenario: 還在處理
- **WHEN** 一組有 `.audio.mp3.part`
- **THEN** 這組列為不可匯入,原因是「VoiceTranscribe 還在處理」

### Requirement: TXT 與 SRT 逐行對齊
系統 SHALL 在匯入與更新時驗證潤稿 TXT 與潤稿 SRT 一對一:TXT 去頭尾空白後的非空行,與 SRT 各區塊(多行文字以一個半形空白連接、去頭尾空白)的文字,行數相同且逐行文字完全相同才算對齊。行數相同但任一行不同、行數不同、沒有 SRT、SRT 無法解析時,SHALL 判為沒有時間對應:照常匯入文字、不帶時間、項目標「沒有時間對應」,MUST NOT 依位置硬配時間。

#### Scenario: 正常一對一
- **WHEN** TXT 為「甲」「乙」兩行,SRT 兩個區塊文字為「甲」「乙」
- **THEN** 判為對齊,項目不標「沒有時間對應」

#### Scenario: 行數相同但某行不同
- **WHEN** TXT 為「甲」「乙」,SRT 區塊文字為「甲」「丙」
- **THEN** 判為沒有時間對應

#### Scenario: 行數不同
- **WHEN** TXT 為「甲」「乙」「丙」,SRT 只有「甲」「乙」兩個區塊
- **THEN** 判為沒有時間對應

#### Scenario: 只有 TXT
- **WHEN** 一組沒有潤稿 SRT
- **THEN** 判為沒有時間對應,TXT 照常匯入

### Requirement: 文字編碼判斷
TXT 與 SRT SHALL 依序嘗試:UTF-8(有無 BOM 皆可)→ 有 BOM 的 UTF-16 → Big5(cp950),以嚴格模式解碼,MUST NOT 以替代字元硬讀;解出的文字含 NUL 字元視為失敗。全部失敗時 SHALL 回報「文字編碼無法辨識」。

#### Scenario: cp950 檔
- **WHEN** TXT 是 cp950 編碼的「會議紀錄」
- **THEN** 解出「會議紀錄」

#### Scenario: 無法辨識
- **WHEN** TXT 的位元組在三種編碼下都無法嚴格解碼
- **THEN** 回報文字編碼無法辨識,不產生含替代字元的文字

#### Scenario: 沒有 BOM 的 UTF-16
- **WHEN** TXT 是不帶 BOM 的 UTF-16LE 英數文字(解成 UTF-8 會含 NUL)
- **THEN** 回報文字編碼無法辨識

### Requirement: SRT 解析
SRT SHALL 接受有無 BOM、CRLF 或 LF 換行、毫秒分隔為逗號或句點的時間行(`HH:MM:SS,mmm --> HH:MM:SS,mmm`),區塊編號行可有可無;文字為空的區塊略過;結束早於開始時以開始時間為結束。任一區塊沒有合法時間行時,整份 SHALL 判為無法解析。

#### Scenario: BOM 與 CRLF 與逗號
- **WHEN** 內容為 BOM 加上 `1\r\n00:00:01,000 --> 00:00:02,500\r\n你好\r\n\r\n`
- **THEN** 得到一個區塊:開始 1000 毫秒、結束 2500 毫秒、文字「你好」

#### Scenario: 句點毫秒與 LF
- **WHEN** 內容為 `1\n00:01:02.300 --> 00:01:04.000\n世界\n`
- **THEN** 得到一個區塊:開始 62300 毫秒、結束 64000 毫秒、文字「世界」

#### Scenario: 缺時間行
- **WHEN** 第二個區塊沒有時間行
- **THEN** 整份判為無法解析

### Requirement: 錄音日期
錄音日期 SHALL 取同前綴 `<前綴>.manifest.json` 的 `started_at`;manifest 不存在、無法讀取或該值不是合法日期時間時,SHALL 改用來源 MP3 的檔案修改時間。

#### Scenario: 有 manifest
- **WHEN** manifest 的 `started_at` 為 `2026-11-30T14:05:09`
- **THEN** 錄音日期是 2026-11-30 14:05:09

#### Scenario: 沒有 manifest
- **WHEN** 這組沒有 manifest
- **THEN** 錄音日期等於來源 MP3 的修改時間

### Requirement: 錄音長度
錄音長度 SHALL 取 manifest 的 `total_duration_s`;沒有時取 SRT 最後一個區塊的結束時間(SRT 可解析時,不論是否與 TXT 對齊);都沒有時長度為未知,畫面不顯示。

#### Scenario: 只有 SRT
- **WHEN** 沒有 manifest,SRT 最後一個區塊結束於 00:42:10,500
- **THEN** 長度為 2530.5 秒

### Requirement: 匯入到分類
使用者 SHALL 勾選可匯入的組並選擇一個既有分類後匯入;匯入畫面 MUST NOT 提供新增分類,分類選擇處 SHALL 以小字提示「要新增分類請到設定」,其中「設定」連到 `/settings?tab=categories`。還沒有任何分類時,匯入按鈕 SHALL 停用,提示同上。每組 SHALL 獨立完成或獨立失敗:一組失敗時該組不留下任何檔案與紀錄、其餘組照常匯入,結果逐組列出。目標分類已有同標題時 SHALL 自動加「 (2)」等序號。複製後的檔案 SHALL 保留來源的修改時間。

#### Scenario: 部分失敗
- **WHEN** 勾選三組匯入,第二組複製時失敗
- **THEN** 第一、三組匯入成功;第二組在分類資料夾內沒有任何檔案、清單上沒有它,結果列出第二組的失敗原因

#### Scenario: 未選分類
- **WHEN** 使用者沒有選分類就按匯入
- **THEN** 不送出匯入,畫面要求選分類

#### Scenario: 只能選既有分類
- **WHEN** 使用者讀取錄音資料夾後查看分類選擇處
- **THEN** 有既有分類的下拉選單與「要新增分類請到設定」提示,沒有新增分類的輸入框;點「設定」進入 `/settings?tab=categories`

#### Scenario: 還沒有任何分類
- **WHEN** 知識庫沒有任何分類,使用者讀取錄音資料夾並勾選一組
- **THEN** 匯入按鈕停用,分類選擇處顯示「要新增分類請到設定」提示連結,沒有送出任何匯入或新增分類的請求

### Requirement: 已匯入與來源已更新
每筆匯入 SHALL 記下來源資料夾、前綴與各檔的 SHA-256。讀取來源資料夾時,已匯入的組 SHALL 依目前來源檔重新比對:檔案組成與每檔雜湊都相同 →「已匯入」,不可再勾選;任一不同(含新增或少了 SRT)→「來源已更新」,並在資料頁該項目上標「來源已更新」。系統 MUST NOT 定時或在背景自動掃描來源。

#### Scenario: 內容相同
- **WHEN** 匯入後未改動來源,再讀取同一資料夾
- **THEN** 該組顯示「已匯入」,不能勾選

#### Scenario: 重新潤稿過
- **WHEN** 匯入後來源的潤稿 TXT 內容被改,再讀取同一資料夾
- **THEN** 該組顯示「來源已更新」,資料頁該項目也出現「來源已更新」

#### Scenario: 不讀取就不比對
- **WHEN** 來源被改,但使用者沒有打開匯入畫面讀取那個資料夾
- **THEN** 項目不出現「來源已更新」

### Requirement: 覆寫更新
標為「來源已更新」的項目 SHALL 提供「更新」;按下後 MUST 先經使用者確認,確認後以來源目前的檔案覆寫知識庫內這組檔案(來源少了的角色檔一併移除),重新判定時間對應、日期、長度並更新雜湊;標題與分類不變。更新失敗時 SHALL 保留更新前的檔案與紀錄。

#### Scenario: 確認更新
- **WHEN** 使用者對「來源已更新」的項目按更新並確認
- **THEN** 知識庫內的 TXT 與來源新內容相同,「來源已更新」標記消失,再讀取來源資料夾時該組顯示「已匯入」

#### Scenario: 取消
- **WHEN** 使用者在確認時取消
- **THEN** 不送出更新,知識庫內檔案不變

#### Scenario: 更新中失敗
- **WHEN** 覆寫到第二個檔時失敗
- **THEN** 知識庫內三個檔都是更新前的內容,項目仍標「來源已更新」,原因含失敗的檔名

### Requirement: 來源只讀
讀取、匯入、更新、移動、刪除等任何作業 MUST NOT 在來源資料夾建立、修改、改名或刪除任何檔案,也 MUST NOT 改變來源檔案的修改時間。

#### Scenario: 全流程後來源不變
- **WHEN** 對一個來源資料夾依序讀取、匯入、改來源後更新、移動項目、刪除項目
- **THEN** 來源資料夾的檔名清單、每檔內容與修改時間,與「改來源」那一步之後的狀態完全相同
