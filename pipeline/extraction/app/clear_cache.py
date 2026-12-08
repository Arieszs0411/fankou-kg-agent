#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import shutil
from pathlib import Path

from config import package_root_from_app_file


def main() -> int:
    pkg_root = package_root_from_app_file(Path(__file__))
    target = pkg_root / "cache" / "llm_cache"
    if not target.exists():
        print("缓存目录不存在，无需清理。")
        return 0

    removed_files = 0
    for p in target.rglob("*"):
        if p.is_file():
            removed_files += 1
    shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    print("已清除缓存目录：")
    print(f"- {target}")
    print(f"删除缓存文件数量：{removed_files}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

