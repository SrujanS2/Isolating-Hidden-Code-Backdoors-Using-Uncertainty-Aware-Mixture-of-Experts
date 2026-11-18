@echo off
REM scripts\verify_build.bat - reinstall the package and run the test suite.
REM Double-click it, or run from the project folder. Log: results\verify_log.txt
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
echo === pip install -e .[dev] === > results\verify_log.txt
python -m pip install -e ".[dev]" >> results\verify_log.txt 2>&1
echo === pytest === >> results\verify_log.txt
python -m pytest -q -rs >> results\verify_log.txt 2>&1
echo === exit %ERRORLEVEL% === >> results\verify_log.txt
type results\verify_log.txt
echo.
echo Done. Log saved to results\verify_log.txt
pause
