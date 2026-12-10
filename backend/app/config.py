from pydantic_settings import BaseSettings, SettingsConfigDict

from app.version import runtime_path

DATABASE_FILE_NAME = "personalkb.db"


def default_database_url() -> str:
    return "sqlite+aiosqlite:///" + runtime_path(DATABASE_FILE_NAME).as_posix()


class Settings(BaseSettings):
    """所有欄位的環境變數名稱 = 前綴 + 欄位名(例如前綴加上 PORT)。

    ⚠️ 欄位一律宣告成 str,不用 int / 列舉 / URL 型別:settings 是模組層級單例,
    型別驗證錯誤會在 import app.config 當下丟 ValidationError,連帶整個 app 匯入失敗 ——
    使用者 .env 打錯一個字,程式就完全打不開。改由進入點的解析函式「設錯就回落預設或明確拒絕」。
    """

    model_config = SettingsConfigDict(
        env_file=runtime_path(".env"),
        # utf-8-sig:Windows(記事本、PowerShell Set-Content -Encoding utf8)存的 .env 常帶 BOM;
        # 用 utf-8 會讓第一個變數名被 BOM 污染而讀不到。utf-8-sig 無 BOM 時行為與 utf-8 相同。
        env_file_encoding="utf-8-sig",
        env_prefix="PKB_",
        extra="ignore",
    )

    DATABASE_URL: str = default_database_url()
    # 監聽埠的覆寫值,空字串代表用進入點的預設埠。
    PORT: str = ""
    # 執行模式:空 = desktop;無法辨識的值拒絕啟動(見 runtime_mode)。
    MODE: str = ""
    # 監聽位址:空 = 127.0.0.1。
    HOST: str = ""
    # server 模式的 Host 標頭允許清單(逗號分隔;`*` = 不限制)。空 = 只允許 localhost 與 127.0.0.1。
    ALLOWED_HOSTS: str = ""
    CORS_ORIGINS: str = "http://localhost:5173"
    # 知識庫位置:空 = 執行期資料目錄下的 KnowledgeBase;其他值必須是完整路徑(見 kb_location)。
    KB_DIR: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


settings = Settings()
