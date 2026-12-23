"""建置元件:PyInstaller → 授權檔 → component.json → zip 與 .sha256(design D13)。

  uv run python tools/build.py
產出 dist/pkb-ocr-v<N>-windows-x64.zip 與同名 .zip.sha256;中間產物在 build/。
"""

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Iterable
from importlib.metadata import distribution, packages_distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pkb_ocr.version import COMPONENT_VERSION, ENGINE_ID, PROTOCOL_VERSION  # noqa: E402

WORK = ROOT / "build"
DIST = ROOT / "dist"
MODULES_REPORT = WORK / "bundled-modules.txt"
LICENSE_MARKS = ("LICENSE", "LICENCE", "NOTICE", "COPYING")


class BuildError(Exception):
    pass


def license_files(dist_name: str) -> list[tuple[Path, Path]]:
    """套件的授權檔:(在 licenses/<套件>/ 底下的相對路徑, 來源)。"""
    found: list[tuple[Path, Path]] = []
    for file in distribution(dist_name).files or []:
        if not any(mark in file.name.upper() for mark in LICENSE_MARKS):
            continue
        if file.suffix.lower() in (".py", ".pyc"):
            continue
        parts = list(file.parts)
        if parts[0].endswith(".dist-info"):
            parts = parts[2:] if parts[1] == "licenses" else parts[1:]
        found.append((Path(*parts), Path(str(file.locate()))))
    return found


def _distributions(modules: Iterable[str]) -> set[str]:
    """收進來的頂層模組 → 散佈套件。對不到任何套件的第三方模組讓建置失敗。"""
    known = packages_distributions()
    names = {"pyinstaller"}  # bootloader 與執行期掛勾一定隨附
    unknown = []
    for module in modules:
        if module == "_pyinstaller_hooks_contrib":
            names.add("pyinstaller-hooks-contrib")
        elif module in known:
            names.update(known[module])
        elif module not in sys.stdlib_module_names and not module.startswith(("pkb_ocr", "pyi")):
            unknown.append(module)
    if unknown:
        raise BuildError(f"cannot tell which package these bundled modules come from: {unknown}")
    return names


def collect_licenses(modules: Iterable[str], target: Path) -> None:
    for name in sorted(_distributions(modules)):
        files = license_files(name)
        if not files:
            raise BuildError(f"no license file found for bundled package {name}")
        for relative, source in files:
            destination = target / name / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.is_file():
        raise BuildError(f"no license file found for Python: {python_license}")
    (target / "python").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(python_license, target / "python" / "LICENSE.txt")
    if (target / "rapidocr").is_dir() and not (target / "rapidocr" / "MODEL_LICENSES.md").is_file():
        raise BuildError("the model license (MODEL_LICENSES.md) of rapidocr is missing")


def write_descriptor(bundle: Path) -> None:
    descriptor = {
        "name": "ocr",
        "component_version": COMPONENT_VERSION,
        "protocol": PROTOCOL_VERSION,
        "engine": ENGINE_ID,
    }
    (bundle / "component.json").write_text(json.dumps(descriptor) + "\n", encoding="utf-8")


def write_archive(bundle: Path, out: Path) -> Path:
    """整個 bundle 放在 zip 的 `ocr/` 底下,旁邊寫 sha256sum 格式的雜湊檔。"""
    out.mkdir(parents=True, exist_ok=True)
    archive = out / f"pkb-ocr-v{COMPONENT_VERSION}-windows-x64.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as opened:
        for path in sorted(bundle.rglob("*")):
            if path.is_file():
                opened.write(path, Path("ocr", path.relative_to(bundle)).as_posix())
    with open(archive, "rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    (out / f"{archive.name}.sha256").write_bytes(f"{digest}  {archive.name}\n".encode("ascii"))
    return archive


def run_pyinstaller() -> Path:
    command = [sys.executable, "-m", "PyInstaller", "ocr.spec", "--noconfirm"]
    command += ["--distpath", str(WORK / "dist"), "--workpath", str(WORK / "work")]
    subprocess.run(command, cwd=ROOT, check=True)
    return WORK / "dist" / "ocr"


def main() -> int:
    shutil.rmtree(DIST, ignore_errors=True)  # 失敗時不可留下上一次的 zip
    bundle = run_pyinstaller()
    try:
        modules = MODULES_REPORT.read_text(encoding="utf-8").splitlines()
        collect_licenses(modules, bundle / "licenses")
    except BuildError as exc:
        print(f"[BUILD] {exc}", file=sys.stderr)
        return 1
    write_descriptor(bundle)
    archive = write_archive(bundle, DIST)
    sizes = [path.stat().st_size for path in bundle.rglob("*") if path.is_file()]
    print(f"unpacked: {sum(sizes)} bytes in {len(sizes)} files")
    print(f"zip: {archive.stat().st_size} bytes  {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
