# -*- coding: utf-8 -*-
"""交付版通用配置：兼容 core/run_extract.py 的 config 模块导入。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAME = "多宝山知识图谱抽取系统_交付版"

OUTPUT_RENAME_MAP = {
    "客户查看报告.md": "01_客户查看报告.md",
    "quality_report.md": "02_图谱质量报告.md",
    "clean_entities.csv": "03_清洗后实体表.csv",
    "clean_triples.csv": "04_清洗后三元组表.csv",
    "attributes.csv": "05_属性表.csv",
    "review_entities.csv": "06_待人工审核实体表.csv",
    "review_triples.csv": "07_待人工审核三元组表.csv",
    "review_triples_simple.xlsx": "07_待人工审核三元组_简易打分表.xlsx",
    "kg_clean.json": "08_extraction_result.json",
    "sample_review_report.md": "09_抽样验收报告.md",
    "run_summary.json": "10_运行日志_run_summary.json",
}

DELIVERY_FILES_ORDER = [
    "01_客户查看报告.md",
    "02_图谱质量报告.md",
    "03_清洗后实体表.csv",
    "04_清洗后三元组表.csv",
    "05_属性表.csv",
    "06_待人工审核实体表.csv",
    "07_待人工审核三元组表.csv",
    "07_待人工审核三元组_简易打分表.xlsx",
    "08_extraction_result.json",
    "09_抽样验收报告.md",
    "10_运行日志_run_summary.json",
]

RAW_MIDDLE_FILES = {
    "extraction_results.json",
    "extraction_results.jsonl",
    "kg.json",
    "table_triples.csv",
    "extracted_tables.json",
    "filtered_tables_review.csv",
    "sample_review_entities.csv",
    "sample_review_triples.csv",
    "sample_review_review_triples.csv",
    "sample_review_attributes.csv",
}


def package_root_from_app_file(app_file: Path) -> Path:
    return app_file.resolve().parents[1]


def _is_local_llm_url(url: str) -> bool:
    u = (url or "").strip().lower()
    if not u:
        return False
    return ("localhost" in u or "127.0.0.1" in u or u.startswith("http://0.0.0.0") or ".local" in u)


def load_json_config(path: Path | None = None) -> Dict[str, Any]:
    p = path or (ROOT / "app" / "config" / "config.json")
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def get_llm_settings(cfg: Dict[str, Any]) -> Dict[str, Any]:
    api = dict(cfg.get("api") or {})
    llm = dict(cfg.get("llm") or {})
    run = dict(cfg.get("run") or {})
    if api:
        llm.setdefault("provider", api.get("provider", "deepseek"))
        llm.setdefault("api_key_env", "DEEPSEEK_API_KEY")
        llm.setdefault("base_url", api.get("base_url", "https://api.deepseek.com"))
        llm.setdefault("model", api.get("model", "deepseek-chat"))
        llm.setdefault("temperature", run.get("temperature", 0))
        llm.setdefault("max_tokens", 4096)
        llm.setdefault("timeout_seconds", 120)
        llm.setdefault("retries", 3)
    env_name = llm.get("api_key_env", "DEEPSEEK_API_KEY")
    file_key = "" if api.get("api_key", "").startswith("在此填入") else api.get("api_key", "")
    llm["api_key_resolved"] = os.getenv("DEEPSEEK_API_KEY") or os.getenv(env_name, "") or file_key
    llm["base_url"] = os.getenv("DEEPSEEK_BASE_URL", llm.get("base_url", "https://api.deepseek.com/v1"))
    llm["model"] = os.getenv("DEEPSEEK_MODEL", llm.get("model", "deepseek-chat"))
    local_flag = (os.getenv("LLM_LOCAL") or "").strip().lower() in ("1", "true", "yes", "on")
    llm["local_mode"] = bool(llm.get("local", False)) or local_flag or _is_local_llm_url(llm["base_url"])
    if not (llm["api_key_resolved"] or "").strip() and llm["local_mode"]:
        llm["api_key_resolved"] = os.getenv("LLM_LOCAL_API_KEY", "local")
    llm["temperature"] = float(os.getenv("DEEPSEEK_TEMPERATURE", str(llm.get("temperature", 0.3))))
    llm["max_tokens"] = int(os.getenv("DEEPSEEK_MAX_TOKENS", str(llm.get("max_tokens", 4096))))
    llm["timeout_seconds"] = float(os.getenv("LLM_TIMEOUT_SECONDS", str(llm.get("timeout_seconds", 120))))
    llm["retries"] = int(os.getenv("DEEPSEEK_RETRIES", str(llm.get("retries", 3))))
    return llm


def get_extract_settings(cfg: Dict[str, Any]) -> Dict[str, Any]:
    ex = dict(cfg.get("extract") or {})
    sch = ex.get("schema_path", "app/config/ontology_schema.json")
    p = Path(sch)
    if not p.is_absolute():
        p = ROOT / p
    ex["schema_path_resolved"] = p
    ex["table_min_rows"] = int(os.getenv("TABLE_MIN_ROWS", str(ex.get("table_min_rows", 2))))
    ex["table_min_cols"] = int(os.getenv("TABLE_MIN_COLS", str(ex.get("table_min_cols", 2))))
    ex["table_max_data_rows_per_unit"] = int(
        os.getenv("TABLE_MAX_DATA_ROWS_PER_UNIT", str(ex.get("table_max_data_rows_per_unit", 50)))
    )
    ex["chunk_size"] = int(os.getenv("EXTRACT_CHUNK_SIZE", str(ex.get("chunk_size", 1500))))
    ex["chunk_overlap"] = int(os.getenv("EXTRACT_CHUNK_OVERLAP", str(ex.get("chunk_overlap", 200))))
    return ex

