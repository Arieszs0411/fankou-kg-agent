# 变更记录

本项目遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] — 2026-12-08

首个面向开源整理的版本。把大创项目的工作区（3,278 个文件 / 12.8 GB）整理成可直接发布的仓库。

### 新增

- `apps/01-graph-qa-standalone/`：纯前端图谱问答（双击 HTML 即用）
- `apps/02-graph-rag-hybrid/`：Flask + 图谱 + Tavily 网络检索
- `apps/03-graph-rag-vector/`：在上者基础上增加 BGE-M3 向量召回与 FAISS 索引
- `pipeline/extraction/`：文献三元组抽取流水线（解析 / 双通道抽取 / 归一 / 过滤 / 合并 / 质检）
- `pipeline/notebooks/`：机器抽取、微调、Neo4j 导入实验（已清空输出）
- `pipeline/scripts/`：数据清洗、三元组归一、入库脚本
- `data/annotation/`：人工抽取，866 条三元组 / 80 篇文献（总表 + 12 个分篇工作簿）
- `data/machine-extraction/`：机器抽取，14,417 条原始输出 + 归一后三元组
- `data/graph/`：图谱快照（749 实例 / 3,339 属性 / 770 关系）与原始三元组
- `data/bibliography/`：121 条文献题录（由 6 张 xlsx 导出为 CSV）
- `data/samples/`：单次运行样例、实体标准名表、实例抽取模板
- `eval/toolkit/`：评测方法、50 题题库、评分脚本、图谱体检与审计脚本
- `eval/reports/`：三系统对比、四系统对比、综合版 26 题评测
- `docs/`：12 篇中文说明书
- `tools/`：整理脚本（`import_from_workspace.py`）、题录导出（`build_bibliography.py`）、
  仓库校验（`check_repo.py`）
- `imports/manifest.json`：源文件 → 目标文件的完整映射

### 安全

- 移除全部明文 API Key（DeepSeek ×2、Tavily），替换为占位符
- 不再收录任何 `.env` 文件，只保留 `.env.example`
- 清除 Notebook 执行输出（可能夹带路径与数据）
- 移除个人绝对路径中的用户名
- 完全剔除报销材料、答辩录像、学号姓名等个人隐私内容

### 移除（相对于原始工作区）

- 1,703 篇文献 PDF（2.67 GB，版权）
- BGE-M3 / reranker 模型权重（6.56 GB，可从 HuggingFace 获取）
- 测试归档、Neo4j 发行包、答辩 PPT 与录像
- SCS 本体 OWL、概念树与 Protégé 安装包（按需求整体不收录）
- 重复的系统快照、`__pycache__`、`.idea`、`dist` 打包产物

### 变更

- 目录从中文散名重排为 `apps/` / `pipeline/` / `data/` / `eval/` / `docs/`
- 人工抽取与机器抽取从原工作区零散位置集中到 `data/annotation/` 与 `data/machine-extraction/`
- 抽取系统三份重复源码合并为一份（MD5 校验一致）
- 综合版、图谱版、RAG 版的重复快照各保留最完整的一份

### 已知问题

- 图谱存在属性键值错位、复合实体名、自环、中英谓词混用等结构缺陷（见 `docs/03`）
- 评测为单评测者执行，未做双盲复核
- RAG 版 CPU 环境下默认不加载 reranker

---

## 整理之前的版本（未纳入本仓库）

原始工作区包含若干历史快照：

| 版本 | 说明 |
|---|---|
| 旧版问答系统 | 加权 62.5 / 100（26 题），模型与 prompt 不可考 |
| 综合版 v1 | 26 题加权 82.9 / 100 |
| RAG + local_tfidf | 50 题 200 / 250（80.0%），向量后端为 TF-IDF 回退 |
| RAG + BGE-M3 | 50 题 221 / 250（88.4%），当前主版本 |

详见 `eval/reports/` 下的各份报告。