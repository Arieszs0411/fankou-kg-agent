#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""谓词对齐诊断：分布、alias 命中、未映射和 F1 前后对比。"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for path in (ROOT, SCRIPT_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from eval_metrics import evaluate_triples  # noqa: E402
from eval_table_extraction import load_pipeline_pred_rows, read_csv_rows  # noqa: E402
from predicate_normalizer import STANDARD_PREDICATES, normalize_predicate  # noqa: E402


BASE_FIELDS = ["subject", "predicate", "object"]


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def dist_rows(rows: list[dict[str, Any]], mode: str, alias_table: str | None, normalized: bool) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    detail_counts: Counter[tuple[str, str, str]] = Counter()
    for row in rows:
        raw = row.get("predicate", "")
        if normalized:
            detail = normalize_predicate(raw, mode=mode, alias_table_path=alias_table, return_detail=True)
            value = detail["normalized"] or "__unknown__"
            detail_counts[(raw, value, detail["matched_by"])] += 1
        else:
            value = raw or "__unknown__"
        counts[value] += 1
    if not normalized:
        return [{"predicate": k, "count": v} for k, v in counts.most_common()]
    return [
        {"raw_predicate": raw, "normalized_predicate": norm, "matched_by": mb, "count": count}
        for (raw, norm, mb), count in detail_counts.most_common()
    ]


def alias_hit_rows(rows: list[dict[str, Any]], alias_table: str | None, dataset: str) -> list[dict[str, Any]]:
    counts: Counter[tuple[str, str, str, str]] = Counter()
    for row in rows:
        detail = normalize_predicate(row.get("predicate", ""), mode="normalized", alias_table_path=alias_table, return_detail=True)
        counts[(row.get("predicate", ""), detail["normalized"], detail["matched_by"], detail["alias_group"])] += 1
    return [
        {
            "dataset": dataset,
            "raw_predicate": raw,
            "normalized_predicate": norm,
            "matched_by": matched_by,
            "alias_group": group,
            "count": count,
        }
        for (raw, norm, matched_by, group), count in counts.most_common()
    ]


def unmapped_rows(rows: list[dict[str, Any]], alias_table: str | None, dataset: str) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter(row.get("predicate", "") or "__unknown__" for row in rows)
    out = []
    for raw, count in counts.most_common():
        detail = normalize_predicate(raw, mode="normalized", alias_table_path=alias_table, return_detail=True)
        if detail["normalized"] not in STANDARD_PREDICATES:
            out.append({
                "dataset": dataset,
                "raw_predicate": raw,
                "normalized_predicate": detail["normalized"],
                "matched_by": detail["matched_by"],
                "count": count,
            })
    return out


def confusion_candidates(gt_rows: list[dict[str, Any]], pred_rows: list[dict[str, Any]], alias_table: str | None) -> list[dict[str, Any]]:
    gt_norm = Counter(str(normalize_predicate(r.get("predicate", ""), mode="normalized", alias_table_path=alias_table)) for r in gt_rows)
    pred_norm = Counter(str(normalize_predicate(r.get("predicate", ""), mode="normalized", alias_table_path=alias_table)) for r in pred_rows)
    keys = sorted(set(gt_norm) | set(pred_norm))
    return [
        {
            "normalized_predicate": key,
            "gt_count": gt_norm.get(key, 0),
            "pred_count": pred_norm.get(key, 0),
            "delta": pred_norm.get(key, 0) - gt_norm.get(key, 0),
        }
        for key in keys
        if gt_norm.get(key, 0) != pred_norm.get(key, 0)
    ]


def main() -> None:
    ap = argparse.ArgumentParser(description="谓词对齐诊断")
    ap.add_argument("--gt-csv", required=True)
    ap.add_argument("--pred-input", required=True)
    ap.add_argument("--alias-table", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    gt_rows = read_csv_rows(Path(args.gt_csv), BASE_FIELDS)
    pred_rows, pred_csv = load_pipeline_pred_rows(Path(args.pred_input), use_all_triples=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    strict = evaluate_triples(gt_rows, pred_rows, predicate_mode="strict")
    normalized = evaluate_triples(gt_rows, pred_rows, predicate_mode="normalized", predicate_alias_table=args.alias_table)
    relaxed = evaluate_triples(gt_rows, pred_rows, predicate_mode="relaxed")

    write_csv(out / "gt_predicate_raw_distribution.csv", dist_rows(gt_rows, "strict", None, normalized=False), ["predicate", "count"])
    write_csv(out / "gt_predicate_normalized_distribution.csv", dist_rows(gt_rows, "normalized", args.alias_table, normalized=True), ["raw_predicate", "normalized_predicate", "matched_by", "count"])
    write_csv(out / "pred_predicate_raw_distribution.csv", dist_rows(pred_rows, "strict", None, normalized=False), ["predicate", "count"])
    write_csv(out / "pred_predicate_normalized_distribution.csv", dist_rows(pred_rows, "normalized", args.alias_table, normalized=True), ["raw_predicate", "normalized_predicate", "matched_by", "count"])
    write_csv(out / "predicate_alias_hits.csv", alias_hit_rows(gt_rows, args.alias_table, "gt") + alias_hit_rows(pred_rows, args.alias_table, "pred"), ["dataset", "raw_predicate", "normalized_predicate", "matched_by", "alias_group", "count"])
    write_csv(out / "predicate_unmapped_gt.csv", unmapped_rows(gt_rows, args.alias_table, "gt"), ["dataset", "raw_predicate", "normalized_predicate", "matched_by", "count"])
    write_csv(out / "predicate_unmapped_pred.csv", unmapped_rows(pred_rows, args.alias_table, "pred"), ["dataset", "raw_predicate", "normalized_predicate", "matched_by", "count"])
    write_csv(out / "predicate_confusion_candidates.csv", confusion_candidates(gt_rows, pred_rows, args.alias_table), ["normalized_predicate", "gt_count", "pred_count", "delta"])
    compare_rows = [
        {"mode": "strict_before", **strict["overall"]},
        {"mode": "normalized", **normalized["overall"]},
        {"mode": "relaxed", **relaxed["overall"]},
    ]
    write_csv(out / "f1_before_after_predicate_normalization.csv", compare_rows, ["mode", "gt_total", "pred_total", "matched_total", "precision", "recall", "f1"])

    strict_pairs = {(m["gt_idx"], m["pred_idx"]) for m in strict["matches"]}
    new_matches = [m for m in normalized["matches"] if (m["gt_idx"], m["pred_idx"]) not in strict_pairs]
    new_match_rows = []
    for match in new_matches:
        gt = match["gt"]
        pred = match["pred"]
        gt_detail = normalize_predicate(gt.get("predicate", ""), mode="normalized", alias_table_path=args.alias_table, return_detail=True)
        pred_detail = normalize_predicate(pred.get("predicate", ""), mode="normalized", alias_table_path=args.alias_table, return_detail=True)
        new_match_rows.append({
            "gt_subject": gt.get("subject", ""),
            "gt_raw_predicate": gt.get("predicate", ""),
            "gt_normalized_predicate": gt_detail["normalized"],
            "gt_object": gt.get("object", ""),
            "pred_subject": pred.get("subject", ""),
            "pred_raw_predicate": pred.get("predicate", ""),
            "pred_normalized_predicate": pred_detail["normalized"],
            "pred_object": pred.get("object", ""),
            "match_score": match["match_score"],
            "alias_group": pred_detail["alias_group"] or gt_detail["alias_group"],
        })
    write_csv(out / "new_matches_after_predicate_normalization.csv", new_match_rows, ["gt_subject", "gt_raw_predicate", "gt_normalized_predicate", "gt_object", "pred_subject", "pred_raw_predicate", "pred_normalized_predicate", "pred_object", "match_score", "alias_group"])

    report = {
        "inputs": {"gt_csv": args.gt_csv, "pred_input": args.pred_input, "pred_csv": str(pred_csv), "alias_table": args.alias_table},
        "strict_before": strict["overall"],
        "normalized": normalized["overall"],
        "relaxed": relaxed["overall"],
        "new_match_count_after_normalized": len(new_match_rows),
        "unmapped_gt_count": len(unmapped_rows(gt_rows, args.alias_table, "gt")),
        "unmapped_pred_count": len(unmapped_rows(pred_rows, args.alias_table, "pred")),
    }
    (out / "predicate_alignment_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 谓词对齐诊断报告",
        "",
        f"- GT 三元组数：{strict['overall']['gt_total']}",
        f"- 预测三元组数：{strict['overall']['pred_total']}",
        f"- alias_table：`{args.alias_table}`",
        "",
        "## F1 前后对比",
        "",
        "| mode | matched_total | precision | recall | f1 |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in compare_rows:
        lines.append(f"| {row['mode']} | {row['matched_total']} | {row['precision']} | {row['recall']} | {row['f1']} |")
    lines.extend(["", "## 新增命中示例", ""])
    for row in new_match_rows[:20]:
        lines.append(f"- {row['gt_subject']} - {row['gt_raw_predicate']}->{row['gt_normalized_predicate']} - {row['gt_object']} / pred: {row['pred_raw_predicate']}->{row['pred_normalized_predicate']}")
    (out / "predicate_alignment_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"REPORT: {out / 'predicate_alignment_report.md'}")


if __name__ == "__main__":
    main()
