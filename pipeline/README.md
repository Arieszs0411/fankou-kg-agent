# pipeline —— 知识获取

从文献到图谱的全部工具。三个子目录分工明确：

| 目录 | 内容 | 什么时候用 |
|---|---|---|
| [`extraction/`](extraction/) | 抽取系统：解析 → 分块 → 双通道抽取 → 归一 → 过滤 → 合并 → 质检 | 要把新文献批量变成三元组 |
| [`notebooks/`](notebooks/) | 实验 Notebook：机器抽取（文本/表格/图片三通道）、模型微调、文献合并、Neo4j 导入 | 想复现实验过程、改算法 |
| [`scripts/`](scripts/) | 独立脚本：数据清洗、三元组归一、Excel↔JSON、入库 | 做数据预处理或一次性批处理 |

## 整体数据流

```text
80 篇文献 ──人工精读──► 866 条三元组        data/annotation/
                              │ 当作 Few-Shot + 词表
                              ├─ result1.json → Neo4j → graph_data.json（上线图谱 749 实例）
1,703 篇文献 ──机器抽取──► 14,417 条        data/machine-extraction/
   │  notebooks/  (unstructured 解析 → 文本/表格/图片 → LLM)
   │  extraction/ (工程化版本，带缓存与指纹)
   └─ 归一、去重、合并 → Neo4j（扩容验证，未替换上线快照）
   ▼
apps/ 读快照 → 问答系统
```

> 人工那 866 条不是"历史遗留"，而是整条流水线的**范例来源与上线图的基础**：
> 抽取提示词里的 few-shot 从这里挑，跑评测时的 GT 也是它。

## extraction/ —— 生产用流水线

**特点**：可交付、可复现。有固定 prompt 版本、温度 0、seed 42、LLM 缓存、输出指纹。

```bash
cd extraction
pip install -r requirements.txt
# 填 config/config.json 的 api_key
python scripts/check_api.py
python scripts/run_extract.py -i input -o output --profile acceptance --prompt-version gt_constrained_v1 --enable-cache
```

Windows 下双击 `一键抽取.bat`。

详见 [`../docs/04-知识抽取流水线.md`](../docs/04-知识抽取流水线.md)。

## notebooks/ —— 实验过程

| Notebook | 内容 |
|---|---|
|---|---|
| `machine-extraction/RAG_三元组抽取.ipynb` | **主实验**：unstructured 解析 + 文本/表格/图片三通道 + 人工 Few-Shot + 实体关系白名单 |
| `machine-extraction/RAG_三元组抽取_test.ipynb` | 抽取效果对比实验 |
| `machine-extraction/RAG_text.ipynb` | 文本检索与召回调试 |
| `machine-extraction/RAG_muti.ipynb` | 多轮 / 多策略抽取实验 |
| `literature-merge/文献合并.ipynb` | 多篇文献抽取结果的合并与去重 |
| `literature-merge/模型微调代码.ipynb` | 句向量模型微调 |
| `literature-merge/模型微调+标准化匹配.ipynb` | 微调 + 实体标准化匹配 |
| `literature-merge/back-end.ipynb` | 早期后端原型 |
| `literature-merge/excel_to_json.ipynb` | Excel → JSON 转换 |
| `literature-merge/将json导入neo4j.ipynb` | JSON → Neo4j 入库 |

> **所有 Notebook 的执行输出已清空**（防止输出里夹带 API Key、个人路径与数据）。
> 运行前需自行配置环境变量，不要把 Key 写死在单元里：
>
> ```bash
> set DEEPSEEK_API_KEY=sk-你的key
> set DASHSCOPE_API_KEY=sk-你的key      # 图片通道用的 qwen 视觉模型
> ```
>
> 主实验的产物是 `data/machine-extraction/result_final.json`（14,417 条），
> 方法细节见 [`../docs/04-知识抽取流水线.md`](../docs/04-知识抽取流水线.md) 第 3 节。

## scripts/ —— 独立脚本

| 脚本 | 作用 |
|---|---|
| `数据清洗.py` | 三元组去重、被动句转主动、实例同义映射 |
| `文献合并.py` | 多篇文献的实体合并与描述整合 |
| `三元组清理.py` | 三元组格式与内容清理 |
| `xlsx_to_json.py` | Excel 三元组表 → JSON 图 |
| `neo4j数据导入.py` | JSON → Neo4j（Cypher `MERGE`） |
| `translation.py` | 英文三元组翻译为中文 |
| `normalization.py` | 用 LLM 批量标准化三元组（实体名、关系方向）|
| `standardisation.py` | 标准化匹配（同上，另一版实现） |

这些脚本是研究过程中的实用工具，**不是生产级代码**：硬编码路径较多，使用前请先改配置区。

## 注意

- 抽取会产生 API 费用：一篇 PDF 约半小时、几十次调用；调试时用 `--max-chunks-per-file 3` 限流；
- `extraction/output/`、`cache/`、`logs/` 已被 `.gitignore` 排除；
- 旧版 `.doc` 不支持，需另存为 `.docx`。