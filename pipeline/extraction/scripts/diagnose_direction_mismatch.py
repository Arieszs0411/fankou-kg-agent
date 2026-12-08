#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断可能的方向反转近似匹配。"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for p in (ROOT, SCRIPT_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from entity_normalizer import EntityNormalizer  # noqa: E402
from eval_table_extraction import load_pipeline_pred_rows, read_csv_rows  # noqa: E402
from predicate_normalizer import normalize_predicate  # noqa: E402


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def sim(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.95
    return SequenceMatcher(None, a, b).ratio()


def main() -> None:
    ap = argparse.ArgumentParser(description="方向反转近似匹配诊断")
    ap.add_argument("--gt-csv", required=True)
    ap.add_argument("--pred-input", required=True)
    ap.add_argument("--entity-alias-table", required=True)
    ap.add_argument("--predicate-alias-table", required=True)
    ap.add_argument("--inverse-table", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    gt_rows = read_csv_rows(Path(args.gt_csv), ["subject", "predicate", "object"])
    pred_rows, _ = load_pipeline_pred_rows(Path(args.pred_input), use_all_triples=True)
    normalizer = EntityNormalizer(args.entity_alias_table)
    inverse = json.loads(Path(args.inverse_table).read_text(encoding="utf-8")).get("inverse_pairs", {})
    cases = []
    for gt in gt_rows:
        gs = normalizer.normalize(gt.get("subject", ""))
        go = normalizer.normalize(gt.get("object", ""))
        gp = str(normalize_predicate(gt.get("predicate", ""), mode="normalized", alias_table_path=args.predicate_alias_table))
        for pred in pred_rows:
            pp = str(normalize_predicate(pred.get("predicate", ""), mode="normalized", alias_table_path=args.predicate_alias_table))
            if inverse.get(pp) != gp:
                continue
            ps = normalizer.normalize(pred.get("subject", ""))
            po = normalizer.normalize(pred.get("object", ""))
            ss = sim(ps, go)
            os = sim(po, gs)
            score = round((ss + os) / 2, 6)
            if score >= 0.8:
                cases.append({
                    "gt_subject": gt.get("subject", ""),
                    "gt_predicate": gt.get("predicate", ""),
                    "gt_object": gt.get("object", ""),
                    "pred_subject": pred.get("subject", ""),
                    "pred_predicate": pred.get("predicate", ""),
                    "pred_object": pred.get("object", ""),
                    "inverse_pair": f"{pp}->{gp}",
                    "subject_similarity_after_norm": round(ss, 6),
                    "object_similarity_after_norm": round(os, 6),
                    "source_file": gt.get("source_file", ""),
                    "match_potential_score": score,
                })
    cases.sort(key=lambda r: -float(r["match_potential_score"]))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    fields = ["gt_subject", "gt_predicate", "gt_object", "pred_subject", "pred_predicate", "pred_object", "inverse_pair", "subject_similarity_after_norm", "object_similarity_after_norm", "source_file", "match_potential_score"]
    write_csv(out / "direction_mismatch_cases.csv", cases, fields)
    report = {"case_count": len(cases), "top_cases": cases[:20]}
    (out / "direction_mismatch_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 方向反转诊断报告", "", f"- 候选反向近似匹配数：{len(cases)}", ""]
    for row in cases[:20]:
        lines.append(f"- GT `{row['gt_subject']} - {row['gt_predicate']} - {row['gt_object']}` / Pred `{row['pred_subject']} - {row['pred_predicate']} - {row['pred_object']}`，score={row['match_potential_score']}")
    (out / "direction_mismatch_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"REPORT: {out / 'direction_mismatch_report.md'}")


if __name__ == "__main__":
    main()
