#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""表格抽取评测入口。

本轮只实现 Ground Truth 探查与解析，不调用 LLM，不把 GT Excel 传入抽取 pipeline。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for path in (ROOT, SCRIPT_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from gt_parser import (  # noqa: E402
    GT_FIELDNAMES,
    inspect_workbook,
    list_gt_excel_files,
    output_name_for_source,
    parse_gt_dir,
)
from predicate_normalizer import (  # noqa: E402
    best_object_property_match,
    normalize_predicate,
    predicate_mapping_gap,
)
from eval_metrics import calc_prf, evaluate_triples  # noqa: E402
from entity_normalizer import EntityNormalizer  # noqa: E402
from noise_filter import NoiseFilter  # noqa: E402

PRED_OPTIONAL_FIELDNAMES = [
    "source_file",
    "source_sheet",
    "source_row",
    "extract_path",
    "confidence",
    "table_id",
    "llm_mode",
]
PRED_BASE_FIELDNAMES = ["subject", "predicate", "object"]
MOCK_PRED_FIELDNAMES = PRED_BASE_FIELDNAMES + PRED_OPTIONAL_FIELDNAMES
PIPELINE_TRIPLES_FIELDS = ["head_label", "relation_type", "tail_label"]
PIPELINE_PRED_FIELDNAMES = MOCK_PRED_FIELDNAMES + [
    "pipeline_source_csv",
    "pipeline_sources",
    "pipeline_pred_idx",
]


def _print_row(row: list[str]) -> str:
    return " | ".join(row)


def run_inspect(gt_dir: Path) -> None:
    """打印 GT Excel 的 sheet 结构摘要。"""
    files = list_gt_excel_files(gt_dir)
    if not files:
        raise FileNotFoundError(f"GT 目录中未找到 .xlsx 文件：{gt_dir}")

    print(f"GT_DIR: {gt_dir}")
    print(f"XLSX_FILES: {len(files)}")
    for path in files:
        info = inspect_workbook(path)
        print("=" * 100)
        print(f"FILE: {info['source_file']}")
        for sheet in info["sheets"]:
            print("-" * 100)
            print(f"SHEET: {sheet['sheet_name']}")
            print(f"USED_RANGE: {sheet['used_range']}")
            print(f"IS_EMPTY_SHEET: {sheet['is_empty_sheet']}")
            print(f"MERGED_CELLS_COUNT: {sheet['merged_cells_count']}")
            if sheet["merged_cells"]:
                print(f"MERGED_CELLS: {sheet['merged_cells'][:20]}")
            print(f"IS_STANDARD_8_COL_GT_TABLE: {sheet['is_standard_gt_table']}")
            print(f"HEADER: {sheet['header']}")
            print("FIRST_5_ROWS:")
            for idx, row in enumerate(sheet["first_rows"], start=1):
                print(f"  R{idx}: {_print_row(row)}")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def read_csv_rows(path: Path, required_fields: list[str]) -> list[dict[str, Any]]:
    """读取 CSV，并校验必需字段。"""
    if not path.is_file():
        raise FileNotFoundError(f"CSV 文件不存在：{path}")
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        missing = [field for field in required_fields if field not in fieldnames]
        if missing:
            raise ValueError(f"{path} 缺少必需字段：{', '.join(missing)}")
        return [
            {key: (value.strip() if isinstance(value, str) else value) for key, value in row.items()}
            for row in reader
        ]


def csv_data_row_count(path: Path) -> int:
    """返回 CSV 数据行数；文件不存在或不可读时返回 0。"""
    if not path.is_file():
        return 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        return sum(1 for _ in csv.DictReader(f))


def build_predicate_mapping_gaps(
    rows: list[dict[str, Any]],
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
) -> list[dict[str, Any]]:
    """汇总无法映射到 ObjectProperty 的谓词。"""
    counts: Counter[str] = Counter(row["predicate"] for row in rows)
    gap_rows: list[dict[str, Any]] = []
    for predicate, count in sorted(counts.items()):
        gap = predicate_mapping_gap(predicate, mode=predicate_mode, alias_table_path=predicate_alias_table)
        if not gap:
            continue
        best_match, best_score = best_object_property_match(predicate)
        gap_rows.append(
            {
                "predicate": predicate,
                "normalized_predicate": normalize_predicate(predicate, mode=predicate_mode, alias_table_path=predicate_alias_table),
                "count": count,
                "needs_manual_review": gap["needs_manual_review"],
                "review_suggestions": gap.get("review_suggestions", ""),
                "suggested_object_property": best_match,
                "suggested_score": round(best_score, 6),
            }
        )
    return gap_rows


def _safe_ratio(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _group_metric_rows(
    gt_rows: list[dict[str, Any]],
    pred_rows: list[dict[str, Any]],
    matches: list[dict[str, Any]],
    gt_key,
    pred_key,
    match_key,
) -> dict[str, dict[str, Any]]:
    gt_counts = Counter(gt_key(row) for row in gt_rows)
    pred_counts = Counter(pred_key(row) for row in pred_rows)
    match_counts = Counter(match_key(match) for match in matches)
    keys = sorted(set(gt_counts) | set(pred_counts) | set(match_counts))
    return {
        key: calc_prf(gt_counts.get(key, 0), pred_counts.get(key, 0), match_counts.get(key, 0))
        for key in keys
    }


def canonical_source_key(value: Any) -> str:
    """将原始文档名与 GT 标注文件名对齐到同一文档 key。"""
    text = str(value or "").strip()
    if "地层矿产" in text:
        return "地层矿产"
    if "侵入岩" in text:
        return "侵入岩"
    if "构造" in text or "物化探" in text:
        return "构造物化探"
    if "火山岩变质岩" in text:
        return "火山岩变质岩"
    return Path(text).stem.replace("（标注）", "").replace("(标注)", "") or "__unknown__"


def build_file_metrics(
    gt_rows: list[dict[str, Any]],
    pred_rows: list[dict[str, Any]],
    matches: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return _group_metric_rows(
        gt_rows,
        pred_rows,
        matches,
        lambda row: canonical_source_key(row.get("source_file")),
        lambda row: canonical_source_key(row.get("source_file")),
        lambda match: canonical_source_key(match["gt"].get("source_file")),
    )


def build_predicate_metrics(
    gt_rows: list[dict[str, Any]],
    pred_rows: list[dict[str, Any]],
    matches: list[dict[str, Any]],
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
) -> dict[str, dict[str, Any]]:
    return _group_metric_rows(
        gt_rows,
        pred_rows,
        matches,
        lambda row: normalize_predicate(row.get("predicate"), mode=predicate_mode, alias_table_path=predicate_alias_table) or "__unknown__",
        lambda row: normalize_predicate(row.get("predicate"), mode=predicate_mode, alias_table_path=predicate_alias_table) or "__unknown__",
        lambda match: normalize_predicate(match["gt"].get("predicate"), mode=predicate_mode, alias_table_path=predicate_alias_table) or "__unknown__",
    )


def build_extract_path_metrics(
    pred_rows: list[dict[str, Any]],
    matches: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    if not any("extract_path" in row and row.get("extract_path") for row in pred_rows):
        return {}
    pred_counts = Counter(row.get("extract_path") or "__unknown__" for row in pred_rows)
    match_counts = Counter(match["pred"].get("extract_path") or "__unknown__" for match in matches)
    rows: dict[str, dict[str, Any]] = {}
    for key in sorted(set(pred_counts) | set(match_counts)):
        pred_total = pred_counts.get(key, 0)
        matched_total = match_counts.get(key, 0)
        rows[key] = {
            "pred_total": pred_total,
            "matched_total": matched_total,
            "precision": round(matched_total / pred_total, 6) if pred_total else 0.0,
        }
    return rows


def run_parse_gt_only(gt_dir: Path, out_dir: Path) -> None:
    """解析 GT，并输出标准化 CSV 与 JSON 摘要。"""
    all_triples, summary, triples_by_file = parse_gt_dir(gt_dir)
    parsed_dir = out_dir / "parsed_gt"
    parsed_dir.mkdir(parents=True, exist_ok=True)

    write_csv(parsed_dir / "all_gt_triples.csv", all_triples, GT_FIELDNAMES)
    for source_file, triples in triples_by_file.items():
        write_csv(parsed_dir / output_name_for_source(source_file), triples, GT_FIELDNAMES)

    gap_rows = build_predicate_mapping_gaps(all_triples)
    summary["predicate_mapping_gaps"] = gap_rows
    write_json(parsed_dir / "gt_parse_summary.json", summary)
    if gap_rows:
        write_csv(
            out_dir / "predicate_mapping_gaps.csv",
            gap_rows,
            [
                "predicate",
                "normalized_predicate",
                "count",
                "needs_manual_review",
                "review_suggestions",
                "suggested_object_property",
                "suggested_score",
            ],
        )

    print(f"GT_DIR: {gt_dir}")
    print(f"OUT_DIR: {out_dir}")
    print(f"TOTAL_FILES: {summary['total_files']}")
    print(f"TOTAL_TRIPLES: {summary['total_triples']}")
    for source_file, file_summary in summary["files"].items():
        print(f"- {source_file}: {file_summary['parsed_triples']} triples")
    if gap_rows:
        print(f"PREDICATE_MAPPING_GAPS: {len(gap_rows)} -> {out_dir / 'predicate_mapping_gaps.csv'}")


def make_mock_pred(gt_csv: Path, out_csv: Path) -> None:
    """生成离线评测用 mock 预测 CSV。"""
    gt_rows = read_csv_rows(gt_csv, PRED_BASE_FIELDNAMES)
    if len(gt_rows) < 100:
        raise ValueError(f"mock 预测至少需要 100 条 GT，当前只有 {len(gt_rows)} 条")

    extract_paths = ["llm", "fallback", "rule"]
    rows: list[dict[str, Any]] = []
    for idx, gt in enumerate(gt_rows[:100]):
        row = {field: gt.get(field, "") for field in PRED_BASE_FIELDNAMES + PRED_OPTIONAL_FIELDNAMES}
        if 10 <= idx < 20:
            row["object"] = f"{row['object']}相关"
        row["extract_path"] = extract_paths[idx % len(extract_paths)]
        row["confidence"] = f"{0.95 - (idx % 10) * 0.01:.2f}"
        row["table_id"] = row.get("table_id") or f"mock_table_{idx // 10 + 1}"
        row["llm_mode"] = row.get("llm_mode") or "mock"
        rows.append(row)

    for idx in range(10):
        rows.append(
            {
                "subject": f"不存在主体{idx + 1}",
                "predicate": "具有",
                "object": f"不存在客体{idx + 1}",
                "source_file": f"mock_false_positive_{idx % 2 + 1}.xlsx",
                "source_sheet": "mock",
                "source_row": str(idx + 1),
                "extract_path": extract_paths[(100 + idx) % len(extract_paths)],
                "confidence": "0.50",
                "table_id": "mock_false_positive",
                "llm_mode": "mock",
            }
        )

    write_csv(out_csv, rows, MOCK_PRED_FIELDNAMES)
    print(f"MOCK_PRED_CSV: {out_csv}")
    print(f"PRED_TOTAL: {len(rows)}")


def matched_rows(
    matches: list[dict[str, Any]],
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for match in matches:
        pred = match["pred"]
        gt = match["gt"]
        rows.append(
            {
                "match_score": match["match_score"],
                "match_type": match.get("match_type", "direct"),
                "subject_score": match.get("subject_score", ""),
                "object_score": match.get("object_score", ""),
                "pred_idx": match["pred_idx"],
                "gt_idx": match["gt_idx"],
                "pred_subject": pred.get("subject", ""),
                "pred_predicate": pred.get("predicate", ""),
                "pred_normalized_predicate": normalize_predicate(pred.get("predicate"), mode=predicate_mode, alias_table_path=predicate_alias_table),
                "pred_object": pred.get("object", ""),
                "gt_subject": gt.get("subject", ""),
                "gt_predicate": gt.get("predicate", ""),
                "gt_normalized_predicate": normalize_predicate(gt.get("predicate"), mode=predicate_mode, alias_table_path=predicate_alias_table),
                "gt_object": gt.get("object", ""),
                "source_file": gt.get("source_file", ""),
                "source_sheet": gt.get("source_sheet", ""),
                "source_row": gt.get("source_row", ""),
                "extract_path": pred.get("extract_path", ""),
                "confidence": pred.get("confidence", ""),
                "table_id": pred.get("table_id", ""),
                "llm_mode": pred.get("llm_mode", ""),
                "pipeline_source_csv": pred.get("pipeline_source_csv", ""),
                "pipeline_sources": pred.get("pipeline_sources", ""),
                "pipeline_pred_idx": pred.get("pipeline_pred_idx", ""),
            }
        )
    return rows


def metric_csv_rows(metrics: dict[str, dict[str, Any]], name_field: str) -> list[dict[str, Any]]:
    rows = []
    for name, values in metrics.items():
        row = {name_field: name}
        row.update(values)
        rows.append(row)
    return rows


def choose_pipeline_triples_csv(pred_input: Path, use_all_triples: bool = False) -> Path:
    """从 pipeline 输出目录中选择可用于评测的三元组 CSV。"""
    if pred_input.is_file():
        return pred_input
    if not pred_input.is_dir():
        raise FileNotFoundError(f"pipeline 输出路径不存在：{pred_input}")

    table_triples = pred_input / "table_triples.csv"
    triples = pred_input / "triples.csv"
    if use_all_triples:
        if csv_data_row_count(triples) > 0:
            return triples
        raise FileNotFoundError(f"--use-all-triples 已指定，但 {triples} 不存在或无数据")
    if csv_data_row_count(table_triples) > 0:
        return table_triples
    if csv_data_row_count(triples) > 0:
        return triples
    raise FileNotFoundError(
        f"未在 {pred_input} 找到有数据的 table_triples.csv 或 triples.csv"
    )


def load_pipeline_pred_rows(pred_input: Path, use_all_triples: bool = False) -> tuple[list[dict[str, Any]], Path]:
    """读取 run_extract.py 输出的 triples.csv/table_triples.csv 并标准化为预测三元组。"""
    csv_path = choose_pipeline_triples_csv(pred_input, use_all_triples=use_all_triples)
    raw_rows = read_csv_rows(csv_path, PIPELINE_TRIPLES_FIELDS)
    pred_rows: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows):
        source_type = row.get("source_type", "")
        source_table = row.get("source_table", "")
        pred_rows.append(
            {
                "subject": row.get("head_label", ""),
                "predicate": row.get("relation_type", ""),
                "object": row.get("tail_label", ""),
                "source_file": row.get("source_file", ""),
                "source_sheet": source_table,
                "source_row": row.get("source_page", ""),
                "extract_path": row.get("extract_path") or source_type or "pipeline",
                "confidence": row.get("confidence", ""),
                "table_id": source_table,
                "llm_mode": row.get("llm_mode", ""),
                "pipeline_source_csv": str(csv_path),
                "pipeline_sources": row.get("sources", ""),
                "pipeline_pred_idx": idx,
            }
        )
    return pred_rows, csv_path


def _markdown_metric_table(rows: list[dict[str, Any]], label_field: str) -> list[str]:
    lines = [
        f"| {label_field} | GT 数 | 预测数 | 命中数 | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            "| {label} | {gt} | {pred} | {matched} | {precision} | {recall} | {f1} |".format(
                label=row.get(label_field, ""),
                gt=row.get("gt_total", 0),
                pred=row.get("pred_total", 0),
                matched=row.get("matched_total", 0),
                precision=_safe_ratio(row.get("precision", 0.0)),
                recall=_safe_ratio(row.get("recall", 0.0)),
                f1=_safe_ratio(row.get("f1", 0.0)),
            )
        )
    return lines


def _markdown_triple_examples(rows: list[dict[str, Any]], limit: int = 10) -> list[str]:
    if not rows:
        return ["无"]
    lines = ["| subject | predicate | object | source_file |", "|---|---|---|---|"]
    for row in rows[:limit]:
        lines.append(
            "| {subject} | {predicate} | {object} | {source_file} |".format(
                subject=row.get("subject", ""),
                predicate=row.get("predicate", ""),
                object=row.get("object", ""),
                source_file=row.get("source_file", ""),
            )
        )
    return lines


def write_markdown_report(
    path: Path,
    report: dict[str, Any],
    unmatched_gt: list[dict[str, Any]],
    false_positives: list[dict[str, Any]],
    gap_rows: list[dict[str, Any]],
) -> None:
    overall = report["overall"]
    file_rows = metric_csv_rows(report["by_source_file"], "source_file")
    predicate_rows = metric_csv_rows(report["by_predicate"], "predicate")
    predicate_mode = report.get("predicate_mode", "strict")
    predicate_alias_table = report.get("predicate_alias_table", "")
    options = report.get("options", {})

    lines = [
        "# 表格抽取评测报告",
        "",
        "## 1. 总体结果",
        "",
        f"- predicate_mode：`{predicate_mode}`",
        f"- predicate_alias_table：`{predicate_alias_table or '未使用'}`",
        f"- entity_normalize：`{options.get('entity_normalize', False)}`",
        f"- entity_alias_table：`{options.get('entity_alias_table') or '未使用'}`",
        f"- allow_inverse：`{options.get('allow_inverse', False)}`",
        f"- inverse_table：`{options.get('inverse_table') or '未使用'}`",
        f"- filter_noise：`{options.get('filter_noise', False)}`",
        f"- noise_filter_mode：`{options.get('noise_filter_mode') or '未使用'}`",
        f"- pred_total_before_filter：`{options.get('pred_total_before_filter', overall['pred_total'])}`",
        f"- pred_total_after_filter：`{options.get('pred_total_after_filter', overall['pred_total'])}`",
        f"- filtered_noise_count：`{options.get('filtered_noise_count', 0)}`",
        "",
        "| gt_total | pred_total | matched_total | Precision | Recall | F1 |",
        "|---:|---:|---:|---:|---:|---:|",
        (
            f"| {overall['gt_total']} | {overall['pred_total']} | {overall['matched_total']} | "
            f"{_safe_ratio(overall['precision'])} | {_safe_ratio(overall['recall'])} | "
            f"{_safe_ratio(overall['f1'])} |"
        ),
        "",
        "## 2. 按文件结果",
        "",
        *_markdown_metric_table(file_rows, "source_file"),
        "",
        "## 3. 按谓词结果",
        "",
        *_markdown_metric_table(predicate_rows, "predicate"),
        "",
        "## 4. 漏召回示例",
        "",
        *_markdown_triple_examples(unmatched_gt, limit=10),
        "",
        "## 5. 误报示例",
        "",
        *_markdown_triple_examples(false_positives, limit=10),
        "",
        "## 6. 谓词映射缺口",
        "",
    ]
    if gap_rows:
        lines.extend(
            [
                "| predicate | normalized_predicate | count | needs_manual_review | review_suggestions | suggested_object_property | suggested_score |",
                "|---|---|---:|---|---|---|---:|",
            ]
        )
        for row in gap_rows:
            lines.append(
                "| {predicate} | {normalized} | {count} | {review} | {review_suggestions} | {suggested} | {score} |".format(
                    predicate=row.get("predicate", ""),
                    normalized=row.get("normalized_predicate", ""),
                    count=row.get("count", 0),
                    review=row.get("needs_manual_review", ""),
                    review_suggestions=row.get("review_suggestions", ""),
                    suggested=row.get("suggested_object_property", ""),
                    score=_safe_ratio(row.get("suggested_score", 0.0)),
                )
            )
    else:
        lines.append("无")

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _distribution(
    rows: list[dict[str, Any]],
    field: str,
    normalize_pred: bool = False,
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
) -> dict[str, int]:
    if normalize_pred:
        counts = Counter(
            normalize_predicate(row.get(field), mode=predicate_mode, alias_table_path=predicate_alias_table) or "__unknown__"
            for row in rows
        )
    else:
        counts = Counter(row.get(field) or "__unknown__" for row in rows)
    return dict(sorted(counts.items()))


def _markdown_compact_triples(rows: list[dict[str, Any]], limit: int = 20) -> list[str]:
    if not rows:
        return ["无"]
    lines = ["| subject | predicate | object | source_file |", "|---|---|---|---|"]
    for row in rows[:limit]:
        lines.append(
            "| {subject} | {predicate} | {object} | {source_file} |".format(
                subject=row.get("subject", ""),
                predicate=row.get("predicate", ""),
                object=row.get("object", ""),
                source_file=row.get("source_file", ""),
            )
        )
    return lines


def _markdown_distribution(title: str, dist: dict[str, int]) -> list[str]:
    lines = [f"## {title}", "", "| value | count |", "|---|---:|"]
    for key, count in dist.items():
        lines.append(f"| {key} | {count} |")
    return lines


def write_zero_match_diagnostics(
    out_dir: Path,
    gt_rows: list[dict[str, Any]],
    pred_rows: list[dict[str, Any]],
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
) -> None:
    """评测 0 命中时输出可复查诊断。"""
    data = {
        "pred_first_20": pred_rows[:20],
        "gt_first_20": gt_rows[:20],
        "pred_source_file_distribution": _distribution(pred_rows, "source_file"),
        "gt_source_file_distribution": _distribution(gt_rows, "source_file"),
        "predicate_mode": predicate_mode,
        "predicate_alias_table": predicate_alias_table or "",
        "pred_predicate_distribution": _distribution(pred_rows, "predicate", normalize_pred=True, predicate_mode=predicate_mode, predicate_alias_table=predicate_alias_table),
        "gt_predicate_distribution": _distribution(gt_rows, "predicate", normalize_pred=True, predicate_mode=predicate_mode, predicate_alias_table=predicate_alias_table),
        "diagnosis": [
            "如果 source_file 完全不重合，通常是 pipeline 输出与 GT 标注文档未对齐。",
            "如果 predicate 分布差异很大，优先检查谓词映射或抽取 prompt。",
            "如果 subject/object 语言、命名粒度差异很大，属于文本内容或实体规范化问题。",
            "如果来源和谓词大体一致但仍 0 命中，优先检查字段映射和模糊阈值。",
        ],
    }
    write_json(out_dir / "zero_match_diagnostics.json", data)
    lines = [
        "# 0 命中诊断",
        "",
        "## 1. pipeline_pred_triples.csv 前 20 条",
        "",
        *_markdown_compact_triples(pred_rows, limit=20),
        "",
        "## 2. all_gt_triples.csv 前 20 条",
        "",
        *_markdown_compact_triples(gt_rows, limit=20),
        "",
        *_markdown_distribution("3. 预测 source_file 分布", data["pred_source_file_distribution"]),
        "",
        *_markdown_distribution("4. GT source_file 分布", data["gt_source_file_distribution"]),
        "",
        *_markdown_distribution("5. 预测 predicate 分布", data["pred_predicate_distribution"]),
        "",
        *_markdown_distribution("6. GT predicate 分布", data["gt_predicate_distribution"]),
        "",
        "## 7. 初步判断",
        "",
        *[f"- {item}" for item in data["diagnosis"]],
    ]
    (out_dir / "zero_match_diagnostics.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_eval_outputs(
    *,
    gt_rows: list[dict[str, Any]],
    pred_rows: list[dict[str, Any]],
    out_dir: Path,
    inputs: dict[str, str],
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
    entity_normalizer: Any = None,
    allow_inverse: bool = False,
    inverse_table: str | None = None,
    options: dict[str, Any] | None = None,
) -> None:
    """执行离线评测并写出通用报告文件。"""
    result = evaluate_triples(
        gt_rows,
        pred_rows,
        predicate_mode=predicate_mode,
        predicate_alias_table=predicate_alias_table,
        entity_normalizer=entity_normalizer,
        allow_inverse=allow_inverse,
        inverse_table=inverse_table,
    )
    matches = result["matches"]
    unmatched_gt = result["unmatched_gt"]
    false_positives = result["false_positives"]

    file_metrics = build_file_metrics(gt_rows, pred_rows, matches)
    predicate_metrics = build_predicate_metrics(
        gt_rows,
        pred_rows,
        matches,
        predicate_mode=predicate_mode,
        predicate_alias_table=predicate_alias_table,
    )
    extract_path_metrics = build_extract_path_metrics(pred_rows, matches)
    gap_rows = build_predicate_mapping_gaps(
        gt_rows + pred_rows,
        predicate_mode=predicate_mode,
        predicate_alias_table=predicate_alias_table,
    )

    report = {
        "overall": result["overall"],
        "by_source_file": file_metrics,
        "by_predicate": predicate_metrics,
        "by_extract_path": extract_path_metrics,
        "predicate_mode": predicate_mode,
        "predicate_alias_table": predicate_alias_table or "",
        "options": options or {},
        "inputs": inputs,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "eval_report.json", report)
    write_markdown_report(out_dir / "eval_report.md", report, unmatched_gt, false_positives, gap_rows)
    if result["overall"]["matched_total"] == 0:
        write_zero_match_diagnostics(
            out_dir,
            gt_rows,
            pred_rows,
            predicate_mode=predicate_mode,
            predicate_alias_table=predicate_alias_table,
        )
    write_csv(
        out_dir / "matched_triples.csv",
        matched_rows(matches, predicate_mode=predicate_mode, predicate_alias_table=predicate_alias_table),
        [
            "match_score",
            "match_type",
            "subject_score",
            "object_score",
            "pred_idx",
            "gt_idx",
            "pred_subject",
            "pred_predicate",
            "pred_normalized_predicate",
            "pred_object",
            "gt_subject",
            "gt_predicate",
            "gt_normalized_predicate",
            "gt_object",
            "source_file",
            "source_sheet",
            "source_row",
            "extract_path",
            "confidence",
            "table_id",
            "llm_mode",
            "pipeline_source_csv",
            "pipeline_sources",
            "pipeline_pred_idx",
        ],
    )
    write_csv(out_dir / "unmatched_gt.csv", unmatched_gt, GT_FIELDNAMES + ["gt_idx"])
    false_positive_fields = list(dict.fromkeys(PIPELINE_PRED_FIELDNAMES + ["pred_idx"]))
    write_csv(out_dir / "false_positives.csv", false_positives, false_positive_fields)
    if gap_rows:
        write_csv(
            out_dir / "predicate_mapping_gaps.csv",
            gap_rows,
            [
                "predicate",
                "normalized_predicate",
                "count",
                "needs_manual_review",
                "review_suggestions",
                "suggested_object_property",
                "suggested_score",
            ],
        )

    overall = report["overall"]
    print(f"GT_TOTAL: {overall['gt_total']}")
    print(f"PRED_TOTAL: {overall['pred_total']}")
    print(f"MATCHED_TOTAL: {overall['matched_total']}")
    print(f"PRECISION: {_safe_ratio(overall['precision'])}")
    print(f"RECALL: {_safe_ratio(overall['recall'])}")
    print(f"F1: {_safe_ratio(overall['f1'])}")


def run_eval_pred_csv(
    gt_csv: Path,
    pred_csv: Path,
    out_dir: Path,
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
    entity_normalize: bool = False,
    entity_alias_table: str | None = None,
    allow_inverse: bool = False,
    inverse_table: str | None = None,
    filter_noise: bool = False,
    noise_rules: str | None = None,
    noise_filter_mode: str = "conservative",
) -> None:
    """离线比较预测三元组 CSV 与 GT 三元组 CSV。"""
    gt_rows = read_csv_rows(gt_csv, PRED_BASE_FIELDNAMES)
    pred_rows = read_csv_rows(pred_csv, PRED_BASE_FIELDNAMES)
    pred_total_before = len(pred_rows)
    filtered_noise_count = 0
    if filter_noise:
        nf = NoiseFilter(noise_rules or str(ROOT / "config" / "noise_filter_rules.json"), noise_filter_mode)
        pred_rows, noise_rows = nf.filter_triples(pred_rows)
        filtered_noise_count = len(noise_rows)
    entity_norm = EntityNormalizer(entity_alias_table or str(ROOT / "config" / "entity_aliases_seed.json")) if entity_normalize else None
    write_eval_outputs(
        gt_rows=gt_rows,
        pred_rows=pred_rows,
        out_dir=out_dir,
        inputs={"gt_csv": str(gt_csv), "pred_csv": str(pred_csv)},
        predicate_mode=predicate_mode,
        predicate_alias_table=predicate_alias_table,
        entity_normalizer=entity_norm,
        allow_inverse=allow_inverse,
        inverse_table=inverse_table,
        options={
            "entity_normalize": entity_normalize,
            "entity_alias_table": entity_alias_table or "",
            "allow_inverse": allow_inverse,
            "inverse_table": inverse_table or "",
            "filter_noise": filter_noise,
            "noise_rules": noise_rules or "",
            "noise_filter_mode": noise_filter_mode if filter_noise else "",
            "pred_total_before_filter": pred_total_before,
            "pred_total_after_filter": len(pred_rows),
            "filtered_noise_count": filtered_noise_count,
        },
    )


def run_eval_pipeline_output(
    gt_csv: Path,
    pred_input: Path,
    out_dir: Path,
    use_all_triples: bool = False,
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
    entity_normalize: bool = False,
    entity_alias_table: str | None = None,
    allow_inverse: bool = False,
    inverse_table: str | None = None,
    filter_noise: bool = False,
    noise_rules: str | None = None,
    noise_filter_mode: str = "conservative",
) -> None:
    """读取 pipeline 输出目录，转为预测三元组并执行离线评测。"""
    gt_rows = read_csv_rows(gt_csv, PRED_BASE_FIELDNAMES)
    pred_rows, source_csv = load_pipeline_pred_rows(pred_input, use_all_triples=use_all_triples)
    pred_total_before = len(pred_rows)
    filtered_noise_count = 0
    noise_rows: list[dict[str, Any]] = []
    if filter_noise:
        nf = NoiseFilter(noise_rules or str(ROOT / "config" / "noise_filter_rules.json"), noise_filter_mode)
        pred_rows, noise_rows = nf.filter_triples(pred_rows)
        filtered_noise_count = len(noise_rows)
    entity_norm = EntityNormalizer(entity_alias_table or str(ROOT / "config" / "entity_aliases_seed.json")) if entity_normalize else None
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "pipeline_pred_triples.csv", pred_rows, PIPELINE_PRED_FIELDNAMES)
    if filter_noise:
        write_csv(out_dir / "filtered_noise_triples.csv", noise_rows, PIPELINE_PRED_FIELDNAMES + ["noise_reason"])
    print(f"PIPELINE_SOURCE_CSV: {source_csv}")
    print(f"PIPELINE_PRED_TRIPLES: {out_dir / 'pipeline_pred_triples.csv'}")
    write_eval_outputs(
        gt_rows=gt_rows,
        pred_rows=pred_rows,
        out_dir=out_dir,
        inputs={
            "gt_csv": str(gt_csv),
            "pred_input": str(pred_input),
            "pipeline_source_csv": str(source_csv),
            "use_all_triples": str(use_all_triples),
            "predicate_alias_table": predicate_alias_table or "",
        },
        predicate_mode=predicate_mode,
        predicate_alias_table=predicate_alias_table,
        entity_normalizer=entity_norm,
        allow_inverse=allow_inverse,
        inverse_table=inverse_table,
        options={
            "entity_normalize": entity_normalize,
            "entity_alias_table": entity_alias_table or "",
            "allow_inverse": allow_inverse,
            "inverse_table": inverse_table or "",
            "filter_noise": filter_noise,
            "noise_rules": noise_rules or "",
            "noise_filter_mode": noise_filter_mode if filter_noise else "",
            "pred_total_before_filter": pred_total_before,
            "pred_total_after_filter": len(pred_rows),
            "filtered_noise_count": filtered_noise_count,
        },
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="多宝山表格抽取评测工具")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", action="store_true", help="仅探查 GT Excel 结构")
    mode.add_argument("--parse-gt-only", action="store_true", help="仅解析 GT 三元组")
    mode.add_argument("--make-mock-pred", action="store_true", help="基于 GT CSV 生成 mock 预测 CSV")
    mode.add_argument("--eval-pred-csv", action="store_true", help="离线评测预测三元组 CSV")
    mode.add_argument("--eval-pipeline-output", action="store_true", help="离线评测 run_extract.py 输出目录")
    parser.add_argument(
        "--gt-dir",
        default=str(ROOT / "sample_input" / "ground_truth"),
        help="Ground Truth Excel 所在目录",
    )
    parser.add_argument("--gt-csv", help="标准化 GT 三元组 CSV")
    parser.add_argument("--pred-csv", help="预测三元组 CSV")
    parser.add_argument("--pred-input", help="pipeline 输出目录或 triples.csv/table_triples.csv 路径")
    parser.add_argument(
        "--predicate-mode",
        choices=["strict", "normalized", "relaxed"],
        default="strict",
        help="谓词归一化模式：strict 原始本体，normalized 使用 alias table，relaxed 用于召回上限诊断",
    )
    parser.add_argument(
        "--predicate-alias-table",
        default=None,
        help="predicate-mode=normalized 时使用的 alias table JSON",
    )
    parser.add_argument(
        "--use-all-triples",
        action="store_true",
        help="评测 pipeline 输出目录时使用 triples.csv，而不是优先 table_triples.csv",
    )
    parser.add_argument("--entity-normalize", action="store_true", help="启用实体别名归一化")
    parser.add_argument("--entity-alias-table", default=None, help="实体别名 seed 表")
    parser.add_argument("--allow-inverse", action="store_true", help="启用反向关系等价匹配")
    parser.add_argument("--inverse-table", default=None, help="反向关系表 JSON")
    parser.add_argument("--filter-noise", action="store_true", help="评测前过滤预测噪声候选")
    parser.add_argument("--noise-rules", default=None, help="噪声过滤规则 JSON")
    parser.add_argument(
        "--noise-filter-mode",
        choices=["conservative", "strict"],
        default="conservative",
        help="噪声过滤模式",
    )
    parser.add_argument(
        "--out",
        default=str(ROOT / "eval_output"),
        help="输出目录；--make-mock-pred 模式下为输出 CSV 路径",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    gt_dir = Path(args.gt_dir).expanduser()
    out_dir = Path(args.out).expanduser()

    if args.inspect:
        if not gt_dir.is_dir():
            raise FileNotFoundError(f"GT 目录不存在：{gt_dir}")
        run_inspect(gt_dir)
    elif args.parse_gt_only:
        if not gt_dir.is_dir():
            raise FileNotFoundError(f"GT 目录不存在：{gt_dir}")
        run_parse_gt_only(gt_dir, out_dir)
    elif args.make_mock_pred:
        if not args.gt_csv:
            raise ValueError("--make-mock-pred 需要指定 --gt-csv")
        make_mock_pred(Path(args.gt_csv).expanduser(), out_dir)
    elif args.eval_pred_csv:
        if not args.gt_csv or not args.pred_csv:
            raise ValueError("--eval-pred-csv 需要同时指定 --gt-csv 和 --pred-csv")
        run_eval_pred_csv(
            Path(args.gt_csv).expanduser(),
            Path(args.pred_csv).expanduser(),
            out_dir,
            predicate_mode=args.predicate_mode,
            predicate_alias_table=args.predicate_alias_table,
            entity_normalize=args.entity_normalize,
            entity_alias_table=args.entity_alias_table,
            allow_inverse=args.allow_inverse,
            inverse_table=args.inverse_table,
            filter_noise=args.filter_noise,
            noise_rules=args.noise_rules,
            noise_filter_mode=args.noise_filter_mode,
        )
    elif args.eval_pipeline_output:
        if not args.gt_csv or not args.pred_input:
            raise ValueError("--eval-pipeline-output 需要同时指定 --gt-csv 和 --pred-input")
        run_eval_pipeline_output(
            Path(args.gt_csv).expanduser(),
            Path(args.pred_input).expanduser(),
            out_dir,
            use_all_triples=args.use_all_triples,
            predicate_mode=args.predicate_mode,
            predicate_alias_table=args.predicate_alias_table,
            entity_normalize=args.entity_normalize,
            entity_alias_table=args.entity_alias_table,
            allow_inverse=args.allow_inverse,
            inverse_table=args.inverse_table,
            filter_noise=args.filter_noise,
            noise_rules=args.noise_rules,
            noise_filter_mode=args.noise_filter_mode,
        )


if __name__ == "__main__":
    main()
