# 请把待抽取文档放在这个目录

支持格式：

- `.pdf`
- `.docx`
- `.txt`
- `.md`
- `.json`

**不支持**旧版 `.doc`（请先用 Word / WPS 另存为 `.docx`）。

## 使用方法

```bash
# 在本目录的上一级（pipeline/extraction/）执行
python scripts/run_extract.py -i input -o output \
  --profile acceptance \
  --prompt-version gt_constrained_v1 \
  --enable-cache
```

Windows 下也可以双击上一级的 `一键抽取.bat`。

## 注意

- 运行前请先在 `../config/config.json` 填写 DeepSeek API Key；
- 结果输出到 `../output/`，先看 `01_客户查看报告.md`；
- 本目录内容不会被提交到 Git（见仓库根目录 `.gitignore`）。