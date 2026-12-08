# -*- coding: utf-8 -*-
"""配置加载：合并 config/config.json 与环境变量（DEEPSEEK_*）。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]


def _is_local_llm_url(url: str) -> bool:
    """判断是否为本机或常见内网 OpenAI 兼容服务地址（无需云端 API Key）。"""
    u = (url or "").strip().lower()
    if not u:
        return False
    return (
        "localhost" in u
        or "127.0.0.1" in u
        or u.startswith("http://0.0.0.0")
        or ".local" in u
    )


def load_json_config(path: Path | None = None) -> Dict[str, Any]:
    p = path or (ROOT / "config" / "config.json")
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
        _api_base = (api.get("base_url") or "").strip()
        _api_base_ok = bool(_api_base) and not _api_base.startswith("在此填入")
        llm.setdefault(
            "base_url",
            _api_base if _api_base_ok else "https://api.deepseek.com/v1",
        )
        llm.setdefault("model", api.get("model", "deepseek-chat"))
        llm.setdefault("temperature", run.get("temperature", 0))
        llm.setdefault("max_tokens", 4096)
        llm.setdefault("timeout_seconds", 120)
        llm.setdefault("retries", 3)
    env_name = llm.get("api_key_env", "DEEPSEEK_API_KEY")
    _raw_key = api.get("api_key") or ""
    file_key = "" if str(_raw_key).startswith("在此填入") else str(_raw_key)
    llm["api_key_resolved"] = os.getenv("DEEPSEEK_API_KEY") or os.getenv(env_name, "") or file_key
    api_base_cfg = (api.get("base_url") or "").strip() if api else ""
    api_base_cfg_ok = bool(api_base_cfg) and not api_base_cfg.startswith("在此填入")
    if api_base_cfg_ok:
        llm["base_url"] = api_base_cfg
    else:
        env_base = (os.getenv("DEEPSEEK_BASE_URL") or "").strip()
        if env_base:
            llm["base_url"] = env_base
        elif api:
            # 存在 api 区块时未填有效 base_url 则留空，由调用处报错，避免误连公网官方地址
            llm["base_url"] = ""
        else:
            llm["base_url"] = llm.get("base_url", "https://api.deepseek.com/v1")
    llm["model"] = os.getenv("DEEPSEEK_MODEL", llm.get("model", "deepseek-chat"))
    local_flag = (os.getenv("LLM_LOCAL") or "").strip().lower() in ("1", "true", "yes", "on")
    llm["local_mode"] = bool(llm.get("local", False)) or local_flag or _is_local_llm_url(llm["base_url"])
    if not (llm["api_key_resolved"] or "").strip() and llm["local_mode"]:
        # Ollama / vLLM / LM Studio 等多数不要求真实密钥，占位即可（可用 LLM_LOCAL_API_KEY 覆盖）
        llm["api_key_resolved"] = os.getenv("LLM_LOCAL_API_KEY", "local")
    llm["temperature"] = float(os.getenv("DEEPSEEK_TEMPERATURE", str(llm.get("temperature", 0.3))))
    llm["max_tokens"] = int(os.getenv("DEEPSEEK_MAX_TOKENS", str(llm.get("max_tokens", 4096))))
    llm["timeout_seconds"] = float(
        os.getenv("LLM_TIMEOUT_SECONDS", str(llm.get("timeout_seconds", 120)))
    )
    llm["retries"] = int(os.getenv("DEEPSEEK_RETRIES", str(llm.get("retries", 3))))
    return llm


def get_extract_settings(cfg: Dict[str, Any]) -> Dict[str, Any]:
    ex = dict(cfg.get("extract") or {})
    sch = ex.get("schema_path", "config/ontology_schema.json")
    p = Path(sch)
    if not p.is_absolute():
        p = ROOT / p
    ex["schema_path_resolved"] = p
    ex["table_min_rows"] = int(os.getenv("TABLE_MIN_ROWS", str(ex.get("table_min_rows", 2))))
    ex["table_min_cols"] = int(os.getenv("TABLE_MIN_COLS", str(ex.get("table_min_cols", 2))))
    ex["table_max_data_rows_per_unit"] = int(
        os.getenv(
            "TABLE_MAX_DATA_ROWS_PER_UNIT",
            str(ex.get("table_max_data_rows_per_unit", 50)),
        )
    )
    ex["chunk_size"] = int(os.getenv("EXTRACT_CHUNK_SIZE", str(ex.get("chunk_size", 1500))))
    ex["chunk_overlap"] = int(os.getenv("EXTRACT_CHUNK_OVERLAP", str(ex.get("chunk_overlap", 200))))
    return ex
