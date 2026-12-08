#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import shutil
import json
from pathlib import Path

from config import PACKAGE_NAME, package_root_from_app_file


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _clean_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _copytree(src: Path, dst: Path) -> None:
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns(
            "__pycache__",
            "*.pyc",
            "*.pyo",
            ".git",
            ".pytest_cache",
            ".mypy_cache",
            ".DS_Store",
            "output",
            "cache",
            "logs",
            "dist",
            "eval_output",
            "tests",
            "test*",
            "*tmp*",
        ),
    )


def build_package() -> tuple[Path, Path]:
    project_root = package_root_from_app_file(Path(__file__))
    dist_root = project_root / "dist"
    pkg_root = dist_root / PACKAGE_NAME

    dist_root.mkdir(parents=True, exist_ok=True)
    try:
        _clean_dir(pkg_root)
    except PermissionError:
        # Windows 下若目录被占用，回退到时间戳目录，避免打包失败。
        from datetime import datetime

        pkg_root = dist_root / f"{PACKAGE_NAME}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        _clean_dir(pkg_root)

    # root files (甲方只看这些)
    _write_text(
        pkg_root / "00_先看我_使用说明.txt",
        """【使用方法】
第一步：请将待抽取文档放入 input 文件夹，支持 .docx、.doc、.pdf、.txt 格式。
第二步：双击 01_一键运行.bat。
第三步：等待程序运行完成。
第四步：打开 output 文件夹查看结果。

【推荐查看顺序】
1. 01_客户查看报告.md
2. 02_图谱质量报告.md
3. 03_清洗后实体表.csv
4. 04_清洗后三元组表.csv
5. 05_属性表.csv
6. 07_待人工审核三元组_简易打分表.xlsx

【什么时候用 02_清缓存并重新运行.bat】
更换了输入文档，或者需要完全重新抽取时使用。

【什么时候用 03_只运行后处理.bat】
不想重新调用大模型，只想重新生成清洗结果和报告时使用。

【出错怎么办】
把 logs 文件夹发给技术人员。

07_待人工审核三元组_简易打分表.xlsx 是人工复核表，只需要在最后一列填写 1 或 0：1 表示通过，0 表示不通过或不确定。

【支持的文件格式】
本系统支持以下格式：
1. Word 文档：.docx
2. 旧版 Word 文档：.doc
3. PDF 文档：.pdf
4. 文本文档：.txt

建议优先使用 .docx 或可复制文字的 .pdf。
如果 PDF 是扫描件图片，可能无法直接抽取，需要先进行 OCR 处理。
如果 .doc 文件读取失败，建议在 Word 中另存为 .docx 后重新运行。

【API 在哪里填写】
请打开 app\\config\\config.json，填写 api.api_key（必要时同时检查 api.base_url 和 api.model）。
""",
    )
    _write_text(
        pkg_root / "01_一键运行.bat",
        """@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/5] 检查 Python...
python --version >nul 2>&1
if errorlevel 1 (
  echo 未检测到 Python，请先安装 Python 3.10+ 并勾选“Add Python to PATH”。
  pause
  exit /b 1
)
echo [2/5] 创建目录...
if not exist "output" mkdir output
if not exist "cache\\llm_cache" mkdir cache\\llm_cache
if not exist "logs" mkdir logs
echo [3/5] 检查 input...
set HAS_INPUT=0
for %%f in (input\\*.docx input\\*.doc input\\*.pdf input\\*.txt) do set HAS_INPUT=1
if "%HAS_INPUT%"=="0" (
  echo 未检测到可抽取文档，请将 .docx、.doc、.pdf 或 .txt 文件放入 input 文件夹后重新运行。
  pause
  exit /b 1
)
echo [4/5] 安装依赖...
python -m pip install -r "app\\requirements.txt"
if errorlevel 1 (
  echo 依赖安装失败，请检查网络或 Python 环境。
  pause
  exit /b 1
)
echo [5/5] 开始执行...
echo 正在执行中，请耐心等待（会自动显示处理进度，文档越多耗时越长）...
python "app\\run_all.py"
echo.
echo 运行结束。结果请查看 output 文件夹。
pause
""",
    )
    _write_text(
        pkg_root / "02_清缓存并重新运行.bat",
        """@echo off
chcp 65001 >nul
cd /d "%~dp0"
python "app\\clear_cache.py"
python "app\\run_all.py"
echo.
echo 已完成清缓存并重跑。结果请查看 output 文件夹。
pause
""",
    )
    _write_text(
        pkg_root / "03_只运行后处理.bat",
        """@echo off
chcp 65001 >nul
cd /d "%~dp0"
python "app\\postprocess_runner.py"
echo.
echo 后处理完成。结果请查看 output 文件夹。
pause
""",
    )

    # empty placeholders
    _write_text(pkg_root / "input" / "请把待抽取文档放在这里.txt", "请把待抽取文档放在这里，支持 .docx、.doc、.pdf、.txt。\n")
    _write_text(pkg_root / "output" / "结果会输出到这里.txt", "程序运行完成后，结果会生成在此文件夹。\n")
    (pkg_root / "cache").mkdir(parents=True, exist_ok=True)
    (pkg_root / "logs").mkdir(parents=True, exist_ok=True)

    # app
    (pkg_root / "app").mkdir(parents=True, exist_ok=True)
    for file_name in [
        "run_all.py",
        "clear_cache.py",
        "postprocess_runner.py",
        "config.py",
        "output_organizer.py",
        "requirements.txt",
    ]:
        shutil.copy2(project_root / "app" / file_name, pkg_root / "app" / file_name)

    _copytree(project_root / "scripts", pkg_root / "app" / "core")
    _copytree(project_root / "postprocess", pkg_root / "app" / "postprocess")
    _copytree(project_root / "config", pkg_root / "app" / "config")
    _write_text(
        pkg_root / "app" / "config" / "请在这里填写API信息.txt",
        """请在同目录的 config.json 中填写以下字段：
1) api.api_key（必须）
2) api.base_url（如使用默认可不改）
3) api.model（如使用默认可不改）

修改后直接双击根目录的 01_一键运行.bat 即可。
""",
    )
    cfg_path = pkg_root / "app" / "config" / "config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg.setdefault("extract", {})
        cfg["extract"]["schema_path"] = "app/config/ontology_schema.json"
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    zip_base = dist_root / pkg_root.name
    if (zip_base.with_suffix(".zip")).exists():
        (zip_base.with_suffix(".zip")).unlink()
    zip_path = Path(shutil.make_archive(str(zip_base), "zip", root_dir=dist_root, base_dir=PACKAGE_NAME))
    return pkg_root, zip_path


if __name__ == "__main__":
    package_dir, zip_file = build_package()
    print(f"交付目录：{package_dir}")
    print(f"压缩包：{zip_file}")

