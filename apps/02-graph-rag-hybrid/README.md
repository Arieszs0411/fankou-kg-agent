# 问答系统综合版

**Neo4j 知识图谱 + Tavily 网络检索 + DeepSeek 综合回答**

## 功能

- 本地 Neo4j 图谱快照检索：102 类别 / 749 实例 / 3339 属性 / 770 关系；
- Tavily 网络检索：补充外部资料、最新信息和交叉验证；
- DeepSeek 流式回答；
- 右侧证据面板同时展示：
  - 图谱实例、类别、属性、关系；
  - Tavily 网络来源标题、域名、摘要和链接；
- Tavily 失败时自动降级为纯图谱回答，不中断问答；
- 浅色简洁界面；
- 密钥全部保存在后端 `.env`，前端不可见。

## 目录

```text
问答系统综合版/
├─ app.py                 # Flask 服务、混合检索编排、SSE
├─ kg_retriever.py        # 本地 Neo4j 图谱快照检索
├─ tavily_client.py       # Tavily 网络检索
├─ deepseek_client.py     # DeepSeek 流式 / 非流式客户端
├─ prompts.py             # 混合证据提示词
├─ graph_data.json        # 从 Neo4j 导出的图谱快照
├─ templates/index.html   # 页面
├─ static/style.css       # 浅色样式
├─ static/app.js          # SSE、证据面板
├─ 原始数据/result1.json   # 原始数据
├─ .env                   # 本地密钥（不要提交）
├─ .env.example
├─ requirements.txt
├─ 启动问答系统.bat
└─ 使用说明.txt
```

## 启动

```powershell
cd <WORKSPACE>\问答系统综合版
pip install -r requirements.txt
python app.py
```

或双击 `启动问答系统.bat`。

浏览器自动打开：

```text
http://127.0.0.1:5055
```

## 混合检索流程

```text
用户问题
   │
   ├─ 本地 Neo4j 图谱快照检索
   │    实例/类别/属性/关系 → 图谱上下文
   │
   ├─ Tavily 网络检索
   │    问题 + 图谱核心实例名 → 5 条网页结果
   │
   ├─ DeepSeek 综合
   │    图谱为主，网络补充/交叉验证
   │
   └─ 回答 + 右侧双证据面板
```

## 配置

`.env`：

```dotenv
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_MODEL=deepseek-chat

TAVILY_API_KEY=tvly-...
TAVILY_SEARCH_DEPTH=advanced
TAVILY_MAX_RESULTS=5
TAVILY_TIMEOUT=60
TAVILY_ENABLED=1

FLASK_PORT=5055
```

### 关于 Tavily Key

Tavily Key 已配置，并通过真实检索验证（HTTP 200）。

如果以后 Key 失效（401）或额度不足（429），系统不会崩溃：
- 图谱检索和 DeepSeek 回答照常工作；
- 右侧会显示“网络检索状态”错误；
- 回答中会说明本次没有网络补充。

## API

- `GET /api/health`：图谱、DeepSeek、Tavily 配置状态；
- `POST /api/chat`：非流式问答；
- `POST /api/chat/stream`：SSE 流式问答。

请求：

```json
{"question": "VCR法用在哪些采场？"}
```

`meta` 事件包含：

```json
{
  "sources": {
    "kg": {"instances": [], "entities": [], "properties": [], "relations": []},
    "web": [{"title": "", "url": "", "content": "", "score": 0}],
    "web_error": "",
    "web_query": ""
  },
  "stats": {
    "instances": 6,
    "properties": 39,
    "relations": 6,
    "web_count": 5,
    "kg_context_chars": 1015
  },
  "context": "图谱上下文"
}
```

## 已验证

- 本地图谱加载：102 类别 / 749 实例 / 3339 属性 / 770 关系；
- Tavily 真实检索返回 200，网络结果正常入库；
- 图谱 + Tavily + DeepSeek 混合回答正常；
- 纯图谱降级回答正常；
- DeepSeek 流式输出正常；
- 页面、静态资源、健康检查正常；
- 回答中的网络来源链接可点击；
- Tavily 读取超时为 60 秒，偶发超时会自动重试一次；
- 若 advanced 仍超时，会自动降级为 basic 检索。

## 安全

- `.env` 包含 DeepSeek 和 Tavily Key，不要上传到 GitHub/网盘；
- 前端只访问本地 Flask 接口，不会拿到 Key；
- 公网部署前需要增加登录、限流、HTTPS 和反向代理。
