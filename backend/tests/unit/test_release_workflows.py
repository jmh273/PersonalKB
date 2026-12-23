"""發版守門的結構檢查(ocr-component design D14):兩條發版流程互不觸發、元件不搶 Latest、
主程式發版帶元件釘選值的兩道閘門、更新程式不選元件的 Release。

workflow 以去掉註解後的文字判讀(不依賴 YAML 套件);看不到重用的 workflow 與執行期才決定的值。
"""

import fnmatch
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
APP_WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
OCR_WORKFLOW = ROOT / ".github" / "workflows" / "release-ocr.yml"
SELECT_PS1 = ROOT / "release" / "update-select.ps1"


def _code(path: Path) -> str:
    """去掉整行註解與行尾註解(註解裡提到的指令不算數)。"""
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in lines)


def _jobs(path: Path) -> dict[str, str]:
    body = _code(path).split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([A-Za-z0-9_-]+):[ \t]*$", body)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def _steps(job: str) -> list[str]:
    return re.split(r"(?m)^      - ", job)[1:]


def _tag_patterns(path: Path) -> list[str]:
    found = re.search(r"(?m)^  push:\n    tags: \[(.*)\]$", _code(path))
    assert found is not None, f"{path.name} 讀不到 push 的 tags"
    return [item.strip().strip("\"'") for item in found.group(1).split(",")]


def _triggers(path: Path, tag: str) -> bool:
    return any(fnmatch.fnmatchcase(tag, pattern) for pattern in _tag_patterns(path))


def test_the_two_release_workflows_never_start_on_the_same_tag() -> None:
    assert _triggers(OCR_WORKFLOW, "ocr-v1")
    assert not _triggers(APP_WORKFLOW, "ocr-v1")
    assert _triggers(APP_WORKFLOW, "v0.5.0")
    assert not _triggers(OCR_WORKFLOW, "v0.5.0")


def test_the_component_release_is_never_marked_latest() -> None:
    lines = [line.strip() for line in _code(OCR_WORKFLOW).splitlines()]
    creating = [line for line in lines if line.startswith("gh release create ")]
    assert len(creating) == 1
    assert "--latest=false" in creating[0].split()


def test_only_a_pushed_tag_publishes_the_component() -> None:
    jobs = _jobs(OCR_WORKFLOW)
    assert list(jobs) == ["version", "build", "publish"]
    assert [name for name, job in jobs.items() if "contents: write" in job] == ["publish"]
    creating = [
        step for job in jobs.values() for step in _steps(job) if "gh release create" in step
    ]
    assert len(creating) == 1
    assert re.search(r"(?m)^        if: github\.event_name == 'push'", creating[0])


def test_the_application_release_checks_the_pin_in_its_first_job() -> None:
    jobs = _jobs(APP_WORKFLOW)
    assert next(iter(jobs)) == "version"
    steps = _steps(jobs["version"])
    checkout = [i for i, step in enumerate(steps) if "uses: actions/checkout@" in step]
    check = [i for i, step in enumerate(steps) if "backend/tools/check_component_pin.py" in step]
    assert len(check) == 1, "version job 沒有檢查元件釘選值"
    assert checkout and checkout[0] < check[0]
    assert "if:" not in steps[check[0]] and "continue-on-error" not in steps[check[0]]


def test_the_application_release_installs_the_component_with_the_built_exe() -> None:
    steps = _steps(_jobs(APP_WORKFLOW)["windows"])
    server = [i for i, step in enumerate(steps) if "-Stage Server" in step]
    component = [i for i, step in enumerate(steps) if "-Stage Component" in step]
    assert len(server) == 1
    assert len(component) == 1, "windows job 沒有跑 Component 段"
    assert server[0] < component[0]
    step = steps[component[0]]
    assert "if:" not in step and "continue-on-error" not in step
    assert "if ($LASTEXITCODE -ne 0)" in step


# --- 更新程式 ---

_RELEASES = [
    {"tag_name": "ocr-v1", "assets": [{"name": "pkb-ocr-v1-windows-x64.zip"}]},
    {"tag_name": "v0.4.2", "assets": [{"name": "PersonalKB-v0.4.2-windows-x64.zip"}]},
    {"tag_name": "v0.4.1", "assets": [{"name": "PersonalKB-v0.4.1-windows-x64.zip"}]},
]


def _select(tmp_path: Path, override: str = "") -> str:
    """載入真正的 update-select.ps1,把清單餵給 Select-WindowsRelease;回傳選到的 tag 或失敗碼。"""
    releases = tmp_path / "releases.json"
    releases.write_text(json.dumps(_RELEASES), encoding="ascii")
    script = tmp_path / "select.ps1"
    script.write_text(
        "param([string]$Select, [string]$Json)\n"
        ". $Select\n"
        f"{override}\n"
        "$list = Get-Content -LiteralPath $Json -Raw | ConvertFrom-Json\n"
        "try { (Select-WindowsRelease -Releases $list -ExeName 'PersonalKB').Tag }\n"
        "catch { 'error ' + $_.Exception.Data['ExitCode'] }\n",
        encoding="ascii",
    )
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    done = subprocess.run(
        [*command, str(SELECT_PS1), str(releases)], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.mark.skipif(
    sys.platform != "win32" or shutil.which("powershell") is None, reason="需要 Windows PowerShell"
)
def test_the_updater_skips_a_newer_component_release(tmp_path: Path) -> None:
    assert _select(tmp_path) == "v0.4.2"
    # 對照:樣式放寬到收得下元件 tag 時,結果就不一樣(元件的 Release 沒有主程式 zip → 9)。
    assert _select(tmp_path, "$script:TagPattern = 'v[0-9]+'") == "error 9"
