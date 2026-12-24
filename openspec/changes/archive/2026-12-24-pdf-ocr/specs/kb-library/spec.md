# kb-library Specification Delta

## ADDED Requirements

### Requirement: 備份範圍
隨附說明檔 SHALL 寫明:完整備份需要知識庫資料夾與資料庫檔兩者;PDF 的辨識結果與修正過的文字存在資料庫,只複製知識庫資料夾不會帶走它們。備份步驟 SHALL 要求先關閉程式。

#### Scenario: 查看說明
- **WHEN** 使用者閱讀隨附說明檔的備份段落
- **THEN** 看到要複製的知識庫資料夾與資料庫檔名,以及修正過的文字存在資料庫

#### Scenario: 兩者一起還原
- **WHEN** 關閉程式後把知識庫資料夾與資料庫檔複製到另一個安裝位置並啟動
- **THEN** 修正過的 PDF 文字仍在
