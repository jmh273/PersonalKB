"""元件發佈守門:tag 必須是 `ocr-v<正整數>` 且等於原始碼裡的 `COMPONENT_VERSION`(design D11、D13)。

用法(只用標準函式庫,不需要安裝相依):
  python tools/check_tag.py ocr-v1       通過時印出 `number=1`,否則以 1 結束
  python tools/check_tag.py --expected   印出這份原始碼應該用的 tag(演練時沒有 tag 可用)

輸出只用 ASCII:CI 主控台的碼頁不一定是 UTF-8。
"""

import importlib.util
import re
import sys
from pathlib import Path

VERSION_FILE = Path(__file__).resolve().parents[1] / "pkb_ocr" / "version.py"


def component_version() -> int:
    """以檔案路徑載入,不經過 `pkb_ocr` 套件。"""
    spec = importlib.util.spec_from_file_location("component_version_file", VERSION_FILE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    version = module.COMPONENT_VERSION
    assert type(version) is int
    return version


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: check_tag.py <tag> | --expected", file=sys.stderr)
        return 2
    version = component_version()
    expected = f"ocr-v{version}"
    if argv[0] == "--expected":
        print(expected)
        return 0
    tag = argv[0]
    if re.fullmatch(r"ocr-v[1-9][0-9]*", tag) is None:
        print(f"[TAG-FORMAT] {tag!r} is not an ocr-v<positive integer> tag", file=sys.stderr)
        return 1
    if tag != expected:
        print(
            f"[TAG-VERSION] {tag!r} does not match COMPONENT_VERSION {version} (expected {expected!r})",
            file=sys.stderr,
        )
        return 1
    print(f"number={version}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
