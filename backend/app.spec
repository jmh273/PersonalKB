# -*- mode: python ; coding: utf-8 -*-
# PyInstaller onedir 設定。這份檔案在 backend/ 底下執行(build.bat 先 pushd backend)。
# 🔴 打包版專屬的失敗形態都藏在這裡:開發模式與單元測試完全正常,只有建好的執行檔壞掉。
#    驗證 MUST 在建好的執行檔上做(scripts/smoke_windows.ps1),不是在原始碼模式。

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

analysis = Analysis(
    ["__main__.py"],
    pathex=["."],
    # PDF 頁面算繪的原生庫(pdfium.dll 在 pypdfium2_raw 套件裡,以 ctypes 載入)。pyinstaller-hooks-contrib 也有 hook;
    # 這裡明寫,理由同下面的 docx。守門:__main__.py --self-test 的 PDF render 項(在建好的執行檔上跑)。
    binaries=collect_dynamic_libs("pypdfium2_raw"),
    datas=[
        ("static", "static"),
        ("_version.txt", "."),
        # 打包版啟動時要自己跑 alembic upgrade head,migration 腳本需以檔案形式存在。
        ("alembic", "alembic"),
        ("alembic.ini", "."),
    ]
    # python-docx 的 Document() 會讀套件內的 templates/default.docx(資料檔,靜態分析看不見)。
    # pyinstaller-hooks-contrib 的 hook-docx 也會收;這裡明寫,讓依賴不藏在別人的 hook 裡。
    # 守門:__main__.py --self-test 的 docx 項(在建好的執行檔上跑)。
    + collect_data_files("docx")
    # pdfminer 的 CMap 資料檔(cmap/*.json.gz;預定義 CMap 與 CID→Unicode 對照要用,靜態分析看不見)。
    # pyinstaller-hooks-contrib 已有 hook-pdfminer.py(collect_data_files("pdfminer")),這裡明寫,理由同 docx。
    # 守門:__main__.py --self-test 的 PDF 項與 scripts/smoke_windows.ps1 Server 段的 PDF 匯入讀回。
    + collect_data_files("pdfminer")
    # pdfium 的資料檔:兩個套件各有一個 version.json,pypdfium2 匯入時就讀。
    + collect_data_files("pypdfium2_raw")
    + collect_data_files("pypdfium2")
    # 授權檔在各自的 dist-info/licenses/ 裡(PDFium 與它相依函式庫的聲明要隨發行包附上)。
    + copy_metadata("pypdfium2")
    + copy_metadata("pillow"),
    # collect_submodules("app") 是「結構性的網」,不是為了某一個模組:
    # PyInstaller 只做靜態分析,任何「執行期才決定模組名」的載入方式都看不見
    # (importlib.import_module("字串")、uvicorn.run("app.main:app") 的字串)。
    # 把整個 app 套件收進來,讓這一整類缺陷不可能再發生,而不是每次事後補一個名字進 hiddenimports。
    # 加了有原生庫的套件(影像、加密、資料庫驅動)時,另外用 collect_dynamic_libs 收它的 .dll,
    # 並加一個在打包版上執行的自測旗標。
    hiddenimports=["app.main", "aiosqlite"]
    + collect_submodules("app")
    + collect_submodules("alembic", filter=lambda name: not name.startswith("alembic.testing"))
    + collect_submodules("uvicorn"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 只列「出現在產物裡就一定是誤收」的開發工具(型別檢查器與測試執行器)。
    # 不要把執行期可能用到的套件放進來:開發模式正常,只有打包版會壞。
    excludes=["mypy", "pytest", "_pytest"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)

executable = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="PersonalKB",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
)

coll = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=True,
    # UPX 壓過的 pdfium.dll 可能載入失敗,維持原樣。
    upx_exclude=["pdfium.dll"],
    name="PersonalKB",
)
