@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
echo This makes today's scores the accepted ones, even if they are lower than before.
set /p sure=Type yes to go on: 
if /i not "%sure%"=="yes" goto end
".venv\Scripts\python.exe" gate.py --accept
:end
echo.
pause
