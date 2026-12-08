@echo off
chcp 65001 >nul
if not exist logs mkdir logs
if not exist eval_output mkdir eval_output
if not exist gt\all_gt_triples.csv (
  echo 没有 GT，跳过评测。
  echo 如需评测，请将 gt\all_gt_triples.csv 放入 gt 目录。
  pause
  exit /b 0
)
if not exist output\triples.csv (
  echo 未发现 output\triples.csv，请先运行 一键抽取.bat。
  pause
  exit /b 1
)

python scripts\eval_table_extraction.py --eval-pipeline-output ^
  --gt-csv gt\all_gt_triples.csv ^
  --pred-input output ^
  --out eval_output ^
  --use-all-triples ^
  --predicate-mode normalized ^
  --predicate-alias-table config\predicate_aliases.json ^
  --entity-normalize ^
  --entity-alias-table config\entity_aliases_seed.json ^
  --allow-inverse ^
  --inverse-table config\predicate_inverse.json ^
  --filter-noise ^
  --noise-rules config\noise_filter_rules.json ^
  --noise-filter-mode conservative > logs\eval.log 2>&1
if errorlevel 1 (
  type logs\eval.log
  echo 评测失败，请查看 logs\eval.log。
  pause
  exit /b 1
)

echo 评测完成，请查看 eval_output。
pause
