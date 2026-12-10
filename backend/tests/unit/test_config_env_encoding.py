"""帶 BOM 的 .env 不得污染第一個鍵。

Windows 的記事本與 PowerShell Set-Content -Encoding utf8 存出來的 .env 常帶 BOM;
以 utf-8 讀的天真讀法會讓第一個變數名變成「BOM + 名稱」,該設定靜默不生效 —— 而且恰好是檔案的第一行。
設定類別 MUST 以容忍 BOM 的編碼讀 .env(app/config.py 的 env_file_encoding)。

⚠️ 觀察:較新版本的 dotenv 解析器對 utf-8 讀進來的 BOM 也能容忍,所以「改回 utf-8 這條測試會紅」並不成立;
這條測試守的是「帶 BOM 的檔讀得到第一個鍵」這個結果,不是編碼設定的字面。你要自己量一次(換版本後重量)。
"""

from pathlib import Path

import pytest

from app.config import Settings

BOM = b"\xef\xbb\xbf"


def _write_env(path: Path) -> Path:
    env_file = path / ".env"
    env_file.write_bytes(BOM + b"PKB_PORT=9123\n")
    return env_file


def test_first_key_of_a_bom_file_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PKB_PORT", raising=False)
    env_file = _write_env(tmp_path)
    settings = Settings(_env_file=env_file)  # type: ignore[call-arg]
    assert settings.PORT == "9123"


def test_the_fixture_really_has_a_bom_that_naive_decoding_keeps(tmp_path: Path) -> None:
    # 對照:證明上一條測試的輸入確實帶 BOM,而天真的 utf-8 讀法會把 BOM 留在第一個鍵的前面。
    env_file = _write_env(tmp_path)
    assert env_file.read_bytes().startswith(BOM)
    first_line = env_file.read_text(encoding="utf-8").splitlines()[0]
    assert first_line.startswith("﻿")
    assert env_file.read_text(encoding="utf-8-sig").splitlines()[0].startswith("PKB_")
