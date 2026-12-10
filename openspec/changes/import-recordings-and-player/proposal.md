# Proposal

## Why

骨架與發版已就緒(階段 1),但知識庫還沒有任何真資料:VoiceTranscribe 產出的 MP3＋潤稿 SRT/TXT 只能在 VoiceTranscribe 裡看。這個 change 是探索文件 §9 的**階段 2**(F1 匯入錄音、F2 播放＋字幕同步、F5 分類),先讓錄音能複製進知識庫、依分類瀏覽、邊聽邊看字幕;階段 3 的索引與出處跳播要接在這一層上。

## What Changes

- **知識庫資料夾**:新增「知識庫位置」(本 change 以環境變數設定,預設在執行期資料目錄下);錄音組複製成 `<知識庫位置>\<分類>\<標題>.audio.mp3 / .polished.srt / .polished.txt`。
- **匯入錄音(F1)**:貼上 VoiceTranscribe 主題資料夾(或其中一個檔案)的路徑,列出可匯入的錄音組與不可匯入的原因;勾選、選分類後複製進知識庫。TXT/SRT 逐行比對文字,對不上就只帶文字、標「沒有時間對應」。錄音日期讀 manifest 的 `started_at`(讀不到用檔案修改時間)、長度讀 manifest 的 `total_duration_s`(沒有就用 SRT 最後一句結束時間)。
- **去重與更新**:記來源路徑與各檔 SHA-256;再次讀取同一資料夾時顯示「已匯入」或「來源已更新」,使用者確認後才覆寫。不定時掃描。
- **分類(F5)**:新增、改名、刪除(還有資料時擋下並說原因)、把項目移到別的分類(＝搬檔,撞名自動加序號,搬到一半失敗回滾)。一份資料只屬一個分類。
- **播放(F2)**:播放頁以 `<audio>` 播放(後端支援 HTTP Range 回 206)、逐句字幕反白並自動捲動、點句跳播、速度、±5 秒、捲離時出現「回到目前位置」、可帶時間參數開啟。
- **刪除項目**:要確認;刪除只動知識庫內的檔案。
- **來源只讀與寫入集中**:VoiceTranscribe 的錄音位置只讀不寫;知識庫所有寫檔都經同一個模組,另有掃描式守門擋住其他模組的寫檔呼叫。
- **BREAKING(僅骨架範例)**:移除骨架的範例資源(`items` 表的 `name` 欄位與 `POST /api/v1/items/`);`/api/v1/items` 改為知識庫項目(只能經匯入產生)。打包冒煙的「建立再讀回」改成建立分類再讀回。
- 前端加入路由:資料頁、匯入頁、播放頁。問答與設定頁留給階段 3。

## Capabilities

### New Capabilities

- `kb-library`:知識庫資料夾的位置與檔案配置、項目清單與篩選、移動項目到別的分類、刪除項目、多檔作業失敗回滾、知識庫寫入不離開知識庫位置。
- `kb-categories`:分類的新增、改名、刪除與名稱規則;分類與資料夾一對一。
- `recording-import`:從 VoiceTranscribe 主題資料夾辨識錄音組、判斷可否匯入、TXT/SRT 對齊與編碼、錄音日期與長度、去重與「來源已更新」的覆寫更新、來源只讀。
- `recording-player`:錄音串流(Range)、字幕資料、播放頁的字幕同步與播放控制、帶時間參數開啟。

### Modified Capabilities

(無:`openspec/specs/` 目前沒有任何主規格。)

## Impact

- 後端:`app/models`、`app/schemas`、`app/routers`(`categories`、`items`、`imports`)、`app/services/library/`(新)、`app/config.py`(新鍵 `KB_DIR`)、`alembic/versions/0002_*`(移除範例表、建立分類／項目／項目檔案)、`__main__.py`(啟動時回復中斷的檔案作業)。
- 前端:新增依賴 `vue-router`;`src/services/`、`src/stores/`、`src/utils/`、`src/views/`、`src/components/` 大幅新增;移除骨架範例畫面與 `stores/items.ts`。
- 腳本:`scripts/smoke_windows.ps1` 的 Server 階段改為建立分類再讀回(退出碼與標籤不變)。
- 設定:`backend/.env.example` 新增 `PKB_KB_DIR`;`.gitignore` 忽略開發模式預設的知識庫資料夾。
- 不動:VoiceTranscribe 的任何檔案(只讀)、發版 workflow、版號流。
