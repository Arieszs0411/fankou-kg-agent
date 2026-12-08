#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 GT 和预测输出中生成实体别名候选，不写入 seed 表。"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for p in (ROOT, SCRIPT_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from entity_normalizer import GENERIC_TERMS, clean_entity_text, strip_suffix  # noqa: E402


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def load_names(gt_csv: Path, pred_input: Path) -> tuple[Counter[str], Counter[str]]:
    gt = Counter()
    pred = Counter()
    for row in read_csv(gt_csv):
        for field in ["subject", "object"]:
            value = clean_entity_text(row.get(field, ""))
            if value:
                gt[value] += 1
    for name in ["triples.csv", "table_triples.csv", "entities.csv"]:
        for row in read_csv(pred_input / name):
            for field in ["head_label", "tail_label", "subject", "object", "label", "name"]:
                value = clean_entity_text(row.get(field, ""))
                if value:
                    pred[value] += 1
    return gt, pred


def candidate_reason(a: str, b: str) -> tuple[str, float]:
    if not a or not b or a == b:
        return "", 0.0
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if short not in GENERIC_TERMS and short in long and abs(len(a) - len(b)) <= 6:
        return "substring", 0.9
    if strip_suffix(a) == strip_suffix(b) and strip_suffix(a) not in GENERIC_TERMS:
        return "suffix_stripped_equal", 0.88
    if min(len(a), len(b)) >= 4:
        ratio = SequenceMatcher(None, a, b).ratio()
        edit_est = int(round((1 - ratio) * max(len(a), len(b))))
        if edit_est <= 2:
            return "edit_distance", round(ratio, 6)
    return "", 0.0


def main() -> None:
    ap = argparse.ArgumentParser(description="生成实体别名候选")
    ap.add_argument("--gt-csv", required=True)
    ap.add_argument("--pred-input", required=True)
    ap.add_argument("--out-candidates", required=True)
    ap.add_argument("--out-auto", required=True)
    args = ap.parse_args()

    gt_counts, pred_counts = load_names(Path(args.gt_csv), Path(args.pred_input))
    names = sorted(set(gt_counts) | set(pred_counts))
    rows = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            reason, score = candidate_reason(a, b)
            if not reason:
                continue
            canonical, alias = (a, b) if gt_counts[a] >= gt_counts[b] else (b, a)
            rows.append({
                "canonical": canonical,
                "alias": alias,
                "reason": reason,
                "score": score,
                "gt_count": gt_counts.get(canonical, 0),
                "pred_count": pred_counts.get(alias, 0),
                "example_gt": canonical if gt_counts.get(canonical, 0) else "",
                "example_pred": alias if pred_counts.get(alias, 0) else "",
                "review_status": "pending",
            })
    rows.sort(key=lambda r: (-float(r["score"]), r["canonical"], r["alias"]))
    write_csv(Path(args.out_candidates), rows, ["canonical", "alias", "reason", "score", "gt_count", "pred_count", "example_gt", "example_pred", "review_status"])
    auto: dict[str, list[str]] = {"_说明": "自动生成的实体别名候选，仅供人工审核，不默认用于正式评测。"}  # type: ignore[assignment]
    for row in rows:
        auto.setdefault(row["canonical"], [])
        if row["alias"] not in auto[row["canonical"]]:
            auto[row["canonical"]].append(row["alias"])
    Path(args.out_auto).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_auto).write_text(json.dumps(auto, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"CANDIDATES: {args.out_candidates}")
    print(f"AUTO_ALIAS: {args.out_auto}")
    print(f"ROWS: {len(rows)}")


if __name__ == "__main__":
    main()
