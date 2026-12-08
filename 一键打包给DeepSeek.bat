@echo off
chcp 65001 >nul
setlocal

set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=%CD%"

echo [DeepSeek FastFix Kit] 正在准备本地预处理打包...
python "%~dp0ctx_pack.py" "%TARGET%"
echo.
pause
