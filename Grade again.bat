@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
echo Grading again with the improved grader (about 5 minutes)...
".venv\Scripts\python.exe" grade.py
if errorlevel 1 goto end
".venv\Scripts\python.exe" report.py > results\report.txt
".venv\Scripts\python.exe" live.py
:end
echo.
pause
