@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem ===== 可移植版启动脚本（2026-12-04）=====
rem 查找 Python：优先 PATH 中的 python；找不到再试常见的 Anaconda 路径。
rem 如果你用 conda rag 环境，把 PY 改成你自己的环境路径即可。
set "PY=python"
where python >nul 2>nul
if errorlevel 1 (
  if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
  if exist "%USERPROFILE%\anaconda3\envs\rag\python.exe" set "PY=%USERPROFILE%\anaconda3\envs\rag\python.exe"
  if exist "C:\ProgramData\anaconda3\python.exe" set "PY=C:\ProgramData\anaconda3\python.exe"
)

"%PY%" -c "import sys" >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python。请安装 Python 3.10+ 并在安装时勾选 Add Python to PATH。
  pause
  exit /b 1
)

if not exist "models\bge-m3\config.json" (
  echo [警告] 未找到 models 文件夹，请把整个 models 目录一起拷贝过来。
)

"%PY%" -c "import flask, requests, dotenv" >nul 2>nul
if errorlevel 1 (
  echo 缺少基础依赖，请执行：
  echo     "%PY%" -m pip install -r requirements.txt
  pause
  exit /b 1
)

echo 正在启动问答系统+RAG，浏览器打开 http://127.0.0.1:5057
echo 若提示缺少 torch/FlagEmbedding，系统会自动回退 TF-IDF，仍可正常使用。
"%PY%" app.py
pause
endlocal
