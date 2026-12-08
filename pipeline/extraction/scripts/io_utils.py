# -*- coding: utf-8 -*-
"""输入读取与表格抽取工具。"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CELL_WARN_LEN = 200
SUPPORTED_EXTENSIONS = {".docx", ".doc", ".pdf", ".txt"}
IGNORED_SUFFIXES = {".tmp", ".bak"}


@dataclass
class ScanStats:
    total: int
    by_extension: Dict[str, int]
    processed: int
    failed: int
    failed_files: List[Dict[str, str]]


def list_document_files(input_dir: Path) -> List[Path]:
    """列出可读文档；支持目录非递归扫描，也支持直接传入单个文件。"""
    files, _ = scan_document_files(input_dir)
    return files


def scan_document_files(input_dir: Path) -> Tuple[List[Path], ScanStats]:
    files: List[Path] = []
    by_ext = {"docx": 0, "doc": 0, "pdf": 0, "txt": 0}
    failed_files: List[Dict[str, str]] = []
    if input_dir.is_file():
        p = input_dir
        if _is_supported_file(p):
            files.append(p)
            by_ext[p.suffix.lower().lstrip(".")] += 1
        return files, ScanStats(total=len(files), by_extension=by_ext, processed=0, failed=0, failed_files=failed_files)
    if not input_dir.is_dir():
        return files, ScanStats(total=0, by_extension=by_ext, processed=0, failed=0, failed_files=failed_files)
    for p in sorted(input_dir.iterdir()):
        if _is_supported_file(p):
            files.append(p)
            by_ext[p.suffix.lower().lstrip(".")] += 1
    return files, ScanStats(total=len(files), by_extension=by_ext, processed=0, failed=0, failed_files=failed_files)


def _is_supported_file(path: Path) -> bool:
    if not path.is_file():
        return False
    name = path.name.lower()
    if name.startswith("~$"):
        return False
    if path.suffix.lower() in IGNORED_SUFFIXES:
        return False
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return False
    try:
        if path.stat().st_size <= 0:
            return False
    except OSError:
        return False
    return True


def read_document_text(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".pdf":
        return _read_pdf(path)
    if suf == ".doc":
        converted = _convert_doc_to_docx(path)
        return _read_docx(converted)
    if suf == ".docx":
        return _read_docx(path)
    if suf == ".txt":
        return _read_utf8(path)
    return ""


def _read_utf8(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def _read_pdf(path: Path) -> str:
    try:
        import pdfplumber
    except ImportError:
        raise RuntimeError("读取 PDF 需要安装 pdfplumber：pip install pdfplumber") from None

    texts: List[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            t = page.extract_text()
            if t:
                texts.append(t)
    return "\n".join(texts)


def _read_docx(path: Path) -> str:
    try:
        from docx import Document
    except ImportError:
        raise RuntimeError("读取 DOCX 需要安装 python-docx：pip install python-docx") from None

    doc = Document(str(path))
    return "\n".join(p.text for p in doc.paragraphs)


def ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def _normalize_grid(grid: List[List[Any]]) -> Tuple[List[List[str]], List[str]]:
    """将原始表格规范为等宽字符串矩阵，并收集超长单元格告警。"""
    warnings: List[str] = []
    if not grid:
        return [], warnings
    out: List[List[str]] = []
    for ri, row in enumerate(grid):
        if row is None:
            row = []
        r = [("" if c is None else str(c).strip()) for c in row]
        for ci, cell in enumerate(r):
            if len(cell) > CELL_WARN_LEN:
                warnings.append(
                    f"row={ri} col={ci} len={len(cell)} exceeds {CELL_WARN_LEN}"
                )
        out.append(r)
    mc = max((len(r) for r in out), default=0)
    for r in out:
        while len(r) < mc:
            r.append("")
    return out, warnings


def _split_headers_rows(grid: List[List[str]]) -> Tuple[List[str], List[List[str]]]:
    """第一行作为表头（即使全空也保留），其余为数据行。"""
    if not grid:
        return [], []
    return list(grid[0]), [list(r) for r in grid[1:]]


def grid_to_markdown(headers: List[str], rows: List[List[str]]) -> str:
    if not headers and not rows:
        return ""
    cols = len(headers) if headers else (max((len(r) for r in rows), default=0))
    if not headers:
        headers = [""] * cols
    lines: List[str] = []
    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    for r in rows:
        rr = list(r)
        while len(rr) < len(headers):
            rr.append("")
        lines.append("| " + " | ".join(rr[: len(headers)]) + " |")
    return "\n".join(lines)


def _pdf_words_context(
    page: Any, bbox: Optional[Tuple[float, float, float, float]], max_chars: int = 400
) -> Tuple[str, str]:
    """根据表格 bbox 从页面词框中取上下方近似上下文。"""
    if bbox is None:
        return "", ""
    try:
        words = page.extract_words() or []
    except Exception:
        return "", ""
    x0, top, x1, bottom = bbox
    above = [w for w in words if float(w.get("bottom", 0)) <= float(top)]
    below = [w for w in words if float(w.get("top", 0)) >= float(bottom)]

    def _join_sorted(ws: List[dict], reverse: bool) -> str:
        ws = sorted(ws, key=lambda w: (-float(w["top"]), float(w["x0"])))
        if reverse:
            ws = sorted(ws, key=lambda w: (float(w["top"]), float(w["x0"])))
        parts: List[str] = []
        n = 0
        for w in ws:
            t = (w.get("text") or "").strip()
            if not t:
                continue
            parts.append(t)
            n += len(t) + 1
            if n >= max_chars:
                break
        return " ".join(parts)

    before = _join_sorted(above, reverse=True)
    after = _join_sorted(below, reverse=False)
    if len(before) > max_chars:
        before = before[-max_chars:]
    if len(after) > max_chars:
        after = after[:max_chars]
    return before, after


def extract_tables_from_pdf(
    path: Path,
    *,
    source_file: Optional[str] = None,
    min_rows: int = 2,
    min_cols: int = 2,
) -> List[Dict[str, Any]]:
    """
    使用 pdfplumber 的 find_tables / extract 抽取表格。
    若结构化检测失败，可回退 extract_tables；仍失败时无表。
    # TODO: PDF 表格提取失败时，可增加基于纯文本/线条的 text strategy fallback。
    """
    try:
        import pdfplumber
    except ImportError:
        raise RuntimeError("读取 PDF 需要安装 pdfplumber：pip install pdfplumber") from None

    fname = source_file or path.name
    blocks: List[Dict[str, Any]] = []
    with pdfplumber.open(str(path)) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            table_objs: List[Any] = []
            try:
                table_objs = list(page.find_tables() or [])
            except Exception:
                table_objs = []

            if not table_objs:
                try:
                    raw_grids = page.extract_tables() or []
                except Exception:
                    raw_grids = []
                for ti, grid in enumerate(raw_grids):
                    _append_pdf_table_block(
                        blocks,
                        fname,
                        page_idx,
                        ti,
                        grid,
                        caption="",
                        context_before="",
                        context_after="",
                        min_rows=min_rows,
                        min_cols=min_cols,
                    )
                continue

            for ti, tobj in enumerate(table_objs):
                try:
                    grid = tobj.extract()
                except Exception:
                    grid = None
                bbox = getattr(tobj, "bbox", None)
                cap = ""
                cb, ca = _pdf_words_context(page, bbox)
                _append_pdf_table_block(
                    blocks,
                    fname,
                    page_idx,
                    ti,
                    grid,
                    caption=cap,
                    context_before=cb,
                    context_after=ca,
                    min_rows=min_rows,
                    min_cols=min_cols,
                )
    return blocks


def _append_pdf_table_block(
    blocks: List[Dict[str, Any]],
    fname: str,
    page_idx: int,
    ti: int,
    grid: Any,
    *,
    caption: str,
    context_before: str,
    context_after: str,
    min_rows: int,
    min_cols: int,
) -> None:
    if not grid:
        return
    norm, warns = _normalize_grid(grid)
    if not norm:
        return
    if len(norm) < min_rows or max((len(r) for r in norm), default=0) < min_cols:
        return
    headers, rows = _split_headers_rows(norm)
    if max(len(headers), max((len(r) for r in rows), default=0)) < min_cols:
        return
    if not rows:
        return
    sid = f"{fname}:p{page_idx}:t{ti}"
    md = grid_to_markdown(headers, rows)
    blocks.append(
        {
            "source_file": fname,
            "source_page": page_idx,
            "table_index": ti,
            "source_id": sid,
            "caption": caption,
            "context_before": context_before,
            "context_after": context_after,
            "headers": headers,
            "rows": rows,
            "raw_markdown": md,
            "warnings": warns,
        }
    )


def _iter_docx_blocks(doc: Any) -> List[Tuple[str, Any]]:
    from docx.document import Document
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    if not isinstance(doc, Document):
        return []
    out: List[Tuple[str, Any]] = []
    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            out.append(("p", Paragraph(child, doc)))
        elif isinstance(child, CT_Tbl):
            out.append(("t", Table(child, doc)))
    return out


def _docx_table_to_grid(table: Any) -> List[List[str]]:
    grid: List[List[str]] = []
    for row in table.rows:
        grid.append(
            [
                (cell.text or "").replace("\n", " ").strip()
                for cell in row.cells
            ]
        )
    return grid


def extract_tables_from_docx(
    path: Path,
    *,
    source_file: Optional[str] = None,
    min_rows: int = 2,
    min_cols: int = 2,
) -> List[Dict[str, Any]]:
    try:
        from docx import Document
    except ImportError:
        raise RuntimeError("读取 DOCX 需要安装 python-docx：pip install python-docx") from None

    fname = source_file or path.name
    doc = Document(str(path))
    items = _iter_docx_blocks(doc)
    blocks: List[Dict[str, Any]] = []
    ti = 0
    for i, (kind, obj) in enumerate(items):
        if kind != "t":
            continue
        prev_ps: List[str] = []
        j = i - 1
        while j >= 0 and len(prev_ps) < 6:
            if items[j][0] != "p":
                break
            t = items[j][1].text.strip()
            if t:
                prev_ps.insert(0, t)
            j -= 1
        next_ps: List[str] = []
        j = i + 1
        while j < len(items) and len(next_ps) < 4:
            if items[j][0] != "p":
                break
            t = items[j][1].text.strip()
            if t:
                next_ps.append(t)
            j += 1
        caption = prev_ps[-1] if prev_ps and len(prev_ps[-1]) < 120 else ""
        context_before = "\n".join(prev_ps[:-1] if caption else prev_ps[-3:])
        if not context_before and prev_ps:
            context_before = "\n".join(prev_ps[:2])
        context_after = "\n".join(next_ps[:3])
        grid = _docx_table_to_grid(obj)
        norm, warns = _normalize_grid(grid)
        if not norm:
            ti += 1
            continue
        if len(norm) < min_rows or max((len(r) for r in norm), default=0) < min_cols:
            ti += 1
            continue
        headers, rows = _split_headers_rows(norm)
        if max(len(headers), max((len(r) for r in rows), default=0)) < min_cols:
            ti += 1
            continue
        if not rows:
            ti += 1
            continue
        sid = f"{fname}:t{ti}"
        md = grid_to_markdown(headers, rows)
        blocks.append(
            {
                "source_file": fname,
                "source_page": 0,
                "table_index": ti,
                "source_id": sid,
                "caption": caption,
                "context_before": context_before,
                "context_after": context_after,
                "headers": headers,
                "rows": rows,
                "raw_markdown": md,
                "warnings": warns,
            }
        )
        ti += 1
    if not blocks:
        blocks.extend(_extract_pseudo_tables_from_docx_paragraphs(doc, fname))
    return blocks


def _extract_pseudo_tables_from_docx_paragraphs(doc: Any, fname: str) -> List[Dict[str, Any]]:
    """旧版 .doc 转换后可能没有 Word 表格，按段落构造轻量伪表兜底。"""
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    if not paragraphs:
        return []

    rows: List[List[str]] = []
    current_unit = ""
    intrusion_context = ""
    for text in paragraphs:
        if "组" in text and len(text) < 80:
            current_unit = text
        if "侵入" in text and len(text) < 80:
            intrusion_context = text.strip("─ ")
        m = re.match(r"^(\d+)[．.]\s*(.+)", text)
        if m:
            lithology = m.group(2).strip()
            if lithology:
                rows.append([current_unit or "剖面地层", lithology, "", intrusion_context])
            continue
        if any(k in text for k in ["岩性为", "厚度", "锆石年龄", "碎屑锆石年龄", "岩浆锆石年龄"]):
            subject = current_unit or (text.split("，", 1)[0][:30] if text else "段落地质对象")
            rows.append([subject, text[:120], "", intrusion_context])

    if not rows:
        return []
    rows = rows[:80]
    headers = ["地层单元", "岩性", "厚度", "侵入关系"]
    return [
        {
            "source_file": fname,
            "source_page": 0,
            "table_index": 0,
            "source_id": f"{fname}:pseudo_t0",
            "caption": "段落伪表：地层岩性与侵入关系候选",
            "context_before": "旧版 DOC 转换后无结构化 Word 表格，按段落生成表格候选。",
            "context_after": "",
            "headers": headers,
            "rows": rows,
            "raw_markdown": grid_to_markdown(headers, rows),
            "warnings": ["pseudo_table_from_paragraphs"],
        }
    ]


def extract_tables_for_path(
    path: Path,
    *,
    min_rows: int = 2,
    min_cols: int = 2,
) -> List[Dict[str, Any]]:
    """按后缀分派 PDF / DOCX 表格抽取；其它类型返回空列表。"""
    suf = path.suffix.lower()
    if suf == ".pdf":
        return extract_tables_from_pdf(
            path, source_file=path.name, min_rows=min_rows, min_cols=min_cols
        )
    if suf == ".doc":
        converted = _convert_doc_to_docx(path)
        return extract_tables_from_docx(
            converted, source_file=path.name, min_rows=min_rows, min_cols=min_cols
        )
    if suf == ".docx":
        return extract_tables_from_docx(
            path, source_file=path.name, min_rows=min_rows, min_cols=min_cols
        )
    return []


def _convert_doc_to_docx(path: Path) -> Path:
    out_dir = Path(tempfile.gettempdir()) / "delivery_converted_docs"
    configured = Path.cwd() / "output" / "_中间文件" / "converted_docs"
    env_value = os.environ.get("DOC_CONVERT_DIR", "").strip()
    if env_value:
        out_dir = Path(env_value)
    elif configured.exists() or configured.parent.exists():
        out_dir = configured
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{path.stem}.docx"
    if target.exists() and target.stat().st_mtime >= path.stat().st_mtime:
        return target
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        raise RuntimeError("未找到 LibreOffice/soffice，无法自动转换 .doc，请先另存为 .docx。")
    cmd = [office, "--headless", "--convert-to", "docx", "--outdir", str(out_dir), str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode != 0 or not target.exists():
        stderr = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f".doc 转换失败：{stderr or 'soffice conversion failed'}")
    return target
