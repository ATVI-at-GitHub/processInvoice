@echo off
REM processInvoice setup - version 0.1.0
REM Run once after copying a new version. Creates the Python environment in .venv,
REM installs the packages and checks the system (changes nothing in the data folder).
REM Optional: setup.cmd --config config_test.toml  (checks the test folder instead)
setlocal
cd /d "%~dp0"
echo === processInvoice setup ===

set "PY="
py -3.14 --version >nul 2>&1 && set "PY=py -3.14"
if not defined PY (
    python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo ERROR: Python 3.14 not found. Install it from python.org, then run setup.cmd again.
    goto :fail
)
echo Using:
%PY% --version

if not exist ".venv\Scripts\python.exe" (
    echo Creating the Python environment in .venv ...
    %PY% -m venv .venv
    if errorlevel 1 goto :fail
)

echo Installing packages ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail

echo.
echo Checking the system ...
".venv\Scripts\python.exe" process_invoices.py --check %*
if errorlevel 1 (
    echo.
    echo Setup finished, but the check reported problems ^(see [FAIL] above^).
    goto :end
)
echo.
echo Setup finished. Start the workflow with run_script.cmd
goto :end

:fail
echo.
echo Setup FAILED. See the messages above.
pause
exit /b 1

:end
pause
exit /b 0
