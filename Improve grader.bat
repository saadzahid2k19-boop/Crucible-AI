@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
echo Practice round for the improved grader: 32 answers, about 10 to 20 minutes. The laptop stays cool, Gemini does the work.
".venv\Scripts\python.exe" improve.py
echo.
pause
