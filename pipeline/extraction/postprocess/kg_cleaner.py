# -*- coding: utf-8 -*-
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from .attribute_converter import parse_attribute_label, should_treat_predicate_as_attribute, split_value_unit
from .config import POSTPROCESS_VERSION
from .entity_normalizer import normalize_entity
from .noise_filter import is_noise_value
from .quality_report import render_quality_report
from .relation_normalizer import normalize_predicate
from .sample_review import generate_sample_review_artifacts
from .table_quality_gate import judge_table_record, load_table_grade_map


def _gen_id(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:12]


def _load_raw_kg(output_dir: Path) -> dict[str, Any]:
    for name in ["kg.json", "extraction_results.json"]:
        p = output_dir / name
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    return {"metadata": {}, "entities": [], "relations": []}


def _write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        for r in rows:
            row = dict(r)
            for k in columns:
                v = row.get(k)
                if isinstance(v, (list, dict)):
                    row[k] = json.dumps(v, ensure_ascii=False)
            w.writerow({k: row.get(k, "") for k in columns})


def _write_review_triples_simple_xlsx(path: Path, rows: list[dict], columns: list[str]) -> None:
    wb = Workbook()
    ws_notice = wb.active
    ws_notice.title = "填写说明"
    ws_notice["A1"] = "【填写说明】"
    ws_notice["A2"] = "请只填写最后一列“人工审核结果”。"
    ws_notice["A3"] = "1 表示该三元组通过审核，可以保留；"
    ws_notice["A4"] = "0 表示该三元组不通过审核，或者不确定，暂不保留。"

    ws = wb.create_sheet("审核表")
    headers = [*columns, "人工审核结果"]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFFFF")
        c.fill = PatternFill(fill_type="solid", fgColor="1F4E78")

    for r in rows:
        row = []
        for k in columns:
            v = r.get(k, "")
            if isinstance(v, (list, dict)):
                v = json.dumps(v, ensure_ascii=False)
            row.append(v)
        row.append("")
        ws.append(row)

    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    last_col_letter = ws.cell(row=1, column=len(headers)).column_letter
    ws.column_dimensions[last_col_letter].width = 18
    data_start = 2
    data_end = max(2, ws.max_row)
    dv = DataValidation(type="list", formula1='"0,1"', allow_blank=True)
    dv.error = "仅允许填写 0 或 1"
    dv.errorTitle = "输入错误"
    dv.prompt = "请输入 0 或 1"
    dv.promptTitle = "人工审核结果"
    ws.add_data_validation(dv)
    dv.add(f"{last_col_letter}{data_start}:{last_col_letter}{data_end}")

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def run_postprocess(output_dir: Path) -> dict[str, Any]:
    kg = _load_raw_kg(output_dir)
    entities = kg.get("entities", []) or []
    relations = kg.get("relations", []) or []
    by_id = {str(e.get("id", "")): dict(e) for e in entities}
    grade_map = load_table_grade_map(output_dir)

    review_entities: list[dict] = []
    clean_entities: dict[str, dict] = {}
    dropped_entities: list[dict] = []
    attr_entities: dict[str, dict] = {}

    for ent in entities:
        eid = str(ent.get("id", ""))
        norm, reason = normalize_entity(ent)
        if reason:
            review_entities.append({**norm, "reason": reason})
            dropped_entities.append({**norm, "reason": reason})
            continue
        attr = parse_attribute_label(norm.get("label", ""))
        if attr:
            attr_entities[eid] = {**attr, "entity": norm}
            dropped_entities.append({**norm, "reason": "attribute_entity_converted"})
            continue
        clean_entities[eid] = norm

    review_relations: list[dict] = []
    clean_relations: list[dict] = []
    attributes_rows: list[dict] = []
    review_to_attribute_count = 0
    unconverted_review_count = 0
    attr_field_counter: Counter[str] = Counter()
    attr_source_counter: Counter[str] = Counter()
    review_examples: list[str] = []

    def _build_attribute_row(
        *,
        relation: dict,
        subject_label: str,
        subject_type: str,
        attribute: str,
        raw_value: str,
        original_predicate: str,
        reason: str,
        need_review: bool,
    ) -> dict:
        value, unit = split_value_unit(raw_value)
        return {
            "subject": subject_label,
            "subject_type": subject_type,
            "attribute": attribute,
            "value": value,
            "unit": unit,
            "source_file": relation.get("source_file", ""),
            "source_table": relation.get("source_table", ""),
            "source_id": str((relation.get("sources") or [relation.get("source", "")])[0] or ""),
            "original_predicate": original_predicate,
            "original_tail": raw_value,
            "confidence": relation.get("confidence", "medium"),
            "need_review": bool(need_review),
            "reason": reason,
        }

    def _relation_to_attribute(relation: dict, action: str, gate_reason: str) -> tuple[dict | None, str]:
        src_id = str(relation.get("source", "") or "")
        tgt_id = str(relation.get("target", "") or "")
        src_ent = by_id.get(src_id) or clean_entities.get(src_id) or {}
        subject_label = str(src_ent.get("label", "") or "")
        subject_type = str(src_ent.get("class", "") or "Unknown")
        original_pred = str(relation.get("relation_type", "") or "")
        extract_path = str(relation.get("extract_path", "") or "")
        tail_label = str((by_id.get(tgt_id, {}) or {}).get("label", "") or "")
        tail_value = tail_label or str(relation.get("target_raw", "") or "")

        parsed = parse_attribute_label(tail_label) if tail_label else None
        if parsed and not subject_label:
            subject_label = parsed["subject"]
        if parsed:
            return (
                _build_attribute_row(
                    relation=relation,
                    subject_label=subject_label or parsed["subject"],
                    subject_type=subject_type,
                    attribute=parsed["attribute"],
                    raw_value=parsed["value"],
                    original_predicate=original_pred,
                    reason="parsed_subject_attribute_value",
                    need_review=is_noise_value(parsed["value"]) or action == "review",
                ),
                "converted",
            )

        if extract_path == "fallback_attribute" or should_treat_predicate_as_attribute(original_pred):
            if not tail_value and tgt_id:
                tail_value = str(tgt_id)
            if not subject_label:
                return None, "missing_subject_for_attribute"
            attr_name = original_pred if original_pred else "属性"
            return (
                _build_attribute_row(
                    relation=relation,
                    subject_label=subject_label,
                    subject_type=subject_type,
                    attribute=attr_name,
                    raw_value=tail_value,
                    original_predicate=original_pred,
                    reason=f"from_relation_{extract_path or gate_reason or 'attribute_predicate'}",
                    need_review=is_noise_value(tail_value) or action == "review",
                ),
                "converted",
            )
        return None, "not_attribute"

    for rel in relations:
        action, gate_reason = judge_table_record(rel, grade_map)
        sid = str(rel.get("source", ""))
        tid = str(rel.get("target", ""))
        relation = dict(rel)
        relation.setdefault("properties", {})
        attr_row, attr_status = _relation_to_attribute(relation, action, gate_reason)
        if attr_row:
            attributes_rows.append(attr_row)
            attr_field_counter[str(attr_row.get("attribute", ""))] += 1
            attr_source_counter[str(attr_row.get("source_table", ""))] += 1
            if action == "review":
                review_to_attribute_count += 1
            continue
        if action == "drop":
            continue
        if action == "review":
            review_relations.append({**rel, "reason": gate_reason})
            if attr_status != "not_attribute":
                unconverted_review_count += 1
            if len(review_examples) < 10:
                review_examples.append(f"{rel.get('relation_type', '')}: {gate_reason}")
            continue

        if tid in attr_entities:
            attr = attr_entities[tid]
            subject = attr["subject"]
            value = attr["value"]
            if sid not in clean_entities:
                src = by_id.get(sid)
                if src:
                    src = dict(src)
                    src["label"] = subject
                    src["class"] = src.get("class", "对象")
                    clean_entities[sid] = src
            relation["target"] = ""
            relation["relation_type"] = "具有属性"
            relation["properties"] = {
                **relation.get("properties", {}),
                "attribute": attr["attribute"],
                "value": value,
                "source_entity_label": attr["source_entity_label"],
            }
            row = _build_attribute_row(
                relation=relation,
                subject_label=subject,
                subject_type=str((clean_entities.get(sid) or {}).get("class", "Unknown")),
                attribute=attr["attribute"],
                raw_value=value,
                original_predicate=str(rel.get("relation_type", "")),
                reason="from_entity_label_subject_attribute_value",
                need_review=is_noise_value(value),
            )
            attributes_rows.append(row)
            attr_field_counter[str(row.get("attribute", ""))] += 1
            attr_source_counter[str(row.get("source_table", ""))] += 1
            continue
        pred, pred_props, pred_reason = normalize_predicate(str(relation.get("relation_type", "")))
        relation["relation_type"] = pred
        if pred_props:
            relation["properties"] = {**relation.get("properties", {}), **pred_props}
        if relation.get("relation_type") == "具有属性":
            src_ent = clean_entities.get(str(relation.get("source", ""))) or by_id.get(str(relation.get("source", ""))) or {}
            value_label = str((by_id.get(str(relation.get("target", "")), {}) or {}).get("label", "") or "")
            attr_name = str((relation.get("properties") or {}).get("attribute", "属性"))
            row = _build_attribute_row(
                relation=relation,
                subject_label=str(src_ent.get("label", "")),
                subject_type=str(src_ent.get("class", "Unknown")),
                attribute=attr_name,
                raw_value=value_label,
                original_predicate=str(rel.get("relation_type", "")),
                reason="from_predicate_具有属性",
                need_review=is_noise_value(value_label),
            )
            attributes_rows.append(row)
            attr_field_counter[str(row.get("attribute", ""))] += 1
            attr_source_counter[str(row.get("source_table", ""))] += 1
            continue
        if pred_reason == "needs_review":
            review_relations.append({**relation, "reason": pred_reason})
            continue
        if relation.get("source") not in clean_entities:
            review_relations.append({**relation, "reason": "missing_endpoint_after_clean"})
            continue
        if relation.get("relation_type") != "具有属性" and relation.get("target") not in clean_entities:
            review_relations.append({**relation, "reason": "missing_endpoint_after_clean"})
            continue
        if gate_reason == "table_grade_B":
            relation["confidence"] = "medium"
        clean_relations.append(relation)

    used = {r.get("source") for r in clean_relations} | {r.get("target") for r in clean_relations}
    clean_entities = {eid: e for eid, e in clean_entities.items() if eid in used or e.get("class") not in {"属性值"}}

    clean_entity_rows = sorted(clean_entities.values(), key=lambda x: str(x.get("label", "")))
    clean_relation_rows = sorted(clean_relations, key=lambda x: (str(x.get("relation_type", "")), str(x.get("source", ""))))
    review_entity_rows = sorted(review_entities, key=lambda x: str(x.get("label", "")))
    review_relation_rows = sorted(review_relations, key=lambda x: str(x.get("relation_type", "")))

    _write_csv(output_dir / "clean_entities.csv", clean_entity_rows, ["id", "label", "class", "sources", "provenance"])
    _write_csv(output_dir / "clean_triples.csv", clean_relation_rows, ["id", "source", "target", "relation_type", "source_type", "source_file", "source_page", "source_table", "sources", "properties", "confidence"])
    _write_csv(output_dir / "review_entities.csv", review_entity_rows, ["id", "label", "class", "sources", "reason", "provenance"])
    review_triples_columns = [
        "id",
        "source",
        "target",
        "relation_type",
        "source_type",
        "source_file",
        "source_page",
        "source_table",
        "extract_path",
        "template_id",
        "sources",
        "properties",
        "reason",
    ]
    _write_csv(output_dir / "review_triples.csv", review_relation_rows, review_triples_columns)
    _write_review_triples_simple_xlsx(
        output_dir / "review_triples_simple.xlsx",
        review_relation_rows,
        review_triples_columns,
    )
    _write_csv(output_dir / "attributes.csv", attributes_rows, ["subject", "subject_type", "attribute", "value", "unit", "source_file", "source_table", "source_id", "original_predicate", "original_tail", "confidence", "need_review", "reason"])

    clean_kg = {
        "metadata": {
            "raw_entity_count": len(entities),
            "raw_relation_count": len(relations),
            "clean_entity_count": len(clean_entity_rows),
            "clean_relation_count": len(clean_relation_rows),
            "review_entity_count": len(review_entity_rows),
            "review_relation_count": len(review_relation_rows),
            "dropped_entity_count": len(dropped_entities),
            "dropped_relation_count": len(relations) - len(clean_relation_rows),
            "postprocess_version": POSTPROCESS_VERSION,
            "rules_applied": [
                "entity_noise_filter", "entity_type_normalization", "element_oxide_recognition",
                "attribute_entity_conversion", "predicate_normalization", "table_quality_gate",
            ],
        },
        "entities": clean_entity_rows,
        "relations": clean_relation_rows,
        "review": {
            "entities": review_entity_rows[:50],
            "relations": review_relation_rows[:50],
        },
    }
    (output_dir / "kg_clean.json").write_text(json.dumps(clean_kg, ensure_ascii=False, indent=2), encoding="utf-8")

    c_review_sources = sorted({str(k) for k, v in grade_map.items() if v == "C_review"})
    c_review_relation_count = sum(
        1 for r in review_relation_rows if str(r.get("reason", "")).startswith("table_grade_C_review")
    )
    run_summary_path = output_dir / "run_summary.json"
    run_summary = json.loads(run_summary_path.read_text(encoding="utf-8")) if run_summary_path.is_file() else {}
    cache_meta = run_summary.get("cache") or {}
    stats = {
        **clean_kg["metadata"],
        "clean_entity_types": Counter([str(x.get("class", "")) for x in clean_entity_rows]),
        "clean_predicates": Counter([str(x.get("relation_type", "")) for x in clean_relation_rows]),
        "dropped_entity_examples": [d.get("label", "") for d in dropped_entities[:10]],
        "attribute_examples": [a.get("source_entity_label", "") for a in attr_entities.values()][:10],
        "attribute_count": len(attributes_rows),
        "converted_from_review_attributes": review_to_attribute_count,
        "unconverted_review_triples_for_attribute": unconverted_review_count,
        "attribute_field_distribution": dict(attr_field_counter),
        "attribute_source_distribution": dict(attr_source_counter),
        "priority_attributes": attributes_rows[:20],
        "c_review_count": len(c_review_sources),
        "c_review_sources": c_review_sources,
        "c_review_relation_count": c_review_relation_count,
        "cache_status": {
            "cleared_before_run": cache_meta.get("cleared_before_run", False),
            "hit_count": cache_meta.get("hit_count", 0),
            "miss_count": cache_meta.get("miss_count", 0),
            "hit_rate": cache_meta.get("hit_rate", 0),
            "full_rerun": (cache_meta.get("miss_count", 0) or 0) > 0 and (cache_meta.get("hit_count", 0) or 0) == 0,
        },
        "relation_alignment": (run_summary.get("relation_alignment") or run_summary.get("metadata", {}).get("relation_alignment") or {}),
        "review_triple_examples": review_examples,
    }
    (output_dir / "quality_report.md").write_text(render_quality_report(stats), encoding="utf-8")
    generate_sample_review_artifacts(output_dir)
    return clean_kg["metadata"]


def main() -> None:
    ap = argparse.ArgumentParser(description="Run KG postprocess cleaner")
    ap.add_argument("--output-dir", default="output")
    args = ap.parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    meta = run_postprocess(output_dir)
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

