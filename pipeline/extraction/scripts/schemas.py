# -*- coding: utf-8 -*-
"""本体 schema 加载：与 extract_handoff/config/ontology_schema.json 口径一致。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def load_ontology_schema(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return _default_schema()
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    return {
        "entity_types": raw.get("entity_types", []),
        "relation_types": raw.get("relation_types", []),
        "raw": raw,
    }


def _default_schema() -> Dict[str, Any]:
    return {
        "entity_types": [
            "矿床",
            "岩石",
            "构造",
            "地层",
            "矿物",
            "蚀变",
            "地质年代",
            "地球化学异常",
            "元素",
        ],
        "relation_types": [
            "位于",
            "包含",
            "控制",
            "形成",
            "伴生",
            "属于",
            "分布于",
            "产出于",
            "指示",
        ],
        "raw": {},
    }


def schema_lists_for_prompt(schema: Dict[str, Any]) -> tuple[List[str], List[str]]:
    return schema["entity_types"], schema["relation_types"]
