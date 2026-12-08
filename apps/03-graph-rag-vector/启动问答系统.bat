@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem ===== 可移植版启动脚本（2026-12-04）=====
rem 本脚本为轻量模式：只检查基础依赖，缺 torch/FlagEmbedding 时自动用 TF-IDF。
rem 想启用完整 BGE-M3 向量检索，请双击「启动问答系统_BGE.bat」。

where python >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python。请安装 Python 3.10+ 并在安装时勾选 Add Python to PATH。
  pause
  exit /b 1
)

python -c "import flask, requests, dotenv, sklearn, numpy" >nul 2>nul
if errorlevel 1 (
  echo 缺少基础依赖，请执行：
  echo     pip install -r requirements.txt
  pause
  exit /b 1
)

echo 正在启动问答系统+RAG（轻量模式），浏览器打开 http://127.0.0.1:5057
python app.py
pause
endlocal
