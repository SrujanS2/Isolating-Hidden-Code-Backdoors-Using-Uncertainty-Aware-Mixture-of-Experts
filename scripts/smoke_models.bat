@echo off
REM scripts\smoke_models.bat - real-model smoke test. Log: results\smoke_log.txt
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
python scripts\smoke_models.py > results\smoke_log.txt 2>&1
echo === exit %ERRORLEVEL% === >> results\smoke_log.txt
type results\smoke_log.txt
pause
