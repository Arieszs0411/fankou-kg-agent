# -*- coding: utf-8 -*-
"""把「25-26 大创」工作区整理成可直接开源到 GitHub 的仓库内容。

设计原则
--------
1. 只读源工作区，绝不修改任何原始文件；
2. 只复制“能公开、有价值、非重复”的内容，并统一放到本仓库对应目录；
3. 复制过程中自动脱敏：API Key、个人绝对路径、Notebook 执行输出；
4. 生成 imports/manifest.json 记录“源路径 -> 目标路径”映射，便于溯源与复核。

用法
----
    python tools/import_from_workspace.py --source "<原始工作区根目录>"

重复执行是安全的（覆盖式复制），但不会删除目标目录中已有的手写文档。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

# --------------------------------------------------------------------------- #
# 脱敏规则
# --------------------------------------------------------------------------- #

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # DashScope / 阿里云百炼的 workspace key，形如 sk-ws-H.xxxx
    (re.compile(r"sk-ws-[A-Za-z0-9._\-]{10,}"), "sk-YOUR_DASHSCOPE_API_KEY"),
    (re.compile(r"sk-[0-9a-fA-F]{24,}"), "sk-YOUR_DEEPSEEK_API_KEY"),
    # 兜底：任何 sk- 开头、足够长的令牌（跳过已替换的占位符）
    (re.compile(r"sk-(?!(?i:your))[A-Za-z0-9._\-]{20,}"), "sk-YOUR_API_KEY"),
    (re.compile(r"tvly-[A-Za-z0-9_\-]{16,}"), "tvly-YOUR_TAVILY_API_KEY"),
    (re.compile(r"C:\\+Users\\+[A-Za-z0-9_.\-]+"), r"C:\\Users\\<user>"),
    (re.compile(r"D:\\+桌面\\+Contest\\+25-26 大创"), "<WORKSPACE>"),
    (re.compile(r"D:\\+dsh\\+大创"), "<WORKSPACE>\\dsh\\大创"),
    (re.compile(r"D:\\+问答系统综合版"), "<WORKSPACE>\\问答系统综合版"),
    (re.compile(r"D:\\+桌面\\+抽取"), "<WORKSPACE>\\抽取"),
    (re.compile(r"D:\\+桌面\\+"), "<WORKSPACE>\\"),
]

TEXT_SUFFIXES = {
    ".py", ".js", ".css", ".html", ".json", ".jsonl", ".md", ".txt",
    ".bat", ".cfg", ".ini", ".yml", ".yaml", ".csv", ".ipynb", ".cff",
}

# 任何位置都不复制的目录 / 文件
SKIP_DIR_NAMES = {
    "__pycache__", ".idea", ".git", ".venv", "venv", "node_modules",
    "dist", "build", ".ipynb_checkpoints", "Release-24.08.0-0",
}

SKIP_FILE_NAMES = {
    ".env", "Thumbs.db", "desktop.ini", "neo4j.dump",
    "Protege.exe", "entity_aliases_auto.json",
}

SKIP_SUFFIXES = {".pyc", ".pyo", ".zip", ".mp4", ".exe", ".dump", ".pt", ".bin", ".onnx", ".safetensors"}


@dataclass
class Plan:
    """一条复制计划。"""

    name: str
    source: str
    target: str
    kind: str = "tree"  # tree | file
    allow_suffixes: set[str] | None = None
    deny_suffixes: set[str] = field(default_factory=set)
    deny_names: set[str] = field(default_factory=set)
    deny_subpaths: tuple[str, ...] = ()
    note: str = ""


MANIFEST: list[dict] = []


def _iter_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        if path.name in SKIP_FILE_NAMES:
            continue
        if any(part in SKIP_DIR_NAMES for part in path.parts):
            continue
        yield path


def sanitize_text(text: str) -> str:
    for pattern, replacement in SECRET_PATTERNS:
        # 用函数替换，避免 replacement 中的反斜杠被当成转义序列
        text = pattern.sub(lambda _m, r=replacement: r, text)
    return text


def sanitize_notebook(raw: str) -> str:
    """清空 Notebook 输出与执行计数，并脱敏源码。"""
    data = json.loads(raw)

    data["cells"] = [
        cell
        for cell in data.get("cells", [])
        if cell.get("cell_type") != "raw"
    ]

    for cell in data.get("cells", []):
        cell["outputs"] = [] if cell.get("cell_type") == "code" else cell.get("outputs", [])
        if cell.get("cell_type") == "code":
            cell["execution_count"] = None
        source = cell.get("source")
        if isinstance(source, list):
            cell["source"] = [sanitize_text(str(line)) for line in source]
        elif isinstance(source, str):
            cell["source"] = sanitize_text(source)

    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def write_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def copy_one(src: Path, dst: Path) -> str:
    """复制并脱敏单个文件；返回状态字符串。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    suffix = src.suffix.lower()

    if suffix == ".ipynb":
        raw = src.read_text(encoding="utf-8", errors="replace")
        write_text(dst, sanitize_notebook(raw))
        return "sanitized-notebook"

    if suffix in TEXT_SUFFIXES:
        raw = src.read_bytes()
        for encoding in ("utf-8", "utf-8-sig", "gbk"):  # bat 可能是 GBK
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:  # pragma: no cover
            shutil.copy2(src, dst)
            return "copied-binary"

        cleaned = sanitize_text(text)
        write_text(dst, cleaned)
        return "sanitized" if cleaned != text else "copied"

    shutil.copy2(src, dst)
    return "copied-binary"


def run_plan(plan: Plan, source_root: Path, target_root: Path) -> None:
    src = source_root / plan.source
    dst = target_root / plan.target

    if not src.exists():
        print(f"  [MISS] {plan.source}")
        return

    count = 0
    if plan.kind == "file":
        status = copy_one(src, dst)
        MANIFEST.append(
            {
                "group": plan.name,
                "source": str(src.relative_to(source_root)),
                "target": str(dst.relative_to(target_root)),
                "status": status,
            }
        )
        print(f"  [FILE] {plan.source} -> {plan.target} ({status})")
        return

    for path in _iter_files(src):
        rel = path.relative_to(src)
        if plan.allow_suffixes is not None and path.suffix.lower() not in plan.allow_suffixes:
            continue
        if path.suffix.lower() in plan.deny_suffixes or path.name in plan.deny_names:
            continue

        # 可移植备份目录不进仓库
        if "backup_before_portable" in str(rel):
            continue

        if plan.deny_subpaths and str(rel).replace("\\", "/").split("/")[0] in plan.deny_subpaths:
            continue

        status = copy_one(path, dst / rel)
        count += 1
        MANIFEST.append(
            {
                "group": plan.name,
                "source": str(path.relative_to(source_root)),
                "target": str((dst / rel).relative_to(target_root)),
                "status": status,
            }
        )

    print(f"  [DIR ] {plan.source} -> {plan.target} ({count} files)")


# --------------------------------------------------------------------------- #
# 复制计划：源工作区 -> 开源仓库
# --------------------------------------------------------------------------- #

PLANS: list[Plan] = [
    # ---------------- 应用 01：纯前端图谱问答 ----------------
    Plan(
        "app-01",
        "图谱问答系统图谱版/图谱问答系统",
        "apps/01-graph-qa-standalone",
        deny_names={"预览.png"},
        note="双击 HTML 即可运行，零后端；config.js 中的 Key 已脱敏",
    ),
    # ---------------- 应用 02：图谱 + 网络（综合版） ----------------
    Plan(
        "app-02",
        "问答系统综合版/问答系统综合版",
        "apps/02-graph-rag-hybrid",
        deny_names={"预览.png"},
        note="Flask + 图谱快照 + Tavily + DeepSeek",
    ),
    # ---------------- 应用 03：图谱 + 向量 + 网络（RAG 版） ----------------
    Plan(
        "app-03",
        "成果交付/问答系统+RAG",
        "apps/03-graph-rag-vector",
        deny_names={"预览.png"},
        deny_subpaths=("models",),
        note="增加 BGE-M3 + FAISS 向量召回；models/ 不随仓库分发",
    ),
    # ---------------- 知识抽取流水线（工程化版） ----------------
    Plan(
        "pipeline-extraction",
        "文献抽取与合并/delivery",
        "pipeline/extraction",
        deny_names={
            "run.log",
            "多宝山知识图谱抽取系统_交付版.zip",
            "实体标准名称表(3).xlsx",
        },
        deny_suffixes={".csv", ".xlsx", ".pdf"},
        deny_subpaths=("cache", "output", "dist", "logs"),
        note="DeepSeek 驱动的文献三元组抽取 + 后处理 + 一致性自检",
    ),
    # ---------------- 抽取样例输出 ----------------
    Plan("sample-extraction-report", "文献抽取与合并/delivery/output/01_客户查看报告.md",
         "data/samples/extraction/01_客户查看报告.md", kind="file"),
    Plan("sample-extraction-quality", "文献抽取与合并/delivery/output/02_图谱质量报告.md",
         "data/samples/extraction/02_图谱质量报告.md", kind="file"),
    Plan("sample-extraction-review", "文献抽取与合并/delivery/output/sample_review_report.md",
         "data/samples/extraction/sample_review_report.md", kind="file"),
    Plan("sample-triples", "文献抽取与合并/delivery/output/04_清洗后三元组表.csv",
         "data/samples/extraction/04_清洗后三元组表.csv", kind="file"),
    Plan("sample-entities", "文献抽取与合并/delivery/output/03_清洗后实体表.csv",
         "data/samples/extraction/03_清洗后实体表.csv", kind="file"),
    # ---------------- 人工抽取（866 条 / 80 篇，机器抽取的范例与基准） ----------------
    Plan("annotation-master", "文献抽取与合并/人工抽取结果.xlsx",
         "data/annotation/人工抽取结果.xlsx", kind="file",
         note="人工抽取总表：866 条三元组，覆盖 80 篇文献"),
    Plan("annotation-batches", "文献抽取与合并/标注", "data/annotation/分篇标注",
         allow_suffixes={".xlsx"},
         note="按论文分表的标注工作簿"),
    # ---------------- 机器抽取输出 ----------------
    Plan("machine-result", "机器抽取/result_final.json",
         "data/machine-extraction/result_final.json", kind="file",
         note="机器抽取原始汇总输出（14,419 条）"),
    Plan("machine-normalized", "机器抽取/triples_final_normalized.xlsx",
         "data/machine-extraction/triples_final_normalized.xlsx", kind="file",
         note="归一清洗后的三元组（含方向校验）"),
    Plan("sample-entity-standard", "文献抽取与合并/抽取数据清洗/实体标准名称表(3).xlsx",
         "data/samples/extraction/实体标准名称表.xlsx", kind="file"),
    Plan("sample-instance-template", "技术路线/实例抽取(构造).xlsx",
         "data/samples/实例抽取模板.xlsx", kind="file"),
    # ---------------- 抽取 Notebook ----------------
    Plan("nb-machine-extraction", "机器抽取", "pipeline/notebooks/machine-extraction",
         allow_suffixes={".ipynb"},
         note="RAG 三元组抽取与文本检索实验 Notebook"),
    Plan("nb-literature-merge", "文献抽取与合并", "pipeline/notebooks/literature-merge",
         allow_suffixes={".ipynb"},
         deny_subpaths=("delivery", "标注", "抽取数据清洗"),
         note="文献合并、模型微调、Neo4j 导入 Notebook"),
    # ---------------- 抽取/清洗脚本（去重后单独存放） ----------------
    Plan("script-clean", "文献抽取与合并/数据清洗.py", "pipeline/scripts/数据清洗.py", kind="file"),
    Plan("script-merge", "文献抽取与合并/文献合并.py", "pipeline/scripts/文献合并.py", kind="file"),
    Plan("script-xlsx2json", "机器抽取/xlsx_to_json.py", "pipeline/scripts/xlsx_to_json.py", kind="file"),
    Plan("script-neo4j", "机器抽取/neo4j数据导入.py", "pipeline/scripts/neo4j数据导入.py", kind="file"),
    Plan("script-triple-clean", "机器抽取/三元组清理.py", "pipeline/scripts/三元组清理.py", kind="file"),
    Plan("script-translation", "机器抽取/translation.py", "pipeline/scripts/translation.py", kind="file"),
    Plan("script-normalization", "机器抽取/normalization.py", "pipeline/scripts/normalization.py", kind="file"),
    Plan("script-standardisation", "机器抽取/standardisation.py", "pipeline/scripts/standardisation.py", kind="file"),
    # 说明：原工作区的「本体/」目录（SCS OWL 与概念树）按需求不纳入本仓库。
    # ---------------- 图谱数据 ----------------
    Plan("graph-json", "问答系统综合版/问答系统综合版/graph_data.json",
         "data/graph/graph_data.json", kind="file"),
    Plan("graph-raw", "问答系统综合版/问答系统综合版/原始数据/result1.json",
         "data/graph/result1.json", kind="file"),
    # ---------------- 评测工具包 ----------------
    Plan("eval-toolkit-doc", "成果交付/大创/评测工具包_更新后/01_评测方法.md",
         "eval/toolkit/01_评测方法.md", kind="file"),
    Plan("eval-toolkit-prompt", "成果交付/大创/评测工具包_更新后/02_基线prompt.txt",
         "eval/toolkit/02_基线prompt.txt", kind="file"),
    Plan("eval-toolkit-model", "成果交付/大创/评测工具包_更新后/03_模型与环境.md",
         "eval/toolkit/03_模型与环境.md", kind="file"),
    Plan("eval-toolkit-readme", "成果交付/大创/评测工具包_更新后/README.md",
         "eval/toolkit/README_原版.md", kind="file"),
    Plan("eval-toolkit-baseline", "成果交付/大创/评测工具包_更新后/baseline_data.py",
         "eval/toolkit/baseline_data.py", kind="file"),
    Plan("eval-toolkit-stats", "成果交付/大创/评测工具包_更新后/kg_stats.py",
         "eval/toolkit/kg_stats.py", kind="file"),
    Plan("eval-toolkit-audit", "成果交付/大创/评测工具包_更新后/kg_audit_repair.py",
         "eval/toolkit/kg_audit_repair.py", kind="file"),
    Plan("eval-toolkit-score", "成果交付/大创/评测工具包_更新后/score.py",
         "eval/toolkit/score.py", kind="file"),
    Plan("eval-toolkit-bank", "成果交付/大创/评测工具包_更新后/凡口矿图谱问答_50题题库.xlsx",
         "eval/toolkit/凡口矿图谱问答_50题题库.xlsx", kind="file"),
    # ---------------- 评测报告 ----------------
    Plan("eval-report-3sys", "成果交付/大创/三系统对比", "eval/reports/三系统对比"),
    Plan("eval-report-4sys", "成果交付/大创/四系统对比", "eval/reports/四系统对比"),
    Plan("eval-report-hybrid", "成果交付/大创/综合版评测_2026-11-21", "eval/reports/综合版评测_2026-11-21",
         deny_subpaths=("method", "question_bank")),
    Plan("eval-report-rag50", "成果交付/问答系统+RAG/评测_50题_2026-11-26", "apps/03-graph-rag-vector/评测_50题_2026-11-26"),
    # 「模型评测/」是 2026-11-21 综合版评测的早期快照，与 eval/reports/综合版评测_2026-11-21 内容重复，不再导入
    # ---------------- 图片素材 ----------------
    Plan("asset-preview-kg", "图谱问答系统图谱版/图谱问答系统/预览.png",
         "assets/preview-01-graph-qa.png", kind="file"),
    Plan("asset-preview-hybrid", "问答系统综合版/问答系统综合版/预览.png",
         "assets/preview-02-hybrid.png", kind="file"),
    Plan("asset-preview-rag", "成果交付/问答系统+RAG/预览.png",
         "assets/preview-03-rag.png", kind="file"),
    Plan("asset-flow", "答辩/流程图.jpg", "assets/workflow.jpg", kind="file"),
]


# --------------------------------------------------------------------------- #
# 补充：从「材料(1).zip」中提取第二批人工标注
# --------------------------------------------------------------------------- #

ANNOTATION_ZIP = "材料(1).zip"
ANNOTATION_PREFIX = "材料/文献抽取/"


def _decode_zip_name(name: str) -> str:
    """压缩包内的中文名被存为 GBK，zipfile 按 cp437 解码，这里还原。"""
    try:
        return name.encode("cp437").decode("gbk")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def run_annotation_zip(source_root: Path, target_root: Path) -> None:
    """把压缩包里的人工标注工作表解出来，补全 data/annotation/分篇标注/第二批/。

    压缩包本身（含 neo4j dump、截图打包）不入库，只取 xlsx 标注表。
    """
    archive = source_root / ANNOTATION_ZIP
    if not archive.exists():
        print(f"[annotation-batch2] 未找到 {ANNOTATION_ZIP}，跳过")
        return

    target_dir = target_root / "data" / "annotation" / "分篇标注" / "第二批"
    target_dir.mkdir(parents=True, exist_ok=True)
    print(f"[annotation-batch2] 从 {ANNOTATION_ZIP} 提取人工标注表")

    written = 0
    skipped: list[str] = []
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = _decode_zip_name(info.filename)
            if info.is_dir() or not name.startswith(ANNOTATION_PREFIX):
                continue
            if not name.lower().endswith(".xlsx"):
                skipped.append(Path(name).name)
                continue
            base = Path(name).name
            for tail in ("(1)", "(2)", "(3)", "（1）", "（2）", "（3）"):
                base = base.replace(tail, "")
            base = base.replace("文献提取", "文献抽取")
            dest = target_dir / base
            dest.write_bytes(zf.read(info))
            MANIFEST.append(
                {
                    "group": "annotation-batch2",
                    "source": f"{ANNOTATION_ZIP}!{name}",
                    "target": dest.relative_to(target_root).as_posix(),
                    "status": "copied-binary",
                }
            )
            written += 1

    message = f"提取 {written} 个标注表 -> data/annotation/分篇标注/第二批/"
    if skipped:
        message += f"；跳过非 xlsx：{', '.join(skipped)}"
    print(f"[annotation-batch2] {message}")


# --------------------------------------------------------------------------- #
# 导入后修补：把研究脚本里的硬编码路径改成仓库内相对路径
# --------------------------------------------------------------------------- #

PATCHES: dict[str, list[tuple[str, str]]] = {
    "pipeline/scripts/xlsx_to_json.py": [
        (r"<WORKSPACE>\triples_final_normalized.xlsx",
         "../../data/machine-extraction/triples_final_normalized.xlsx"),
    ],
    "pipeline/scripts/neo4j数据导入.py": [
        (r"<WORKSPACE>\result_final.json",
         "../../data/machine-extraction/result_final.json"),
    ],
    "pipeline/scripts/三元组清理.py": [
        (r"<WORKSPACE>\文献标注\result1.json", "../../data/graph/result1.json"),
    ],
}

# 形如 NEO4J_PASSWORD = "..." 的本地口令，一律替换为占位符
PASSWORD_PATTERN = re.compile(r'(NEO4J_PASSWORD\s*=\s*)"[^"]*"')
PASSWORD_REPLACEMENT = r'\1"YOUR_NEO4J_PASSWORD"'


def apply_patches(target_root: Path) -> None:
    """修正导入文件中的硬编码路径与本地数据库口令。"""
    for relative, rules in PATCHES.items():
        path = target_root / relative
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        original = text
        for old, new in rules:
            text = text.replace(old, new)
        text = PASSWORD_PATTERN.sub(PASSWORD_REPLACEMENT, text)
        if text != original:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"[patch] {relative}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, help="原始工作区根目录")
    parser.add_argument("--target", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args()

    source_root = Path(args.source).resolve()
    target_root = Path(args.target).resolve()
    print(f"源目录: {source_root}\n目标目录: {target_root}\n")

    for plan in PLANS:
        print(f"[{plan.name}] {plan.note}")
        run_plan(plan, source_root, target_root)

    run_annotation_zip(source_root, target_root)
    apply_patches(target_root)

    manifest_path = target_root / "imports" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "source_root": "<WORKSPACE>",
                "file_count": len(MANIFEST),
                "entries": MANIFEST,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\n共处理 {len(MANIFEST)} 个文件，清单写入 {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())