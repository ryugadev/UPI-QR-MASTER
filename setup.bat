@echo off
REM gpt_signup_hybrid - 1 lenh setup + start web UI (Windows).
REM
REM Parity voi setup.sh: pin Python 3.13, cai deps tu requirements.txt,
REM wire package qua junction shim, fetch Camoufox + GeoIP, start web UI.
REM Neu may CHUA co Python 3.13 -> auto-install (winget hoac python.org silent).
REM
REM Usage:
REM   setup.bat                            (defaults: 127.0.0.1:8083)
REM   setup.bat --port 8085 --db db8085
REM   setup.bat --hide-reg --no-auth
REM   setup.bat --help
REM
REM Env override: PYTHON, HOST, PORT, GSH_DB_PATH, RUNTIME_DIR,
REM               HIDE_REG, NO_AUTH, UNSAFE_EXPOSE

setlocal enabledelayedexpansion
cd /d "%~dp0"

set "ROOT_DIR=%CD%"
set "PKG_NAME=gpt_signup_hybrid"
set "PY_VERSION_PIN=3.13.1"
set "PY_INSTALL_DIR=%LOCALAPPDATA%\Programs\Python\Python313"

REM ----- Defaults (env override neu co) -----
if not defined HOST         set "HOST=127.0.0.1"
if not defined PORT         set "PORT=8083"
if not defined GSH_DB_PATH  set "GSH_DB_PATH=runtime\data.db"
if not defined RUNTIME_DIR  set "RUNTIME_DIR=runtime"

REM ----- Parse args -----
:parse_args
if "%~1"=="" goto :parse_done
set "ARG=%~1"
set "VAL=%~2"

if /i "%ARG%"=="-h"      goto :show_help
if /i "%ARG%"=="--help"  goto :show_help

if /i "%ARG%"=="--port" (
    if "%VAL%"=="" goto :arg_missing
    set "PORT=%VAL%"
    shift & shift
    goto :parse_args
)
if /i "%ARG%"=="--host" (
    if "%VAL%"=="" goto :arg_missing
    set "HOST=%VAL%"
    shift & shift
    goto :parse_args
)
if /i "%ARG%"=="--db" (
    if "%VAL%"=="" goto :arg_missing
    set "GSH_DB_PATH=%VAL%"
    shift & shift
    goto :parse_args
)
if /i "%ARG%"=="--runtime" (
    if "%VAL%"=="" goto :arg_missing
    set "RUNTIME_DIR=%VAL%"
    shift & shift
    goto :parse_args
)
if /i "%ARG%"=="--hide-reg" (
    set "HIDE_REG=1"
    shift
    goto :parse_args
)
if /i "%ARG%"=="--no-auth" (
    set "NO_AUTH=1"
    shift
    goto :parse_args
)
if /i "%ARG%"=="--unsafe-expose-network" (
    set "UNSAFE_EXPOSE=1"
    shift
    goto :parse_args
)
if /i "%ARG%"=="--no-open-browser" (
    set "NO_OPEN_BROWSER=1"
    shift
    goto :parse_args
)

echo ERROR: unknown arg: %ARG%
echo Xem: setup.bat --help
exit /b 1

:arg_missing
echo ERROR: %ARG% thieu value
exit /b 1

:show_help
echo Usage: setup.bat [--port N] [--db PATH^|name] [--host H] [--runtime DIR] [--hide-reg] [--no-auth] [--unsafe-expose-network] [--no-open-browser]
echo.
echo   --port N                 port cho web UI (default 8083)
echo   --host H                 bind host (default 127.0.0.1)
echo   --db PATH^|name           duong dan DB (vd runtime\data2.db) hoac ten
echo                            ngan (vd db4444 -^> %%RUNTIME_DIR%%\db4444.db)
echo   --runtime DIR            runtime dir (default runtime)
echo   --hide-reg               an tab Reg (giu Get Session/UPI QR/Settings)
echo   --no-auth                TAT token auth cho /api/* (INSECURE)
echo   --unsafe-expose-network  cho phep bind non-loopback (LAN/0.0.0.0)
echo   --no-open-browser        KHONG tu mo browser sau khi start web UI
echo                            (default: tu mo tab moi voi token da gan URL)
echo.
echo Neu may chua co Python 3.13, script se tu dong cai user-scope
echo (khong can admin) qua winget hoac installer python.org.
echo.
echo Env override: PORT, HOST, GSH_DB_PATH, RUNTIME_DIR,
echo               HIDE_REG, NO_AUTH, UNSAFE_EXPOSE, NO_OPEN_BROWSER, PYTHON
exit /b 0

:parse_done

REM ----- Normalize --db shortname -> %RUNTIME_DIR%\<name>.db -----
set "HAS_SEP="
echo %GSH_DB_PATH% | findstr /c:"\" /c:"/" >nul && set "HAS_SEP=1"
set "TAIL=%GSH_DB_PATH:~-3%"
set "HAS_EXT="
if /i "%TAIL%"==".db" set "HAS_EXT=1"
if not defined HAS_SEP if not defined HAS_EXT set "GSH_DB_PATH=%RUNTIME_DIR%\%GSH_DB_PATH%.db"

REM Export env cho Python (config._lookup uu tien os.environ truoc .env)
set GSH_DB_PATH=%GSH_DB_PATH%
set RUNTIME_DIR=%RUNTIME_DIR%

echo ==============================================================
echo   gpt_signup_hybrid - auto setup + start (Windows)
echo   root:   %ROOT_DIR%
echo ==============================================================

REM ----- Detect Python 3.13 (auto-install neu chua co) -----
set "PY_RAW="

if defined PYTHON (
    set "PY_RAW=%PYTHON%"
    goto :resolve_python
)

REM Preferred: auto-installed path (idempotent giua cac lan chay)
if exist "%PY_INSTALL_DIR%\python.exe" (
    set "PY_RAW=%PY_INSTALL_DIR%\python.exe"
    goto :resolve_python
)

py -3.13 --version >nul 2>&1
if not errorlevel 1 (
    set "PY_RAW=py -3.13"
    goto :resolve_python
)

python3.13 --version >nul 2>&1
if not errorlevel 1 (
    set "PY_RAW=python3.13"
    goto :resolve_python
)

where python >nul 2>&1
if not errorlevel 1 (
    python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" > "%TEMP%\gsh_pyver_probe.txt" 2>nul
    set "PYVER="
    if exist "%TEMP%\gsh_pyver_probe.txt" set /p PYVER=<"%TEMP%\gsh_pyver_probe.txt"
    del "%TEMP%\gsh_pyver_probe.txt" >nul 2>&1
    if "!PYVER!"=="3.13" (
        set "PY_RAW=python"
        goto :resolve_python
    )
)

REM Khong tim thay -> auto-install
call :auto_install_python
if errorlevel 1 exit /b 1
if not exist "%PY_INSTALL_DIR%\python.exe" (
    echo ERROR: auto-install xong nhung %PY_INSTALL_DIR%\python.exe khong ton tai.
    exit /b 1
)
set "PY_RAW=%PY_INSTALL_DIR%\python.exe"

:resolve_python
REM Resolve PY_RAW ve full path qua sys.executable (unify quoting).
REM Dung temp-file + set /p thay for/f-in-command de tranh cmd quote-stripping
REM quirk khi PY_BIN co dau " trong lenh python -c "...".
%PY_RAW% -c "import sys; print(sys.executable)" > "%TEMP%\gsh_pybin.txt" 2>nul
set "PY_BIN="
if exist "%TEMP%\gsh_pybin.txt" set /p PY_BIN=<"%TEMP%\gsh_pybin.txt"
del "%TEMP%\gsh_pybin.txt" >nul 2>&1
if not defined PY_BIN (
    echo ERROR: khong lay duoc sys.executable tu %PY_RAW%.
    exit /b 1
)
if not exist "%PY_BIN%" (
    echo ERROR: PY_BIN "%PY_BIN%" khong ton tai.
    exit /b 1
)

"%PY_BIN%" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" > "%TEMP%\gsh_pyver.txt" 2>nul
set "PY_VERSION="
if exist "%TEMP%\gsh_pyver.txt" set /p PY_VERSION=<"%TEMP%\gsh_pyver.txt"
del "%TEMP%\gsh_pyver.txt" >nul 2>&1
if not "%PY_VERSION%"=="3.13" (
    echo ERROR: "%PY_BIN%" la Python "%PY_VERSION%", can 3.13.
    exit /b 1
)
echo   python: %PY_BIN% (%PY_VERSION%)

REM ----- Check requirements.txt -----
set "REQ_FILE=%ROOT_DIR%\requirements.txt"
if not exist "%REQ_FILE%" (
    echo ERROR: %REQ_FILE% khong ton tai.
    exit /b 1
)

REM ----- 1. Python venv -----
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" > "%TEMP%\gsh_venvver.txt" 2>nul
    set "VENV_VER="
    if exist "%TEMP%\gsh_venvver.txt" set /p VENV_VER=<"%TEMP%\gsh_venvver.txt"
    del "%TEMP%\gsh_venvver.txt" >nul 2>&1
    if not "!VENV_VER!"=="3.13" (
        echo [1/6] .venv dang dung Python !VENV_VER!, recreate cho 3.13...
        rmdir /s /q .venv
        "%PY_BIN%" -m venv .venv || goto :fail_venv
    ) else (
        echo [1/6] .venv exists ^(python 3.13^) OK
    )
) else (
    echo [1/6] Creating .venv ^(python 3.13^)...
    "%PY_BIN%" -m venv .venv || goto :fail_venv
)

set "VENV_PY=%ROOT_DIR%\.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    echo ERROR: %VENV_PY% khong ton tai sau khi tao venv.
    exit /b 1
)

REM ----- 2. Install pinned deps -----
echo [2/6] Installing dependencies ^(pinned^)...
"%VENV_PY%" -m pip install -q --upgrade pip || goto :fail_pip
"%VENV_PY%" -m pip install -q -r "%REQ_FILE%" || goto :fail_pip

REM ----- 3. Shim junction + .pth (import package bat ke ten folder) -----
echo [3/6] Wiring package import via shim junction...
"%VENV_PY%" -c "import site; print(site.getsitepackages()[0])" > "%TEMP%\gsh_sitepkg.txt" 2>nul
set "SITE_PKG="
if exist "%TEMP%\gsh_sitepkg.txt" set /p SITE_PKG=<"%TEMP%\gsh_sitepkg.txt"
del "%TEMP%\gsh_sitepkg.txt" >nul 2>&1
if not defined SITE_PKG (
    echo ERROR: khong xac dinh duoc site-packages.
    exit /b 1
)
set "SHIM_DIR=%SITE_PKG%\_gpt_signup_hybrid_shim"
if not exist "%SHIM_DIR%" mkdir "%SHIM_DIR%"
set "SHIM_LINK=%SHIM_DIR%\%PKG_NAME%"
if exist "%SHIM_LINK%" rmdir "%SHIM_LINK%" >nul 2>&1
mklink /J "%SHIM_LINK%" "%ROOT_DIR%" >nul || goto :fail_mklink
(echo %SHIM_DIR%)>"%SITE_PKG%\_gpt_signup_hybrid_root.pth"
echo   junction %SHIM_LINK%
echo            -^> %ROOT_DIR%
echo   pth      %SITE_PKG%\_gpt_signup_hybrid_root.pth

REM ----- 4. Playwright Firefox driver -----
echo [4/6] Installing Playwright Firefox ^(driver^)...
"%VENV_PY%" -m playwright install firefox || goto :fail_playwright

REM ----- 5. Camoufox binary + GeoIP -----
echo [5/6] Fetching Camoufox binary + GeoIP...
"%VENV_PY%" "%ROOT_DIR%\scripts\fetch_camoufox_geoip.py" || goto :fail_camoufox

REM ----- 6. .env (chi tao khi chua co) -----
if not exist ".env" (
    echo [6/6] Creating .env...
    >  .env echo # Browser / runtime config ^(doc boi config.load_settings^)
    >> .env echo BROWSER_ENGINE=camoufox
    >> .env echo RUNTIME_DIR=runtime
    >> .env echo BROWSER_VIEWPORT_WIDTH=1440
    >> .env echo BROWSER_VIEWPORT_HEIGHT=800
    >> .env echo BROWSER_USE_PROFILE_TEMPLATE=true
    >> .env echo BROWSER_PROFILE_TEMPLATE_DIR=runtime/profiles/template
    >> .env echo BROWSER_CAMOUFOX_PROFILE_DIR=runtime/profiles/camoufox_template
    >> .env echo.
    >> .env echo # Web UI config ^(doc boi web.manager^)
    >> .env echo HYBRID_MAX_CONCURRENT=2
    >> .env echo HYBRID_OUTLOOK_PROXY=
    >> .env echo HYBRID_JOB_TIMEOUT=240
    echo   .env created
) else (
    echo [6/6] .env exists OK
)

REM ----- Runtime dirs (theo %RUNTIME_DIR%, ho tro instance rieng) -----
for %%d in (profiles\template profiles\camoufox_template sessions outlook_state outlook_pool har_hybrid) do (
    if not exist "%RUNTIME_DIR%\%%d" mkdir "%RUNTIME_DIR%\%%d"
)

REM ----- Build optional flags cho lenh web -----
set "HIDE_REG_FLAG="
if defined HIDE_REG if not "%HIDE_REG%"=="0" set "HIDE_REG_FLAG=--hide-reg"
set "NO_AUTH_FLAG="
if defined NO_AUTH if not "%NO_AUTH%"=="0" set "NO_AUTH_FLAG=--no-auth"
set "UNSAFE_FLAG="
if defined UNSAFE_EXPOSE if not "%UNSAFE_EXPOSE%"=="0" set "UNSAFE_FLAG=--unsafe-expose-network"

REM --open-browser default ON (bootstrap UX). User co the opt-out qua
REM --no-open-browser hoac env NO_OPEN_BROWSER=1.
set "OPEN_BROWSER_FLAG=--open-browser"
if defined NO_OPEN_BROWSER if not "%NO_OPEN_BROWSER%"=="0" set "OPEN_BROWSER_FLAG="

echo.
echo ==============================================================
echo   Setup done. Starting web UI...
echo   -^> http://%HOST%:%PORT%/
echo   DB:      %GSH_DB_PATH%
echo   RUNTIME: %RUNTIME_DIR%
if defined HIDE_REG_FLAG echo   MODE:    hide-reg ^(tab Reg an^)
if defined NO_AUTH_FLAG  echo   AUTH:    TAT ^(no-auth, INSECURE^)
if defined UNSAFE_FLAG   echo   EXPOSE:  non-loopback bind
if defined OPEN_BROWSER_FLAG (
    echo   BROWSER: tu mo tab moi ^(token gan URL^)
) else (
    echo   BROWSER: KHONG tu mo ^(--no-open-browser^)
)
echo.
echo   Paste combo vao textarea + bam Run.
echo   Format: email^|password^|refresh_token^|client_id
echo ==============================================================
echo.

"%VENV_PY%" -m gpt_signup_hybrid web --host %HOST% --port %PORT% %HIDE_REG_FLAG% %NO_AUTH_FLAG% %UNSAFE_FLAG% %OPEN_BROWSER_FLAG%
set "WEB_RC=%ERRORLEVEL%"

if not "%WEB_RC%"=="0" (
    echo.
    echo Web UI thoat voi ma loi %WEB_RC%.
    pause
)
exit /b %WEB_RC%


REM ==============================================================
REM  Subroutines
REM ==============================================================

:auto_install_python
echo.
echo Python 3.13 khong tim thay tren PATH. Auto-installing user-scope...
echo   Target: %PY_INSTALL_DIR%
echo.

REM --- Method 1: winget (Windows 10 1809+ / Windows 11) ---
where winget >nul 2>&1
if not errorlevel 1 (
    echo   [install] winget install Python.Python.3.13 --scope user ...
    winget install --id Python.Python.3.13 -e --scope user --silent --accept-source-agreements --accept-package-agreements
    if exist "%PY_INSTALL_DIR%\python.exe" (
        echo   [install] winget OK.
        exit /b 0
    )
    echo   [install] winget khong tao "%PY_INSTALL_DIR%\python.exe", thu direct download...
)

REM --- Method 2: direct download tu python.org ---
set "PY_URL=https://www.python.org/ftp/python/%PY_VERSION_PIN%/python-%PY_VERSION_PIN%-amd64.exe"
set "PY_INSTALLER=%TEMP%\gpt_signup_py%PY_VERSION_PIN%_installer.exe"

echo   [install] Downloading %PY_URL%
if exist "%PY_INSTALLER%" del "%PY_INSTALLER%" >nul 2>&1

curl.exe --version >nul 2>&1
if not errorlevel 1 (
    curl.exe -fSL --retry 3 --retry-delay 2 -o "%PY_INSTALLER%" "%PY_URL%"
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; try { Invoke-WebRequest -Uri '%PY_URL%' -OutFile '%PY_INSTALLER%' -UseBasicParsing } catch { exit 1 }"
)

if not exist "%PY_INSTALLER%" (
    echo ERROR: khong download duoc Python installer.
    echo   Kiem tra internet + tai thu cong tu https://www.python.org/downloads/
    exit /b 1
)

echo   [install] Silent install -^> %PY_INSTALL_DIR% ...
"%PY_INSTALLER%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0 SimpleInstall=1 TargetDir="%PY_INSTALL_DIR%"
set "INST_RC=%ERRORLEVEL%"
del "%PY_INSTALLER%" >nul 2>&1

if not "%INST_RC%"=="0" (
    echo ERROR: silent install exit code %INST_RC%.
    echo   Thu chay lai setup.bat, hoac cai thu cong tu python.org.
    exit /b 1
)

if not exist "%PY_INSTALL_DIR%\python.exe" (
    echo ERROR: install xong nhung "%PY_INSTALL_DIR%\python.exe" khong ton tai.
    exit /b 1
)
echo   [install] Python %PY_VERSION_PIN% installed.
exit /b 0


:fail_venv
echo ERROR: khong tao duoc venv voi "%PY_BIN%".
exit /b 1

:fail_pip
echo ERROR: pip install that bai. Kiem tra network + requirements.txt.
exit /b 1

:fail_mklink
echo ERROR: mklink /J that bai. Windows co the chan junction creation.
echo   Thu bat "Developer Mode" trong Settings ^> Update ^& Security ^> For Developers.
exit /b 1

:fail_playwright
echo ERROR: playwright install firefox that bai.
exit /b 1

:fail_camoufox
echo ERROR: fetch Camoufox binary/GeoIP that bai.
exit /b 1
