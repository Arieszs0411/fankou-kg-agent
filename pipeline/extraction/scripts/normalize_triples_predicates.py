#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线标准化三元组 CSV 的 predicate 字段。"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for path in (ROOT, SCRIPT_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from predicate_normalizer import normalize_predicate  # noqa: E402


DETAIL_FIELDS = [
    "raw_predicate",
    "normalized_predicate",
    "predicate_matched_by",
    "predicate_alias_group",
    "predicate_normalize_confidence",
]


def predicate_field(fieldnames: list[str]) -> str:
    if "predicate" in fieldnames:
        return "predicate"
    if "relation_type" in fieldnames:
        return "relation_type"
    raise ValueError("输入 CSV 缺少 predicate 或 relation_type 字段")


def read_rows(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])


def write_rows(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def main() -> None:
    ap = argparse.ArgumentParser(description="标准化三元组 CSV predicate 字段")
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--alias-table")
    ap.add_argument("--mode", choices=["strict", "normalized", "relaxed"], default="normalized")
    args = ap.parse_args()

    rows, fields = read_rows(Path(args.input))
    pfield = predicate_field(fields)
    out_rows = []
    for row in rows:
        detail = normalize_predicate(
            row.get(pfield, ""),
            mode=args.mode,
            alias_table_path=args.alias_table,
            return_detail=True,
        )
        out = dict(row)
        raw = row.get(pfield, "")
        out["raw_predicate"] = raw
        out["normalized_predicate"] = detail["normalized"]
        out["predicate_matched_by"] = detail["matched_by"]
        out["predicate_alias_group"] = detail["alias_group"]
        out["predicate_normalize_confidence"] = detail["confidence"]
        out[pfield] = detail["normalized"]
        out_rows.append(out)
    out_fields = list(dict.fromkeys(fields + DETAIL_FIELDS))
    write_rows(Path(args.output), out_rows, out_fields)
    print(f"INPUT: {args.input}")
    print(f"OUTPUT: {args.output}")
    print(f"ROWS: {len(out_rows)}")


if __name__ == "__main__":
    main()
