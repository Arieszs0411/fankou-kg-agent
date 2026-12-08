# -*- coding: utf-8 -*-
"""
文本分块与规范化：与 extract_handoff/src/preprocess/text_cleaner.py + batch_extract._split_text 对齐。
表格：按数据行切分为多个子单元，每个子单元保留完整表头。
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List

from io_utils import grid_to_markdown


def normalize_for_match(s: str) -> str:
    """strip + 连续空白压成单空格（与 result_validator 对齐）。"""
    if s is None or not isinstance(s, str):
        return ""
    t = s.strip()
    if not t:
        return ""
    return re.sub(r"\s+", " ", t)


def clean_chunk_text(text: str) -> str:
    """分块前轻量清理。"""
    if not text:
        return ""
    return text.strip()


def split_text(text: str, chunk_size: int = 1500, overlap: int = 200) -> List[str]:
    """约 chunk_size 字窗口、overlap 重叠，尽量在中文句号「。」处截断。"""
    text = clean_chunk_text(text)
    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        if end < len(text):
            last_period = text.rfind("。", start, end)
            if last_period > start + chunk_size // 2:
                end = last_period + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end - overlap
    return chunks


def split_table_block_into_units(
    block: Dict[str, Any],
    max_data_rows: int,
) -> List[Dict[str, Any]]:
    """
    每张表一个抽取单元；若数据行过多则按行切分，每个子块复用同一表头。
    max_data_rows <= 0 时不切分。
    """
    headers = list(block.get("headers") or [])
    rows = list(block.get("rows") or [])
    if max_data_rows <= 0 or len(rows) <= max_data_rows:
        one = copy.deepcopy(block)
        one.setdefault("warnings", list(block.get("warnings") or []))
        return [one]
    base_sid = str(block.get("source_id", "table"))
    out: List[Dict[str, Any]] = []
    part = 0
    for start in range(0, len(rows), max_data_rows):
        chunk_rows = rows[start : start + max_data_rows]
        sub = copy.deepcopy(block)
        sub["rows"] = chunk_rows
        sub["raw_markdown"] = grid_to_markdown(headers, chunk_rows)
        sub["source_id"] = f"{base_sid}:part{part}"
        sub["warnings"] = list(block.get("warnings") or [])
        out.append(sub)
        part += 1
    return out
