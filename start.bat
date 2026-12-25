@echo off
chcp 65001 >nul
setlocal EnableExtensions

set "WB_DIR=%~dp0"
if "%WB_DIR:~-1%"=="\" set "WB_DIR=%WB_DIR:~0,-1%"

if exist "%WB_DIR%\runtime\ffmpeg\ffmpeg.exe" (
    set "PATH=%WB_DIR%\runtime\ffmpeg;%PATH%"
)

set "PY_EXE="
if exist "%WB_DIR%\runtime\python\python.exe" (
    set "PY_EXE=%WB_DIR%\runtime\python\python.exe"
) else if exist "%WB_DIR%\.venv\Scripts\python.exe" (
    set "PY_EXE=%WB_DIR%\.venv\Scripts\python.exe"
) else (
    where python >nul 2>nul && set "PY_EXE=python"
)

if "%PY_EXE%"=="" (
    echo [ERROR] Python executable not found. Please install Python 3.11+ or run scripts\setup_dev.ps1.
    pause
    exit /b 1
)

if not exist "%WB_DIR%\frontend\dist\index.html" (
    echo [INFO] frontend\dist not found. Building frontend with pnpm...
    pushd "%WB_DIR%\frontend"
    call pnpm build
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend build failed.
        pause
        exit /b 1
    )
    popd
)

echo Starting MUSE SWAP Workbench at http://127.0.0.1:18765 ...
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:18765"

"%PY_EXE%" "%WB_DIR%\backend\run_server.py"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo [ERROR] Server exited with code %RC%.
    pause
)
exit /b %RC%
