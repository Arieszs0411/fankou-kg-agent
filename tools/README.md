# tools —— 整理与校验脚本

三个脚本，各管一件事。

| 脚本 | 作用 | 会改原始工作区吗 |
|---|---|---|
| `import_from_workspace.py` | 把原始工作区整理成本仓库 | 否（只读）|
| `build_bibliography.py` | 文献信息表 → CSV 题录 | 否（只读）|
| `check_repo.py` | 发布前自检 | 否 |

---

## 1. `import_from_workspace.py`

按预定义的复制计划（`PLANS`）从原始工作区抽取文件到本仓库，并在复制过程中脱敏。

```bash
python tools/import_from_workspace.py --source "D:\桌面\Contest\25-26 大创"
```

### 它做什么

1. **按计划复制**：每个 `Plan` 指定源目录、目标目录、保留/排除规则；
2. **自动脱敏**：
   - `sk-<32位十六进制>` → `sk-YOUR_DEEPSEEK_API_KEY`
   - `tvly-…` → `tvly-YOUR_TAVILY_API_KEY`
   - `C:\Users\<真实用户名>` → `C:\Users\<user>`
   - 本地工作区绝对路径 → `<WORKSPACE>`
3. **清空 Notebook 输出**：删除 `outputs`、重置 `execution_count`（防止输出里夹带 Key 与路径）；
4. **写清单**：生成 `imports/manifest.json`，记录每一对源→目标映射与处理状态；
5. **生成哈希**：`copied` / `sanitized` 状态便于事后核对。

### 它不做什么

- 不删除原始文件；
- 不修改原始文件（只读打开）；
- 不覆盖手写文档（只写计划中列出的路径）。

### 改收录范围

编辑文件里的 `PLANS` 列表：

```python
Plan(
    "app-02",                              # 分组名
    "问答系统综合版/问答系统综合版",          # 源（相对原始工作区）
    "apps/02-graph-rag-hybrid",            # 目标（相对本仓库）
    deny_names={"预览.png"},                # 排除指定文件名
    deny_subpaths=("models",),             # 排除指定子目录
)
```

改完重跑即可，无需手工搬文件。整理的完整说明见
[`../docs/08-仓库结构与整理说明.md`](../docs/08-仓库结构与整理说明.md)。

---

## 2. `build_bibliography.py`

原始文献信息表（6 个 xlsx，内嵌图片，合计约 48 MB）导出为纯文本 CSV。

```bash
python tools/build_bibliography.py --source "<原始工作区>/参考文献"
```

### 输出

```text
data/bibliography/
├── 凡口中文期刊文献信息表.csv
├── 凡口期刊文献信息表1.csv ~ 4.csv
├── 凡口英文期刊文献信息表.csv
└── 凡口文献题录_合并.csv      ← 按「题目+作者」去重，121 条
```

### 为什么这么做

- xlsx 里塞了大量页面截图，导致单表 20 MB，Git 无法有效 diff；
- CSV 只有文本，体积从 48 MB 降到约 250 KB，且能被 pandas/Excel 直接读；
- 去重后得到唯一的题录主表，便于统计与引用。

---

## 3. `check_repo.py`

发布前自检，也可直接用于 CI（见 [`.github/workflows/check.yml`](../.github/workflows/check.yml)）。

```bash
python tools/check_repo.py           # 完整输出
python tools/check_repo.py --quiet   # 只输出失败项
```

### 检查项

| 检查 | 规则 |
|---|---|
| 密钥与个人路径 | 扫描 `sk-<32hex>`、`tvly-…`、`ghp_…`、`C:\Users\<真实用户名>` |
| 禁止文件 | `.env`、`*.pyc`、模型权重、视频、`neo4j.dump`、自动生成的别名表 |
| 必需文件 | 28 个核心文件（README、LICENSE、12 篇文档、图谱、人工/机器抽取数据、三套应用入口…）|
| Python 语法 | 全部 `.py` 用 `ast.parse` 校验 |
| JSON / Notebook | 全部 `.json` / `.jsonl` / `.ipynb` 可解析 |
| 文档相对链接 | 所有 Markdown 相对链接指向的文件必须存在 |
| 目录占位符 | `pipeline/extraction/{input,output,logs}` 存在 |
| 文件体积 | 无单文件 >50 MB；报告总大小与最大文件 |

### 退出码

- `0`：全部通过；
- `1`：有失败项（CI 会因此失败）。

### 典型输出

```text
[ OK ] 密钥与个人路径扫描: 未发现明文密钥或个人路径
[ OK ] 禁止文件检查: 无 .env / 模型权重 / 视频 / 编译产物
[ OK ] 必需文件检查: 27 个必需文件齐全
[ OK ] Python 语法: 74 个文件全部可解析
[ OK ] JSON / Notebook 合法性: 38 个 JSON 类文件全部合法
[ OK ] 文档相对链接: 检查 110 条相对链接，全部有效
[ OK ] 目录占位符: input / output / logs 目录存在
[ OK ] 文件体积: 总计 15.6 MB；最大：kg_bge_m3.faiss(5.7MB)…

自检通过：共 8 项全部通过
```

---

## 建议的发布流程

```bash
# 1. 整理（如有新增材料）
python tools/import_from_workspace.py --source "<原始工作区>"
python tools/build_bibliography.py --source "<原始工作区>/参考文献"

# 2. 自检
python tools/check_repo.py

# 3. 人工过一遍新增/改动
git status
git diff --stat

# 4. 提交
git add .
git commit -m "docs: 补充 xxx"
```

> **最后一道防线**：提交前 `git diff` 看一眼有没有 Key、有没有大文件。
> `check_repo.py` 能挡住绝大多数，但挡不住"你自己刚填进去的真实 Key"。