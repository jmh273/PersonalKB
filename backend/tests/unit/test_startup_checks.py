from pathlib import Path

from app.startup_checks import (
    NOT_A_MOUNT_MARKER,
    SKIP_MOUNT_CHECK_ENV,
    check_database_location,
    check_server_data_dir,
)
from app.version import DATA_DIR_ENV


def _env(path: Path, **extra: str) -> dict[str, str]:
    return {DATA_DIR_ENV: str(path), **extra}


def test_mounted_writable_directory_passes(tmp_path: Path) -> None:
    assert check_server_data_dir(_env(tmp_path), is_mount=lambda _p: True) == []


def test_missing_mount_is_refused_with_the_marker(tmp_path: Path) -> None:
    problems = check_server_data_dir(_env(tmp_path), is_mount=lambda _p: False)
    assert len(problems) == 1
    assert NOT_A_MOUNT_MARKER in problems[0]


def test_escape_hatch_skips_only_the_mount_check(tmp_path: Path) -> None:
    env = _env(tmp_path, **{SKIP_MOUNT_CHECK_ENV: "1"})
    assert check_server_data_dir(env, is_mount=lambda _p: False) == []
    # 對照:逃生口不放行「目錄不存在」。
    env_missing = _env(tmp_path / "nope", **{SKIP_MOUNT_CHECK_ENV: "1"})
    assert check_server_data_dir(env_missing, is_mount=lambda _p: False)


def test_unset_or_relative_data_dir_is_refused() -> None:
    assert check_server_data_dir({}, is_mount=lambda _p: True)
    assert check_server_data_dir({DATA_DIR_ENV: "relative/dir"}, is_mount=lambda _p: True)


def test_database_outside_data_dir_is_refused(tmp_path: Path) -> None:
    env = _env(tmp_path)
    inside = "sqlite+aiosqlite:///" + (tmp_path / "x.db").as_posix()
    outside = "sqlite+aiosqlite:///" + (tmp_path.parent / "elsewhere.db").as_posix()
    assert check_database_location(inside, env) == []
    assert check_database_location(outside, env)
    assert check_database_location("sqlite+aiosqlite:///relative.db", env)
