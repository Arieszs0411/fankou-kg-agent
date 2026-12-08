#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""预测三元组噪声过滤。"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for p in (ROOT, SCRIPT_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from predicate_normalizer import STANDARD_PREDICATES, normalize_predicate  # noqa: E402


def read_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


class NoiseFilter:
    def __init__(self, rules_path: str = "config/noise_filter_rules.json", mode: str = "conservative"):
        self.rules_path = rules_path
        self.mode = mode
        self.rules = json.loads(Path(rules_path).read_text(encoding="utf-8"))

    @staticmethod
    def _field(triple: dict, *names: str) -> str:
        for name in names:
            if triple.get(name):
                return str(triple.get(name, ""))
        return ""

    def is_noise(self, triple: dict) -> tuple[bool, str]:
        subject = self._field(triple, "subject", "head_label")
        predicate = self._field(triple, "predicate", "relation_type")
        obj = self._field(triple, "object", "tail_label")
        extract_path = self._field(triple, "extract_path")
        if extract_path in set(self.rules.get("block_extract_path", [])):
            return True, "blocked_extract_path"
        if subject == obj and subject:
            return True, "self_loop"
        if len(subject) < int(self.rules.get("min_subject_length", 1)) or len(obj) < int(self.rules.get("min_object_length", 1)):
            return True, "too_short"
        if len(subject) > int(self.rules.get("max_subject_length", 999)) or len(obj) > int(self.rules.get("max_object_length", 999)):
            return True, "too_long"
        lower_pred = predicate.lower()
        for token in self.rules.get("block_predicates_containing", []):
            if token.lower() in lower_pred:
                return True, "blocked_predicate_token"
        for pattern in self.rules.get("block_subject_patterns", []):
            if re.fullmatch(pattern, subject):
                return True, "blocked_subject_pattern"
        for pattern in self.rules.get("block_object_patterns", []):
            if re.fullmatch(pattern, obj):
                return True, "blocked_object_pattern"
        if self.mode == "strict":
            normalized = str(normalize_predicate(predicate, mode="normalized"))
            valid = set(self.rules.get("valid_predicates", [])) | STANDARD_PREDICATES
            if normalized not in valid:
                return True, "predicate_not_valid"
        return False, ""

    def filter_triples(self, triples: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        clean, noise = [], []
        for triple in triples:
            is_noise, reason = self.is_noise(triple)
            row = dict(triple)
            row["noise_reason"] = reason
            if is_noise:
                noise.append(row)
            else:
                clean.append(row)
        return clean, noise


def main() -> None:
    ap = argparse.ArgumentParser(description="过滤预测三元组噪声")
    ap.add_argument("--input", required=True)
    ap.add_argument("--output-clean", required=True)
    ap.add_argument("--output-noise", required=True)
    ap.add_argument("--rules", default="config/noise_filter_rules.json")
    ap.add_argument("--mode", choices=["conservative", "strict"], default="conservative")
    args = ap.parse_args()
    rows, fields = read_csv(Path(args.input))
    nf = NoiseFilter(args.rules, args.mode)
    clean, noise = nf.filter_triples(rows)
    out_fields = list(dict.fromkeys(fields + ["noise_reason"]))
    write_csv(Path(args.output_clean), clean, out_fields)
    write_csv(Path(args.output_noise), noise, out_fields)
    print(f"CLEAN: {len(clean)}")
    print(f"NOISE: {len(noise)}")


if __name__ == "__main__":
    main()
