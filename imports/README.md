# imports —— 溯源清单

`manifest.json` 记录本仓库每个文件**来自原始工作区的哪个位置**，以及复制时做了什么处理。

## 为什么需要它

整理一个 3,278 个文件的项目，最怕两件事：

1. **不知道某个文件为什么不在仓库里** —— 是漏了，还是故意剔除的？
2. **不知道仓库里的文件对应原始的哪一份** —— 会不会拷错了版本？

有了 manifest，这些问题都能当场回答。

## 结构

```json
{
  "source_root": "<WORKSPACE>",
  "file_count": 206,
  "entries": [
    {
      "group": "app-02",
      "source": "问答系统综合版\\问答系统综合版\\app.py",
      "target": "apps/02-graph-rag-hybrid/app.py",
      "status": "sanitized"
    }
  ]
}
```

| 字段 | 说明 |
|---|---|
| `group` | 复制计划的名称（见 `tools/import_from_workspace.py` 的 `PLANS`）|
| `source` | 在原始工作区中的相对路径 |
| `target` | 在本仓库中的相对路径 |
| `status` | 处理方式 |

## status 取值

| 值 | 含义 |
|---|---|
| `copied` | 原样复制，内容未变 |
| `sanitized` | 复制并脱敏（API Key / 个人路径被替换为占位符）|
| `sanitized-notebook` | Notebook：清空输出、重置执行计数、源码脱敏 |
| `copied-binary` | 二进制原样复制（图片、xlsx、faiss、压缩包内文件）|

## 常用查询

```bash
# 某个文件从哪来
python -c "import json;[print(e['source'],'->',e['target']) for e in json.load(open('imports/manifest.json',encoding='utf-8'))['entries'] if 'app.py' in e['source']]"

# 哪些文件被脱敏过
python -c "import json;[print(e['target']) for e in json.load(open('imports/manifest.json',encoding='utf-8'))['entries'] if e['status'].startswith('sanitized')]"

# 某个分组导入了多少文件
python -c "import json,collections;c=collections.Counter(e['group'] for e in json.load(open('imports/manifest.json',encoding='utf-8'))['entries']);print(c)"
```

## 重新生成

manifest 由整理脚本自动生成，不要手工编辑：

```bash
python tools/import_from_workspace.py --source "<原始工作区路径>"
```

整理规则与剔除清单见 [`../docs/08-仓库结构与整理说明.md`](../docs/08-仓库结构与整理说明.md)。