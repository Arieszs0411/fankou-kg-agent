# -*- coding: utf-8 -*-
from __future__ import annotations

import csv
from pathlib import Path


def _read_rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _write_rows(path: Path, rows: list[dict], columns: list[str]) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in columns})


def _sample(rows: list[dict], n: int = 50) -> list[dict]:
    return rows[:n]


def _to_review_rows(rows: list[dict], kind: str) -> list[dict]:
    out: list[dict] = []
    for idx, r in enumerate(rows, start=1):
        if kind == "entities":
            content = r.get("label", "")
            source = r.get("sources", "")
            typ = r.get("class", "")
        elif kind == "triples":
            content = f"{r.get('source', '')} --{r.get('relation_type', '')}--> {r.get('target', '')}"
            source = r.get("source_file", "")
            typ = r.get("relation_type", "")
        else:
            content = f"{r.get('subject', '')} | {r.get('attribute', '')} = {r.get('value', '')}"
            source = r.get("source_file", "")
            typ = r.get("attribute", "")
        out.append(
            {
                "序号": idx,
                "内容": content,
                "来源": source,
                "当前类型/关系": typ,
                "建议人工判断": "待定",
                "备注": "",
            }
        )
    return out


def generate_sample_review_artifacts(output_dir: Path) -> None:
    clean_entities = _sample(_read_rows(output_dir / "clean_entities.csv"), 50)
    clean_triples = _sample(_read_rows(output_dir / "clean_triples.csv"), 50)
    review_triples = _sample(_read_rows(output_dir / "review_triples.csv"), 50)
    attributes = _sample(_read_rows(output_dir / "attributes.csv"), 50)

    se = _to_review_rows(clean_entities, "entities")
    st = _to_review_rows(clean_triples, "triples")
    srt = _to_review_rows(review_triples, "triples")
    sa = _to_review_rows(attributes, "attributes")

    columns = ["序号", "内容", "来源", "当前类型/关系", "建议人工判断", "备注"]
    _write_rows(output_dir / "sample_review_entities.csv", se, columns)
    _write_rows(output_dir / "sample_review_triples.csv", st, columns)
    _write_rows(output_dir / "sample_review_review_triples.csv", srt, columns)
    _write_rows(output_dir / "sample_review_attributes.csv", sa, columns)

    lines = ["# 抽样人工验收报告", ""]
    sections = [
        ("clean_entities 抽样（50）", se),
        ("clean_triples 抽样（50）", st),
        ("review_triples 抽样（50）", srt),
        ("attributes 抽样（最多50）", sa),
    ]
    for title, rows in sections:
        lines.append(f"## {title}")
        if not rows:
            lines.append("- 无")
            lines.append("")
            continue
        for r in rows:
            lines.append(
                f"- {r['序号']}. 内容：{r['内容']} | 来源：{r['来源']} | 当前类型/关系：{r['当前类型/关系']} | 建议人工判断：{r['建议人工判断']} | 备注："
            )
        lines.append("")
    (output_dir / "sample_review_report.md").write_text("\n".join(lines), encoding="utf-8")

