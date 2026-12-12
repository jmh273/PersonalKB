# concept-graph-format Specification

## Purpose

定義 PersonalKB 自己的概念圖檔格式(版本 1)與驗證規則,並提供把 graphify 的輸出轉成此格式、以與切分時相同的規則重算出處行號的轉換與切分工具,讓在作者電腦建好的圖譜能交給沒有金鑰的人使用。

## Requirements

### Requirement: 格式識別與版本
概念圖檔 SHALL 是 UTF-8(可帶 BOM)的 JSON 物件,`format` 為 `pkb-concept-graph`、`version` 為整數 1。`format` 不符或不是 JSON 物件時 SHALL 拒絕並說明這不是概念圖檔;`version` 是其他整數時 SHALL 拒絕,原因含檔案的版本與「只支援版本 1」。

#### Scenario: 版本 2
- **WHEN** 匯入 `version` 為 2、其餘合格的檔案
- **THEN** 拒絕,原因指出這個概念圖是版本 2、只支援版本 1

#### Scenario: 不是概念圖檔
- **WHEN** 匯入內容為 graphify 原始 `graph.json` 的檔案
- **THEN** 拒絕,原因指出這不是概念圖檔

### Requirement: 概念、關係與群組的結構
概念圖 SHALL 至少有一個概念;每個概念的 `id` 非空且唯一、`label` 非空,`topic`、`note`、`aliases`(字串陣列)可省略。每條關係的 `from`、`to` SHALL 是兩個不同且存在的概念,`type` 為小寫英數與底線組成的字串,`confidence` 為 `extracted`、`inferred`、`ambiguous` 之一(省略視為 `extracted`)。群組可省略,其成員 SHALL 都是存在的概念。任何一條不符 SHALL 整份拒絕,原因指出第幾筆、哪個欄位。

#### Scenario: 關係指向不存在的概念
- **WHEN** 關係第 12 筆的 `to` 是檔案中不存在的 `tcm_x`
- **THEN** 整份拒絕,原因含「關係第 12 筆」與 `tcm_x`

#### Scenario: 概念 id 重複
- **WHEN** 兩個概念的 `id` 都是 `a`
- **THEN** 整份拒絕,原因指出重複的 id `a`

#### Scenario: 未知的關係種類
- **WHEN** 一條關係的 `type` 是 `prevents`,其餘合格
- **THEN** 接受

### Requirement: 出處以來源檔名與行號範圍表示
每個概念與關係 SHALL 可帶零到多筆出處;每筆出處指向 `sources` 中的一個來源,帶 `line_from`、`line_to`(正整數、起不大於訖)與可省略的 `anchor_line`(落在起訖之間)。來源 SHALL 有唯一的 `id` 與只含檔名(不含路徑分隔字元)的 `file`,`sha256` 可省略、有則為 64 位十六進位。行號 SHALL 以 CRLF、CR、LF 分行、從 1 起算、空行也算一行。

#### Scenario: 出處指向不存在的來源
- **WHEN** 某概念的出處 `source` 是 `s9`,而 `sources` 沒有 `s9`
- **THEN** 整份拒絕,原因指出 `s9`

#### Scenario: 起大於訖
- **WHEN** 出處的 `line_from` 為 20、`line_to` 為 10
- **THEN** 整份拒絕,原因指出該筆出處的行號範圍不合法

#### Scenario: 來源檔名含路徑
- **WHEN** 來源的 `file` 是 `D:\錄音\a.polished.txt`
- **THEN** 整份拒絕,原因指出來源只能是檔名

### Requirement: 未知欄位與同義詞欄位
同一版本內,檔案中未列在格式裡的欄位 SHALL 被忽略而不造成拒絕。概念的 `aliases` 是保留給日後同義詞合併的欄位:本版 SHALL 接受並保存在檔案中,但 MUST NOT 顯示、MUST NOT 用來合併概念或比對搜尋。

#### Scenario: 多出的欄位
- **WHEN** 概念帶有格式未定義的欄位 `color`
- **THEN** 接受,顯示時不受影響

#### Scenario: aliases 不參與搜尋
- **WHEN** 概念「腹動悸」的 `aliases` 含「臍悸」,使用者在概念圖頁搜尋「臍悸」
- **THEN** 清單顯示沒有符合的概念

### Requirement: 切分工具與既有切分規則一致
repo 內 SHALL 有一支只用 Python 標準庫的切分工具:依「名稱對照」把來源資料夾第一層的每個文字檔以 UTF-8(可帶 BOM)解碼、逐行累積,加入下一行會使目前段超過字數上限(預設 10000 字)且目前段非空時另起一段,輸出 `<短名>-<兩位數段號>.txt`,內容為兩行標頭(含指定的標題、短名、段號與總段數)加上該段原文;標題相同時與試做時使用的切分腳本逐位元組相同。

#### Scenario: 剛好超過上限
- **WHEN** 上限為 10 字,原檔三行各 4 字(含換行)
- **THEN** 切成兩段:第 1 段含前兩行、第 2 段含第三行

#### Scenario: 單行超過上限
- **WHEN** 上限為 10 字,原檔第一行就有 15 字
- **THEN** 第一行單獨成為第 1 段,不被截斷

#### Scenario: 名稱對照對不到
- **WHEN** 名稱對照中的某個短名在來源資料夾找不到、或對到兩個檔
- **THEN** 工具以非零結束碼結束並說明是哪個短名,不產生任何輸出檔

### Requirement: 轉換工具把 graphify 輸出轉成概念圖檔
repo 內 SHALL 有一支只用 Python 標準庫的轉換工具:讀 graphify 的 `graph.json`、原檔資料夾與名稱對照,依切分規則重算每個切分小檔在原檔中的起訖行號,輸出符合版本 1 的概念圖檔。每個用到的原檔 SHALL 成為一個來源,`file` 為原檔檔名、`sha256` 為原檔位元組的 SHA-256。輸出 SHALL 通過產品的匯入驗證。

#### Scenario: 第 3 段的行號
- **WHEN** 原檔 `A.polished.txt` 依上限切成三段,第 3 段是原檔第 41～60 行,某概念的 `source_file` 是 `A短名-03.txt`
- **THEN** 該概念的出處指向來源 `A.polished.txt`,`line_from` 為 41、`line_to` 為 60

#### Scenario: 原檔含其他分行字元
- **WHEN** 原檔某一行中間有 U+2028 字元
- **THEN** 轉出的行號仍以 CRLF、CR、LF 分行計算,與文件檢視頁的行號一致

#### Scenario: 段號超出
- **WHEN** 某概念的 `source_file` 是 `A短名-09.txt`,而 A 只切成三段
- **THEN** 工具以非零結束碼結束,說明是哪個 `source_file`,不產生輸出檔

### Requirement: 轉換時清理 graphify 的雜訊
轉換工具 SHALL 把社群名稱轉為 `topic`、說明轉為 `note`、信心轉為小寫;丟棄自我迴圈與端點不存在的關係;群組讀頂層 `hyperedges`(沒有時讀 `graph.hyperedges`)並依 id 去重,移除不存在的成員、丟棄剩不到 2 個成員的群組;`source_file` 無法解析的概念或關係保留但不帶出處。結束時 SHALL 印出概念、關係、群組數與丟棄、警告的筆數。

#### Scenario: 重複的群組
- **WHEN** `graph.json` 的頂層與 `graph.hyperedges` 都有 id 為 `g1` 的群組
- **THEN** 輸出只有一個 `g1`

#### Scenario: 自我迴圈
- **WHEN** 有一條關係的兩端是同一個概念
- **THEN** 輸出不含這條關係,摘要的丟棄數含它

### Requirement: 轉換時找出段內的定位行
轉換工具 SHALL 為每筆出處找定位行:概念取段內第一個含其標籤原字串的行;關係取段內第一個同時含兩端標籤的行;找不到時省略 `anchor_line`。起訖行號 MUST NOT 因定位行而改變。

#### Scenario: 標籤在段內
- **WHEN** 概念「腹動悸」的出處是第 401～652 行,第 433 行是段內第一個含「腹動悸」的行
- **THEN** 出處的 `anchor_line` 為 433,`line_from`、`line_to` 仍為 401、652

#### Scenario: 標籤不在段內
- **WHEN** 段內沒有任何一行含該概念的標籤
- **THEN** 出處沒有 `anchor_line`
