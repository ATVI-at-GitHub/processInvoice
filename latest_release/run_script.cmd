@echo off
REM processInvoice run - version 0.9.1
REM Runs the whole invoice workflow. Double-click, or call from cmd with options:
REM   run_script.cmd --dry-run                  show what would happen, change nothing
REM   run_script.cmd --config config_test.toml  use the test folder
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: The Python environment is missing. Run setup.cmd first.
    pause
    exit /b 2
)
REM Safeguard: ONNX Runtime telemetry off (ONNX Runtime is not installed, see TOOLS.md).
set "ORT_DISABLE_TELEMETRY=1"
".venv\Scripts\python.exe" process_invoices.py %*
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
