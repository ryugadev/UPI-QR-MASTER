@echo off
REM gpt_signup_hybrid - fast start web UI (skip bootstrap).
REM
REM Dung sau khi setup.bat da chay lan dau tien (venv + deps + browsers da
REM cai). start.bat KHONG cai lai deps -> khoi dong web UI trong ~1s va tu
REM mo tab browser voi token da gan URL.
REM
REM Neu .venv chua co -> fallback goi setup.bat (full bootstrap).
REM
REM Usage:
REM   start.bat                          (defaults: 127.0.0.1:8083, mo browser)
REM   start.bat --port 8085
REM   start.bat --hide-reg --no-auth
REM   start.bat --no-open-browser        (khong tu mo browser)

setlocal enabledelayedexpansion
cd /d "%~dp0"

set "ROOT_DIR=%CD%"
set "VENV_PY=%ROOT_DIR%\.venv\Scripts\python.exe"

REM Fast-path chi khi .venv da san sang. Neu missing -> setup.bat (full
REM bootstrap + start). setup.bat cung honor cac flag duoi day nen forward
REM %* xuong luon.
if not exist "%VENV_PY%" (
    echo [start] .venv chua ton tai - can chay setup.bat truoc.
    echo         Auto-forward -^> setup.bat %*
    call "%ROOT_DIR%\setup.bat" %*
    exit /b %ERRORLEVEL%
)

REM ----- Defaults (env override neu co) -----
if not defined HOST         set "HOST=127.0.0.1"
if not defined PORT         set "PORT=8083"
if not defined GSH_DB_PATH  set "GSH_DB_PATH=runtime\data.db"
if not defined RUNTIME_DIR  set "RUNTIME_DIR=runtime"

REM ----- Parse args (giu tuong duong setup.bat) -----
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
echo Xem: start.bat --help
exit /b 1

:arg_missing
echo ERROR: %ARG% thieu value
exit /b 1

:show_help
echo Usage: start.bat [--port N] [--db PATH^|name] [--host H] [--runtime DIR] [--hide-reg] [--no-auth] [--unsafe-expose-network] [--no-open-browser]
echo.
echo Fast-path start web UI (KHONG cai lai deps). Neu .venv thieu -^>
echo tu dong goi setup.bat de bootstrap.
exit /b 0

:parse_done

REM ----- Normalize --db shortname -----
set "HAS_SEP="
echo %GSH_DB_PATH% | findstr /c:"\" /c:"/" >nul && set "HAS_SEP=1"
set "TAIL=%GSH_DB_PATH:~-3%"
set "HAS_EXT="
if /i "%TAIL%"==".db" set "HAS_EXT=1"
if not defined HAS_SEP if not defined HAS_EXT set "GSH_DB_PATH=%RUNTIME_DIR%\%GSH_DB_PATH%.db"

set GSH_DB_PATH=%GSH_DB_PATH%
set RUNTIME_DIR=%RUNTIME_DIR%

REM ----- Build optional flags -----
set "HIDE_REG_FLAG="
if defined HIDE_REG if not "%HIDE_REG%"=="0" set "HIDE_REG_FLAG=--hide-reg"
set "NO_AUTH_FLAG="
if defined NO_AUTH if not "%NO_AUTH%"=="0" set "NO_AUTH_FLAG=--no-auth"
set "UNSAFE_FLAG="
if defined UNSAFE_EXPOSE if not "%UNSAFE_EXPOSE%"=="0" set "UNSAFE_FLAG=--unsafe-expose-network"
set "OPEN_BROWSER_FLAG=--open-browser"
if defined NO_OPEN_BROWSER if not "%NO_OPEN_BROWSER%"=="0" set "OPEN_BROWSER_FLAG="

echo ==============================================================
echo   gpt_signup_hybrid - fast start (skip bootstrap)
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
