@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
echo Grading with small models on this laptop. Plug in the charger and close games and heavy apps.
".venv\Scripts\python.exe" laptop.py
echo.
pause
