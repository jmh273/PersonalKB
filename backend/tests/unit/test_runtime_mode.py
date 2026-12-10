import pytest

from app.runtime_mode import InvalidModeError, Mode, parse_mode


@pytest.mark.parametrize("raw", [None, "", "   "])
def test_empty_means_desktop(raw: str | None) -> None:
    assert parse_mode(raw) is Mode.DESKTOP


@pytest.mark.parametrize("raw", ["server", "SERVER", "  Server "])
def test_server_is_recognized_case_insensitively(raw: str) -> None:
    assert parse_mode(raw) is Mode.SERVER


@pytest.mark.parametrize("raw", ["serv", "servers", "desktop2", "tile-workstation"])
def test_unrecognized_value_is_rejected_not_defaulted(raw: str) -> None:
    # 打錯字回落成任何一個模式,都是「畫面正常而資料走錯地方」。
    with pytest.raises(InvalidModeError):
        parse_mode(raw)
