@echo off
chcp 65001 >nul
@echo off
setlocal
title 多宝山地质知识图谱 - 一键抽取
cd /d "%~dp0"
if not exist logs mkdir logs
if not exist output mkdir output
if not exist cache mkdir cache
if not exist cache\llm_cache mkdir cache\llm_cache

for /f "delims=" %%T in ('powershell -NoProfile -Command "Get-Date -Format 'yyyy-MM-dd HH:mm:ss'"') do set "START_TS=%%T"

REM --------- output 非空：残留结果提示 ---------
dir /b /a "output\*" 2>nul | findstr /r "^" >nul
if errorlevel 1 goto AFTER_RES_CHECK
echo.
echo 【注意】检测到 output 中有上次运行的结果文件！
echo 如果直接运行，新旧结果可能混淆。
echo.
echo 建议：先运行「清除缓存.bat」清理后再抽取。
echo.
set /p "RES_IN=请选择 [Y] 忽略并继续  [N] 退出去清理: "
if /i "%RES_IN%"=="Y" goto AFTER_RES_CHECK
echo 已退出。建议先运行「清除缓存.bat」或通过资源管理器备份/清空 output。
pause
exit /b 1

:AFTER_RES_CHECK
set HAS_INPUT=0
if exist input\*.docx set HAS_INPUT=1
if exist input\*.doc set HAS_INPUT=1
if exist input\*.pdf set HAS_INPUT=1
if exist input\*.txt set HAS_INPUT=1
if "%HAS_INPUT%"=="0" goto INPUT_FAIL

cls
@echo off
echo ============================================================
echo   多宝山地质知识图谱 - 一键抽取
echo ============================================================
echo.
echo 开始时间：%START_TS%
echo.

echo [1/4] 检查 API 连接...
python scripts\check_api.py --check-key-only > logs\run.log
if errorlevel 1 goto API_CHECK_FAIL
echo       API 连接正常。
echo.

echo [2/4] 正在抽取，请耐心等待...
echo       下方进度为实时进度：
echo.
ver >nul 2>nul
python scripts\run_extract.py ^
  -i input ^
  -o output ^
  --profile acceptance ^
  --prompt-version gt_constrained_v1 ^
  --llm-mode deepseek ^
  --enable-relation-fallback ^
  --enable-cache ^
  --cache-dir cache\llm_cache ^
  --speed-mode normal ^
  --llm-concurrency 1 ^
  --temperature 0 ^
  --random-seed 42 >> logs\run.log
if errorlevel 1 goto EXTRACT_FAIL
echo.

goto POSTPROCESS

:INPUT_FAIL
echo 未检测到可抽取文档，请将 .docx、.doc、.pdf 或 .txt 文件放入 input 文件夹后重新运行。
pause
endlocal
exit /b 1

:API_CHECK_FAIL
echo.
echo ============================================================
echo   API 检查未通过
echo ------------------------------------------------------------
echo 可能原因：
echo   - config.json 中 API 地址、Key 或模型名称填写错误
echo   - 内网模型服务未启动
echo   - 当前电脑无法访问模型服务
echo   - 模型未加载或接口不兼容
echo.
echo 建议：
echo   1. 双击运行「检查API.bat」
echo   2. 检查 config\config.json
echo   3. 确认模型服务已启动
echo.
echo 关键日志如下：
call :RUNLOG_TAIL
echo ============================================================
pause
endlocal
exit /b 1

:EXTRACT_FAIL
echo.
echo ============================================================
echo   抽取过程出现错误
echo ------------------------------------------------------------
echo 常见原因：
echo   - API Key 无效或网络不通
echo   - 输入文档格式问题
echo   - 模型返回内容不符合 JSON 格式
echo   - 缓存或旧结果干扰
echo.
echo 排查步骤：
echo   1. 先运行「清除缓存.bat」
echo   2. 再运行「检查API.bat」
echo   3. 打开 logs\run.log 查看详细日志
echo   4. 若仍无法解决，请将窗口截图和 logs 文件夹发给技术支持
echo.
echo 关键日志如下：
call :RUNLOG_TAIL
echo ============================================================
pause
endlocal
exit /b 1

:POSTPROCESS
echo [3/4] 生成报告与整理输出...
echo.
python scripts\generate_output_fingerprint.py >> logs\run.log 2>&1
if errorlevel 1 goto POSTPROCESS_FAIL
python scripts\generate_client_summary.py >> logs\run.log 2>&1
if errorlevel 1 goto POSTPROCESS_FAIL
python app\output_organizer.py >> logs\run.log 2>&1
if errorlevel 1 goto POSTPROCESS_FAIL
goto SUCCESS

:POSTPROCESS_FAIL
echo.
echo ============================================================
echo   报告与输出整理失败
echo ------------------------------------------------------------
echo 抽取可能已经完成，但报告或交付文件整理失败。
echo 请查看 logs\run.log。
echo.
echo 关键日志如下：
call :RUNLOG_TAIL
echo ============================================================
pause
endlocal
exit /b 1

:SUCCESS
for /f "delims=" %%T in ('powershell -NoProfile -Command "Get-Date -Format 'yyyy-MM-dd HH:mm:ss'"') do set "END_TS=%%T"
set "RUN_START=%START_TS%"
set "DUR="
powershell -NoProfile -Command "$s=[datetime]::ParseExact($env:RUN_START,'yyyy-MM-dd HH:mm:ss',[cultureinfo]::InvariantCulture);$t=(Get-Date)-$s;$h=[int][math]::Floor($t.TotalHours);(('{0:00}' -f $h)+':'+('{0:00}' -f $t.Minutes)+':'+('{0:00}' -f $t.Seconds)) | Out-File -Encoding ascii -NoNewline -FilePath ([System.IO.Path]::Combine($env:TEMP,'~dur_delivery_tmp.txt'))"
if exist "%TEMP%\~dur_delivery_tmp.txt" set /p DUR=<"%TEMP%\~dur_delivery_tmp.txt"
del "%TEMP%\~dur_delivery_tmp.txt" 2>nul
if not defined DUR set "DUR=--:--:--"
echo.
echo [4/4] 完成!
echo ------------------------------------------------------------
echo   建议先看：output\01_客户查看报告.md
echo   详细日志：logs\run.log
echo   结束时间：%END_TS%
echo   本次耗时：%DUR%
echo ============================================================
pause
endlocal
exit /b 0

:RUNLOG_TAIL
if not exist "logs\run.log" (
  echo [提示] 未找到 logs\run.log，无法展示日志尾部。
  goto :eof
)
powershell -NoProfile -Command "Get-Content -Path 'logs\run.log' -Tail 80 -Encoding utf8"
goto :eof
