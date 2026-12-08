#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def clear_llm_cache(root: Path) -> dict:
    check_paths = [
        root / "cache" / "llm_cache",
        root / "cache",
        root / "output" / "cache",
        root / ".cache",
        root / "__pycache__",
    ]
    removed_files = 0
    cleared_dirs: list[str] = []
    target = root / "cache" / "llm_cache"

    if target.is_dir():
        for p in target.rglob("*"):
            if p.is_file():
                removed_files += 1
        shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)
        cleared_dirs.append(str(target))

    print("缓存检查目录：")
    for p in check_paths:
        print(f"- {p}: {'存在' if p.exists() else '不存在'}")
    if not cleared_dirs:
        print("缓存目录不存在，无需清理。")
    else:
        print("已清除缓存目录：")
        for c in cleared_dirs:
            print(f"- {c}")
        print(f"删除缓存文件数量：{removed_files}")
    return {"cleared_dirs": cleared_dirs, "removed_files": removed_files}


if __name__ == "__main__":
    clear_llm_cache(ROOT)

