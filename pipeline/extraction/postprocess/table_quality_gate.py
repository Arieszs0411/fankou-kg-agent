# -*- coding: utf-8 -*-
from __future__ import annotations

import csv
import json
from pathlib import Path


def load_table_grade_map(output_dir: Path) -> dict[str, str]:
    grade_by_source_id: dict[str, str] = {}
    extracted = output_dir / "extracted_tables.json"
    if extracted.is_file():
        data = json.loads(extracted.read_text(encoding="utf-8"))
        for row in data if isinstance(data, list) else []:
            sid = str(row.get("source_id", "") or "").strip()
            grade = str(row.get("table_grade", "") or "").strip()
            if sid and grade:
                grade_by_source_id[sid] = grade
    review_csv = output_dir / "filtered_tables_review.csv"
    if review_csv.is_file():
        with open(review_csv, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                sid = str(row.get("source_id", "") or "").strip()
                grade = str(row.get("grade", "") or "").strip()
                if sid and grade:
                    grade_by_source_id[sid] = grade
    return grade_by_source_id


def judge_table_record(rel: dict, grade_by_source_id: dict[str, str]) -> tuple[str, str]:
    if rel.get("source_type") != "table":
        return "allow", "non_table"
    sid = str((rel.get("sources") or [rel.get("source", "")])[0] or "").strip()
    grade = grade_by_source_id.get(sid, "unknown")
    if grade == "C_skip":
        return "drop", "table_grade_C_skip"
    if grade == "C_review":
        return "review", "table_grade_C_review"
    if grade in {"A", "B"}:
        return "allow", f"table_grade_{grade}"
    return "review", f"table_grade_{grade}"

