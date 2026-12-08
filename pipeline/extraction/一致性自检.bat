@echo off
chcp 65001 >nul
if not exist logs mkdir logs
if not exist output\triples.csv (
  echo 未发现 output\triples.csv，请先运行 一键抽取.bat。
  pause
  exit /b 1
)

if exist output_check_run1 rmdir /s /q output_check_run1
if exist output_check_run2 rmdir /s /q output_check_run2
if exist output_consistency_check rmdir /s /q output_consistency_check
xcopy output output_check_run1 /E /I /Y > logs\consistency_check.log 2>&1

echo 正在进行第二次完整抽取...
python scripts\run_extract.py ^
  -i input ^
  -o output_check_run2 ^
  --profile acceptance ^
  --prompt-version gt_constrained_v1 ^
  --llm-mode deepseek ^
  --enable-relation-fallback ^
  --enable-cache ^
  --cache-dir cache\llm_cache ^
  --speed-mode normal ^
  --llm-concurrency 1 ^
  --temperature 0 ^
  --random-seed 42 >> logs\consistency_check.log 2>&1
if errorlevel 1 (
  type logs\consistency_check.log
  echo 第二次抽取失败。
  pause
  exit /b 1
)

python scripts\check_graph_consistency.py ^
  --runs output_check_run1 output_check_run2 ^
  --out output_consistency_check >> logs\consistency_check.log 2>&1
if errorlevel 1 (
  type logs\consistency_check.log
  echo 一致性自检失败。
  pause
  exit /b 1
)

echo 一致性自检完成，请查看 output_consistency_check\graph_consistency_report.md
type output_consistency_check\graph_consistency_report.md
pause
