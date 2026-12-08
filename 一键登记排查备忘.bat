@echo off
chcp 65001 >nul
setlocal

set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=%CD%"

python "%~dp0memo.py" "%TARGET%"
echo.
pause
