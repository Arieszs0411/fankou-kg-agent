# apps —— 三套问答系统

三套系统共用同一份图谱快照（[`data/graph/graph_data.json`](../data/graph/graph_data.json)）
与同一套提示词原则，**唯一变量是检索通道**，因此构成一条干净的消融链。

| 目录 | 架构 | 启动 | 端口 | 50 题加权分 |
|---|---|---|---:|---:|
| [`01-graph-qa-standalone/`](01-graph-qa-standalone/) | KG | 双击 HTML | — | 72.28 |
| [`02-graph-rag-hybrid/`](02-graph-rag-hybrid/) | KG + Tavily | `python app.py` | 5055 | 77.47 |
| [`03-graph-rag-vector/`](03-graph-rag-vector/) | KG + BGE-M3 + Tavily | `python app.py` | 5057 | **88.57** |

## 怎么选

```text
只想看看效果、要零部署           → 01
要最新外部信息、装环境不麻烦      → 02
追求回答质量、有 GPU 或能忍慢     → 03
```

## 共同点

- **同一份图谱**：`graph_data.json` 三处各存一份副本，避免跨目录依赖；
- **同一套证据规则**：只依据证据回答、无据须拒答、冲突时并列陈述；
- **同一套检索算法**：停用词表、图谱词表最长匹配、截断阈值保持一致
  （01 是同一算法在浏览器端的 JS 实现）；
- **都有证据面板**：答案右侧展示命中的实例、属性、关系与来源。

## 与仓库其他部分的依赖

| 应用 | 依赖 | 是否随仓库 |
|---|---|---|
| 01 | `graph-data.js`（由 `graph_data.json` 转换） | ✅ |
| 02 | `graph_data.json`、DeepSeek API、Tavily API | ✅ / 需自备 Key |
| 03 | 在 02 基础上加 `kg_chunks.jsonl`、`kg_bge_m3.faiss` | ✅ |
| 03 | BGE-M3 / reranker 模型权重（约 4.5 GB） | ❌ 需自行下载 |

## 数据流

```text
用户问题
   ├─ 图谱检索 ──────► 实例 / 属性 / 关系
   ├─ 向量检索 ──────► 语义相近的图谱文本块（仅 03）
   └─ 网络检索 ──────► 网页摘要（02 / 03）
                          ↓
                   提示词装配 → DeepSeek → 答案 + 证据面板
```

## 注意事项

- 三套系统的 `.env` / `config.js` 都**不含真实 Key**，需自行填写；
- `03` 的模型权重需下载到 `models/` 下，或保持 `VECTOR_BACKEND=auto` 让它自动回退 TF-IDF；
- 端口 5055 / 5057 刻意错开，可同时启动对比。

详细说明见 [`docs/05-问答系统.md`](../docs/05-问答系统.md)。