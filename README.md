# 凡口铅锌矿知识图谱与智能问答系统

**Fankou Zn–Pb Mine Knowledge Graph & GraphRAG Question Answering**

以广东凡口铅锌矿为对象，构建"人工标注 → 机器抽取 → 知识图谱 → 检索增强问答 → 系统评测"的完整链路：
先人工精读文献抽出 866 条三元组定标准，再用大模型批量抽取 14,417 条扩规模，归一后建成图谱，
最后把这张图接进大模型，让回答"有据可查"。

> 本项目为大学生创新创业训练计划（大创）项目成果整理版。
> 仓库面向开源：去除了密钥、个人隐私、第三方版权原文与模型权重，只保留可复现的代码、配置、图谱快照与评测材料。

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![Neo4j](https://img.shields.io/badge/Neo4j-Cypher-4581C3?logo=neo4j&logoColor=white)](https://neo4j.com/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Docs](https://img.shields.io/badge/Docs-中文-blue)](docs/)

---

## 目录

- [1. 项目背景](#1-项目背景)
- [2. 交付内容](#2-交付内容)
- [3. 核心结果](#3-核心结果)
- [4. 系统架构](#4-系统架构)
- [5. 快速开始](#5-快速开始)
- [6. 仓库结构](#6-仓库结构)
- [7. 文档索引](#7-文档索引)
- [8. 知识图谱数据](#8-知识图谱数据)
- [9. 评测](#9-评测)
- [10. 已知限制](#10-已知限制)
- [11. 路线图](#11-路线图)
- [12. 引用](#12-引用)
- [13. 许可证与致谢](#13-许可证与致谢)

---

## 1. 项目背景

矿产资源预测与矿山生产长期面临三个痛点：

1. **知识碎片化**：地质特征、勘探成果、采矿工艺分散在数百篇中英文文献、图件和内部报告中，检索靠人脑；
2. **隐性经验难以复用**：老专家的"哪个断层控哪个矿体、哪个矿段用什么方法"无法沉淀为可计算的结构化知识；
3. **通用大模型"幻觉"**：直接问通用模型凡口矿的具体产量、矿段归属、采场工艺，它会给出语气笃定但并无出处的数字。

本项目以**知识图谱 + 检索增强生成（GraphRAG）**为技术路线，在一座具体矿山（凡口铅锌矿）上做完整闭环验证：
把领域知识显式建模成图，再把图作为证据交给大模型，并**用一套 50 题、六维度的可复现评测**量化"加不加检索"到底差多少。

---

## 2. 交付内容

| # | 交付物 | 形态 | 位置 |
|---|---|---|---|
| 1 | **三套问答系统** | 纯前端 / Flask / Flask+RAG | [`apps/`](apps/) |
| 2 | **人工抽取结果** | 866 条三元组 / 80 篇文献 | [`data/annotation/`](data/annotation/) |
| 3 | **机器抽取流水线 + 结果** | Notebook + Python 流水线 + 14,417 条 | [`pipeline/extraction/`](pipeline/extraction/)、[`data/machine-extraction/`](data/machine-extraction/) |
| 4 | **知识图谱快照** | JSON（749 实例 / 3339 属性 / 770 关系） | [`data/graph/`](data/graph/) |
| 5 | **评测工具包 + 4 份评测报告** | 50 题题库、评分脚本、对比报告 | [`eval/`](eval/) |
| 6 | **中文说明书全套** | 12 篇文档 | [`docs/`](docs/) |

三套问答系统共用同一份图谱快照与同一套提示词框架，**差异只在检索通道**，因此构成一条干净的消融链：

```text
① 图谱问答系统      = KG
② 问答系统综合版    = KG + Tavily 网络
③ 问答系统+RAG      = KG + BGE-M3 向量 + Tavily 网络
```

---

## 3. 核心结果

### 3.1 50 题评测（同一题库、同一评分规则、同一六维权重）

| 指标 | ① 图谱问答 | ② 综合版 | ③ +RAG | ④ DeepSeek-V4.1 裸模型 |
|---|---:|---:|---:|---:|
| 总分（/250） | 177 | 199 | **221** | 140 |
| 逐题均分（/5） | 3.54 | 3.98 | **4.42** | 2.80 |
| 通过率（≥4 分） | 52% | 62% | **84%** | 34% |
| 综合加权（/100） | 72.28 | 77.47 | **88.57** | 57.76 |
| 编造题（0 分） | 0 | 1 | **0** | 8 |
| 平均耗时（秒） | 1.40 | 6.27 | 12.43 | 6.19 |

**一句话结论**：带检索的三个系统都显著优于同一模型的裸答版本；其中"图谱 + 向量 + 网络"三路证据
把通过率从 34% 拉到 84%，同时把编造题压回 0——**增益来自证据，不是来自更大的模型**。

六维打分中差距最大的是**多跳推理**（裸模型 3.36 / 纯图谱 1.91 / RAG 3.91），
最容易被忽视的风险是**一致性与稳定性**（综合版仅 2.30：网络信息污染导致前后矛盾）。
详细拆解见 [`docs/06-评测方法与结果.md`](docs/06-评测方法与结果.md)。

### 3.2 知识图谱规模

| 项 | 数量 |
|---|---:|
| 实体类别（label） | 102 |
| 实例（节点） | 749 |
| 属性（attribute） | 3,339 |
| 关系（relationship） | 770 |
| 源三元组记录（人工 / 机器） | 866 / 14,417 |

两阶段抽取的对比：

| 指标 | 人工抽取 | 机器抽取 |
|---|---:|---:|
| 三元组 | 866 | 14,417 |
| 覆盖文献 | 80 篇 | 文献库全量批量 |
| 实体类型 | 51 | 292 |
| 关系类型 | 56 | 164 |

机器规模大 16 倍，但类型也散 5–6 倍——这正是必须做归一清洗的原因，也是人工那 866 条不可替代的地方：
它给出了收敛的目标结构。**当前上线图谱由人工 866 条构建**；机器 14,417 条已导入 Neo4j 做过扩容验证，
因噪声率偏高未替换快照。详见 [`data/annotation/`](data/annotation/) 与 [`data/machine-extraction/`](data/machine-extraction/)。

### 3.3 抽取流水线实测

单篇 PDF 文献（《广东凡口铅锌矿床构造–蚀变填图与三维地质建模》）端到端运行：

- 耗时 1,783 秒（`deepseek-v4-pro`，`temperature=0`，`concurrency=1`）
- 产出 75 个实体、55 条关系
- 输出结果一致性指纹（`kg_hash`），同输入同配置可校验

---

## 4. 系统架构

```mermaid
flowchart TB
    subgraph DATA["数据层"]
        A0[80 篇文献<br/>人工精读] --> A00[866 条人工三元组]
        A1[1,703 篇文献<br/>121 条题录] --> A2[PDF / DOCX 原文]
        A2 --> A3[文本 / 表格 / 图片解析与分块]
        A00 -.Few-Shot + 词表.-> A4
        A3 --> A4[大模型三元组抽取<br/>14,417 条]
        A4 --> A5[后处理<br/>实体归一 / 谓词归一 / 噪声过滤]
        A5 --> A6[14,417 条扩容实验三元组]
    end

    subgraph KG["知识层"]
        A00 --> B1[(Neo4j 图数据库)]
        A6 -.扩容验证.-> B1
        B1 --> B2[graph_data.json<br/>图谱快照 749 实例]
    end

    subgraph RET["检索层"]
        B2 --> C1[规则/关键词召回<br/>kg_retriever.py]
        B2 --> C2[图谱分块 → BGE-M3 → FAISS<br/>vector_retriever.py]
        C3[Tavily 网络检索<br/>tavily_client.py]
    end

    subgraph GEN["生成层"]
        C1 --> D1[提示词编排<br/>prompts.py]
        C2 --> D1
        C3 --> D1
        D1 --> D2[DeepSeek 流式生成]
        D2 --> D3[答案 + 三栏证据面板]
    end

    subgraph EVAL["评测层"]
        E1[50 题题库] --> E2[逐题 0–5 分人工/代理评分]
        E2 --> E3[六维加权 + 分组统计]
        E3 --> E4[多系统横向对比]
    end

    D3 -.被评测.-> E2
```

三套应用的具体差异：

| | ① 图谱问答 | ② 综合版 | ③ +RAG |
|---|---|---|---|
| 运行方式 | 双击 HTML，纯浏览器 | Flask + SSE | Flask + SSE |
| 图谱检索 | 浏览器内 JS（`engine.js`） | 服务端 Python（`kg_retriever.py`） | 同左 |
| 向量检索 | ✗ | ✗ | BGE-M3 + FAISS（1451 块 / 1024 维）|
| 网络检索 | ✗ | Tavily | Tavily |
| 端口 | — | 5055 | 5057 |
| 依赖 | 无（只要浏览器） | Flask / requests / dotenv | 另加 torch / FlagEmbedding / faiss |

---

## 5. 快速开始

> 完整步骤（含虚拟环境、显卡/CPU 选择、常见报错）见 [`docs/07-快速开始.md`](docs/07-快速开始.md)。

### 5.1 最快上手：不装任何环境

```text
双击 apps/01-graph-qa-standalone/图谱问答系统.html
```

填入自己的 DeepSeek API Key 即可提问，图谱数据随包携带，全程不连数据库。

### 5.2 综合版（图谱 + 网络）

```bash
cd apps/02-graph-rag-hybrid
pip install -r requirements.txt
copy .env.example .env      # 填入 DEEPSEEK_API_KEY / TAVILY_API_KEY
python app.py               # http://127.0.0.1:5055
```

### 5.3 RAG 版（图谱 + 向量 + 网络）

```bash
cd apps/03-graph-rag-vector
pip install -r requirements.txt
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-rag.txt
copy .env.example .env      # 填入 Key，并把 VECTOR_BACKEND 设为 auto
python app.py               # http://127.0.0.1:5057
```

> 仓库**不包含 BGE 模型权重**（约 4.5 GB）。首次运行前请下载并放到 `apps/03-graph-rag-vector/models/`：
> `BAAI/bge-m3` 与（可选）`BAAI/bge-reranker-v2-m3`。
> 未下载时把 `VECTOR_BACKEND=auto` 即可自动回退到本地 TF-IDF 召回，功能不中断。

### 5.4 文献抽取流水线

```bash
cd pipeline/extraction
pip install -r requirements.txt
# 编辑 config/config.json，填入 api_key
# 把待抽取的 .docx / .pdf / .txt 放进 input/
python scripts/run_extract.py -i input -o output --profile acceptance --prompt-version gt_constrained_v1
```

Windows 下也可直接双击 `一键抽取.bat`。

> **不想花钱跑抽取？** 仓库里已经有结果：
> 人工 866 条在 [`data/annotation/`](data/annotation/)，机器 14,417 条在
> [`data/machine-extraction/result_final.json`](data/machine-extraction/result_final.json)，
> 三套应用读的图谱快照在 [`data/graph/`](data/graph/)。可以直接跳到 5.2 / 5.3 启动系统。

---

## 6. 仓库结构

```text
fankou-kg-agent/
├── README.md                      ← 你正在看的文件
├── README.en.md                   英文简介
├── LICENSE                        MIT
├── CITATION.cff                   引用信息
├── CHANGELOG.md
├── CONTRIBUTING.md
├── .gitignore
│
├── apps/                          三套问答系统
│   ├── 01-graph-qa-standalone/    ① 纯前端，双击即用
│   ├── 02-graph-rag-hybrid/       ② Flask + 图谱 + Tavily
│   └── 03-graph-rag-vector/       ③ Flask + 图谱 + BGE-M3 + Tavily
│
├── pipeline/                      知识获取
│   ├── extraction/                抽取系统（解析→抽取→后处理→质检）
│   ├── notebooks/                 机器抽取/微调/入库实验 Notebook
│   └── scripts/                   数据清洗、三元组归一、Neo4j 导入
│
├── data/                          数据
│   ├── annotation/                人工抽取（866 条 / 80 篇 + 分篇工作簿）
│   ├── machine-extraction/        机器抽取（14,417 条原始 + 归一后）
│   ├── graph/                     图谱快照 + 原始三元组
│   ├── bibliography/              121 条文献题录（CSV）
│   └── samples/                   单次运行样例、抽取模板
│
├── eval/                          评测
│   ├── toolkit/                   方法、题库、评分脚本、基线原文
│   └── reports/                   3 系统 / 4 系统 / 单系统对比报告
│
├── docs/                          中文说明书（12 篇）
├── assets/                        预览图
├── tools/                         整理与校验脚本
└── imports/manifest.json          "原始文件 → 本仓库"映射清单
```

---

## 7. 文档索引

| 文档 | 内容 |
|---|---|
| [01-项目简介](docs/01-项目简介.md) | 立项背景、科学问题、创新点、研究内容 |
| [02-系统架构](docs/02-系统架构.md) | 分层设计、模块职责、数据流、关键取舍 |
| [03-知识图谱与数据](docs/03-知识图谱与数据.md) | 数据从哪来、图谱 schema、规模统计、已知缺陷 |
| [04-知识抽取流水线](docs/04-知识抽取流水线.md) | 人工标注 → 机器抽取（文本/表格/图片）→ 归一 → 质检 |
| [05-问答系统](docs/05-问答系统.md) | 三套系统的检索策略、提示词、API、证据面板 |
| [06-评测方法与结果](docs/06-评测方法与结果.md) | 50 题设计、六维权重、四系统对比与归因 |
| [07-快速开始](docs/07-快速开始.md) | 环境、安装、启动、排错 |
| [08-仓库结构与整理说明](docs/08-仓库结构与整理说明.md) | **原始工作区如何整理成本仓库**、去重与剔除清单 |
| [09-数据来源与版权](docs/09-数据来源与版权.md) | 文献版权、数据可用性、二次使用边界 |
| [10-常见问题](docs/10-常见问题.md) | FAQ |
| [11-术语表](docs/11-术语表.md) | 地质与 GraphRAG 术语对照 |
| [12-后续规划](docs/12-后续规划.md) | 图谱扩容、智能体、论文与专利计划 |

---

## 8. 知识图谱数据

`data/graph/graph_data.json` 是从 Neo4j 导出的**只读快照**，三套应用都直接读它，因此不需要部署 Neo4j 也能跑：

```json
{
  "meta": {"title": "凡口矿知识图谱", "entities": 102, "instances": 749,
           "properties": 3339, "relations": 770},
  "entities":  [{"name": "地层", "count": 92}, {"name": "采矿方法", "count": 62}],
  "instances": [{
    "uid": "64c57d64…", "name": "12m跨度采场", "entity": "采场",
    "properties": [["无支护顶板最大位移", "7.62cm"]],
    "relations": [{"relation": "含有", "target_name": "位移响应", "target_entity": "属性"}]
  }]
}
```

- 完整 schema 与 Cypher 示例：[`docs/03-知识图谱与数据.md`](docs/03-知识图谱与数据.md)
- 重新入库方式：[`pipeline/scripts/neo4j数据导入.py`](pipeline/scripts/neo4j数据导入.py)

---

## 9. 评测

评测材料全部可复现：题目、判分要点、评分脚本、逐题回答原文、汇总表。

```bash
cd eval/toolkit
python kg_stats.py ../../data/graph/result1.json      # 图谱体检
python score.py --init                               # 生成空白记录表
python score.py --score results.csv                  # 出评分
```

| 报告 | 说明 |
|---|---|
| [三系统对比](eval/reports/三系统对比/评测对比报告.md) | 三个带检索系统的横向对比 |
| [四系统对比](eval/reports/四系统对比/评测对比报告.md) | 增加 DeepSeek 裸模型作为下界 |
| [综合版 26 题](eval/reports/综合版评测_2026-11-21/README.md) | 单系统细粒度分析（图谱体检 + 逐题诊断）|
| [RAG 50 题](apps/03-graph-rag-vector/评测_50题_2026-11-26/README.md) | BGE-M3 版本的完整 50 题 |

---

## 10. 已知限制

1. **单评测者**：评分为单人执行、非双盲，未做第二人独立复核；含工程判断成分。
2. **样本量小**：50 题覆盖 6 类能力，适合发现问题，不足以做统计显著性检验。
3. **生成模型不完全一致**：三个带检索系统与裸模型所用模型版本略有差异，因此"裸模型差距"含模型版本因素。
4. **图谱规模有限**：102 类 / 749 实例，相比通用地学图谱仍属小样本；未做跨矿床泛化验证。
5. **网络检索不稳定**：Tavily 结果随时间变化，同名编号（如 F3 断层）易串到其他矿区。
6. **未启用 reranker**：CPU 环境下 `VECTOR_RERANK=0`，精排能力未纳入主评测。
7. **图谱快照非实时**：应用读取 JSON 快照，更新图谱后需重新导出并重建向量索引。

---

## 11. 路线图

- [ ] 图谱扩容：补全"断层 → 矿体 → 采场 → 采矿方法"的显式多跳链路
- [ ] 多值冲突仲裁：同一属性多来源冲突时的置信度与出处排序
- [ ] 垂直大模型 → 领域智能体（工具调用 + 多步规划）
- [ ] 多模态：图件、剖面、钻孔柱状图的结构化抽取
- [ ] 评测升级：双人独立评分、温度固定、重复实验与置信区间

---

## 12. 引用

```bibtex
@misc{fankou_kg_agent_2026,
  title  = {凡口铅锌矿知识图谱与智能问答系统 (Fankou Zn-Pb Mine Knowledge Graph & GraphRAG QA)},
  author = {Fankou KG Project Team},
  year   = {2026},
  note   = {大学生创新创业训练计划项目},
  url    = {https://github.com/<your-account>/fankou-kg-agent}
}
```

也可直接使用仓库内的 [`CITATION.cff`](CITATION.cff)。

---

## 13. 许可证与致谢

- 代码以 [MIT License](LICENSE) 开源。
- **文献原文、图件、数据库导出、模型权重不在本仓库内**，其版权归原作者/原出版方所有，详见
  [`docs/09-数据来源与版权.md`](docs/09-数据来源与版权.md)。
- 感谢 DeepSeek 提供大模型 API 与三元组抽取、Tavily 提供网络检索 API、阿里云 DashScope 提供
  qwen 视觉模型（文献图片通道）、BAAI 开源 BGE-M3 与 bge-reranker-v2-m3、Neo4j 提供图数据库、
  Unstructured 提供 PDF 版面解析。
- 本项目的地质学判断参考了凡口铅锌矿相关公开文献，题录见 [`data/bibliography/`](data/bibliography/)。

---

> **免责声明**：本仓库内容为科研与教学用途的方法验证，**不构成任何勘探、采矿或投资建议**。
> 系统回答由大模型基于图谱证据生成，可能存在错误；涉及生产决策时请以原始文献与现场实测为准。