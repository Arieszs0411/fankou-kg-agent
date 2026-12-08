@echo off
chcp 65001 >nul
if not exist logs mkdir logs
REM -X utf8: 日志按 UTF-8 写入，配合上方 chcp 65001 用 type 可正常显示中文
python -X utf8 scripts\check_api.py > logs\api_check.log 2>&1
if errorlevel 1 (
  type logs\api_check.log
  echo.
  echo [FAIL] API check failed. Read messages above. Fix config\config.json
  pause
  exit /b 1
)
type logs\api_check.log
echo.
echo [OK] API check finished. Details are in logs\api_check.log
pause
