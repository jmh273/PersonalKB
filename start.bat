@echo off
setlocal
REM start.bat - one-click local test environment (backend + frontend).
REM For a person to try the app. Automated verification (unit tests, e2e) does not use this script.
REM Set PKB_NO_BROWSER to any value for automation: no browser, no pause.
REM Exit codes: 0 ok, 2 tool missing, 3 file missing, 4 port in use, 5 npm ci / no lock file,
REM             6 migration failed, 7 backend not ready, 8 frontend not ready, 9 proxy cannot reach backend.

REM ---- Settings (values, not measurements) ---------------------------------
set "BACKEND_WAIT_TRIES=60"
set "FRONTEND_WAIT_TRIES=60"
set "BACKEND_PORT=8761"
set "TAG_BACKEND=personalkb-devenv-backend"
set "TAG_FRONTEND=personalkb-devenv-frontend"
set "ROOT=%~dp0"

REM Remember whether a console user is present BEFORE we override NO_BROWSER below.
set "QUIET="
if defined PKB_NO_BROWSER set "QUIET=1"

echo.
echo [start] Test environment for personalkb
echo.

REM ---- Step 1: tools -------------------------------------------------------
where uv >nul 2>&1
if errorlevel 1 goto :no_uv
where npm >nul 2>&1
if errorlevel 1 goto :no_npm
where curl.exe >nul 2>&1
if errorlevel 1 goto :no_curl

REM ---- Step 2: files (rooted at this script, not at the current directory) --
if not exist "%ROOT%backend\pyproject.toml" set "MISSING=backend\pyproject.toml"
if not exist "%ROOT%backend\pyproject.toml" goto :no_file
if not exist "%ROOT%backend\__main__.py" set "MISSING=backend\__main__.py"
if not exist "%ROOT%backend\__main__.py" goto :no_file
if not exist "%ROOT%frontend\package.json" set "MISSING=frontend\package.json"
if not exist "%ROOT%frontend\package.json" goto :no_file

REM ---- Step 3: ports (backend port, frontend port = backend port + 1) ------
if %BACKEND_PORT% GTR 65534 goto :port_range
set /a FRONTEND_PORT=BACKEND_PORT+1
call :port_busy %BACKEND_PORT% backend [start]
if errorlevel 1 goto :port_in_use
call :port_busy %FRONTEND_PORT% frontend [start]
if errorlevel 1 goto :port_in_use

REM ---- Step 4: frontend dependencies ---------------------------------------
if exist "%ROOT%frontend\node_modules" goto :deps_ok
if not exist "%ROOT%frontend\package-lock.json" goto :no_lock
echo [start] frontend\node_modules is missing; running npm ci (first run downloads packages)...
pushd "%ROOT%frontend"
call npm ci
set "NPM_RC=%ERRORLEVEL%"
popd
if not "%NPM_RC%"=="0" goto :npm_failed
:deps_ok

REM ---- Pin the backend settings so backend\.env cannot change them ---------
set "PKB_PORT=%BACKEND_PORT%"
set "PKB_HOST=127.0.0.1"
set "PKB_MODE=desktop"
set "PKB_NO_BROWSER=1"
set "VITE_API_PROXY_PORT=%BACKEND_PORT%"

REM ---- Step 5: migration (same function the packaged app runs) -------------
echo [start] Applying database migration (first run downloads packages)...
pushd "%ROOT%backend"
uv run python -c "import sys; from app.db_migrations import upgrade_database; sys.exit(0 if upgrade_database() else 1)"
set "MIGRATE_RC=%ERRORLEVEL%"
popd
if not "%MIGRATE_RC%"=="0" goto :migrate_failed

REM ---- Step 6: backend in its own window, then poll the health endpoint ----
echo [start] Starting backend on port %BACKEND_PORT% in a new window...
start "%TAG_BACKEND%" /D "%ROOT%backend" cmd /k "title %TAG_BACKEND%&& uv run python __main__.py"
set "TRY=0"
:wait_backend
curl.exe --noproxy "*" -s -f -o nul --max-time 2 http://127.0.0.1:%BACKEND_PORT%/api/v1/health
if not errorlevel 1 goto :backend_ok
set /a TRY+=1
if %TRY% GEQ %BACKEND_WAIT_TRIES% goto :backend_timeout
ping -n 2 127.0.0.1 >nul
goto :wait_backend
:backend_ok
echo [start] Backend answers /api/v1/health.

REM ---- Step 7: frontend in its own window, then poll its home page ---------
echo [start] Starting frontend on port %FRONTEND_PORT% in a new window...
start "%TAG_FRONTEND%" /D "%ROOT%frontend" cmd /k "title %TAG_FRONTEND%&& npm run dev -- --host 127.0.0.1 --port %FRONTEND_PORT% --strictPort"
set "TRY=0"
:wait_frontend
curl.exe --noproxy "*" -s -f -o nul --max-time 2 http://127.0.0.1:%FRONTEND_PORT%/
if not errorlevel 1 goto :frontend_ok
set /a TRY+=1
if %TRY% GEQ %FRONTEND_WAIT_TRIES% goto :frontend_timeout
ping -n 2 127.0.0.1 >nul
goto :wait_frontend
:frontend_ok
echo [start] Frontend answers /.

REM ---- Step 8: through the frontend proxy to the backend -------------------
curl.exe --noproxy "*" -s -f -o nul --max-time 5 http://127.0.0.1:%FRONTEND_PORT%/api/v1/health
if errorlevel 1 goto :proxy_failed

REM ---- Step 9: done --------------------------------------------------------
echo.
echo [start] Ready.
echo   Frontend : http://127.0.0.1:%FRONTEND_PORT%/
echo   Backend  : http://127.0.0.1:%BACKEND_PORT%/
echo   API docs : http://127.0.0.1:%BACKEND_PORT%/docs
echo   Each service runs in its own window. Run stop.bat to stop both.
echo.
if not defined QUIET start "" http://127.0.0.1:%FRONTEND_PORT%/
if not defined QUIET pause
exit /b 0

REM ---- Failure paths: say why, stop, exit with the step's code -------------
:no_uv
echo [start] ERROR: uv not found on PATH. Install it from https://docs.astral.sh/uv/ and reopen this window.
set "RC=2"
goto :fail
:no_npm
echo [start] ERROR: npm not found on PATH. Install Node.js and reopen this window.
set "RC=2"
goto :fail
:no_curl
echo [start] ERROR: curl.exe not found on PATH. It ships with Windows 10 and later; check that the Windows System32 folder is on PATH.
set "RC=2"
goto :fail
:no_file
echo [start] ERROR: %MISSING% is missing under %ROOT%
set "RC=3"
goto :fail
:port_range
echo [start] ERROR: backend port %BACKEND_PORT% is too large; the frontend port is backend port + 1 and must be 65535 or less.
set "RC=4"
goto :fail
:port_in_use
echo [start] If that is a previous test environment, run stop.bat first. start.bat never ends a process it did not start.
set "RC=4"
goto :fail
:no_lock
echo [start] ERROR: frontend\node_modules is missing and frontend\package-lock.json does not exist. Run npm install in frontend first and commit the lock file.
set "RC=5"
goto :fail
:npm_failed
echo [start] ERROR: npm ci failed in frontend with exit code %NPM_RC%.
set "RC=5"
goto :fail
:migrate_failed
echo [start] ERROR: migration failed (exit code %MIGRATE_RC%); the backend was not started. See the message above.
set "RC=6"
goto :fail
:backend_timeout
echo [start] ERROR: backend did not answer /api/v1/health after %BACKEND_WAIT_TRIES% tries. Read the message in the backend window, then run stop.bat.
set "RC=7"
goto :fail
:frontend_timeout
echo [start] ERROR: frontend did not answer / after %FRONTEND_WAIT_TRIES% tries. Read the message in the frontend window, then run stop.bat.
set "RC=8"
goto :fail
:proxy_failed
echo [start] ERROR: the frontend is up but its /api proxy cannot reach the backend on port %BACKEND_PORT%. Check proxy settings in frontend\vite.config.ts, then run stop.bat.
set "RC=9"
goto :fail
:fail
echo.
echo [start] Launch aborted.
if not defined QUIET pause
exit /b %RC%

REM ---- Subroutine: is anything LISTENING on a port? ------------------------
REM Matches the local-address column exactly (a colon before the port, a space after it), IPv4 and IPv6.
REM Usage: call :port_busy PORT LABEL PREFIX. Exit 1 and prints the owner when busy, 0 when free.
:port_busy
set "OWNER_PID="
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":%~1 .*LISTENING"') do set "OWNER_PID=%%p"
if not defined OWNER_PID exit /b 0
set "OWNER_IMG=unknown"
for /f "tokens=1 delims=," %%i in ('tasklist /FI "PID eq %OWNER_PID%" /FO CSV /NH 2^>nul') do set "OWNER_IMG=%%~i"
if "%OWNER_IMG:~0,5%"=="INFO:" set "OWNER_IMG=unknown"
echo %~3 ERROR: %~2 port %~1 is in use by PID %OWNER_PID% (image %OWNER_IMG%)
exit /b 1
