@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
echo The fair test: 40 new questions, then the two-step grader. Plug in the charger and close heavy apps.
".venv\Scripts\python.exe" fresh.py
echo.
pause
