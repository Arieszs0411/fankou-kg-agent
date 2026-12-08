# -*- coding: utf-8 -*-
"""表格预处理、过滤分级与保底三元组生成。"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

from io_utils import grid_to_markdown

NUMERIC_RE = re.compile(
    r"^\s*[<>≤≥]?\s*-?\d+(?:\.\d+)?(?:\s*[±~\-]\s*\d+(?:\.\d+)?)?\s*[%‰]?\s*(?:[a-zA-Zμµ/·\u4e00-\u9fff²³]+)?\s*$"
)
UNIT_RE = re.compile(r"[（(]([^()（）]{1,20})[）)]")
SPECIAL_EMPTY_VALUES = {"", "-", "—", "–", "/", "\\", "*", "nd", "n.d.", "n.d", "未检出"}

GEO_HEADER_KEYWORDS = [
    "样品",
    "含量",
    "品位",
    "矿物",
    "元素",
    "地层",
    "时代",
    "年龄",
    "坐标",
    "面积",
    "储量",
    "厚度",
    "深度",
    "指标",
    "方法",
    "类型",
    "等级",
    "编号",
    "异常",
    "概率",
    "SiO2",
    "Al2O3",
    "CaO",
    "MgO",
    "Cu",
    "Au",
    "Mo",
]
GT_TABLE_KEYWORDS = [
    "地层",
    "组",
    "段",
    "岩性",
    "时代",
    "接触关系",
    "上覆",
    "下伏",
    "矿产",
    "矿床",
    "矿体",
    "矿石",
    "矿化",
    "蚀变",
    "侵入岩",
    "岩体",
    "岩株",
    "岩脉",
    "花岗岩",
    "闪长岩",
    "辉长岩",
    "斑岩",
    "形成时代",
    "同位素",
    "锆石",
    "年龄",
    "测年",
    "构造",
    "断裂",
    "褶皱",
    "物探",
    "化探",
    "异常",
    "元素",
    "样品",
    "分析",
    "测试",
    "品位",
    "含量",
    "Cu",
    "Au",
    "Mo",
    "Ag",
    "Pb",
    "Zn",
    "Fe",
]
GT_HEADER_B_PATTERNS = [
    ["地层", "时代", "岩性"],
    ["地层", "厚度"],
    ["接触关系"],
    ["岩体", "岩性"],
    ["岩性", "年龄"],
    ["侵入", "时代"],
    ["元素", "含量"],
    ["异常", "元素"],
    ["样品", "分析"],
]
BLACKLIST_KEYWORDS = [
    "摘要",
    "Abstract",
    "关键词",
    "Keywords",
    "收稿日期",
    "修订日期",
    "基金项目",
    "通讯作者",
    "作者简介",
    "参考文献",
    "References",
    "doi",
    "ISSN",
]


def _cell_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _pad_row(row: List[Any], width: int) -> List[str]:
    out = [_cell_text(c) for c in row]
    while len(out) < width:
        out.append("")
    return out[:width]


def _extract_unit(text: str) -> Optional[str]:
    m = UNIT_RE.search(text or "")
    if not m:
        return None
    unit = m.group(1).strip()
    return unit or None


def _strip_unit(text: str) -> str:
    return UNIT_RE.sub("", text or "").strip()


def _looks_like_subheader(row: List[str]) -> bool:
    filled = [c for c in row if c.strip()]
    if not filled:
        return False
    numeric = sum(1 for c in filled if is_numeric_cell(c))
    return numeric / max(len(filled), 1) < 0.3


def normalize_table_block(block: Dict[str, Any]) -> Dict[str, Any]:
    """展开多级表头、提取列单位，并记录疑似合并单元格。"""
    table = dict(block)
    headers = [_cell_text(c) for c in table.get("headers") or []]
    rows = [[_cell_text(c) for c in r] for r in table.get("rows") or []]
    width = max([len(headers), *(len(r) for r in rows)] or [0])
    headers = _pad_row(headers, width)
    rows = [_pad_row(r, width) for r in rows]

    warnings = list(table.get("warnings") or [])
    column_units: Dict[str, str] = {}
    header_rows = 1

    if rows and _looks_like_subheader(rows[0]) and (
        any(not h for h in headers) or any(_extract_unit(h) for h in headers)
    ):
        subheaders = rows[0]
        expanded: List[str] = []
        current_group = ""
        for i, top in enumerate(headers):
            if top:
                current_group = top
            sub = subheaders[i] if i < len(subheaders) else ""
            if current_group and sub and _strip_unit(current_group) != _strip_unit(sub):
                col = f"{current_group}_{sub}"
            else:
                col = top or sub or f"列{i + 1}"
            expanded.append(col)
            unit = _extract_unit(current_group) or _extract_unit(sub) or _extract_unit(col)
            if unit:
                column_units[col] = unit
        headers = expanded
        rows = rows[1:]
        header_rows = 2
        warnings.append("multi_level_header_expanded")
    else:
        for i, h in enumerate(headers):
            if not h:
                headers[i] = f"列{i + 1}"
            unit = _extract_unit(headers[i])
            if unit:
                column_units[headers[i]] = unit

    merged_cells: List[List[int]] = []
    for ri, row in enumerate(rows):
        for ci in range(1, max(len(row) - 1, 1)):
            if ci < len(row) - 1 and not row[ci] and row[ci - 1] and row[ci + 1]:
                merged_cells.append([ri, ci - 1, ci])

    table.update(
        {
            "headers": headers,
            "rows": rows,
            "raw_markdown": grid_to_markdown(headers, rows),
            "column_units": column_units,
            "merged_cells": merged_cells,
            "header_rows": header_rows,
            "data_start_row": header_rows,
            "warnings": warnings,
        }
    )
    return table


def _header_similarity(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    ha = " ".join(_cell_text(c) for c in a.get("headers") or [])
    hb = " ".join(_cell_text(c) for c in b.get("headers") or [])
    return SequenceMatcher(None, ha, hb).ratio()


def merge_continued_tables(tables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按同文件相邻页、列数接近、表头相似合并跨页续表。"""
    ordered = sorted(
        tables,
        key=lambda t: (
            str(t.get("source_file", "")),
            int(t.get("source_page") or 0),
            int(t.get("table_index") or 0),
        ),
    )
    merged: List[Dict[str, Any]] = []
    i = 0
    while i < len(ordered):
        cur = dict(ordered[i])
        cur.setdefault("merged_from", [cur.get("source_id")])
        j = i + 1
        while j < len(ordered):
            nxt = ordered[j]
            same_file = cur.get("source_file") == nxt.get("source_file")
            cur_page = int(cur.get("source_page") or 0)
            nxt_page = int(nxt.get("source_page") or 0)
            cur_cols = len(cur.get("headers") or [])
            nxt_cols = len(nxt.get("headers") or [])
            if not (
                same_file
                and cur_page > 0
                and nxt_page == cur_page + 1
                and abs(cur_cols - nxt_cols) <= 1
                and _header_similarity(cur, nxt) >= 0.8
            ):
                break
            nxt_rows = list(nxt.get("rows") or [])
            cur["rows"] = list(cur.get("rows") or []) + nxt_rows
            cur["raw_markdown"] = grid_to_markdown(cur.get("headers") or [], cur["rows"])
            cur["continued_to"] = nxt.get("source_id")
            cur["merged_from"].append(nxt.get("source_id"))
            nxt["continued_from"] = cur.get("source_id")
            j += 1
        merged.append(cur)
        i = j
    return merged


def is_numeric_cell(value: Any) -> bool:
    text = _cell_text(value)
    if not text:
        return False
    return bool(NUMERIC_RE.match(text))


def _keyword_hits(text: str, keywords: List[str]) -> List[str]:
    return [kw for kw in keywords if kw and kw in text]


def _header_has_b_pattern(header_text: str) -> bool:
    return any(all(key in header_text for key in pattern) for pattern in GT_HEADER_B_PATTERNS)


def _with_review_note(
    grade: str,
    reasons: List[str],
    metrics: Dict[str, Any],
    note: str,
    original_grade: str,
) -> Dict[str, Any]:
    out_reasons = list(reasons)
    if note not in out_reasons:
        out_reasons.append(note)
    return {
        "grade": grade,
        "reasons": out_reasons,
        "metrics": metrics,
        "review_note": note,
        "original_grade": original_grade,
    }


def _promote_by_gt_keywords(
    classification: Dict[str, Any],
    *,
    headers: List[str],
    rows: List[List[str]],
    table: Dict[str, Any],
) -> Dict[str, Any]:
    grade = classification["grade"]
    if grade in {"A", "B"}:
        return classification
    header_text = " ".join(headers)
    preview_cells = [c for row in rows[:5] for c in row]
    full_text = " ".join([table.get("caption", ""), header_text, *preview_cells])
    hits = _keyword_hits(full_text, GT_TABLE_KEYWORDS)
    header_hits = _keyword_hits(header_text, GT_TABLE_KEYWORDS)
    metrics = dict(classification.get("metrics") or {})
    metrics["gt_keyword_hits"] = len(hits)
    metrics["gt_keywords"] = hits
    metrics["gt_header_keyword_hits"] = len(header_hits)
    reasons = list(classification.get("reasons") or [])
    enough_shape = len(rows) >= 2 and (len(headers) if headers else 0) >= 2

    if enough_shape and (_header_has_b_pattern(header_text) or len(hits) >= 3):
        return _with_review_note(
            "B",
            reasons,
            metrics,
            "gt_keyword_promoted_to_B",
            grade,
        )
    if len(hits) >= 2:
        return _with_review_note(
            "C_review",
            reasons,
            metrics,
            "gt_keyword_promoted_to_C_review",
            grade,
        )
    out = dict(classification)
    out["metrics"] = metrics
    return out


def classify_table(table: Dict[str, Any]) -> Dict[str, Any]:
    """返回表格等级、原因和质量指标。"""
    headers = [_cell_text(h) for h in table.get("headers") or []]
    rows = [[_cell_text(c) for c in r] for r in table.get("rows") or []]
    num_cols = len(headers) if headers else (len(rows[0]) if rows else 0)
    all_cells = [c for row in rows for c in _pad_row(row, num_cols)]
    reasons: List[str] = []

    metrics = {
        "num_cols": num_cols,
        "data_rows": len(rows),
        "empty_ratio": 0.0,
        "long_cell_ratio": 0.0,
        "avg_cell_len": 0.0,
        "numeric_ratio": 0.0,
        "header_keyword_hits": 0,
    }

    if num_cols < 2:
        return _promote_by_gt_keywords(
            {"grade": "C_skip", "reasons": ["too_few_columns"], "metrics": metrics},
            headers=headers,
            rows=rows,
            table=table,
        )
    if len(rows) < 2:
        return _promote_by_gt_keywords(
            {"grade": "C_skip", "reasons": ["too_few_data_rows"], "metrics": metrics},
            headers=headers,
            rows=rows,
            table=table,
        )

    denom = max(len(all_cells), 1)
    empty_count = sum(1 for c in all_cells if not c.strip())
    long_count = sum(1 for c in all_cells if len(c) > 100)
    numeric_count = sum(1 for c in all_cells if is_numeric_cell(c))
    avg_len = sum(len(c) for c in all_cells) / denom
    full_text = " ".join(headers + all_cells)
    blacklist_hits = [kw for kw in BLACKLIST_KEYWORDS if kw in full_text]
    header_text = " ".join(headers)
    header_hits = sum(1 for kw in GEO_HEADER_KEYWORDS if kw in header_text)

    metrics.update(
        {
            "empty_ratio": round(empty_count / denom, 4),
            "long_cell_ratio": round(long_count / denom, 4),
            "avg_cell_len": round(avg_len, 2),
            "numeric_ratio": round(numeric_count / denom, 4),
            "header_keyword_hits": header_hits,
        }
    )

    if metrics["long_cell_ratio"] > 0.6 or avg_len > 80:
        return _promote_by_gt_keywords(
            {"grade": "C_skip", "reasons": ["paragraph_like_cells"], "metrics": metrics},
            headers=headers,
            rows=rows,
            table=table,
        )
    if metrics["empty_ratio"] > 0.8:
        return _promote_by_gt_keywords(
            {"grade": "C_skip", "reasons": ["too_many_empty_cells"], "metrics": metrics},
            headers=headers,
            rows=rows,
            table=table,
        )
    if blacklist_hits:
        if len(blacklist_hits) == 1 and metrics["numeric_ratio"] >= 0.1:
            return {
                "grade": "C_review",
                "reasons": [f"blacklist_keyword:{blacklist_hits[0]}"],
                "metrics": metrics,
            }
        return _promote_by_gt_keywords(
            {
            "grade": "C_skip",
            "reasons": [f"blacklist_keyword:{kw}" for kw in blacklist_hits],
            "metrics": metrics,
            },
            headers=headers,
            rows=rows,
            table=table,
        )
    if metrics["numeric_ratio"] < 0.05:
        return _promote_by_gt_keywords(
            {"grade": "C_skip", "reasons": ["too_few_numeric_cells"], "metrics": metrics},
            headers=headers,
            rows=rows,
            table=table,
        )
    if metrics["numeric_ratio"] < 0.10:
        reasons.append("numeric_ratio_review")
        return _promote_by_gt_keywords(
            {"grade": "C_review", "reasons": reasons, "metrics": metrics},
            headers=headers,
            rows=rows,
            table=table,
        )
    if header_hits >= 2:
        return {"grade": "A", "reasons": ["high_confidence"], "metrics": metrics}
    if header_hits >= 1:
        return {"grade": "B", "reasons": ["medium_confidence"], "metrics": metrics}
    return {"grade": "B", "reasons": ["structure_valid_header_weak"], "metrics": metrics}


def enrich_table(table: Dict[str, Any]) -> Dict[str, Any]:
    normalized = normalize_table_block(table)
    classification = classify_table(normalized)
    normalized["table_quality"] = classification
    normalized["table_grade"] = classification["grade"]
    normalized["filter_reasons"] = classification["reasons"]
    normalized["table_template"] = match_table_template(normalized)
    return normalized


def prepare_table_blocks(tables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    normalized = [normalize_table_block(t) for t in tables]
    return [enrich_table(t) for t in merge_continued_tables(normalized)]


def match_table_template(table: Dict[str, Any]) -> str:
    text = " ".join(table.get("headers") or []) + " " + table.get("caption", "")
    lower = text.lower()
    if any(k in text for k in ["样品", "编号"]) and any(k in text for k in ["Cu", "Au", "Mo", "Ag", "Pb", "Zn", "SiO2", "Al2O3"]):
        return "geochem"
    if any(k in text for k in ["矿床", "矿体", "矿段"]) and any(k in text for k in ["储量", "品位", "资源量", "矿石量"]):
        return "reserve"
    if any(k in text for k in ["年龄", "方法", "U-Pb", "Ar-Ar", "K-Ar"]) or "ma" in lower or "ga" in lower:
        return "dating"
    if any(k in text for k in ["RF", "SVM", "LR", "AUC", "准确率", "远景区", "概率", "等级"]):
        return "model"
    if any(k in text for k in ["地层", "岩性", "时代", "厚度", "组", "段"]):
        return "stratum"
    return "generic"


def should_send_to_llm(table: Dict[str, Any]) -> bool:
    return table.get("table_grade") in {"A", "B"}


def detect_special_value(value: Any) -> Tuple[bool, Optional[str], Optional[str]]:
    text = _cell_text(value)
    low = text.lower().replace(" ", "")
    if low in SPECIAL_EMPTY_VALUES:
        qualifier = "not_detected" if low in {"nd", "n.d.", "n.d", "未检出"} else "empty_or_placeholder"
        return True, qualifier, None
    if text.startswith("<"):
        return True, "below_detection", text[1:].strip() or None
    return False, None, text


def _infer_subject_type(headers: List[str], subject_col: int) -> str:
    header = headers[subject_col] if 0 <= subject_col < len(headers) else ""
    if any(k in header for k in ["样品", "编号"]):
        return "地质实体-岩石"
    if any(k in header for k in ["矿床", "矿体", "矿段"]):
        return "地质实体-矿床"
    if any(k in header for k in ["地层", "组", "段"]):
        return "地质实体-地层"
    if any(k in header for k in ["岩体", "岩石"]):
        return "地质实体-岩石"
    if any(k in header for k in ["异常", "远景区"]):
        return "地质要素-化探异常"
    return "地质实体-岩石"


def identify_subject_column(headers: List[str], rows: List[List[str]]) -> int:
    priority = [
        "地层",
        "岩组",
        "组",
        "段",
        "岩体",
        "侵入体",
        "岩株",
        "岩脉",
        "矿床",
        "矿体",
        "矿段",
        "样品",
        "编号",
        "名称",
        "远景区",
        "异常",
        "构造",
    ]
    for key in priority:
        for i, h in enumerate(headers):
            if key in h:
                return i
    best_idx = 0
    best_score = -1
    for i in range(len(headers)):
        values = [_cell_text(r[i]) if i < len(r) else "" for r in rows]
        non_empty = sum(1 for v in values if v)
        non_numeric = sum(1 for v in values if v and not is_numeric_cell(v))
        score = non_empty + non_numeric * 2
        if score > best_score:
            best_idx = i
            best_score = score
    return best_idx


def _relation_predicate_for_header(header: str, clean_value: str, subject: str) -> Optional[Tuple[str, str]]:
    h = _strip_unit(header) or header
    if not h or not clean_value:
        return None
    if any(k in h for k in ["上覆"]):
        return "上覆", clean_value
    if any(k in h for k in ["下伏"]):
        return "下伏", clean_value
    if any(k in h for k in ["接触关系"]):
        return "具有", clean_value
    if any(k in h for k in ["年龄", "时代", "年代", "测年", "形成时代", "地质年代"]):
        return "形成于", clean_value
    if any(k in h for k in ["位置", "分布", "产出位置", "地点", "层位"]):
        return "位于", clean_value
    if any(k in h for k in ["分析方法", "测试方法", "采用方法", "方法"]):
        return "采用", clean_value
    if any(k in h for k in ["分析结果", "测试结果", "测定结果", "结果"]):
        return "分析", clean_value
    if any(k in h for k in ["围岩", "侵入"]):
        return "侵入", clean_value
    if any(k in h for k in ["元素", "异常元素"]):
        return "富集于", clean_value
    if re.fullmatch(r"[A-Z][a-z]?", h):
        return "具有", h
    if any(
        k in h
        for k in [
            "岩性",
            "岩石",
            "矿物",
            "成分",
            "厚度",
            "产状",
            "矿化",
            "蚀变",
            "品位",
            "含量",
            "储量",
            "规模",
            "特征",
            "韵律",
            "喷发方式",
            "构造形迹",
            "构造样式",
            "影响地质体",
        ]
    ):
        return "具有", clean_value
    if any(k in h for k in ["地层", "组", "段"]) and clean_value != subject:
        return "包含", clean_value
    return None


def fallback_table_result(table: Dict[str, Any]) -> Dict[str, Any]:
    """按“行对象-列属性-单元格值”规则生成保底实体和关系。"""
    headers = [_cell_text(h) for h in table.get("headers") or []]
    rows = [[_cell_text(c) for c in r] for r in table.get("rows") or []]
    if not headers or not rows:
        return {"entities": [], "relations": [], "fallback_generated": True}

    subject_col = identify_subject_column(headers, rows)
    subject_type = _infer_subject_type(headers, subject_col)
    column_units = table.get("column_units") or {}
    entities_by_name: Dict[str, Dict[str, Any]] = {}
    relations: List[Dict[str, Any]] = []
    attribute_relation_count = 0
    relation_fallback_count = 0

    def add_entity(name: str, etype: str, properties: Optional[Dict[str, Any]] = None) -> None:
        if name and name not in entities_by_name:
            entities_by_name[name] = {
                "name": name,
                "type": etype,
                "properties": properties or {},
            }

    last_subject = ""
    for row in rows:
        row = _pad_row(row, len(headers))
        subject = row[subject_col].strip()
        if not subject and last_subject:
            subject = last_subject
        if not subject:
            continue
        last_subject = subject
        add_entity(subject, subject_type, {"source": "table_fallback"})

        for ci, value in enumerate(row):
            if ci == subject_col:
                continue
            header = headers[ci] if ci < len(headers) else f"列{ci + 1}"
            is_special, qualifier, clean_value = detect_special_value(value)
            if is_special:
                continue
            if not clean_value:
                continue
            unit = column_units.get(header)
            predicate = _strip_unit(header) or header
            tail = f"{subject}_{predicate}_{clean_value}"
            if unit and is_numeric_cell(clean_value) and unit not in clean_value:
                tail_value = f"{clean_value}{unit}"
            else:
                tail_value = clean_value
            add_entity(
                tail,
                "地质要素-化学元素" if re.fullmatch(r"[A-Z][a-z]?", predicate) else "地质实体-矿物",
                {
                    "attribute": predicate,
                    "value": clean_value,
                    "unit": unit,
                    "qualifier": qualifier,
                    "display_value": tail_value,
                },
            )
            relations.append(
                {
                    "head": subject,
                    "relation": predicate,
                    "tail": tail,
                    "extract_path": "fallback_attribute",
                }
            )
            attribute_relation_count += 1

            relation_candidate = _relation_predicate_for_header(header, tail_value, subject)
            if relation_candidate:
                rel_predicate, rel_tail = relation_candidate
                if rel_tail and rel_tail != subject:
                    add_entity(rel_tail, "地质实体-岩石", {"source": "table_relation_fallback"})
                    relations.append(
                        {
                            "head": subject,
                            "relation": rel_predicate,
                            "tail": rel_tail,
                            "extract_path": "fallback_relation",
                            "evidence_column": header,
                        }
                    )
                    relation_fallback_count += 1

    return {
        "entities": list(entities_by_name.values()),
        "relations": relations,
        "fallback_generated": True,
        "fallback_subject_column": subject_col,
        "attribute_fallback_triple_count": attribute_relation_count,
        "relation_fallback_triple_count": relation_fallback_count,
        "relation_fallback_enabled": True,
    }


def merge_extraction_results(
    primary: Dict[str, Any],
    fallback: Dict[str, Any],
    include_relation_fallback: bool = False,
) -> Dict[str, Any]:
    """LLM 有产出时保留 LLM；失败或零产出时使用保底结果。"""
    has_llm_output = bool(primary.get("entities")) or bool(primary.get("relations"))
    if has_llm_output:
        primary.setdefault("fallback_available", bool(fallback.get("relations")))
        if include_relation_fallback:
            fallback_relations = [
                r for r in fallback.get("relations", [])
                if r.get("extract_path") == "fallback_relation"
            ]
            if fallback_relations:
                primary.setdefault("entities", [])
                primary.setdefault("relations", [])
                existing_entities = {
                    str(e.get("name", "")).strip()
                    for e in primary.get("entities", [])
                    if str(e.get("name", "")).strip()
                }
                for entity in fallback.get("entities", []):
                    name = str(entity.get("name", "")).strip()
                    if name and name not in existing_entities:
                        primary["entities"].append(entity)
                        existing_entities.add(name)
                seen_relations = {
                    (
                        str(r.get("head", "")).strip(),
                        str(r.get("relation", "")).strip(),
                        str(r.get("tail", "")).strip(),
                    )
                    for r in primary.get("relations", [])
                }
                added = 0
                for relation in fallback_relations:
                    key = (
                        str(relation.get("head", "")).strip(),
                        str(relation.get("relation", "")).strip(),
                        str(relation.get("tail", "")).strip(),
                    )
                    if key in seen_relations:
                        continue
                    primary["relations"].append(relation)
                    seen_relations.add(key)
                    added += 1
                primary["fallback_generated"] = bool(added)
                primary["relation_fallback_triple_count"] = added
                primary["attribute_fallback_triple_count"] = 0
                primary["relation_fallback_enabled"] = True
        return primary
    merged = dict(primary)
    merged["entities"] = fallback.get("entities", [])
    merged["relations"] = fallback.get("relations", [])
    merged["fallback_generated"] = True
    if "parse_error" in primary:
        merged["llm_parse_error"] = primary["parse_error"]
        merged.pop("parse_error", None)
    return merged
