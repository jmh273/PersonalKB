@echo off
setlocal enabledelayedexpansion
REM ============================================================================
REM update.bat - install the newest WINDOWS release over the existing copy.
REM User data next to the exe (.env, the database file and its -wal/-shm, the
REM db-snapshots folder) is NOT touched.
REM
REM ASCII-only on purpose: this .bat is read by CMD using the system OEM code
REM page (CP950 on zh-TW Windows). Any CJK bytes here get mis-parsed and can be
REM executed as bogus commands, so keep every line plain English.
REM
REM Which release: update-select.ps1 (it MUST sit next to this file) picks it.
REM It never uses releases/latest, because the newest release of the repo can
REM belong to another product line (for example the phone app) and have no
REM Windows zip. Rule and limits: windows-release skill, references/packaging-pattern.md.
REM
REM Auth model (works whether the repo is private or public):
REM   * If a GitHub token is available (GH_TOKEN env var, or `gh auth token`
REM     from an authenticated gh CLI), the updater uses it -> PRIVATE repos work.
REM   * If no token is available, it falls back to anonymous public download
REM     -> PUBLIC repos work with NO login and NO gh required.
REM
REM Override defaults via env vars:
REM   set INSTALL_DIR=<folder to install into>
REM   set REPO=<owner>/<repo>
REM   set GH_TOKEN=ghp_xxx   (optional; only for a private repo on a machine
REM                           without gh logged in)
REM   UPDATE_API_BASE        test hook for a local fake API (loopback only,
REM                          never sends a token); see update-select.ps1
REM
REM Exit codes: 0 ok or already latest; 3 query failed; 4 download failed;
REM   5 extract or copy failed; 6 exe missing after copy; 7 version mismatch;
REM   8 no Windows release in the first page of the list; 9 the newest Windows
REM   release has no expected zip; 10 update-select.ps1 missing next to this
REM   file; 11 UPDATE_API_BASE not accepted.
REM ============================================================================

REM -- defaults ----------------------------------------------------------------
if not defined REPO set REPO=jmh273/PersonalKB
REM Default install dir = the folder this update.bat sits in (the bundle root).
if not defined INSTALL_DIR set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

echo [update] Repo:    %REPO%
echo [update] Install: %INSTALL_DIR%

REM -- pick the release --------------------------------------------------------
set "SELECT_PS1=%~dp0update-select.ps1"
if not exist "%SELECT_PS1%" (
    echo [update] ERROR: update-select.ps1 not found next to update.bat.
    echo [update]   Expected: %SELECT_PS1%
    echo [update]   Fix: extract the newest release zip again as a whole ^(update.bat and
    echo [update]   update-select.ps1 are a pair; do not copy update.bat alone^).
    pause
    exit /b 10
)

echo [update] Selecting the newest Windows release...
REM The script prints exactly one line on stdout: <tag>#<download-url>#<auth-flag>
REM auth-flag=1 means the URL is the API asset endpoint and needs the token; 0 means
REM it is the anonymous download URL. All diagnostics go to stderr (shown here).
REM The exit code is read on the very next line, never through a pipe.
set "SEL_OUT=%TEMP%\personalkb-update-select.out"
if exist "%SEL_OUT%" del "%SEL_OUT%" >nul 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%SELECT_PS1%" > "%SEL_OUT%"
set _selrc=%errorlevel%

if "%_selrc%"=="3" (
    echo [update] ERROR: the release query failed ^(see the line above for the HTTP status or network error^).
    echo [update]   - Private repo: make sure gh is logged in ^(gh auth status^)
    echo [update]     or set GH_TOKEN.
    echo [update]   - Public repo: check your network.
    echo [update]   Releases page: https://github.com/%REPO%/releases
    del "%SEL_OUT%" >nul 2>nul
    pause
    exit /b 3
)
if "%_selrc%"=="8" (
    echo [update] ERROR: this repository has no Windows release to install ^(see the line above^).
    echo [update]   Releases page: https://github.com/%REPO%/releases
    del "%SEL_OUT%" >nul 2>nul
    pause
    exit /b 8
)
if "%_selrc%"=="9" (
    echo [update] ERROR: the newest Windows release has no expected zip ^(see the line above^).
    echo [update]   Nothing was downloaded and the install is untouched.
    echo [update]   Releases page: https://github.com/%REPO%/releases
    del "%SEL_OUT%" >nul 2>nul
    pause
    exit /b 9
)
if "%_selrc%"=="11" (
    echo [update] ERROR: UPDATE_API_BASE is set to a value that is not accepted ^(see the line above^).
    del "%SEL_OUT%" >nul 2>nul
    pause
    exit /b 11
)
if not "%_selrc%"=="0" (
    echo [update] ERROR: update-select.ps1 ended with unexpected exit code %_selrc%.
    del "%SEL_OUT%" >nul 2>nul
    pause
    exit /b 3
)

set LATEST_TAG=
set DL_URL=
set AUTH_FLAG=
set _selextra=
set _selshape=0
set /a _sellines=0
if exist "%SEL_OUT%" (
    for /f "usebackq tokens=1,2,3,* delims=#" %%a in ("%SEL_OUT%") do (
        set /a _sellines+=1
        set "LATEST_TAG=%%a"
        set "DL_URL=%%b"
        set "AUTH_FLAG=%%c"
        set "_selextra=%%d"
    )
)
REM Shape check on the raw lines: for /f with delims=# silently swallows empty fields (a trailing # or a
REM doubled ##), so it cannot prove "exactly three fields". findstr /V prints every line that is NOT
REM <tag>#<url>#<0 or 1> with no other #; any such line (exit 0) means a bad output.
if exist "%SEL_OUT%" findstr /R /X /V /C:"[^#][^#]*#[^#][^#]*#[01]" "%SEL_OUT%" >nul && set _selshape=1
del "%SEL_OUT%" >nul 2>nul

set _selbad=0
if not "!_sellines!"=="1" set _selbad=1
if "!LATEST_TAG!"=="" set _selbad=1
if "!DL_URL!"=="" set _selbad=1
if not "!_selextra!"=="" set _selbad=1
if "!_selshape!"=="1" set _selbad=1
if not "!AUTH_FLAG!"=="0" if not "!AUTH_FLAG!"=="1" set _selbad=1
if "!_selbad!"=="1" (
    echo [update] ERROR: the selection script output did not match the expected format.
    echo [update]   Releases page: https://github.com/%REPO%/releases
    pause
    exit /b 3
)

REM Strip a single leading 'v' (avoid stripping every v from versions whose suffix contains a v)
set LATEST_VERSION=%LATEST_TAG%
if "%LATEST_VERSION:~0,1%"=="v" set LATEST_VERSION=%LATEST_VERSION:~1%
echo [update] Selected tag: %LATEST_TAG% (version %LATEST_VERSION%)
if "%AUTH_FLAG%"=="1" (
    echo [update] Download: GitHub API asset endpoint, with your token.
) else (
    echo [update] Download: anonymous release URL, no token.
)

REM -- read local version (if any) ---------------------------------------------
REM PyInstaller 6.x onedir ships bundled datas (incl. _version.txt) under
REM _internal\, not the bundle root, so look there.
set LOCAL_VERSION=none
if exist "%INSTALL_DIR%\_internal\_version.txt" (
    for /f "usebackq tokens=*" %%v in ("%INSTALL_DIR%\_internal\_version.txt") do set LOCAL_VERSION=%%v
)
echo [update] Local version: %LOCAL_VERSION%

REM -- short-circuit if already up to date -------------------------------------
if /i "%LOCAL_VERSION%"=="%LATEST_VERSION%" (
    echo [update] Already on latest version. Nothing to do.
    pause
    exit /b 0
)

REM -- download asset ----------------------------------------------------------
set DOWNLOAD_DIR=%TEMP%\personalkb-update
if exist "%DOWNLOAD_DIR%" rmdir /s /q "%DOWNLOAD_DIR%"
mkdir "%DOWNLOAD_DIR%"
set OUT_ZIP=%DOWNLOAD_DIR%\personalkb.zip
echo [update] Downloading %LATEST_TAG%...
REM Download script re-resolves the token (so we never pass it through batch env)
REM and, when auth is needed, requests the API asset endpoint as an octet-stream.
set DPS1=%TEMP%\personalkb-download-release.ps1
> "%DPS1%" echo $h=@{}
>>"%DPS1%" echo $h['User-Agent']='personalkb-updater'
>>"%DPS1%" echo if ($env:AUTH_FLAG -eq '1') {
>>"%DPS1%" echo   $tok=$env:GH_TOKEN
>>"%DPS1%" echo   if (-not $tok) { $g=Get-Command gh -ErrorAction SilentlyContinue; if ($g) { try { $tok=(^& gh auth token 2^>$null) } catch { $tok=$null } } }
>>"%DPS1%" echo   $tok=($tok ^| Out-String).Trim()
>>"%DPS1%" echo   if ($tok) { $h['Authorization']='Bearer '+$tok }
>>"%DPS1%" echo   $h['Accept']='application/octet-stream'
>>"%DPS1%" echo }
>>"%DPS1%" echo try { Invoke-WebRequest -Uri $env:DL_URL -Headers $h -OutFile $env:OUT_ZIP -UseBasicParsing; exit 0 } catch { Write-Host ('[update] download error: '+$_.Exception.Message); exit 1 }

powershell -NoProfile -ExecutionPolicy Bypass -File "%DPS1%"
set _dlrc=%errorlevel%
del "%DPS1%" >nul 2>nul
if not "%_dlrc%"=="0" (
    echo [update] ERROR: download failed. Existing install left untouched.
    pause
    exit /b 4
)

REM -- stop running instance (kill process tree + wait for full release) -------
echo [update] Stopping any running PersonalKB.exe...
taskkill /F /T /IM PersonalKB.exe >nul 2>nul

REM Poll until the process is gone (up to ~10 seconds). Without this the DLL
REM files may still be locked when we overwrite them, causing partial extracts.
set /a _wait=0
:wait_kill
tasklist /FI "IMAGENAME eq PersonalKB.exe" 2>nul | find /I "PersonalKB.exe" >nul
if errorlevel 1 goto :killed
set /a _wait+=1
if !_wait! GEQ 20 (
    echo [update] WARNING: PersonalKB.exe still running after 10s; continuing anyway.
    goto :killed
)
ping -n 2 127.0.0.1 >nul
goto :wait_kill
:killed

REM Extra grace period for Windows to release DLL handles after process exit
ping -n 4 127.0.0.1 >nul

REM -- extract to a fresh staging dir (never locked) ---------------------------
REM Extracting straight over the live install meant a single transiently-locked
REM file (e.g. _internal\select.pyd briefly held by Defender / Search indexer
REM right after the app exits) aborted the whole Expand-Archive and left a
REM half-written, corrupt install. Instead we extract to a clean temp dir first.
set STAGE=%DOWNLOAD_DIR%\stage
if exist "%STAGE%" rmdir /s /q "%STAGE%"
mkdir "%STAGE%"
echo [update] Extracting to staging...
for %%Z in ("%DOWNLOAD_DIR%\*.zip") do (
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
      "$ErrorActionPreference='Stop'; try { Expand-Archive -Path '%%Z' -DestinationPath '%STAGE%' -Force; exit 0 } catch { Write-Host ('[update] PowerShell error: ' + $_.Exception.Message); exit 1 }"
    if errorlevel 1 (
        echo [update] ERROR: extract to staging failed. Existing install untouched.
        pause
        exit /b 5
    )
)

REM -- copy staged files over install, retrying locked files -------------------
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"
echo [update] Installing files (retries locked files automatically)...
REM robocopy /R:10 /W:2 retries any locked file up to 10 times, 2s apart, instead
REM of aborting the whole update -- this beats the transient antivirus/indexer
REM lock. Two layers protect user data:
REM   1. No /PURGE: files in the install dir that the zip does not have stay.
REM   2. /XF and /XD: even if a zip wrongly contains these names, they are never
REM      copied over the user's own copies. The names MUST match the project
REM      skeleton (new-pc-app): .env, the database file personalkb.db with its
REM      -wal and -shm, and the snapshot folder db-snapshots. Rename one there,
REM      rename it here too.
REM update.bat is excluded because it is the script currently running; it is
REM swapped in after we exit (see helper below).
REM robocopy exit codes 0-7 are success.
robocopy "%STAGE%" "%INSTALL_DIR%" /E /R:10 /W:2 /XF update.bat .env personalkb.db personalkb.db-wal personalkb.db-shm /XD db-snapshots /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
    echo [update] ERROR: copy failed even after retries -- a file is still locked.
    echo [update]   Recovery: close every PersonalKB.exe window AND its console,
    echo [update]   wait ~10s for antivirus to release files, then rerun update.bat.
    echo [update]   Or clean install: rmdir /s /q "%INSTALL_DIR%" then rerun.
    pause
    exit /b 5
)

REM -- post-extract sanity check -----------------------------------------------
if not exist "%INSTALL_DIR%\PersonalKB.exe" (
    echo [update] ERROR: PersonalKB.exe missing after extract; install corrupted.
    echo [update]   Recovery: rmdir /s /q "%INSTALL_DIR%" then rerun update.bat.
    pause
    exit /b 6
)
set NEW_VERSION=unknown
if exist "%INSTALL_DIR%\_internal\_version.txt" (
    for /f "usebackq tokens=*" %%v in ("%INSTALL_DIR%\_internal\_version.txt") do set NEW_VERSION=%%v
)
if not "!NEW_VERSION!"=="%LATEST_VERSION%" (
    echo [update] ERROR: version mismatch after extract. Expected %LATEST_VERSION%, got !NEW_VERSION!.
    echo [update]   The zip may not have replaced all files. Try a clean reinstall:
    echo [update]   rmdir /s /q "%INSTALL_DIR%" then rerun update.bat.
    pause
    exit /b 7
)

REM -- self-update the updater script (safely, after this script exits) --------
REM We deliberately did NOT overwrite the running update.bat above (overwriting a
REM batch file mid-execution makes cmd read the new file from the old byte offset
REM and run garbage). Instead spawn a detached helper that waits for us to finish,
REM then swaps in the new updater from staging. update-select.ps1 needs no such
REM trick: it has already finished by now, so robocopy replaced it above.
if exist "%STAGE%\update.bat" (
    > "%TEMP%\personalkb-swap-updater.cmd" (
        echo @echo off
        echo ping -n 2 127.0.0.1 ^>nul
        echo copy /y "%STAGE%\update.bat" "%INSTALL_DIR%\update.bat" ^>nul
    )
    start "" /min cmd /c "%TEMP%\personalkb-swap-updater.cmd"
)

REM -- restart -----------------------------------------------------------------
echo [update] Restarting PersonalKB.exe...
start "" "%INSTALL_DIR%\PersonalKB.exe"

echo.
echo [update] Updated to %LATEST_VERSION%. Done.
exit /b 0
