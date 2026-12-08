# 凡口矿知识图谱问答系统 · 评测工具包 v1

一次完整评测的**全部可复现材料**：方法、prompt、模型信息、脚本、原始数据。

## 文件清单

| 文件 | 内容 |
|---|---|
| `01_评测方法.md` | 评测对象、26 题设计、执行协议、评分规则（含 2026-12-04 链路顺序修订）、局限 |
| `02_基线prompt.txt` | 无检索基线 prompt **全文**（2026-11-21 实际使用，未删改） |
| `03_模型与环境.md` | 三个模型角色、环境参数、版本缺口与建议 |
| `kg_stats.py` | 图谱规模/关系/缺陷统计，输出 `kg_stats.txt` |
| `kg_audit_repair.py` | 866 条逐条标记 + 保守修复，输出审计 CSV 与候选 JSON |
| `score.py` | 生成记录模板 / 读取填写结果 / 输出评分汇总 |
| `baseline_data.py` | 26 条基线回答原文 + 得分 |
| `凡口矿图谱问答_50题题库.xlsx` | 50 题（原 26 + 新增 24），含考察点与判分要点 |
| `results.csv` | 50 题空白记录表（`score.py --init` 生成） |

## 快速开始

```powershell
# 0. 设定 Python（用 DSH 自带运行时或任意 Python 3.9+）
$py = "C:\\Users\\<user>\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"

# 1. 图谱体检
& $py kg_stats.py "C:\\Users\\<user>\Desktop\图谱问答系统\原始数据\result1.json"

# 2. 逐条审计 + 生成候选修复版
& $py kg_audit_repair.py "C:\\Users\\<user>\Desktop\图谱问答系统\原始数据\result1.json"

# 3. 生成空白记录表
& $py score.py --init

# 4. 人工跑题、填写 results.csv 的“判定/得分/证据数”
#    判分口径：不按图谱链路顺序扣分；看事实、直接问到的实体/数值、证据

# 5. 出评分
& $py score.py --score results.csv
```

## 三个脚本在评测流程里的位置

```
result1.json ──kg_stats.py──────────► 图谱体检报告（规模/关系/缺陷）
             └─kg_audit_repair.py──► 逐条标记 + 候选修复版
页面问答 ────人工记录──────────────► results.csv
                                      └─score.py──► 评分汇总.xlsx / metrics.json
基线模型 ────02_基线prompt.txt──────► baseline_data.py（26 条原文）
```

## 注意

- 2026-12-04 判分口径修订：不再强制回答按图谱链路顺序展开；只按“事实正确、用户直接问到的实体/属性/数值完整、证据可追溯”评分。题库中 F12、F13、F16、F40 已同步改写；原文件备份在 `backup_before_rule_revision_2026-12-04/`。
- 这些脚本**不调用**被测页面，问答执行是人工的（一题一轮、截图、填表）。
- `kg_audit_repair.py` 只做机械修复，语义问题（多值塌缩、嵌套、方向反转）不会自动解决。
- 修复产物是**候选版**，替换前请抽样核对 `result1_log.csv`。
