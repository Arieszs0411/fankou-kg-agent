@echo off
chcp 65001 >nul
if not exist logs mkdir logs
if not exist input mkdir input
if not exist output mkdir output
if not exist cache mkdir cache
if not exist cache\llm_cache mkdir cache\llm_cache
if not exist eval_output mkdir eval_output
if not exist gt mkdir gt

echo 正在检查 Python 环境...
python --version > logs\env_check.log 2>&1
if errorlevel 1 (
  echo 未检测到 Python。请安装 Python 3.10+，并勾选 Add to PATH。
  type logs\env_check.log
  pause
  exit /b 1
)

echo 正在检查 pip...
python -m pip --version >> logs\env_check.log 2>&1
if errorlevel 1 (
  echo 未检测到 pip，请检查 Python 安装。
  type logs\env_check.log
  pause
  exit /b 1
)

echo 正在安装依赖，请稍候...
python -m pip install -r requirements.txt >> logs\env_check.log 2>&1
if errorlevel 1 (
  echo 默认源安装失败，尝试清华源...
  python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt >> logs\env_check.log 2>&1
)
if errorlevel 1 (
  echo 依赖安装失败，请查看 logs\env_check.log。
  pause
  exit /b 1
)

echo 环境安装完成。请打开 config\config.json 配置 DeepSeek API Key。
pause
