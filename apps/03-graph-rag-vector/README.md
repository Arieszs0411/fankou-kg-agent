# 问答系统+RAG

在“问答系统综合版”基础上增加 **BGE-M3 向量召回**（可选 bge-reranker-v2-m3 精排），形成：

```text
Neo4j 图谱快照
   +
BGE-M3 向量检索（FAISS，1451 块 / 1024 维）
   +
bge-reranker-v2-m3 精排（CPU 默认关闭，GPU 可开）
   +
Tavily 网络检索
   +
DeepSeek-V4.1-Flash 生成
```

本文件夹可整体拷到任何 Windows 电脑使用，端口使用 **5057**，不会和综合版 5055 冲突。

## 50 题评测结果

| 指标 | 旧 TF-IDF 轮次 | 当前 BGE-M3 轮次 |
|---|---:|---:|
| 综合加权 | 81.8 / 100 | **88.57 / 100** |
| 逐题 | 200 / 250（80.0%） | **221 / 250（88.4%）** |
| 均分 | 4.00 / 5 | **4.42 / 5** |
| 通过（≥4） | 30 / 50 | **42 / 50** |
| 编造（0 分） | 0 | **0** |

旧报告与明细在 `评测_50题_2026-11-26/`（向量后端为 local_tfidf 回退）。BGE-M3 版本已于 2026-12-04 按修订规则重新测完 50 题，结果在工作区 `evaluation_output_rag_bge/`。

---

## 1. 当前运行状态

当前已启用真实 BGE-M3：

- 索引：`kg_bge_m3.faiss`，1451 个文本块，1024 维；
- 向量模型：`models\bge-m3`（相对路径，换机自动定位到本文件夹）；
- reranker：`models\bge-reranker-v2-m3`，但 CPU 模式默认 `VECTOR_RERANK=0`，不加载，避免单次问答过慢；
- 状态栏显示：`三路 RAG 已就绪`；
- 证据面板标题：`BGE-M3 向量证据`。

如果 BGE 依赖或索引缺失，`VECTOR_BACKEND=auto` 才会回退到 `local_tfidf`。

启动：

先进入本文件夹，再执行：

```bat
python app.py
```

或双击：

```text
启动问答系统.bat
```

打开：

```text
http://127.0.0.1:5057
```

---

## 2. 启用真正的 BGE-M3

### 2.1 建独立环境

BGE 需要 PyTorch，建议 Python 3.10/3.11，不要塞进当前 Python 3.14：

```powershell
conda create -n rag python=3.11 -y
conda activate rag

pip install -r requirements.txt
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-rag.txt
```

国内下载模型可设置：

```powershell
$env:HF_ENDPOINT = "https://hf-mirror.com"
```

### 2.2 构建向量索引

先进入本文件夹，再执行：

```bat
python build_bge_index.py
```

会生成：

```text
kg_chunks.jsonl       # 约 1450 个图谱文本块
kg_bge_m3.faiss       # BGE-M3 稠密向量索引
```

模型已随文件夹携带（`models/` 约 6.5 GB），通常**不需要联网下载**。
`kg_chunks.jsonl` 和 `kg_bge_m3.faiss` 也已随包，只有更新图谱后才需重建索引。

### 2.3 启动真实 BGE 模式

把 `.env` 改成：

```ini
VECTOR_BACKEND=auto
VECTOR_USE_FP16=0
VECTOR_RERANK=0
VECTOR_MODEL=models\bge-m3
VECTOR_RERANKER=models\bge-reranker-v2-m3
```

然后运行：

```text
启动问答系统_BGE.bat
```

或：

```powershell
conda activate rag
cd /d "<本文件夹路径>"
python app.py
```

状态栏显示 `三路 RAG 已就绪`，证据面板标题为 `BGE-M3 向量证据`。

> 如果 `VECTOR_BACKEND=auto`：在 rag 环境且索引存在时自动用 BGE；否则自动回退 TF-IDF。

---

## 3. 配置项

`.env` 中与向量有关：

```ini
VECTOR_ENABLED=1
VECTOR_BACKEND=auto        # auto | bge | local | off（换机推荐 auto）
VECTOR_TOP_K=8             # 向量召回候选数
VECTOR_TOP_N=5             # 送入模型的向量证据条数
VECTOR_USE_FP16=0          # GPU 可设 1
VECTOR_RERANK=0            # CPU 建议 0；GPU 可设 1 启用 reranker
VECTOR_MODEL=models\bge-m3
VECTOR_RERANKER=models\bge-reranker-v2-m3
```

端口：

```ini
FLASK_PORT=5057
```

---

## 4. 代码结构

| 文件 | 作用 |
|---|---|
| `vector_retriever.py` | 图谱分块、TF-IDF 回退、BGE-M3 + FAISS + reranker |
| `build_bge_index.py` | 建 `kg_chunks.jsonl` 与 `kg_bge_m3.faiss` |
| `app.py` | 三路证据编排、SSE 流式接口、健康检查 |
| `prompts.py` | 三类证据的提示词与优先级 |
| `kg_retriever.py` | 原有图谱规则检索 |
| `tavily_client.py` | 网络检索 |
| `templates/`、`static/` | 三路证据面板 |
| `requirements-rag.txt` | BGE 可选依赖 |

### API 新增字段

`/api/chat`、`/api/chat/stream` 的 `sources` 增加：

```json
{
  "vector": [
    {
      "name": "N2#VCR采场",
      "entity": "采场",
      "type": "relation",
      "text": "...",
      "vector_score": 0.62,
      "rerank_score": 0.81
    }
  ],
  "vector_backend": "bge_m3",
  "vector_note": "",
  "vector_error": ""
}
```

`/api/health` 增加：

```json
"vector": {
  "enabled": true,
  "ready": true,
  "backend": "bge_m3",
  "note": "",
  "error": ""
}
```

---

## 5. 分块方式

`vector_retriever.make_chunks()` 把 `graph_data.json` 拆成：

- 每个实例的属性块（每 12 条属性一块）；
- 每个实例的关系块（每 10 条关系一块）；
- 没有属性/关系的实例生成摘要块。

当前约 **1451 个文本块**：657 个属性块、794 个关系块。

BGE-M3 索引使用：

- 稠密向量 1024 维；
- L2 归一化；
- FAISS `IndexFlatIP`（内积 = 余弦相似度）；
- 召回 Top 20；
- `bge-reranker-v2-m3` 精排；
- 默认取 Top 6。

---

## 6. 性能与部署

- BGE-M3 和 reranker 在进程启动时加载一次，不要每次请求重新加载；
- CPU 也能跑，但首次加载和查询会慢一些；
- 公网部署时建议把向量检索拆成独立服务，Flask 只调用它；
- 不要把 Neo4j 7687 端口直接暴露到公网；
- 当前版本仍使用 `graph_data.json` 快照，不实时连接 Neo4j；更新图谱后需要重新导出并重建索引。

---

## 7. 评测建议

用原 26 题做消融：

```text
KG-only
KG + TF-IDF
KG + BGE-M3
KG + BGE-M3 + reranker
KG + BGE-M3 + reranker + Tavily
```

重点看：

- A/B 组：向量是否补足同义改写；
- C 组：多跳链路是否因语义召回而改善；
- D 组：聚合/计数是否仍以图谱精确查询为主；
- 证据面板：向量证据是否可追溯到实例/属性。

---

## 8. 注意

- 当前已启用 **BGE-M3**；只有在 BGE 依赖/索引缺失时，`VECTOR_BACKEND=auto` 才回退到 TF-IDF。
- `VECTOR_BACKEND=bge` 时，如果缺依赖或索引，向量检索会报错，但图谱和 Tavily 仍可回答。
- `VECTOR_BACKEND=auto` 适合第一次部署，能自动降级。
- `.env` 含 API Key，不要上传到 GitHub 或公开网盘。
- **可移植性（2026-12-04）**：`app.py` 会把 `.env` 中的相对模型路径自动解析到脚本目录，
  两个 bat 启动脚本会自动查找 Python；整个文件夹拷到任何电脑都可直接用，无需改路径。
  本次改造前的原始配置备份在 `backup_before_portable_2026-12-04/`。
