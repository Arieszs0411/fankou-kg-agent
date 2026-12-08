#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实体别名归一化工具。"""
from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

GENERIC_TERMS = {
    "矿床", "矿区", "矿体", "地层", "岩体", "断裂", "断裂带", "铜矿",
    "异常", "元素", "地区", "组", "段", "样品", "分析", "岩石",
}
SUFFIXES = ["矿床", "矿区", "矿体", "地层", "岩体", "断裂带", "蚀变带", "地区", "组", "段"]


def clean_entity_text(text: object) -> str:
    s = unicodedata.normalize("NFKC", "" if text is None else str(text)).strip()
    s = s.replace("(", "（").replace(")", "）")
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"^[,，。；;:：、/\\|·\-—_\"'“”‘’]+|[,，。；;:：、/\\|·\-—_\"'“”‘’]+$", "", s)
    return s


def strip_suffix(text: str) -> str:
    value = clean_entity_text(text)
    for suffix in SUFFIXES:
        if value.endswith(suffix) and len(value) > len(suffix):
            return value[: -len(suffix)]
    return value


class EntityNormalizer:
    def __init__(self, alias_path: str = "config/entity_aliases_seed.json"):
        self.alias_path = Path(alias_path)
        self.alias_table = self._load_aliases(self.alias_path)
        self.reverse: dict[str, str] = {}
        for canonical, aliases in self.alias_table.items():
            if canonical.startswith("_"):
                continue
            clean_canonical = clean_entity_text(canonical)
            self.reverse[clean_canonical] = clean_canonical
            for alias in aliases:
                self.reverse[clean_entity_text(alias)] = clean_canonical

    @staticmethod
    def _load_aliases(path: Path) -> dict[str, list[str]]:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if isinstance(v, list)}

    def normalize(self, entity_text: str, return_detail: bool = False):
        raw = "" if entity_text is None else str(entity_text)
        cleaned = clean_entity_text(raw)
        if not cleaned:
            detail = {"raw": raw, "normalized": "", "matched_by": "none", "canonical": "", "confidence": 0.0}
            return detail if return_detail else ""
        if cleaned in self.reverse:
            canonical = self.reverse[cleaned]
            matched_by = "exact_canonical" if canonical == cleaned else "exact_alias"
            detail = {"raw": raw, "normalized": canonical, "matched_by": matched_by, "canonical": canonical, "confidence": 1.0}
            return detail if return_detail else canonical
        for alias, canonical in sorted(self.reverse.items(), key=lambda item: -len(item[0])):
            shorter = min(len(alias), len(cleaned))
            if len(canonical) >= 3 and shorter >= 3 and abs(len(alias) - len(cleaned)) <= 6:
                if alias not in GENERIC_TERMS and cleaned not in GENERIC_TERMS and (alias in cleaned or cleaned in alias):
                    detail = {"raw": raw, "normalized": canonical, "matched_by": "contains", "canonical": canonical, "confidence": 0.9}
                    return detail if return_detail else canonical
        # 后缀相同（如“铜山组”与“铜山矿床”）不一定语义等价。
        # seed 表正式评测中只使用显式别名和高置信包含匹配，自动 suffix 候选仅进入审核表。
        detail = {"raw": raw, "normalized": cleaned, "matched_by": "none", "canonical": "", "confidence": 0.0}
        return detail if return_detail else cleaned

    def normalize_triple(self, triple: dict) -> dict:
        out = dict(triple)
        for field in ["subject", "object", "head_label", "tail_label"]:
            if field in out:
                out[field] = self.normalize(out.get(field, ""))
        return out


def _read_csv(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def main() -> None:
    ap = argparse.ArgumentParser(description="实体别名归一化 CSV")
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--alias-table", default="config/entity_aliases_seed.json")
    args = ap.parse_args()
    normalizer = EntityNormalizer(args.alias_table)
    rows, fields = _read_csv(Path(args.input))
    out_rows = []
    for row in rows:
        out = dict(row)
        for field in ["subject", "object", "head_label", "tail_label"]:
            if field in out:
                detail = normalizer.normalize(out.get(field, ""), return_detail=True)
                out[f"raw_{field}"] = out.get(field, "")
                out[f"normalized_{field}"] = detail["normalized"]
                out[f"{field}_entity_matched_by"] = detail["matched_by"]
                out[field] = detail["normalized"]
        out_rows.append(out)
    extra = []
    for field in ["subject", "object", "head_label", "tail_label"]:
        if field in fields:
            extra.extend([f"raw_{field}", f"normalized_{field}", f"{field}_entity_matched_by"])
    _write_csv(Path(args.output), out_rows, list(dict.fromkeys(fields + extra)))
    print(f"OUTPUT: {args.output}")
    print(f"ROWS: {len(out_rows)}")


if __name__ == "__main__":
    main()
