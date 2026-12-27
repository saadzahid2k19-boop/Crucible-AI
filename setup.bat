@echo off
cd /d "%~dp0"
echo Setting up Crucible AI (about a minute)...
if not exist .venv py -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 goto failed
echo.
echo Setup finished. Next: double-click "Mark answers.bat".
goto end
:failed
echo.
echo Something went wrong. Send Claude a screenshot of this window.
:end
echo.
pause
