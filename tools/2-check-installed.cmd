@echo off
REM AnswerFloat - check whether the extension is installed
set "PY=python"
where python >nul 2>nul
if errorlevel 1 set "PY=py"
"%PY%" "%~dp0check-installed.py" %*
echo.
pause
