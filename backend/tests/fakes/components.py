"""測試用:在丟棄式資料夾裡擺出「已安裝的元件」,以及組出元件 zip。"""

import json
import zipfile
from pathlib import Path


def descriptor(version: int = 1, protocol: int = 1, name: str = "ocr") -> str:
    return json.dumps(
        {"name": name, "component_version": version, "protocol": protocol, "engine": "fake-engine"}
    )


def install_fake(folder: Path, version: int = 1, protocol: int = 1) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pkb-ocr.exe").write_bytes(b"not a real executable")
    (folder / "component.json").write_text(descriptor(version, protocol), encoding="utf-8")
    return folder


def build_zip(
    path: Path,
    version: int = 1,
    protocol: int = 1,
    behavior: str = "ok",
    extra: dict[str, bytes] | None = None,
) -> Path:
    """`behavior.txt` 是給測試讀的:決定假元件怎麼表現。"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("ocr/pkb-ocr.exe", b"not a real executable")
        archive.writestr("ocr/component.json", descriptor(version, protocol))
        archive.writestr("ocr/behavior.txt", behavior)
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return path
