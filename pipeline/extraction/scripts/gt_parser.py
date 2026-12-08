# -*- coding: utf-8 -*-
"""Ground Truth Excel 解析器。

当前人工标注 Excel 已确认为统一 8 列三元组扩展表：
第 2 列为 subject，第 4 列为 predicate，第 6 列为 object。
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Iterable
from zipfile import ZipFile

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover - 无依赖时使用标准库只读兜底
    load_workbook = None

GT_FIELDNAMES = [
    "subject",
    "predicate",
    "object",
    "subject_type",
    "subject_attrs",
    "object_type",
    "object_attrs",
    "project",
    "source_file",
    "source_sheet",
    "source_row",
]

STANDARD_HEADER_ALIASES = {
    "subject_type": {"实体A", "本体A"},
    "subject": {"实例"},
    "subject_attrs": {"属性"},
    "predicate": {"关系"},
    "object_type": {"实体B", "本体B"},
    "object": {"实例"},
    "object_attrs": {"属性"},
    "project": {"项目", "题目", "项目名称"},
}

OUTPUT_NAME_BY_FILE_KEYWORD = {
    "地层矿产": "地层矿产_gt.csv",
    "侵入岩": "侵入岩_gt.csv",
    "构造": "构造物化探_gt.csv",
    "火山岩变质岩": "火山岩变质岩_gt.csv",
}


def cell_text(value: Any) -> str:
    """单元格文本归一化：None 转空字符串，其余 strip。"""
    return "" if value is None else str(value).strip()


def list_gt_excel_files(gt_dir: Path) -> list[Path]:
    """列出 GT 目录中的 Excel 文件，跳过 Office 临时文件。"""
    return sorted(
        path
        for path in gt_dir.iterdir()
        if path.is_file() and path.suffix.lower() == ".xlsx" and not path.name.startswith("~$")
    )


def output_name_for_source(source_file: str) -> str:
    """按文件名映射为验收期望的解析结果文件名。"""
    for keyword, output_name in OUTPUT_NAME_BY_FILE_KEYWORD.items():
        if keyword in source_file:
            return output_name
    return f"{Path(source_file).stem}_gt.csv"


XLSX_NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pkgrel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def _xml_name(ns_key: str, tag: str) -> str:
    return f"{{{XLSX_NS[ns_key]}}}{tag}"


def _column_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha())
    idx = 0
    for ch in letters:
        idx = idx * 26 + ord(ch.upper()) - 64
    return idx


def _row_index(cell_ref: str) -> int:
    match = re.search(r"(\d+)$", cell_ref)
    return int(match.group(1)) if match else 0


def _read_shared_strings(zf: ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    values: list[str] = []
    for si in root.findall(_xml_name("main", "si")):
        values.append("".join((node.text or "") for node in si.iter(_xml_name("main", "t"))))
    return values


def _sheet_targets(zf: ZipFile) -> list[tuple[str, str]]:
    wb = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map = {
        rel.attrib["Id"]: rel.attrib["Target"]
        for rel in rels.findall(_xml_name("pkgrel", "Relationship"))
    }
    out: list[tuple[str, str]] = []
    sheets_el = wb.find(_xml_name("main", "sheets"))
    if sheets_el is None:
        return out
    for sheet in sheets_el.findall(_xml_name("main", "sheet")):
        name = sheet.attrib["name"]
        rid = sheet.attrib[f"{{{XLSX_NS['rel']}}}id"]
        target = rel_map[rid]
        if target.startswith("worksheets/"):
            target = "xl/" + target
        else:
            target = target.lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
        out.append((name, target))
    return out


def _xlsx_cell_text(cell: Any, shared: list[str]) -> str:
    cell_type = cell.attrib.get("t")
    if cell_type == "s":
        value = cell.find(_xml_name("main", "v"))
        if value is None or value.text is None:
            return ""
        idx = int(value.text)
        return cell_text(shared[idx] if idx < len(shared) else "")
    if cell_type == "inlineStr":
        return cell_text("".join((node.text or "") for node in cell.iter(_xml_name("main", "t"))))
    value = cell.find(_xml_name("main", "v"))
    return cell_text(value.text if value is not None else "")


def _parse_range_anchor(ref: str) -> tuple[int, int]:
    first = ref.split(":", 1)[0]
    return _row_index(first), _column_index(first)


def _range_bounds(ref: str) -> tuple[int, int, int, int]:
    start, _, end = ref.partition(":")
    end = end or start
    return _row_index(start), _column_index(start), _row_index(end), _column_index(end)


def _load_xlsx_sheets(path: Path) -> list[dict[str, Any]]:
    """标准库 XLSX 只读兜底，覆盖本项目 GT 解析和 inspect 所需字段。"""
    sheets: list[dict[str, Any]] = []
    with ZipFile(path) as zf:
        shared = _read_shared_strings(zf)
        for sheet_name, target in _sheet_targets(zf):
            root = ET.fromstring(zf.read(target))
            dim_el = root.find(_xml_name("main", "dimension"))
            dimension = dim_el.attrib.get("ref", "A1") if dim_el is not None else "A1"
            grid: dict[tuple[int, int], str] = {}
            max_row = 0
            max_col = 0
            sheet_data = root.find(_xml_name("main", "sheetData"))
            if sheet_data is not None:
                for row in sheet_data.findall(_xml_name("main", "row")):
                    row_idx = int(row.attrib.get("r", "0"))
                    max_row = max(max_row, row_idx)
                    for cell in row.findall(_xml_name("main", "c")):
                        ref = cell.attrib.get("r", "")
                        col_idx = _column_index(ref)
                        max_col = max(max_col, col_idx)
                        grid[(row_idx, col_idx)] = _xlsx_cell_text(cell, shared)

            merges_el = root.find(_xml_name("main", "mergeCells"))
            merges = [] if merges_el is None else [mc.attrib["ref"] for mc in merges_el.findall(_xml_name("main", "mergeCell"))]
            for merge_ref in merges:
                anchor_row, anchor_col = _parse_range_anchor(merge_ref)
                anchor_value = grid.get((anchor_row, anchor_col), "")
                min_row, min_col, max_merge_row, max_merge_col = _range_bounds(merge_ref)
                for row_idx in range(min_row, max_merge_row + 1):
                    for col_idx in range(min_col, max_merge_col + 1):
                        grid.setdefault((row_idx, col_idx), anchor_value)

            sheets.append(
                {
                    "sheet_name": sheet_name,
                    "used_range": dimension,
                    "max_row": max_row,
                    "max_col": max(max_col, 8),
                    "grid": grid,
                    "merged_cells": merges,
                }
            )
    return sheets


def _fallback_row_values(sheet: dict[str, Any], row: int, width: int) -> list[str]:
    grid = sheet["grid"]
    return [cell_text(grid.get((row, col), "")) for col in range(1, width + 1)]


def _fallback_is_empty_sheet(sheet: dict[str, Any]) -> bool:
    return not any(cell_text(value) for value in sheet["grid"].values())


def _empty_file_summary() -> dict[str, Any]:
    return {
        "valid_sheets": 0,
        "parsed_triples": 0,
        "skipped_empty_rows": 0,
        "skipped_incomplete_rows": 0,
        "predicate_counts": {},
        "subject_type_counts": {},
        "object_type_counts": {},
    }


def _finalize_file_summary(
    triples: list[dict[str, Any]],
    summary: dict[str, Any],
    predicate_counts: Counter[str],
    subject_type_counts: Counter[str],
    object_type_counts: Counter[str],
) -> dict[str, Any]:
    summary["parsed_triples"] = len(triples)
    summary["predicate_counts"] = dict(sorted(predicate_counts.items()))
    summary["subject_type_counts"] = dict(sorted(subject_type_counts.items()))
    summary["object_type_counts"] = dict(sorted(object_type_counts.items()))
    return summary


def _parse_rows_from_sheet(
    *,
    path: Path,
    sheet_name: str,
    max_row: int,
    row_reader: Any,
    summary: dict[str, Any],
    triples: list[dict[str, Any]],
    predicate_counts: Counter[str],
    subject_type_counts: Counter[str],
    object_type_counts: Counter[str],
) -> None:
    summary["valid_sheets"] += 1
    for row_idx in range(2, max_row + 1):
        row = row_reader(row_idx, 8)
        if not any(row):
            summary["skipped_empty_rows"] += 1
            continue

        subject = row[1]
        predicate = row[3]
        obj = row[5]
        if not subject or not predicate or not obj:
            summary["skipped_incomplete_rows"] += 1
            continue

        record = {
            "subject": subject,
            "predicate": predicate,
            "object": obj,
            "subject_type": row[0],
            "subject_attrs": row[2],
            "object_type": row[4],
            "object_attrs": row[6],
            "project": row[7],
            "source_file": path.name,
            "source_sheet": sheet_name,
            "source_row": row_idx,
        }
        triples.append(record)
        predicate_counts[predicate] += 1
        subject_type_counts[row[0]] += 1
        object_type_counts[row[4]] += 1


def _merged_value_map(ws: Any) -> dict[tuple[int, int], tuple[int, int]]:
    """将合并单元格非左上角坐标映射到左上角坐标。"""
    mapping: dict[tuple[int, int], tuple[int, int]] = {}
    for merged_range in ws.merged_cells.ranges:
        anchor = (merged_range.min_row, merged_range.min_col)
        for row in range(merged_range.min_row, merged_range.max_row + 1):
            for col in range(merged_range.min_col, merged_range.max_col + 1):
                if (row, col) != anchor:
                    mapping[(row, col)] = anchor
    return mapping


def _cell_text_with_merged(ws: Any, row: int, col: int, merged_map: dict[tuple[int, int], tuple[int, int]]) -> str:
    anchor = merged_map.get((row, col), (row, col))
    return cell_text(ws.cell(row=anchor[0], column=anchor[1]).value)


def _row_values(ws: Any, row: int, width: int, merged_map: dict[tuple[int, int], tuple[int, int]]) -> list[str]:
    return [_cell_text_with_merged(ws, row, col, merged_map) for col in range(1, width + 1)]


def is_empty_sheet(ws: Any) -> bool:
    """判断 sheet 是否为空。"""
    for row in ws.iter_rows():
        for cell in row:
            if cell_text(cell.value):
                return False
    return True


def is_standard_gt_header(header: Iterable[str]) -> bool:
    """判断首行是否疑似标准 8 列 GT 表头。"""
    values = list(header)
    if len(values) < 8:
        return False
    return (
        values[0] in STANDARD_HEADER_ALIASES["subject_type"]
        and values[1] in STANDARD_HEADER_ALIASES["subject"]
        and values[2] in STANDARD_HEADER_ALIASES["subject_attrs"]
        and values[3] in STANDARD_HEADER_ALIASES["predicate"]
        and values[4] in STANDARD_HEADER_ALIASES["object_type"]
        and values[5] in STANDARD_HEADER_ALIASES["object"]
        and values[6] in STANDARD_HEADER_ALIASES["object_attrs"]
        and values[7] in STANDARD_HEADER_ALIASES["project"]
    )


def inspect_workbook(path: Path, preview_rows: int = 5) -> dict[str, Any]:
    """读取工作簿结构摘要，用于 --inspect。"""
    if load_workbook is None:
        sheets = []
        for sheet in _load_xlsx_sheets(path):
            empty = _fallback_is_empty_sheet(sheet)
            width = max(sheet["max_col"], 8)
            header = [] if empty else _fallback_row_values(sheet, 1, min(width, 8))
            rows = []
            if not empty:
                for row_idx in range(1, min(sheet["max_row"], preview_rows) + 1):
                    rows.append(_fallback_row_values(sheet, row_idx, width))
            sheets.append(
                {
                    "sheet_name": sheet["sheet_name"],
                    "used_range": sheet["used_range"],
                    "header": header,
                    "first_rows": rows,
                    "merged_cells_count": len(sheet["merged_cells"]),
                    "merged_cells": sheet["merged_cells"],
                    "is_standard_gt_table": is_standard_gt_header(header),
                    "is_empty_sheet": empty,
                }
            )
        return {"source_file": path.name, "sheets": sheets}

    wb = load_workbook(path, read_only=False, data_only=True)
    try:
        sheets = []
        for ws in wb.worksheets:
            merged_map = _merged_value_map(ws)
            width = max(ws.max_column, 8)
            empty = is_empty_sheet(ws)
            header = [] if empty else _row_values(ws, 1, min(width, 8), merged_map)
            rows = []
            if not empty:
                for row_idx in range(1, min(ws.max_row, preview_rows) + 1):
                    rows.append(_row_values(ws, row_idx, width, merged_map))
            sheets.append(
                {
                    "sheet_name": ws.title,
                    "used_range": ws.calculate_dimension(),
                    "header": header,
                    "first_rows": rows,
                    "merged_cells_count": len(ws.merged_cells.ranges),
                    "merged_cells": [str(rng) for rng in ws.merged_cells.ranges],
                    "is_standard_gt_table": is_standard_gt_header(header),
                    "is_empty_sheet": empty,
                }
            )
        return {"source_file": path.name, "sheets": sheets}
    finally:
        wb.close()


def parse_gt_workbook(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """解析单个 GT Excel，返回三元组列表与文件级摘要。"""
    triples: list[dict[str, Any]] = []
    summary = _empty_file_summary()
    predicate_counts: Counter[str] = Counter()
    subject_type_counts: Counter[str] = Counter()
    object_type_counts: Counter[str] = Counter()

    if load_workbook is None:
        for sheet in _load_xlsx_sheets(path):
            if _fallback_is_empty_sheet(sheet):
                continue

            header = _fallback_row_values(sheet, 1, 8)
            if not is_standard_gt_header(header):
                summary["skipped_incomplete_rows"] += max(sheet["max_row"] - 1, 0)
                continue

            _parse_rows_from_sheet(
                path=path,
                sheet_name=sheet["sheet_name"],
                max_row=sheet["max_row"],
                row_reader=lambda row_idx, width, sheet=sheet: _fallback_row_values(sheet, row_idx, width),
                summary=summary,
                triples=triples,
                predicate_counts=predicate_counts,
                subject_type_counts=subject_type_counts,
                object_type_counts=object_type_counts,
            )
        return triples, _finalize_file_summary(
            triples,
            summary,
            predicate_counts,
            subject_type_counts,
            object_type_counts,
        )

    wb = load_workbook(path, read_only=False, data_only=True)
    try:
        for ws in wb.worksheets:
            if is_empty_sheet(ws):
                continue

            merged_map = _merged_value_map(ws)
            header = _row_values(ws, 1, 8, merged_map)
            if not is_standard_gt_header(header):
                # 非标准 sheet 不猜测结构，按未完成行跳过其数据行。
                summary["skipped_incomplete_rows"] += max(ws.max_row - 1, 0)
                continue

            _parse_rows_from_sheet(
                path=path,
                sheet_name=ws.title,
                max_row=ws.max_row,
                row_reader=lambda row_idx, width, ws=ws, merged_map=merged_map: _row_values(ws, row_idx, width, merged_map),
                summary=summary,
                triples=triples,
                predicate_counts=predicate_counts,
                subject_type_counts=subject_type_counts,
                object_type_counts=object_type_counts,
            )
    finally:
        wb.close()

    return triples, _finalize_file_summary(
        triples,
        summary,
        predicate_counts,
        subject_type_counts,
        object_type_counts,
    )


def parse_gt_dir(gt_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """解析目录下所有 GT Excel。"""
    files = list_gt_excel_files(gt_dir)
    all_triples: list[dict[str, Any]] = []
    triples_by_file: dict[str, list[dict[str, Any]]] = {}
    file_summaries: dict[str, dict[str, Any]] = {}
    global_predicates: Counter[str] = Counter()
    global_subject_types: Counter[str] = Counter()
    global_object_types: Counter[str] = Counter()

    for path in files:
        triples, summary = parse_gt_workbook(path)
        triples_by_file[path.name] = triples
        file_summaries[path.name] = summary
        all_triples.extend(triples)
        global_predicates.update(summary["predicate_counts"])
        global_subject_types.update(summary["subject_type_counts"])
        global_object_types.update(summary["object_type_counts"])

    summary = {
        "total_files": len(files),
        "total_triples": len(all_triples),
        "files": file_summaries,
        "global_predicate_counts": dict(sorted(global_predicates.items())),
        "global_subject_type_counts": dict(sorted(global_subject_types.items())),
        "global_object_type_counts": dict(sorted(global_object_types.items())),
    }
    return all_triples, summary, triples_by_file
