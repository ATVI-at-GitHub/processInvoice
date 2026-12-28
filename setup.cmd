@echo off
REM processInvoice setup - version 0.9.1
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

REM A fresh environment for every version, so no old packages are left over.
if exist ".venv" (
    echo Removing the old Python environment .venv ...
    rmdir /s /q ".venv"
    if exist ".venv" (
        echo ERROR: .venv could not be removed. Is the tool still running?
        goto :fail
    )
)
echo Creating the Python environment in .venv ...
%PY% -m venv .venv
if errorlevel 1 goto :fail

REM Exact versions, verified by SHA-256 hashes (see TOOLS.md).
echo Installing packages ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --require-hashes --only-binary=:all: -r requirements.txt
if errorlevel 1 goto :fail
REM PyMuPDF without its optional dependencies (onnxruntime, numpy, ...), which this tool does not use.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-deps --require-hashes --only-binary=:all: -r requirements-pymupdf.txt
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
