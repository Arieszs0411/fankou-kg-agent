# 评测结果会生成到这个目录

有 Ground Truth 时，双击上一级的 `一键评测.bat` 或执行：

```bash
python scripts/eval_table_extraction.py --help
```

GT 文件请放在 `../gt/`，格式为 8 列三元组扩展表（第 2 列 subject、
第 4 列 predicate、第 6 列 object）。

输出包括：

- 三元组级 P / R / F1；
- 实体级、关系级的分项指标；
- 逐条匹配明细（便于定位漏抽与误抽）。

本目录内容不会被提交到 Git。