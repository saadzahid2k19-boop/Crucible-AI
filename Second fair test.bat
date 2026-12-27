@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
echo The second fair test: 60 new answers, graded by the old and the new grader. About 20 to 35 minutes. The laptop stays cool.
".venv\Scripts\python.exe" improve.py --fair
echo.
pause
