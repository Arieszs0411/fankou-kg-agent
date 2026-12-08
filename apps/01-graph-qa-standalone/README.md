# ① 纯前端图谱问答系统

**零安装**：双击 `图谱问答系统.html` 就能用。不启动 Flask、不装 Python、不连 Neo4j。

## 它是什么

把服务端的图谱检索算法（[`apps/02`](../02-graph-rag-hybrid/) 的 `kg_retriever.py`）
用 JavaScript 重写了一遍，图谱数据以 `window.KG_DATA = {...}` 内联进 `graph-data.js`，
浏览器用 `file://` 协议直接加载，调 DeepSeek 生成回答。

这是三套系统里**唯一不依赖后端**的一套，也是"最小可用版本"的参考实现。

## 快速开始

1. 用记事本打开 `config.js`，填入你的 Key：

   ```js
   window.APP_CONFIG = {
     apiKey: "sk-你的key",      // ← 改这里
     baseUrl: "https://api.deepseek.com",
     model: "deepseek-chat",
     temperature: 0.2,
     maxTokens: 1400,
   };
   ```

2. 双击 `图谱问答系统.html`（推荐 Edge / Chrome）；
3. 输入问题，Enter 发送，Shift + Enter 换行。

## 推荐问题

```text
凡口铅锌矿的矿床类型和规模是什么？
VCR法用在哪些采场？
F3断层与成矿有什么关系？
凡口铅锌矿的采矿方法有哪些？
石炭系地层分布在哪些地方？
```

## 文件说明

| 文件 | 作用 |
|---|---|
| `图谱问答系统.html` | 页面骨架 |
| `config.js` | API Key / 模型 / 温度（**需自己填**）|
| `graph-data.js` | 图谱快照（749 实例 / 3,339 属性 / 770 关系）|
| `assets/engine.js` | 检索：停用词 → 分词 → 图谱词表匹配 → 子图扩展 → 上下文拼装 |
| `assets/app.js` | 交互：SSE 流式、证据面板、Markdown 渲染 |
| `assets/style.css` | 样式 |
| `原始数据/result1.json` | 原始三元组，供查阅与备份 |

## 检索逻辑

```text
问题
  → 剥离停用词（是什么 / 有哪些 / 之间 / 用在 …）
  → 正则切词
  → 与图谱词表（实例名 + 类别名 + 属性名 + 关系名）做最长匹配
  → 命中实例 → 子图扩展 1 跳
  → 属性取 28 条、关系取 12 条、上下文 ≤9000 字
  → 拼进提示词 → DeepSeek 流式生成
```

与服务端版本刻意保持一致，这样"纯前端 vs 服务端"的差异只来自有没有网络/向量通道。

## 更新图谱

`graph-data.js` 是 `graph_data.json` 的 JS 包装。重新生成：

```bash
python -c "import json;d=json.load(open('../../data/graph/graph_data.json',encoding='utf-8'));open('graph-data.js','w',encoding='utf-8').write('window.KG_DATA = '+json.dumps(d,ensure_ascii=False)+';')"
```

或者直接从 [`data/graph/graph_data.json`](../../data/graph/graph_data.json) 手动转换。

## 已知限制

- **Key 是明文的**：任何拿到这个文件夹的人都能看到。不要提交到 Git、不要传网盘；
- 无网络检索、无向量检索，覆盖面受图谱限制；
- 图谱召回靠关键词匹配，同义改写能力弱（"采场用的什么方法"可能召不到）；
- 单文件 `graph-data.js` 约 500 KB，图谱再大就需要改成分片加载。

## 安全提醒

本仓库中的 `config.js` 已把 Key 清空为占位符。如果你填了真实 Key：

- 不要 `git add config.js`；
- 不要把这个文件夹发给别人；
- Key 一旦泄露，立即到 DeepSeek 后台吊销并重新生成。