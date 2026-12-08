#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成面向甲方的抽取结果摘要。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"


def count_csv(path: Path) -> int:
    if not path.is_file():
        return 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        return max(0, sum(1 for _ in csv.reader(f)) - 1)


def main() -> None:
    summary = json.loads((OUT / "run_summary.json").read_text(encoding="utf-8")) if (OUT / "run_summary.json").is_file() else {}
    fp = json.loads((OUT / "output_fingerprint.json").read_text(encoding="utf-8")) if (OUT / "output_fingerprint.json").is_file() else {}
    cache = summary.get("cache") or {}
    timing = summary.get("timing") or {}
    input_files = summary.get("input_files") or {}
    by_ext = input_files.get("by_extension") or {}
    failed_files = input_files.get("failed_files") or []
    file_warnings = summary.get("file_warnings") or []
    lines = [
        "# 知识图谱抽取结果摘要",
        "",
        "## 1. 本次运行概况",
        "",
        f"- 输入文档数量：{summary.get('files_processed', 0)}",
        f"- 本次检测到文件数量：{input_files.get('total', summary.get('files_processed', 0))}",
        f"- 成功处理文件数量：{input_files.get('processed', summary.get('files_processed', 0))}",
        f"- docx 数量：{by_ext.get('docx', 0)}",
        f"- doc 数量：{by_ext.get('doc', 0)}",
        f"- pdf 数量：{by_ext.get('pdf', 0)}",
        f"- txt 数量：{by_ext.get('txt', 0)}",
        f"- 实体数量：{summary.get('entity_count', count_csv(OUT / 'entities.csv'))}",
        f"- 关系数量：{summary.get('relation_count', count_csv(OUT / 'triples.csv'))}",
        f"- 表格三元组数量：{summary.get('table_triple_count', count_csv(OUT / 'table_triples.csv'))}",
        f"- 总耗时：{summary.get('duration_seconds', '')} 秒",
        f"- 是否启用缓存：{cache.get('enabled', True)}",
        f"- 缓存命中率：{cache.get('hit_rate', 0)}",
        f"- Prompt 版本：{summary.get('prompt_version', 'gt_constrained_v1')}",
        f"- 运行模式：{summary.get('profile', 'acceptance')}",
        "",
        "## 2. 运行配置",
        "",
        f"- profile：{summary.get('profile', 'acceptance')}",
        f"- prompt_version：{summary.get('prompt_version', 'gt_constrained_v1')}",
        f"- model：{summary.get('model', '')}",
        f"- temperature：{summary.get('temperature', 0)}",
        f"- random_seed：{summary.get('random_seed', 42)}",
        f"- llm_concurrency：{(summary.get('speed') or {}).get('llm_concurrency', 1)}",
        f"- cache_enabled：{cache.get('enabled', True)}",
        "",
        "## 3. 结果一致性指纹",
        "",
        f"- entities_hash：{fp.get('entities_hash', '')}",
        f"- triples_hash：{fp.get('triples_hash', '')}",
        f"- table_triples_hash：{fp.get('table_triples_hash', '')}",
        f"- kg_hash：{fp.get('kg_hash', '')}",
        "",
        "以上 hash 用于确认结果文件是否被改变。同一输入、同一配置下，核心图谱结果应保持一致。",
        "",
        "## 4. 输出文件说明",
        "",
        "- entities.csv：实体结果；",
        "- triples.csv：三元组关系结果；",
        "- table_triples.csv：表格相关三元组；",
        "- kg.json：程序可读图谱；",
        "- run_summary.json：运行统计和配置。",
        "",
        "## 5. 查看建议",
        "",
        "先看本报告，再看 triples.csv。",
    ]
    if failed_files or file_warnings:
        lines.extend(["", "## 6. 失败或告警文件", ""])
        if failed_files:
            lines.append("### 失败文件")
            for item in failed_files:
                lines.append(f"- {item.get('file', '')}：{item.get('reason', '')}")
            if any(".doc" in str(item.get("file", "")).lower() for item in failed_files):
                lines.append("- 提示：部分 .doc 文件转换失败，未参与抽取。")
        if file_warnings:
            lines.append("")
            lines.append("### 告警文件")
            for item in file_warnings:
                lines.append(f"- {item.get('file', '')}：{item.get('reason', '')}")
    (OUT / "客户查看报告.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("已生成 output/客户查看报告.md")


if __name__ == "__main__":
    main()
