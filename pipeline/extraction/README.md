# 多宝山地质知识图谱 - 三元组抽取系统

## 快速开始（三步）

### 第 1 步：安装环境

双击 安装环境.bat。

要求：
- Windows 10/11；
- Python 3.10+；
- 安装 Python 时勾选 Add to PATH。

### 第 2 步：配置 API Key

1. 打开 config/config.json；
2. 将 api_key 改成自己的 DeepSeek API Key；
3. 双击 检查API.bat。

### 第 3 步：抽取

1. 将待抽取文档放入 input/；
2. 双击 一键抽取.bat；
3. 结果在 output/。

## 支持文件格式

支持：
- .docx
- .pdf
- .txt
- .md
- .json

不支持：
- 旧版 .doc，需要用 Word/WPS 另存为 .docx。

## 输出结果说明

- 客户查看报告.md：本次运行摘要；
- entities.csv：实体结果；
- triples.csv：三元组关系结果；
- table_triples.csv：表格相关三元组；
- kg.json：程序可读图谱；
- run_summary.json：运行统计和配置；
- output_fingerprint.json：结果一致性指纹。

## 结果一致性说明

本工具默认使用验收模式，已固定 Prompt、模型参数、随机种子、输出排序，并启用缓存。对于同一批输入文档，在不清空 cache、不修改配置、不修改文档的情况下，多次运行会得到一致的核心图谱结果。

如果需要验证一致性，可双击：

04_一致性自检.bat

查看：

output_consistency_check/graph_consistency_report.md

说明：
- 第一次运行会调用 API，耗时较长；
- 第二次相同文档会优先使用缓存，速度更快，结果保持一致；
- 如果清空 cache，系统会重新请求 API，理论上仍使用低温确定性配置，但服务端模型可能存在极小波动；
- 正式交付时建议保留 cache、run_summary.json 和 output_fingerprint.json。

## 可选：运行评测

如果甲方有自己的 GT 标注文件，可将 GT 放入 gt/，然后双击 一键评测.bat。

如果没有 GT，可以跳过此步骤。

## 常见问题

Q1：提示 python 不是命令？
A：Python 安装时未勾选 Add to PATH，请重新安装并勾选。

Q2：提示 API Key 未配置？
A：请打开 config/config.json，填写 api_key。

Q3：为什么第一次运行慢？
A：第一次需要调用大模型。第二次相同文件会使用缓存，速度会明显加快。

Q4：为什么 doc 文件没处理？
A：当前支持 docx，不支持旧版 doc。请用 Word/WPS 另存为 docx。

Q5：想清缓存重跑？
A：删除 cache/llm_cache 下的文件。

Q6：结果怎么看？
A：先打开 output/客户查看报告.md，再查看 triples.csv。

Q7：运行失败怎么办？
A：查看 logs/run.log，把错误信息发给技术人员。
