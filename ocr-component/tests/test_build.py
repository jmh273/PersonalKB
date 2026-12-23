"""`tools/build.py` 的授權檔收集與壓縮(design D13)。不跑 PyInstaller。"""

import hashlib
import json
import zipfile
from importlib.metadata import distribution
from pathlib import Path

import pytest

from tools import build


def test_licenses_of_bundled_modules_are_collected(tmp_path: Path) -> None:
    build.collect_licenses(
        ["rapidocr", "cv2", "PIL", "yaml", "os", "pkb_ocr", "pyimod02"], tmp_path
    )
    assert (tmp_path / "rapidocr" / "LICENSE").is_file()
    assert (tmp_path / "rapidocr" / "MODEL_LICENSES.md").is_file()
    assert (tmp_path / "opencv-python-headless" / "LICENSE-3RD-PARTY.txt").is_file()
    assert (tmp_path / "pillow" / "LICENSE").is_file()
    assert (tmp_path / "PyYAML" / "LICENSE").is_file()
    assert (tmp_path / "pyinstaller").is_dir()  # bootloader 一定隨附
    assert (tmp_path / "python" / "LICENSE.txt").is_file()


def test_a_package_without_a_license_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = build.license_files
    monkeypatch.setattr(build, "license_files", lambda dist: [] if dist == "pillow" else real(dist))
    with pytest.raises(build.BuildError, match="pillow"):
        build.collect_licenses(["PIL"], tmp_path)


def test_an_unknown_bundled_module_fails(tmp_path: Path) -> None:
    with pytest.raises(build.BuildError, match="mystery"):
        build.collect_licenses(["mystery"], tmp_path)


def test_license_files_skip_python_sources() -> None:
    names = [str(path) for path, _ in build.license_files("rapidocr")]
    assert names and not any(name.endswith((".py", ".pyc")) for name in names)
    assert distribution("rapidocr").version == "3.10.1"


def test_archive_layout_and_checksum(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    (bundle / "_internal").mkdir(parents=True)
    (bundle / "pkb-ocr.exe").write_bytes(b"exe")
    (bundle / "_internal" / "a.dll").write_bytes(b"dll")
    build.write_descriptor(bundle)
    archive = build.write_archive(bundle, tmp_path / "out")
    assert archive.name == "pkb-ocr-v1-windows-x64.zip"
    with zipfile.ZipFile(archive) as opened:
        assert sorted(opened.namelist()) == [
            "ocr/_internal/a.dll",
            "ocr/component.json",
            "ocr/pkb-ocr.exe",
        ]
        assert json.loads(opened.read("ocr/component.json")) == {
            "name": "ocr",
            "component_version": 1,
            "protocol": 1,
            "engine": "rapidocr-3.10.1/PP-OCRv6-small",
        }
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert (tmp_path / "out" / f"{archive.name}.sha256").read_bytes() == (
        f"{digest}  {archive.name}\n".encode("ascii")
    )
