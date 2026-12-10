@echo off
setlocal
REM stop.bat - stops ONLY the two windows that start.bat opened (found by the title marker in
REM the cmd.exe command line), together with their child processes. It never kills by port or image name.
REM Exit codes: 0 both ports free, 1 a port is still in use by something else (or port out of range).
REM Set PKB_NO_BROWSER to any value for automation: no pause.

set "STOP_WAIT_TRIES=10"
set "BACKEND_PORT=8761"

set "QUIET="
if defined PKB_NO_BROWSER set "QUIET=1"

echo.
if %BACKEND_PORT% GTR 65534 goto :port_range
set /a FRONTEND_PORT=BACKEND_PORT+1

REM The marker is assembled inside PowerShell, so no process command line of this query
REM contains the full marker text (otherwise the query would match itself).
REM Only cmd.exe processes whose command line carries the marker are ended, with /T for their children.
REM A failed query exits 2 (goes to :query_failed, overall exit 1). taskkill may report a child that already exited with the tree;
REM that is not an error here (exit 0 after the loop), the port check below is the verdict.
powershell -NoProfile -Command "$base = 'personalkb-devenv-'; $tags = @(($base + 'backend'), ($base + 'frontend')); $found = @(); try { $found = @(Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object { $_.Name -eq 'cmd.exe' -and $_.ProcessId -ne $PID -and ($_.CommandLine -like ('*title ' + $tags[0] + '*') -or $_.CommandLine -like ('*title ' + $tags[1] + '*')) }) } catch { exit 2 }; if ($found.Count -eq 0) { Write-Host '[stop] No test environment window found.' }; foreach ($p in $found) { Write-Host ('[stop] Stopping window PID ' + $p.ProcessId + ' and its children'); taskkill /PID $p.ProcessId /T /F 2>&1 | Out-Null }; exit 0"
if errorlevel 1 goto :query_failed

REM ---- Both ports must be free now -----------------------------------------
set "TRY=0"
:wait_ports
call :port_busy %BACKEND_PORT% backend >nul
set "BUSY_BACKEND=%ERRORLEVEL%"
call :port_busy %FRONTEND_PORT% frontend >nul
set "BUSY_FRONTEND=%ERRORLEVEL%"
if "%BUSY_BACKEND%%BUSY_FRONTEND%"=="00" goto :ports_free
set /a TRY+=1
if %TRY% GEQ %STOP_WAIT_TRIES% goto :still_busy
ping -n 2 127.0.0.1 >nul
goto :wait_ports

:ports_free
echo [stop] Ports %BACKEND_PORT% and %FRONTEND_PORT% are free.
echo [stop] Done.
if not defined QUIET pause
exit /b 0

:still_busy
if not "%BUSY_BACKEND%"=="0" call :port_busy %BACKEND_PORT% backend
if not "%BUSY_FRONTEND%"=="0" call :port_busy %FRONTEND_PORT% frontend
echo [stop] That process was not started by start.bat, so stop.bat will not touch it.
echo [stop] Done with errors.
if not defined QUIET pause
exit /b 1

:port_range
echo [stop] ERROR: backend port %BACKEND_PORT% is too large; the frontend port is backend port + 1 and must be 65535 or less.
if not defined QUIET pause
exit /b 1

:query_failed
echo [stop] ERROR: could not query running processes with PowerShell.
if not defined QUIET pause
exit /b 1

REM ---- Subroutine: is anything LISTENING on a port? ------------------------
REM Matches the local-address column exactly (a colon before the port, a space after it), IPv4 and IPv6.
REM Usage: call :port_busy PORT LABEL. Exit 1 and prints the owner when busy, 0 when free.
:port_busy
set "OWNER_PID="
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":%~1 .*LISTENING"') do set "OWNER_PID=%%p"
if not defined OWNER_PID exit /b 0
set "OWNER_IMG=unknown"
for /f "tokens=1 delims=," %%i in ('tasklist /FI "PID eq %OWNER_PID%" /FO CSV /NH 2^>nul') do set "OWNER_IMG=%%~i"
if "%OWNER_IMG:~0,5%"=="INFO:" set "OWNER_IMG=unknown"
echo [stop] ERROR: %~2 port %~1 is in use by PID %OWNER_PID% (image %OWNER_IMG%)
exit /b 1
