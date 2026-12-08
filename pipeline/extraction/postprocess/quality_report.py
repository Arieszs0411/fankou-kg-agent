# -*- coding: utf-8 -*-
from __future__ import annotations

from collections import Counter


def render_quality_report(stats: dict) -> str:
    et = Counter(stats.get("clean_entity_types", {}))
    rp = Counter(stats.get("clean_predicates", {}))
    lines = [
        "# 图谱后处理质量报告",
        "",
        "## 1. 本次后处理概况",
        f"- raw 实体数：{stats.get('raw_entity_count', 0)}",
        f"- clean 实体数：{stats.get('clean_entity_count', 0)}",
        f"- 过滤实体数：{stats.get('dropped_entity_count', 0)}",
        f"- raw 关系数：{stats.get('raw_relation_count', 0)}",
        f"- clean 关系数：{stats.get('clean_relation_count', 0)}",
        f"- 待审核关系数：{stats.get('review_relation_count', 0)}",
        "",
        "## 1.1 缓存状态",
        f"- 是否清缓存：{(stats.get('cache_status') or {}).get('cleared_before_run', False)}",
        f"- hit_count：{(stats.get('cache_status') or {}).get('hit_count', 0)}",
        f"- miss_count：{(stats.get('cache_status') or {}).get('miss_count', 0)}",
        f"- hit_rate：{(stats.get('cache_status') or {}).get('hit_rate', 0)}",
        f"- 是否完整重新抽取：{(stats.get('cache_status') or {}).get('full_rerun', False)}",
        "",
        "## 1.2 端点补全统计",
        f"- 自动补入实体数：{((stats.get('relation_alignment') or {}).get('auto_added_endpoint_entities', 0))}",
        f"- 缺失端点进入 review 关系数：{((stats.get('relation_alignment') or {}).get('moved_to_review_missing_endpoint', 0))}",
        f"- 噪声端点过滤关系数：{((stats.get('relation_alignment') or {}).get('dropped_noise_endpoint', 0))}",
        "",
        "## 2. 实体类型分布（clean）",
    ]
    lines.extend([f"- {k}: {v}" for k, v in et.most_common(12)] or ["- 无"])
    lines += ["", "## 3. 关系谓词分布（clean）"]
    lines.extend([f"- {k}: {v}" for k, v in rp.most_common(15)] or ["- 无"])
    lines += [
        "",
        "## 4. 被过滤伪实体示例",
    ]
    lines.extend([f"- {x}" for x in stats.get("dropped_entity_examples", [])[:10]] or ["- 无"])
    lines += ["", "## 5. 转换为属性的实体示例"]
    lines.extend([f"- {x}" for x in stats.get("attribute_examples", [])[:10]] or ["- 无"])
    lines += [
        "",
        "## 6. C_review 表格统计",
        f"- C_review 数量：{stats.get('c_review_count', 0)}",
        f"- C_review 三元组数（进入 review）：{stats.get('c_review_relation_count', 0)}",
    ]
    lines.extend([f"- {x}" for x in stats.get("c_review_sources", [])[:10]] or ["- 无"])
    lines += [
        "",
        "## 7. 属性抽取统计",
        f"- attributes.csv 记录数：{stats.get('attribute_count', 0)}",
        f"- 从 review_triples 转换属性数：{stats.get('converted_from_review_attributes', 0)}",
        f"- 未能转换的 review_triples 数：{stats.get('unconverted_review_triples_for_attribute', 0)}",
        "",
        "### 7.1 属性字段分布",
    ]
    afd = Counter(stats.get("attribute_field_distribution", {}))
    lines.extend([f"- {k}: {v}" for k, v in afd.most_common(20)] or ["- 无"])
    lines += ["", "### 7.2 属性来源表格分布"]
    asd = Counter(stats.get("attribute_source_distribution", {}))
    lines.extend([f"- 表格 {k}: {v}" for k, v in asd.most_common(20)] or ["- 无"])
    lines += ["", "### 7.3 建议优先审核前20条属性"]
    for row in stats.get("priority_attributes", [])[:20]:
        lines.append(
            f"- {row.get('subject', '')} | {row.get('attribute', '')}={row.get('value', '')}{row.get('unit', '')} | {row.get('source_file', '')}:{row.get('source_table', '')}"
        )

    lines += ["", "## 8. 待人工审核三元组示例"]
    lines.extend([f"- {x}" for x in stats.get("review_triple_examples", [])[:10]] or ["- 无"])
    lines += [
        "",
        "## 9. 入库建议",
        "- raw 结果保留完整召回，但噪声较高；clean 结果更适合检索、可视化和入库。",
        "- 建议先用 clean 版本入库，再对 review 队列做人工复核后增量合并。",
        "- raw 版本用于追溯，review 版本用于人工审核后增量合并。",
    ]
    return "\n".join(lines) + "\n"

