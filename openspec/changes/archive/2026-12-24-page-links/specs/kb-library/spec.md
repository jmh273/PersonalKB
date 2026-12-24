# kb-library Specification Delta

## ADDED Requirements

### Requirement: 頁次連結的備份
錄音與 PDF 的連結、頁次、分界與位移 SHALL 存在資料庫,MUST NOT 寫入知識庫資料夾。隨附說明檔的備份段落 SHALL 寫明這些要連同資料庫檔一起複製。

#### Scenario: 兩者一起還原
- **WHEN** 關閉程式後把知識庫資料夾與資料庫檔複製到另一個安裝位置並啟動
- **THEN** 錄音的講義連結與修正過的頁次仍在

## MODIFIED Requirements

### Requirement: 刪除項目
刪除項目 MUST 經使用者確認;確認後 SHALL 移除資料庫紀錄與知識庫內這組檔案。要刪除的 PDF 有錄音連到它時,確認內容 SHALL 寫明幾筆錄音的頁次連結會一起移除。來源檔案 MUST NOT 受影響。這組檔案任何一個無法移開(例如正在播放而被占用)時,SHALL 保留項目與全部檔案並說明原因。

#### Scenario: 確認刪除
- **WHEN** 使用者在項目選單按刪除並確認
- **THEN** 項目從清單消失,分類資料夾內不再有它的檔案,來源資料夾的檔案不變

#### Scenario: 取消
- **WHEN** 使用者在確認時取消
- **THEN** 不送出刪除,項目與檔案都在

#### Scenario: 檔案被占用
- **WHEN** 刪除時這組的 MP3 無法移開
- **THEN** 項目仍在清單、三個檔都在原位,原因含 MP3 的檔名

#### Scenario: 刪除有連結的 PDF
- **WHEN** 兩筆錄音連到「講義」,使用者在資料頁或檢視頁按刪除
- **THEN** 確認內容含「講義」與「2 筆錄音的頁次連結會一起移除」

#### Scenario: 刪除沒有連結的項目
- **WHEN** 沒有錄音連到要刪除的項目
- **THEN** 確認內容只有標題,與原本相同

#### Scenario: 刪除失敗時連結不變
- **WHEN** 有連結的 PDF 因檔案被占用而刪除失敗
- **THEN** 錄音的連結與頁次都不變
