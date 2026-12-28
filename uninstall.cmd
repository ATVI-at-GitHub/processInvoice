@echo off
REM processInvoice uninstall - version 0.1.0
REM Removes what setup.cmd installed: the Python environment .venv in this folder.
REM Does not touch: invoices, invoiceList.xlsx, config.toml, the scripts, Python, Ollama, models.
setlocal
cd /d "%~dp0"
echo === processInvoice uninstall ===
echo Folder: %CD%
echo.

if not exist "process_invoices.py" goto :wrongfolder
if not exist ".venv" goto :novenv
if not exist ".venv\pyvenv.cfg" goto :notavenv

echo This deletes the Python environment and all packages in it:
echo   %CD%\.venv
choice /c YN /n /m "Continue? [Y/N] "
if not "%ERRORLEVEL%"=="1" goto :cancelled

echo.
echo pip also keeps downloaded copies of packages in a cache for your Windows user.
echo Clearing it is safe. Other Python projects keep working.
choice /c YN /n /m "Clear the pip cache too? [Y/N] "
if not "%ERRORLEVEL%"=="1" goto :remove
".venv\Scripts\python.exe" -m pip cache purge --disable-pip-version-check

:remove
echo.
echo Removing .venv ...
rmdir /s /q ".venv"
if exist ".venv" goto :inuse
if exist "__pycache__" rmdir /s /q "__pycache__"
if exist "invoiceflow\__pycache__" rmdir /s /q "invoiceflow\__pycache__"
echo.
echo Done. All packages installed by setup.cmd are removed.
pause
exit /b 0

:wrongfolder
echo ERROR: process_invoices.py is not in this folder.
echo Put uninstall.cmd next to setup.cmd and run it again.
pause
exit /b 1

:novenv
echo Nothing to remove: there is no .venv in this folder.
pause
exit /b 0

:notavenv
echo ERROR: .venv does not look like a Python environment. Nothing was deleted.
pause
exit /b 1

:inuse
echo.
echo ERROR: .venv could not be removed completely. A file is probably in use.
echo Close run_script.cmd, VS Code and other Python windows, then delete the
echo folder .venv in Explorer.
pause
exit /b 1

:cancelled
echo Cancelled. Nothing was deleted.
pause
exit /b 0
