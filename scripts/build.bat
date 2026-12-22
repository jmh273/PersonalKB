@echo off
setlocal EnableExtensions
REM ============================================================================
REM build.bat - build the Windows bundle (PyInstaller onedir) and zip it.
REM
REM ASCII-only on purpose: CMD reads this file with the system OEM code page (CP950 on a Traditional
REM Chinese Windows). Any CJK byte can be mis-parsed and executed as a bogus command, so keep every
REM line plain English. The explanation lives in the windows-release skill.
REM
REM Version: the VERSION environment variable (CI passes the tag), otherwise the latest Windows
REM release tag (a v followed by a digit). A phone-app tag (mobile-v followed by digits) is never taken as the version.
REM Only a LEADING "v" is removed.
REM "--abbrev=0" is quoted on purpose: inside the command string of a for /f ... in ('...') loop CMD turns an
REM unquoted "=" into a space, and git then fails with "Not a valid object name 0". The same command typed
REM alone on a line works, which is why this went unnoticed.
REM ============================================================================

pushd "%~dp0.." || exit /b 1

if not defined VERSION (
    for /f "delims=" %%i in ('git describe --tags "--abbrev=0" --match "v[0-9]*"') do set "VERSION=%%i"
)

if not defined VERSION (
    echo Unable to determine VERSION from the environment or a Git tag.
    popd
    exit /b 1
)

if "%VERSION:~0,1%"=="v" set "VERSION=%VERSION:~1%"
echo Building PersonalKB version %VERSION%

powershell -NoProfile -Command "[System.IO.File]::WriteAllText('backend\_version.txt', $env:VERSION, (New-Object System.Text.UTF8Encoding($false)))" || goto :failure

REM npm can exit with a NEGATIVE code (EPERM is -4048) and "if errorlevel 1" only sees 1 and above,
REM so test for "not zero" with ||. Otherwise a failed install falls through to the next step.
call npm ci --prefix frontend || goto :failure

REM Use "npm run build" (type-check AND build), not "build-only": a type error MUST stop a release.
call npm run build --prefix frontend || goto :failure

if exist backend\static rmdir /s /q backend\static
xcopy frontend\dist backend\static /E /I /Y >nul
if errorlevel 1 goto :failure

if exist build\pyinstaller rmdir /s /q build\pyinstaller
if exist dist\PersonalKB rmdir /s /q dist\PersonalKB
pushd backend || goto :failure
uv run pyinstaller --noconfirm --clean --distpath "..\dist" --workpath "..\build\pyinstaller" app.spec
set "PYINSTALLER_EXIT=%ERRORLEVEL%"
popd
if not "%PYINSTALLER_EXIT%"=="0" goto :failure

copy /Y release\README.txt dist\PersonalKB\README.txt >nul
if errorlevel 1 goto :failure

copy /Y release\update.bat dist\PersonalKB\update.bat >nul
if errorlevel 1 goto :failure

REM update.bat and update-select.ps1 are a pair: update.bat calls the script next to it.
copy /Y release\update-select.ps1 dist\PersonalKB\update-select.ps1 >nul
if errorlevel 1 goto :failure

REM The NAS update scripts come from the nas-docker-deploy skill; copy them only when they exist.
if exist scripts\nas-update.bat (
    copy /Y scripts\nas-update.bat dist\PersonalKB\nas-update.bat >nul
    if errorlevel 1 goto :failure
)
if exist scripts\nas-update.ps1 (
    copy /Y scripts\nas-update.ps1 dist\PersonalKB\nas-update.ps1 >nul
    if errorlevel 1 goto :failure
)

powershell -NoProfile -Command "Compress-Archive -Path 'dist\PersonalKB\*' -DestinationPath 'dist\PersonalKB-v%VERSION%-windows-x64.zip' -Force" || goto :failure

echo Created dist\PersonalKB-v%VERSION%-windows-x64.zip
popd
exit /b 0

:failure
echo Build failed.
popd
exit /b 1
