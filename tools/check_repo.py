# -*- coding: utf-8 -*-
"""仓库自检：密钥、结构、语法、JSON、文档链接。

在提交/发布前跑一遍：

    python tools/check_repo.py

任何一项失败都会以非零状态退出，方便直接用于 CI。
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# --------------------------------------------------------------------------- #
# 规则
# --------------------------------------------------------------------------- #

# 真实密钥（占位符 sk-YOUR_… 不会命中：占位符含下划线与大写，且长度/字符集不同）
SECRET_PATTERNS = [
    ("DashScope API Key", re.compile(r"sk-ws-[A-Za-z0-9._\-]{10,}")),
    ("DeepSeek API Key", re.compile(r"sk-[0-9a-f]{32}")),
    # 兜底：sk- 开头且不含占位词（your / xxx / placeholder）的长令牌
    ("未识别的 sk- 令牌", re.compile(r"sk-(?!(?i:your|xxx|placeholder|你的))[A-Za-z0-9._\-]{20,}")),
    ("Tavily API Key", re.compile(r"tvly-[A-Za-z0-9]{20,}")),
    ("GitHub Token", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
]

# 个人绝对路径（<user> 是允许的占位符）
PERSONAL_PATH = re.compile(r"C:\\+Users\\+(?!<user>)[A-Za-z0-9_.\-]{2,}")

FORBIDDEN_FILES = {
    ".env": "本地密钥文件不应提交",
    "neo4j.dump": "数据库转储不应提交",
}

FORBIDDEN_SUFFIXES = {
    ".pyc": "编译产物",
    ".pyo": "编译产物",
    ".mp4": "视频",
    ".safetensors": "模型权重",
    ".onnx": "模型权重",
    ".bin": "模型权重（可能是权重，请人工确认）",
}

REQUIRED_FILES = [
    "README.md",
    "README.en.md",
    "LICENSE",
    "CITATION.cff",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    ".gitignore",
    ".gitattributes",
    "docs/01-项目简介.md",
    "docs/02-系统架构.md",
    "docs/03-知识图谱与数据.md",
    "docs/04-知识抽取流水线.md",
    "docs/05-问答系统.md",
    "docs/06-评测方法与结果.md",
    "docs/07-快速开始.md",
    "docs/08-仓库结构与整理说明.md",
    "docs/09-数据来源与版权.md",
    "docs/10-常见问题.md",
    "docs/11-术语表.md",
    "docs/12-后续规划.md",
    "data/graph/graph_data.json",
    "data/annotation/人工抽取结果.xlsx",
    "data/machine-extraction/result_final.json",
    "eval/toolkit/01_评测方法.md",
    "apps/01-graph-qa-standalone/图谱问答系统.html",
    "apps/02-graph-rag-hybrid/app.py",
    "apps/03-graph-rag-vector/app.py",
    "pipeline/extraction/scripts/run_extract.py",
]

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".idea", ".ipynb_checkpoints"}

results: list[tuple[bool, str, str]] = []


def record(ok: bool, name: str, detail: str = "") -> None:
    results.append((ok, name, detail))


def iter_files() -> list[Path]:
    out: list[Path] = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        out.append(path)
    return out


# --------------------------------------------------------------------------- #
# 各项检查
# --------------------------------------------------------------------------- #


def check_secrets(files: list[Path]) -> None:
    hits: list[str] = []
    for path in files:
        if path.stat().st_size > 5 * 1024 * 1024:
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".faiss", ".xlsx", ".docx", ".owl"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = path.relative_to(ROOT)
        for name, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                hits.append(f"{rel}: 疑似 {name} -> {match.group(0)[:12]}…")
        for match in PERSONAL_PATH.finditer(text):
            hits.append(f"{rel}: 个人绝对路径 -> {match.group(0)}")

    if hits:
        record(False, "密钥与个人路径扫描", "\n    ".join([""] + hits))
    else:
        record(True, "密钥与个人路径扫描", "未发现明文密钥或个人路径")


def check_forbidden(files: list[Path]) -> None:
    bad: list[str] = []
    for path in files:
        rel = path.relative_to(ROOT)
        if path.name in FORBIDDEN_FILES:
            bad.append(f"{rel}: {FORBIDDEN_FILES[path.name]}")
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            bad.append(f"{rel}: {FORBIDDEN_SUFFIXES[path.suffix.lower()]}")
        if path.name == "entity_aliases_auto.json":
            bad.append(f"{rel}: 自动生成的别名候选，不应入库")

    if bad:
        record(False, "禁止文件检查", "\n    ".join([""] + bad))
    else:
        record(True, "禁止文件检查", "无 .env / 模型权重 / 视频 / 编译产物")


def check_required() -> None:
    missing = [name for name in REQUIRED_FILES if not (ROOT / name).exists()]
    if missing:
        record(False, "必需文件检查", "缺少：\n    " + "\n    ".join(missing))
    else:
        record(True, "必需文件检查", f"{len(REQUIRED_FILES)} 个必需文件齐全")


def check_python(files: list[Path]) -> None:
    errors: list[str] = []
    count = 0
    for path in files:
        if path.suffix != ".py":
            continue
        count += 1
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            errors.append(f"{path.relative_to(ROOT)}:{exc.lineno}: {exc.msg}")
    if errors:
        record(False, "Python 语法", "\n    ".join([""] + errors))
    else:
        record(True, "Python 语法", f"{count} 个文件全部可解析")


def check_json(files: list[Path]) -> None:
    errors: list[str] = []
    count = 0
    for path in files:
        suffix = path.suffix.lower()
        if suffix not in {".json", ".ipynb", ".jsonl"}:
            continue
        count += 1
        try:
            text = path.read_text(encoding="utf-8")
            if suffix == ".jsonl":
                for lineno, line in enumerate(text.splitlines(), 1):
                    if line.strip():
                        json.loads(line)
            else:
                json.loads(text)
        except json.JSONDecodeError as exc:
            errors.append(f"{path.relative_to(ROOT)}:{exc.lineno}: {exc.msg}")
    if errors:
        record(False, "JSON / Notebook 合法性", "\n    ".join([""] + errors[:20]))
    else:
        record(True, "JSON / Notebook 合法性", f"{count} 个 JSON 类文件全部合法")


LINK_RE = re.compile(r"\]\(([^)\s]+?)(?:\s+\"[^\"]*\")?\)")


def check_links(files: list[Path]) -> None:
    broken: list[str] = []
    checked = 0
    for path in files:
        if path.suffix.lower() != ".md":
            continue
        text = path.read_text(encoding="utf-8")
        for target in LINK_RE.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            clean = target.split("#", 1)[0].strip()
            if not clean:
                continue
            checked += 1
            resolved = (path.parent / clean).resolve()
            if not resolved.exists():
                broken.append(f"{path.relative_to(ROOT)} -> {target}")
    if broken:
        record(False, "文档相对链接", "\n    ".join([""] + broken[:40]))
    else:
        record(True, "文档相对链接", f"检查 {checked} 条相对链接，全部有效")


def check_placeholders() -> None:
    """抽取流水线需要 input/ output/ 目录存在但为空。"""
    problems = []
    for rel in ["pipeline/extraction/input", "pipeline/extraction/output", "pipeline/extraction/logs"]:
        path = ROOT / rel
        if not path.exists():
            problems.append(f"缺少目录 {rel}")
    if problems:
        record(False, "目录占位符", "\n    ".join([""] + problems))
    else:
        record(True, "目录占位符", "input / output / logs 目录存在")


def check_size() -> None:
    total = 0
    biggest: list[tuple[int, Path]] = []
    for path in iter_files():
        size = path.stat().st_size
        total += size
        biggest.append((size, path))
    biggest.sort(reverse=True)

    # GitHub 单文件硬限制 100 MB，软警告 50 MB
    oversize = [(s, p) for s, p in biggest if s > 50 * 1024 * 1024]
    if oversize:
        detail = "\n    ".join(f"{p.relative_to(ROOT)}: {s / 1048576:.1f} MB" for s, p in oversize)
        record(False, "文件体积", "超过 50 MB 的文件：\n    " + detail)
    else:
        top = "、".join(f"{p.name}({s / 1048576:.1f}MB)" for s, p in biggest[:3])
        record(True, "文件体积", f"总计 {total / 1048576:.1f} MB；最大：{top}")


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #


def main() -> int:
    parser = argparse.ArgumentParser(description="仓库自检")
    parser.add_argument("--quiet", action="store_true", help="只输出失败项")
    args = parser.parse_args()

    files = iter_files()
    print(f"仓库根目录: {ROOT}")
    print(f"待检查文件: {len(files)}\n")

    check_secrets(files)
    check_forbidden(files)
    check_required()
    check_python(files)
    check_json(files)
    check_links(files)
    check_placeholders()
    check_size()

    failed = 0
    for ok, name, detail in results:
        if ok:
            if not args.quiet:
                print(f"[ OK ] {name}: {detail}")
        else:
            failed += 1
            print(f"[FAIL] {name}")
            if detail:
                print(f"    {detail}")

    print()
    if failed:
        print(f"自检未通过：{failed} 项失败 / 共 {len(results)} 项")
        return 1
    print(f"自检通过：共 {len(results)} 项全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())