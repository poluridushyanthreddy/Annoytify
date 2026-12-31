@echo off
setlocal

cd /d "%~dp0" || exit /b 1
set "UV_EXE=C:\Users\DUSHYANT\AppData\Local\Programs\Python\Python310\Scripts\uv.exe"
if not exist "%UV_EXE%" (
    echo uv.exe was not found at the configured path. 1>&2
    exit /b 1
)

set "ONCE_FLAG="
set "SEND_FLAG="
set "MODE_LABEL=dry-run mode"

:parse_options
if "%~1"=="" goto start_worker
if /i "%~1"=="--once" (
    set "ONCE_FLAG=--once"
) else if /i "%~1"=="--send" (
    set "SEND_FLAG=--send"
    set "MODE_LABEL=live Telegram mode"
) else (
    echo Usage: start-reminder-worker.cmd [--once] [--send] 1>&2
    exit /b 2
)
shift
goto parse_options

:start_worker
if not defined ANNOYTIFY_LOG_DIR set "ANNOYTIFY_LOG_DIR=%LOCALAPPDATA%\Annoytify"
if not exist "%ANNOYTIFY_LOG_DIR%\." mkdir "%ANNOYTIFY_LOG_DIR%" || exit /b 1
set "WORKER_LOG=%ANNOYTIFY_LOG_DIR%\reminder-worker.log"

echo [%DATE% %TIME%] Starting Annoytify reminder worker in %MODE_LABEL%.>>"%WORKER_LOG%"
"%UV_EXE%" run --locked --no-sync --env-file .env python -m reminder_worker --timezone Asia/Kolkata %ONCE_FLAG% %SEND_FLAG% >>"%WORKER_LOG%" 2>&1
set "WORKER_EXIT=%ERRORLEVEL%"
echo [%DATE% %TIME%] Worker exited with code %WORKER_EXIT%.>>"%WORKER_LOG%"
exit /b %WORKER_EXIT%
