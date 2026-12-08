#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为输出结果生成稳定一致性指纹，并补齐交付版友好文件名。"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"


def stable_hash(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def read_csv_stable(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]
    return sorted(rows, key=lambda r: json.dumps(r, ensure_ascii=False, sort_keys=True))


def ensure_friendly_files() -> None:
    kg_src = OUT / "kg.json"
    if not kg_src.is_file() and (OUT / "extraction_results.json").is_file():
        kg_src.write_text((OUT / "extraction_results.json").read_text(encoding="utf-8"), encoding="utf-8")
    entities_csv = OUT / "entities.csv"
    if not entities_csv.is_file() and kg_src.is_file():
        kg = json.loads(kg_src.read_text(encoding="utf-8"))
        with open(entities_csv, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "label", "class", "sources"])
            for ent in sorted(kg.get("entities", []), key=lambda e: (str(e.get("label", "")), str(e.get("id", "")))):
                writer.writerow([ent.get("id", ""), ent.get("label", ent.get("name", "")), ent.get("class", ent.get("type", "")), ";".join(ent.get("sources", []) or [])])


def main() -> None:
    ensure_friendly_files()
    summary = json.loads((OUT / "run_summary.json").read_text(encoding="utf-8")) if (OUT / "run_summary.json").is_file() else {}
    kg_obj = json.loads((OUT / "kg.json").read_text(encoding="utf-8")) if (OUT / "kg.json").is_file() else {}
    fingerprint = {
        "entities_hash": stable_hash(read_csv_stable(OUT / "entities.csv")),
        "triples_hash": stable_hash(read_csv_stable(OUT / "triples.csv")),
        "table_triples_hash": stable_hash(read_csv_stable(OUT / "table_triples.csv")),
        "kg_hash": stable_hash(kg_obj),
        "profile": summary.get("profile", "acceptance"),
        "prompt_version": summary.get("prompt_version", "gt_constrained_v1"),
        "model": summary.get("model", ""),
        "temperature": summary.get("temperature", 0),
        "random_seed": summary.get("random_seed", 42),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    (OUT / "output_fingerprint.json").write_text(json.dumps(fingerprint, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已生成 output/output_fingerprint.json")


if __name__ == "__main__":
    main()
