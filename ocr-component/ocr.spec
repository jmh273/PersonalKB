# PyInstaller:onedir、不用 UPX(壓縮原生 DLL 容易被防毒擋)。由 tools/build.py 呼叫。
# 不需要任何 hiddenimports:cv2、onnxruntime、shapely 由現成的 hook 處理。
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

datas = [("pkb_ocr/assets/selftest.png", "pkb_ocr/assets")]
# 只收偵測與辨識兩個模型(cls 用不到)。
datas += collect_data_files(
    "rapidocr",
    includes=[
        "config.yaml",
        "default_models.yaml",
        "models/PP-OCRv6_det_small.onnx",
        "models/PP-OCRv6_rec_small.onnx",
    ],
)

a = Analysis(
    ["__main__.py"],
    pathex=[SPECPATH],
    datas=datas,
    excludes=[
        "torch", "paddle", "openvino", "MNN", "tensorrt", "tkinter", "matplotlib",
        "pytest", "_pytest", "mypy", "ruff", "setuptools", "pkg_resources", "PyInstaller",
    ],
)


def keep(entry):
    """用不到或沒有被匯入的原生檔(design D13)。onnxruntime_providers_shared.dll 要留。"""
    path = entry[0].replace("\\", "/").lower()
    name = path.rsplit("/", 1)[-1]
    if name.startswith("opencv_videoio_ffmpeg"):
        return False
    if path == "onnxruntime/capi/onnxruntime.dll":
        return False
    return not (path.startswith("pil/") and name.startswith(("_avif.", "_webp.", "_imagingtk.")))


a.binaries = [entry for entry in a.binaries if keep(entry)]
a.datas = [entry for entry in a.datas if keep(entry)]

# 給 build.py 收授權檔用:實際收進來的頂層模組,以及來自 hooks-contrib 的執行期掛勾。
top_levels = {entry[0].split(".")[0] for entry in a.pure}
for entry in a.binaries + a.datas:
    folder, separator, _ = entry[0].replace("\\", "/").partition("/")
    # *.libs 是 delvewheel 放原生 DLL 的資料夾,屬於同名套件;授權跟著該套件。
    if separator and not folder.endswith((".libs", ".dist-info")):
        top_levels.add(folder.split(".")[0])
if any("_pyinstaller_hooks_contrib" in entry[1] for entry in a.scripts):
    top_levels.add("_pyinstaller_hooks_contrib")
report = Path(SPECPATH) / "build" / "bundled-modules.txt"
report.parent.mkdir(exist_ok=True)
report.write_text("\n".join(sorted(top_levels)), encoding="utf-8")

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="pkb-ocr", strip=False, upx=False, console=True
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ocr")
