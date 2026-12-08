# data —— 数据

本目录只放**可公开、可版本化**的数据。文献原文、模型权重、个人材料均不在其中。

## 目录

```text
data/
├── annotation/               人工抽取（知识的起点）
│   ├── 人工抽取结果.xlsx       866 条三元组 / 80 篇文献（总表）
│   └── 分篇标注/               按论文分表的标注工作簿（两批 12 个）
├── machine-extraction/       机器抽取（以人工结果为范例）
│   ├── result_final.json      汇总输出 14,417 条（属性为扁平数组）
│   └── triples_final_normalized.xlsx  同一批数据的 7 列表格版
├── graph/                    知识图谱
│   ├── graph_data.json        应用读取的快照（749 实例 / 3,339 属性 / 770 关系）
│   └── result1.json           人工抽结果的 JSON 版（866 条）
├── bibliography/             文献题录
│   ├── 凡口中文期刊文献信息表.csv
│   ├── 凡口英文期刊文献信息表.csv
│   └── 凡口文献题录_合并.csv   去重合并版（121 条）
└── samples/                  单次抽取运行的样例输出
    ├── extraction/            报告 + 清洗后实体表/三元组表 + 实体标准名表
    └── 实例抽取模板.xlsx        人工填实例的表格模板
```

## 数据是怎么来的

```text
1,703 篇候选文献
      ↓ 人工筛选 80 篇 + 逐篇阅读填写
   866 条三元组            data/annotation/
      ├─ 转 JSON（result1.json）→ Neo4j → 图谱快照 749 实例 / 770 关系   data/graph/
      ↓ 作为 Few-Shot 范例 + 实体/关系词表
  14,417 条机器输出         data/machine-extraction/
      └─ 导入 Neo4j 做过扩容验证，尚未替换上线快照
```

> 上线图谱由**人工 866 条**构建（`graph_data.json` 的 `meta.source` 就是 `result1.json`）；
> 机器 14,417 条是规模化抽取实验的产物，噪声率偏高，保留下来供后续归一与扩容使用。

三个阶段的数据都保留，是为了让"人工抽了什么、机器多抽了什么、为什么没直接上线"可追溯。

## annotation/ —— 人工抽取

| 文件 | 说明 |
|---|---|
| `人工抽取结果.xlsx` | **总表**：1 个工作表 866 行，8 列（实体A/实例A/属性A/关系/实体B/实例B/属性B/题目）|
| `分篇标注/*.xlsx` | 按论文分表的工作簿，一篇论文一个 sheet |
| `分篇标注/第二批/*.xlsx` | 第二批（从 `材料(1).zip` 解出），文件名与第一批重复但论文不同 |

覆盖 80 篇文献、56 种关系、51 种实体类型。详细统计与已知问题见
[`annotation/README.md`](annotation/README.md)。

> 这是机器抽取的**范例来源**：抽取提示词里的 few-shot 就是从这张表里挑的
> "原文句子 → 三元组"配对。

## machine-extraction/ —— 机器抽取

| 文件 | 说明 |
|---|---|
| `result_final.json` | 14,417 条，属性为 `[键,值,键,值]` 扁平数组 |
| `triples_final_normalized.xlsx` | 同一批数据的 7 列表格版（属性为 JSON 字符串），JSON 由它转换而来 |

机器输出比人工多 16 倍，但也更脏：164 种关系里有"测试""有值"这类噪声，
9,164 个实例名远多于上线图谱的 749 个。详见
[`machine-extraction/README.md`](machine-extraction/README.md)。

## graph/ —— 图谱

### `graph_data.json`（应用实际读的）

```json
{
  "meta": {"title": "凡口矿知识图谱", "entities": 102, "instances": 749,
           "properties": 3339, "relations": 770},
  "entities":  [{"name": "地层", "count": 92}],
  "instances": [{
    "uid": "64c57d64…", "name": "12m跨度采场", "entity": "采场",
    "properties": [["无支护顶板最大位移", "7.62cm"]],
    "relations": [{"relation": "含有", "target_name": "位移响应", "target_entity": "属性"}]
  }]
}
```

- 这是图谱的**只读快照**，三套应用都直接读它，不需要部署数据库；
- 更新图谱后需重新导出（[`../docs/03-知识图谱与数据.md`](../docs/03-知识图谱与数据.md) 第 4 节）；
- RAG 版还需重建向量索引（`python build_bge_index.py`）。

### `result1.json`（人工抽取的 JSON 版）

与 `人工抽取结果.xlsx` 同源，866 条，用于审计与重建。
评测脚本 `eval/toolkit/kg_stats.py` 与 `kg_audit_repair.py` 都接收这个文件。

## bibliography/ —— 文献题录

由 6 张 Excel 文献信息表导出为 3 个 CSV（原表内嵌图片，单表可达 20 MB）：
中文表 100 条、英文表 21 条，合并去重后 **121 条**。字段：

| 字段 | 说明 |
|---|---|
| 语种 | 中文 / 英文 |
| 期刊 | 期刊名、卷期 |
| 题目 | 论文标题 |
| 作者 | 作者列表 |
| 发表时间 | 年份或年月 |
| 研究地点 | 研究对象所在矿区 |
| 研究领域 | 矿床学 / 采矿 / 勘查方法…… |
| 研究内容 | 主要内容摘要（人工整理）|
| 方法 | 采用的技术方法 |
| 结论 | 主要结论 |
| 不足与问题设想 | 局限与可延伸方向 |
| 备注 / 补充说明 / 编号 | 其他 |

合并表按「题目 + 作者」去重，带「序号」列，便于引用时定位。

> 题录只含书目信息与人工摘要，**不含论文正文、图表、公式**。
> 定位原文请用期刊名 + 卷期 + 年份；1,703 篇 PDF 因版权原因不在仓库内。

## samples/ —— 单次运行样例

用来展示"输入长什么样、输出长什么样"，也是运行流水线时的对照参考。

| 文件 | 说明 |
|---|---|
| `extraction/01_客户查看报告.md` | 单篇 PDF 运行的摘要（75 实体 / 55 关系 / 1,783 秒）|
| `extraction/02_图谱质量报告.md` | 类型分布、谓词分布、异常项 |
| `extraction/03_清洗后实体表.csv` | 归一后的实体 |
| `extraction/04_清洗后三元组表.csv` | 归一后的三元组 |
| `extraction/sample_review_report.md` | 抽样人工复核报告 |
| `extraction/实体标准名称表.xlsx` | 实体标准名与别名映射 |
| `实例抽取模板.xlsx` | 人工填实例的表格模板 |

## 三个注意点

1. **不是权威事实库**：图谱由文献抽取而来，存在属性错位、复合实体名、多值冲突等缺陷
   （见 [`../docs/03-知识图谱与数据.md`](../docs/03-知识图谱与数据.md) 第 3 节）；
2. **有版本**：`graph_data.json` 是某一时点的快照，所有评测结论都对应这个版本；
3. **有版权边界**：题录与图谱可研究性使用，商用请先联系作者
   （见 [`../docs/09-数据来源与版权.md`](../docs/09-数据来源与版权.md)）。

## 重建

```bash
# 图谱快照 → 向量索引
cd apps/03-graph-rag-vector && python build_bge_index.py

# 题录 CSV（从原始 xlsx 重新导出）
python tools/build_bibliography.py --source "<原始工作区>/参考文献"
```