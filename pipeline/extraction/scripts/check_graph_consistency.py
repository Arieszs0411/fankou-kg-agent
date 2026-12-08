#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查多次运行核心图谱一致性。"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for p in (ROOT, SCRIPT_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from predicate_normalizer import OBJECT_PROPERTIES, normalize_predicate  # noqa: E402


def norm(text: object) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    s = re.sub(r"[（(][^()（）]{0,20}[）)]", "", s)
    s = re.sub(r"[\s,，。；;:：、/\\|·\-—_\"'“”‘’\[\]【】{}<>《》]+", "", s)
    return s


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)


def jaccard(a: set[Any], b: set[Any]) -> float:
    return round(len(a & b) / len(a | b), 6) if a or b else 1.0


def load_run(run_dir: Path) -> dict[str, Any]:
    entities: set[str] = set()
    triples: set[tuple[str, str, str, str]] = set()
    for csv_name in ["triples.csv", "table_triples.csv"]:
        for row in read_csv(run_dir / csv_name):
            s = row.get("head_label") or row.get("subject") or ""
            p = normalize_predicate(row.get("relation_type") or row.get("predicate") or "", mode="strict")
            o = row.get("tail_label") or row.get("object") or ""
            sf = row.get("source_file", "")
            if norm(s):
                entities.add(norm(s))
            if norm(o):
                entities.add(norm(o))
            if norm(s) and p and norm(o):
                triples.add((norm(s), p, norm(o), norm(sf)))
    kg_path = run_dir / "extraction_results.json"
    if not kg_path.is_file():
        kg_path = run_dir / "kg.json"
    if kg_path.is_file():
        kg = json.loads(kg_path.read_text(encoding="utf-8"))
        id_to_label = {}
        for e in kg.get("entities", []):
            label = e.get("label") or e.get("name") or ""
            if e.get("id"):
                id_to_label[str(e["id"])] = label
            entities.add(norm(label))
        for rel in kg.get("relations", []):
            s = rel.get("head_label") or rel.get("source_label") or id_to_label.get(str(rel.get("source", "")), rel.get("source", ""))
            p = normalize_predicate(rel.get("relation_type") or rel.get("predicate") or "", mode="strict")
            o = rel.get("tail_label") or rel.get("target_label") or id_to_label.get(str(rel.get("target", "")), rel.get("target", ""))
            sf = rel.get("source_file", "")
            if norm(s) and p and norm(o):
                triples.add((norm(s), p, norm(o), norm(sf)))
    core = {t for t in triples if t[1] in OBJECT_PROPERTIES}
    return {"run_dir": str(run_dir), "entities": entities, "triples": triples, "core_triples": core}


def rows_from_triples(triples: set[tuple[str, str, str, str]], run: str = "") -> list[dict[str, Any]]:
    return [
        {"run": run, "subject": s, "predicate": p, "object": o, "source_file": sf}
        for s, p, o, sf in sorted(triples)
    ]


def main() -> None:
    ap = argparse.ArgumentParser(description="检查图谱一致性")
    ap.add_argument("--run-a")
    ap.add_argument("--run-b")
    ap.add_argument("--runs", nargs="*")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    run_paths = [Path(p) for p in (args.runs or [])]
    if not run_paths and args.run_a and args.run_b:
        run_paths = [Path(args.run_a), Path(args.run_b)]
    if len(run_paths) < 2:
        raise SystemExit("至少需要两个运行目录")

    runs = [load_run(p) for p in run_paths]
    entity_sets = [r["entities"] for r in runs]
    triple_sets = [r["triples"] for r in runs]
    core_sets = [r["core_triples"] for r in runs]
    stable_core = set.intersection(*core_sets) if core_sets else set()
    union_core = set.union(*core_sets) if core_sets else set()
    union_triples = set.union(*triple_sets) if triple_sets else set()

    pair_entity = []
    pair_triple = []
    for i in range(len(runs)):
        for j in range(i + 1, len(runs)):
            pair_entity.append(jaccard(entity_sets[i], entity_sets[j]))
            pair_triple.append(jaccard(core_sets[i], core_sets[j]))

    pred_counters = [Counter(t[1] for t in r["core_triples"]) for r in runs]
    pred_keys = set().union(*[set(c) for c in pred_counters])
    pred_similarity = 1.0
    if len(pred_counters) >= 2 and pred_keys:
        sims = []
        for i in range(len(pred_counters)):
            for j in range(i + 1, len(pred_counters)):
                a = sum((pred_counters[i][k] - pred_counters[j][k]) ** 2 for k in pred_keys)
                total = sum(pred_counters[i].values()) + sum(pred_counters[j].values())
                sims.append(max(0.0, 1.0 - (a ** 0.5 / max(total, 1))))
        pred_similarity = round(sum(sims) / len(sims), 6)

    run_only = []
    for r in runs:
        others = set.union(*[x["core_triples"] for x in runs if x is not r])
        for t in sorted(r["core_triples"] - others):
            run_only.append({"run": Path(r["run_dir"]).name, "subject": t[0], "predicate": t[1], "object": t[2], "source_file": t[3]})

    out = Path(args.out)
    write_csv(out / "stable_core_triples.csv", rows_from_triples(stable_core), ["run", "subject", "predicate", "object", "source_file"])
    write_csv(out / "unstable_triples.csv", rows_from_triples(union_core - stable_core), ["run", "subject", "predicate", "object", "source_file"])
    write_csv(out / "run_only_triples.csv", run_only, ["run", "subject", "predicate", "object", "source_file"])
    write_csv(out / "entity_consistency.csv", [{"run": Path(r["run_dir"]).name, "entity_count": len(r["entities"])} for r in runs], ["run", "entity_count"])
    write_csv(out / "predicate_consistency.csv", [{"predicate": k, **{Path(r["run_dir"]).name: Counter(t[1] for t in r["core_triples"])[k] for r in runs}} for k in sorted(pred_keys)], ["predicate", *[Path(r["run_dir"]).name for r in runs]])

    report = {
        "run_count": len(runs),
        "core_entity_consistency": round(sum(pair_entity) / len(pair_entity), 6) if pair_entity else 1.0,
        "core_triple_consistency": round(sum(pair_triple) / len(pair_triple), 6) if pair_triple else 1.0,
        "predicate_distribution_similarity": pred_similarity,
        "stable_triple_ratio": round(len(stable_core) / len(union_core), 6) if union_core else 1.0,
        "stable_core_triple_count": len(stable_core),
        "unstable_core_triple_count": len(union_core - stable_core),
        "passed": False,
    }
    report["passed"] = (
        report["core_entity_consistency"] >= 0.95
        and report["core_triple_consistency"] >= 0.90
        and report["predicate_distribution_similarity"] >= 0.90
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / "graph_consistency_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 核心图谱一致性报告",
        "",
        f"- 运行次数：{report['run_count']}",
        f"- entity consistency：{report['core_entity_consistency']}",
        f"- core triple consistency：{report['core_triple_consistency']}",
        f"- predicate distribution similarity：{report['predicate_distribution_similarity']}",
        f"- stable triple ratio：{report['stable_triple_ratio']}",
        f"- 是否达到阈值：{'是' if report['passed'] else '否'}",
        "",
        "## 不稳定三元组示例",
    ]
    for row in run_only[:30]:
        lines.append(f"- `{row['run']}`: {row['subject']} - {row['predicate']} - {row['object']}")
    (out / "graph_consistency_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"REPORT: {out / 'graph_consistency_report.md'}")


if __name__ == "__main__":
    main()
