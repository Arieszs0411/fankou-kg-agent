# -*- coding: utf-8 -*-
"""
抽取 Prompt 模板：与 extract_handoff/src/extraction/batch_extract.py::_extract_with_llm 硬编码模板对齐。
仅将文本截断长度参数化（原项目为 text[:2000]）。
"""
from __future__ import annotations

from typing import Any, Dict, List


TABLE_TEMPLATE_GUIDANCE = {
    "geochem": """模板A：地球化学分析表。每行通常是样品，每个元素/指标列生成“样品-指标含量-属性值”知识；N.D.、<数值、*、— 等特殊值不要当作普通数值。""",
    "reserve": """模板B：矿床储量/品位表。识别矿床、矿体或矿段为主体，抽取矿床类型、主矿种、储量、矿石量、品位等属性。""",
    "dating": """模板C：测年数据表。识别岩体/地层/样品来源，抽取形成年龄、误差、单位、测年方法和文献来源。""",
    "model": """模板E：模型评价与远景区表。识别模型名称或远景区编号，抽取AUC、准确率、面积、概率、等级和主控因素。""",
    "stratum": """模板F：地层岩性表。识别地层、组、段为主体，抽取岩性、时代、厚度、分布区域和接触关系。""",
    "generic": """模板D：通用地质数据表。第一列或名称列通常为主体，其余列为属性或关系；逐行生成结构化知识。""",
}

TARGET_RELATION_WHITELIST = [
    "上覆",
    "下伏",
    "位于",
    "具有",
    "分析",
    "划分",
    "包含",
    "反映",
    "受影响",
    "圈定",
    "富集于",
    "对应",
    "属于",
    "形成",
    "形成于",
    "影响",
    "控制",
    "推断",
    "早于",
    "晚于",
    "解析",
    "解译",
    "评价",
    "调查",
    "采用",
    "采集",
    "侵入",
    "赋存于",
    "产出于",
    "控矿",
    "含矿",
    "赋矿",
]

GT_RELATION_TEMPLATE_GUIDANCE = """【GT 高频关系模板白名单】
- stratigraphic_order：地层/组/段 — 上覆/下伏 — 地层/组/段
- location：矿床/矿体/岩体/异常/地层 — 位于/赋存于/产出于 — 地区/构造/地层/岩体/成矿带
- control：构造/断裂/褶皱/岩体 — 控制/控矿/影响 — 矿床/矿体/矿化/蚀变
- property：地层/岩体/矿体/矿床/矿石 — 具有 — 岩性/矿物/矿化/蚀变/品位/厚度/产状/特征
- age：地层/岩体/矿床/矿化 — 形成于 — 时代/年龄/年代
- analysis_method：样品/分析对象/地质对象 — 采用 — 分析方法/测试方法
- analysis_result：样品/分析对象/地质对象 — 分析 — 分析结果/测试结果
- element_enrichment：异常/样品/矿体/矿石/地质对象 — 富集于 — 元素
- intrusion：侵入岩/岩体/岩株/岩脉 — 侵入/影响 — 地层/岩体/围岩
"""

ATTRIBUTE_MAPPING_RULES = """【属性到关系转换规则】
- 岩性、矿物成分、蚀变、矿化、厚度、产状、品位、含量、特征 → 具有
- 年龄、时代、形成时代、成矿时代、地层时代 → 形成于
- 位置、地处、分布、产出位置 → 位于
- 分析方法、测试方法、测定方法 → 采用
- 分析结果、测试结果、测定结果 → 分析
- 元素异常、元素组合、高值区 → 富集于
- 控矿构造、断裂控制、受构造控制 → 控制
- 上覆/下伏/接触关系 → 上覆/下伏/具有
- 侵入关系、穿切关系 → 侵入/影响
- 赋存、产于、产出于 → 赋存于 或 位于
"""

GT_FEWSHOT_EXAMPLES = """【few-shot：仅示范目标关系格式】
1. {"subject": "多宝山组", "predicate": "下伏", "object": "铜山组", "subject_type": "地层", "object_type": "地层", "evidence": "多宝山组下伏铜山组", "confidence": 0.85, "template_id": "stratigraphic_order"}
2. {"subject": "多宝山斑岩型铜矿床", "predicate": "位于", "object": "多宝山矿集区", "subject_type": "矿床", "object_type": "地区", "evidence": "多宝山斑岩型铜矿床位于多宝山矿集区", "confidence": 0.85, "template_id": "location"}
3. {"subject": "断裂构造", "predicate": "控制", "object": "铜矿化", "subject_type": "构造", "object_type": "矿化", "evidence": "断裂构造控制铜矿化展布", "confidence": 0.8, "template_id": "control"}
4. {"subject": "花岗闪长斑岩", "predicate": "侵入", "object": "铜山组", "subject_type": "侵入岩", "object_type": "地层", "evidence": "花岗闪长斑岩侵入铜山组", "confidence": 0.8, "template_id": "intrusion"}
5. {"subject": "DBS-01样品", "predicate": "采用", "object": "锆石U-Pb测年", "subject_type": "样品", "object_type": "分析方法", "evidence": "DBS-01样品采用锆石U-Pb测年", "confidence": 0.8, "template_id": "analysis_method"}
"""


def _target_relations(relation_types: List[str]) -> str:
    allowed = [r for r in TARGET_RELATION_WHITELIST if not relation_types or r in relation_types or r in TARGET_RELATION_WHITELIST]
    return "、".join(dict.fromkeys(allowed))


def _gt_constrained_output_schema() -> str:
    return """【输出格式】必须是严格 JSON，不要输出解释性文字:
{
  "triples": [
    {
      "subject": "...",
      "predicate": "...",
      "object": "...",
      "subject_type": "...",
      "object_type": "...",
      "evidence": "...",
      "confidence": 0.0,
      "template_id": "..."
    }
  ]
}
"""


def build_extraction_prompt(
    text: str,
    entity_types: List[str],
    relation_types: List[str],
    max_chars: int = 2000,
    prompt_version: str = "default",
) -> str:
    body = text if len(text) <= max_chars else text[:max_chars]
    if prompt_version == "gt_constrained_v1":
        return f"""你是地质学知识图谱抽取专家。请按 GT 高频关系模板进行三元组抽取。

【核心原则】
只抽取符合本体关系和目标模板的三元组；不要自由扩展，不要把所有看起来相关的短语都输出。
如果证据不足、主体或客体不明确、关系不在白名单内，则不要输出该三元组。

【实体类型】
{", ".join(entity_types)}

【关系白名单】
{_target_relations(relation_types)}

{GT_RELATION_TEMPLATE_GUIDANCE}
{ATTRIBUTE_MAPPING_RULES}
{GT_FEWSHOT_EXAMPLES}
【禁止项】
- 不要把列名或属性名直接当 predicate。
- 不要输出“岩性/厚度/品位/颜色/备注”等属性名作为 predicate，应按规则转换为标准关系。
- 不要输出“相关/关联/描述/说明/属性”等泛化关系。
- 不要输出没有明确原文证据的关系。
- 不要输出 subject 或 object 为空的三元组。
- 不要输出过长句子作为 subject/object，实体应是短名词短语。

【输入文本】
{body}

{_gt_constrained_output_schema()}"""
    return f"""你是地质学知识图谱抽取专家。请从以下文本中抽取实体和关系。

【本体约束】
实体类型: {", ".join(entity_types)}
关系类型: {", ".join(relation_types)}

【输入文本】
{body}

【输出格式】严格JSON:
{{
  "entities": [
    {{"name": "实体名", "type": "类型", "properties": {{}}}}
  ],
  "relations": [
    {{"head": "头实体", "relation": "关系", "tail": "尾实体"}}
  ]
}}
"""


def build_table_extraction_prompt(
    table_block: Dict[str, Any],
    entity_types: List[str],
    relation_types: List[str],
    max_md_chars: int = 8000,
    prompt_version: str = "default",
) -> str:
    """表格专用：强调表头语义、逐行实体与关系；输出 JSON 与正文抽取一致。"""
    cap = (table_block.get("caption") or "").strip()
    cb = (table_block.get("context_before") or "").strip()
    ca = (table_block.get("context_after") or "").strip()
    md = (table_block.get("raw_markdown") or "").strip()
    template = table_block.get("table_template") or "generic"
    guidance = TABLE_TEMPLATE_GUIDANCE.get(template, TABLE_TEMPLATE_GUIDANCE["generic"])
    units = table_block.get("column_units") or {}
    unit_lines = "\n".join(f"- {k}: {v}" for k, v in units.items()) or "（无预解析单位）"
    merged_cells = table_block.get("merged_cells") or []
    merged_note = (
        f"检测到疑似合并单元格: {merged_cells}。遇到空主体单元格时向上或向左继承相邻主体。"
        if merged_cells
        else "未检测到疑似合并单元格。"
    )
    if len(md) > max_md_chars:
        md = md[:max_md_chars] + "\n…(表格已截断)"

    if prompt_version == "gt_constrained_v1":
        return f"""你是地质学知识图谱抽取专家。下列材料来自文档中的表格。请结合表头、标题和上下文，只抽取符合 GT 高频模板的目标三元组。

【核心原则】
只抽取符合本体关系和目标模板的三元组；不要自由扩展。表格列名只能作为理解依据，不能直接当 predicate。
每条三元组必须有 evidence，evidence 应来自原文、表格标题、表头或具体单元格。

【实体类型】
{", ".join(entity_types)}

【关系白名单】
{_target_relations(relation_types)}

{GT_RELATION_TEMPLATE_GUIDANCE}
{ATTRIBUTE_MAPPING_RULES}
{GT_FEWSHOT_EXAMPLES}
【表格模板提示】
{guidance}

【表格标题 caption】
{cap or "（无）"}

【表格前上下文 context_before】
{cb or "（无）"}

【表格后上下文 context_after】
{ca or "（无）"}

【列单位预解析】
{unit_lines}

【合并单元格提示】
{merged_note}

【表格内容 raw_markdown】
{md}

【禁止项】
- 不要把列名直接当 predicate。
- 不要输出“岩性/厚度/品位/颜色/备注”等属性名作为 predicate，应按规则转换为标准关系。
- 不要输出“相关/关联/描述/说明/属性”等泛化关系。
- 不要输出 N.D.、<数值、*、—、-、/ 作为普通实体。
- 不要输出没有明确证据的关系。
- 不要输出 subject 或 object 为空的三元组。
- 不要输出整行或长句作为 subject/object。

{_gt_constrained_output_schema()}"""

    return f"""你是地质学知识图谱抽取专家。下列材料来自文档中的**表格**（Markdown 还原）。请结合**表头**理解各列的地质学语义，**逐行**识别实体、属性与实体间关系；表格外上下文可帮助理解标题与缩写。

【本体约束】
实体类型: {", ".join(entity_types)}
关系类型: {", ".join(relation_types)}
强约束：优先使用本体 ObjectProperty，尤其是：上覆、下伏、位于、具有、分析、划分、包含、反映、受影响、圈定、富集于、对应、属于、形成、形成于、影响、控制、推断、早于、晚于、解析、解译、评价、调查、采用、采集。不要把列名直接当 predicate。

【表格模板】
{guidance}

【表格标题 caption】
{cap or "（无）"}

【表格前上下文 context_before】
{cb or "（无）"}

【表格后上下文 context_after】
{ca or "（无）"}

【列单位预解析】
{unit_lines}

【合并单元格提示】
{merged_note}

【表格内容 raw_markdown】
{md}

【要求】
1. 实体类型优先使用上述本体；properties 中可用表头列名作为键，但 relations 的 predicate 必须尽量使用本体关系。
2. 不要把列名直接当 predicate。属性列应尽量转成关系：
   - 岩性/成分/厚度/产状/品位/含量 → 具有
   - 年龄/时代/形成时代 → 形成于
   - 位置/分布/产出位置 → 位于
   - 分析方法/测试方法 → 采用
   - 分析结果/测试结果 → 分析
   - 元素异常/元素含量 → 富集于
3. 对每行表格至少尝试输出 1 条关系型三元组；如果一行包含多个属性，可输出多条关系。
4. 特殊值处理：N.D.、<数值、*、—、-、/ 不要作为普通实体；若保留在 properties 中，请记录 raw_value 和 qualifier。
5. 数值属性尽量拆分 value/unit 写入 properties；列单位以“列单位预解析”为准。
6. 每条 relation 可额外保留 confidence 和 evidence_cell 字段。
7. 输出与正文任务相同的 JSON 对象结构，不要输出解释性文字。

【few-shot 示例1：地球化学表】
输入行: | DBS-01 | 0.35 | 1.2 |
表头: | 样品号 | Cu(%) | Au(g/t) |
输出实体包含 DBS-01、Cu、Au；关系优先为 DBS-01 - 具有 - Cu、DBS-01 - 具有 - Au，并在 relation 或 entity properties 中记录含量数值。

【few-shot 示例2：检测限值】
输入行: | DBS-05 | <0.001 | N.D. |
表头: | 样品号 | Au(g/t) | Ag(ppm) |
不要把 <0.001 或 N.D. 作为普通数值实体；如记录在 properties 中，qualifier 分别为 below_detection、not_detected。

【输出格式】严格JSON:
{{
  "entities": [
    {{"name": "实体名", "type": "类型", "properties": {{}}}}
  ],
  "relations": [
    {{"head": "头实体", "relation": "关系", "tail": "尾实体"}}
  ]
}}
"""
