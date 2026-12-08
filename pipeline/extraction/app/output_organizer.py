# -*- coding: utf-8 -*-
from __future__ import annotations

import shutil
from pathlib import Path

from config import DELIVERY_FILES_ORDER, OUTPUT_RENAME_MAP, RAW_MIDDLE_FILES


RAW_RESULTS_FILES = {
    "entities.csv",
    "triples.csv",
    "table_triples.csv",
    "kg.json",
}

MIDDLE_FILES = {
    "extraction_results.json",
    "extraction_results.jsonl",
    "extracted_tables.json",
    "filtered_tables_review.csv",
    "output_fingerprint.json",
}

SAMPLE_REVIEW_FILES = {
    "sample_review_attributes.csv",
    "sample_review_entities.csv",
    "sample_review_review_triples.csv",
    "sample_review_triples.csv",
}


def _safe_move(src: Path, dst: Path) -> None:
    if not src.exists() or src.resolve() == dst.resolve():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.is_dir():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    shutil.move(str(src), str(dst))


def organize_output(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = output_dir / "_原始结果"
    middle_dir = output_dir / "_中间文件"
    sample_dir = output_dir / "_抽样验收"
    uncategorized_dir = middle_dir / "_未分类"

    for src_name, dst_name in OUTPUT_RENAME_MAP.items():
        src = output_dir / src_name
        if not src.exists():
            continue
        dst = output_dir / dst_name
        _safe_move(src, dst)

    for name in RAW_RESULTS_FILES:
        _safe_move(output_dir / name, raw_dir / name)

    for name in MIDDLE_FILES:
        _safe_move(output_dir / name, middle_dir / name)

    for name in SAMPLE_REVIEW_FILES:
        _safe_move(output_dir / name, sample_dir / name)

    # 兼容历史配置，继续处理可能仍在 RAW_MIDDLE_FILES 中定义的文件。
    for legacy_name in RAW_MIDDLE_FILES:
        src = output_dir / legacy_name
        if src.exists():
            _safe_move(src, middle_dir / legacy_name)

    for item in output_dir.iterdir():
        if item.name in DELIVERY_FILES_ORDER:
            continue
        if item.name in {raw_dir.name, middle_dir.name, sample_dir.name}:
            continue
        _safe_move(item, uncategorized_dir / item.name)


def main() -> int:
    organize_output(Path(__file__).resolve().parents[1] / "output")
    print("output 整理完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
