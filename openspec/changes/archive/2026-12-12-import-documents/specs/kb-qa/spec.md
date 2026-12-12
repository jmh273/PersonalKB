# Spec Delta

## Purpose

讓問答的出處也能指到文件的頁碼、章節或行號,點了開到那裡;本 delta 只追加文件相關的需求(本 capability 由 change `index-and-qa` 新增)。

## ADDED Requirements

### Requirement: 依據帳帶文件位置
交給 Gemini 的依據帳中,文件段落 SHALL 附上它的位置:PDF 的頁碼、`.docx` 的標題路徑、`.txt` 的行號範圍、`.md` 的標題路徑與行號範圍。

#### Scenario: PDF 段落
- **WHEN** 依據帳的 `S2` 是某 PDF 第 7 頁的段落
- **THEN** 提示內容中 `S2` 那段標有第 7 頁

### Requirement: 文件出處的顯示與開啟
出處清單上的文件 SHALL 顯示標題、位置(PDF「第 N 頁」;`.docx` 的標題路徑,空時不顯示;`.txt`「第 a–b 行」;`.md` 的標題路徑與行號)與摘錄,不顯示時間。點 PDF 出處 SHALL 在新分頁以瀏覽器內建檢視器開啟原檔並帶 `#page=<頁碼>`;點 `.docx`/`.txt`/`.md` 出處 SHALL 開啟該文件的檢視頁並反白、捲到該段的起訖行。

#### Scenario: PDF 出處
- **WHEN** 出處是某 PDF 第 7 頁的段落,使用者點它
- **THEN** 新分頁開啟該 PDF 原檔,網址帶 `#page=7`

#### Scenario: txt 出處
- **WHEN** 出處是某 `.txt` 第 12～18 行的段落,使用者點它
- **THEN** 開啟該文件的檢視頁,第 12～18 行反白

#### Scenario: 混合出處
- **WHEN** 回答引用一筆錄音段落與一筆 PDF 段落
- **THEN** 錄音出處顯示時間並開播放頁,PDF 出處顯示頁碼並開原檔
