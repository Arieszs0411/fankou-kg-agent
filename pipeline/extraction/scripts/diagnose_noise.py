#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""噪声过滤诊断报告。"""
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
for p in (ROOT, SCRIPT_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from eval_table_extraction import load_pipeline_pred_rows  # noqa: E402
from noise_filter import NoiseFilter, write_csv  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="诊断预测三元组噪声")
    ap.add_argument("--pred-input", required=True)
    ap.add_argument("--noise-rules", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    pred_rows, _ = load_pipeline_pred_rows(Path(args.pred_input), use_all_triples=True)
    nf = NoiseFilter(args.noise_rules, "conservative")
    clean, noise = nf.filter_triples(pred_rows)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pred_dist = Counter(row.get("predicate", "") or "__unknown__" for row in pred_rows)
    reason_dist = Counter(row.get("noise_reason", "") or "__unknown__" for row in noise)
    write_csv(out / "predicate_distribution.csv", [{"predicate": k, "count": v} for k, v in pred_dist.most_common()], ["predicate", "count"])
    write_csv(out / "noise_by_reason.csv", [{"reason": k, "count": v} for k, v in reason_dist.most_common()], ["reason", "count"])
    write_csv(out / "clean_triples_preview.csv", clean[:100], list(clean[0].keys()) if clean else [])
    write_csv(out / "noise_triples_preview.csv", noise[:100], list(noise[0].keys()) if noise else [])
    report = {
        "pred_total": len(pred_rows),
        "clean_total": len(clean),
        "noise_total": len(noise),
        "noise_by_reason": dict(reason_dist),
    }
    (out / "noise_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 噪声候选诊断报告",
        "",
        f"- 过滤前候选数：{len(pred_rows)}",
        f"- conservative 过滤后候选数：{len(clean)}",
        f"- conservative 噪声数：{len(noise)}",
        "",
        "## 噪声原因分布",
        "",
    ]
    for reason, count in reason_dist.most_common():
        lines.append(f"- {reason}：{count}")
    (out / "noise_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"REPORT: {out / 'noise_report.md'}")


if __name__ == "__main__":
    main()
