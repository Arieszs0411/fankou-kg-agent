# -*- coding: utf-8 -*-
"""把「参考文献/」下的文献信息表（含内嵌图片，单表可达 20 MB）导出为纯文本 CSV。

这样仓库里保留的是可检索、可 diff 的题录元数据，而不是几十 MB 的 xlsx 与图片。
重复行（多张表之间有重叠）按「题目 + 作者」去重。

用法：
    python tools/build_bibliography.py --source "<原始工作区>/参考文献"
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

COLUMNS_CN = [
    ("期刊", "期刊"),
    ("题目", "题目"),
    ("作者", "作者"),
    ("发表时间", "发表时间"),
    ("研究地点", "研究地点"),
    ("研究领域", "研究领域"),
    ("研究内容", "研究内容"),
    ("方法", "方法"),
    ("结论", "结论"),
    ("不足/问题设想", "不足与问题设想"),
    ("备注", "备注"),
    ("补充说明", "补充说明"),
    ("编号（文件名）", "编号（文件名）"),
]

FILE_ORDER = [
    ("凡口中文期刊文献信息表.xlsx", "中文"),
    ("凡口期刊文献信息表1.xlsx", "中文"),
    ("凡口期刊文献信息表2.xlsx", "中文"),
    ("凡口期刊文献信息表3.xlsx", "中文"),
    ("凡口期刊文献信息表4.xlsx", "中文"),
    ("凡口英文期刊文献信息表.xlsx", "英文"),
]

WHITESPACE = re.compile(r"[\s\u3000]+")


def clean(value) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r", "\n")
    text = WHITESPACE.sub(" ", text)
    return text.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", default=str(Path(__file__).resolve().parents[1] / "data" / "bibliography"))
    args = parser.parse_args()

    import openpyxl  # 延迟导入，方便 --help

    source = Path(args.source)
    target = Path(args.target)
    target.mkdir(parents=True, exist_ok=True)

    merged: dict[tuple[str, str], dict[str, str]] = {}
    per_file: dict[str, int] = {}

    for filename, language in FILE_ORDER:
        path = source / filename
        if not path.exists():
            print(f"[MISS] {filename}")
            continue
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = ws.iter_rows(values_only=True)
        header = [clean(c) for c in next(rows)]
        index = {name: header.index(name) for name, _ in COLUMNS_CN if name in header}

        out_path = target / (path.stem + ".csv")
        count = 0
        with out_path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["语种"] + [label for _, label in COLUMNS_CN] + ["来源表"])
            for row in rows:
                record = {"语种": language}
                for name, label in COLUMNS_CN:
                    pos = index.get(name)
                    record[label] = clean(row[pos]) if pos is not None and pos < len(row) else ""
                if not record["题目"]:
                    continue
                record["来源表"] = path.name
                writer.writerow([record["语种"]] + [record[label] for _, label in COLUMNS_CN] + [record["来源表"]])
                count += 1

                key = (record["题目"].lower(), record["作者"].lower())
                existing = merged.get(key)
                if existing is None:
                    record["来源表"] = path.name
                    merged[key] = record
                else:
                    # 合并：空字段用后出现的非空值补齐
                    for field, value in record.items():
                        if not existing.get(field) and value:
                            existing[field] = value
        per_file[filename] = count
        wb.close()
        print(f"[OK] {filename} -> {out_path.name} ({count} 行)")

    merged_path = target / "凡口文献题录_合并.csv"
    with merged_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["序号", "语种"] + [label for _, label in COLUMNS_CN] + ["来源表"])
        for i, record in enumerate(
            sorted(merged.values(), key=lambda r: (r["语种"], r["发表时间"], r["题目"])), 1
        ):
            writer.writerow(
                [i, record["语种"]]
                + [record[label] for _, label in COLUMNS_CN]
                + [record["来源表"]]
            )
    print(f"[OK] 合并 -> {merged_path.name} ({len(merged)} 条去重后记录)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())