# -*- coding: utf-8 -*-
"""谓词归一化工具。

本模块只做确定性映射，不调用 LLM。无法确认的关系保留原值并标记为 gap，
便于后续人工维护 ontology 映射表。
"""
from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Optional

OBJECT_PROPERTIES = {
    "上覆",
    "下伏",
    "位于",
    "具有",
    "分析",
    "划分",
    "包含",
    "反映",
    "受影响",
    "圈定",
    "富集于",
    "对应",
    "属于",
    "形成",
    "形成于",
    "影响",
    "控制",
    "推断",
    "早于",
    "晚于",
    "解析",
    "解译",
    "评价",
    "调查",
    "采用",
    "采集",
}

PROJECT_RELATIONS = {
    "侵入",
    "赋存于",
    "产出于",
    "控矿",
    "含矿",
    "赋矿",
    "围岩",
    "接触",
    "覆盖",
    "被覆盖",
    "穿切",
    "控制于",
    "受控于",
    "发育",
    "分布于",
    "地处",
}

STANDARD_PREDICATES = set(OBJECT_PROPERTIES) | {
    "侵入",
    "赋存于",
    "产出于",
    "接触",
    "覆盖",
    "被覆盖",
    "穿切",
    "发育",
}

PREDICATE_ALIASES = {
    "地处": "位于",
    "分布于": "位于",
    "受到": "受影响",
    "提取": "解译",
    "开展过": "调查",
}

MANUAL_REVIEW_PREDICATES = {"赋存于", "沿革", "侵入"}

RELAXED_PREDICATE_ALIASES = {
    "形成": "形成于",
    "岩性": "具有",
    "岩石名称": "具有",
    "岩石类型": "具有",
    "矿物成分": "具有",
    "化学成分": "具有",
    "蚀变": "具有",
    "矿化": "具有",
    "厚度": "具有",
    "产状": "具有",
    "储量": "具有",
    "品位": "具有",
    "含量": "具有",
    "形态": "具有",
    "规模": "具有",
    "特征": "具有",
    "分布特征": "具有",
    "韵律": "具有",
    "喷发方式": "具有",
    "位置": "位于",
    "产出位置": "位于",
    "年代": "形成于",
    "时代": "形成于",
    "地层时代": "形成于",
    "成矿时代": "形成于",
    "形成时代": "形成于",
    "分析方法": "采用",
    "测试方法": "采用",
    "采用方法": "采用",
    "分析结果": "分析",
    "测试结果": "分析",
    "测定结果": "分析",
}

RELAXED_REVIEW_SUGGESTIONS = {
    "元素": ["富集于", "具有"],
    "元素名称": ["富集于", "具有"],
    "异常元素": ["富集于", "具有"],
    "含矿岩石": ["位于", "具有"],
    "围岩": ["位于", "具有"],
    "赋矿层位": ["位于", "具有"],
}

_ALIAS_TABLE_CACHE: dict[str, dict[str, Any]] = {}


def normalize_text(value: object) -> str:
    """统一谓词文本的基础空值与空白处理。"""
    return "" if value is None else str(value).strip()


def normalize_match_text(value: object) -> str:
    """用于 alias 匹配的强规范化文本。"""
    text = unicodedata.normalize("NFKC", normalize_text(value))
    text = text.replace("……", "...").replace("...", "...")
    text = re.sub(r"[（(][^()（）]{0,30}[）)]", "", text)
    text = re.sub(r"[\s,，。；;:：、/\\|·\-—_\"'“”‘’\[\]【】{}<>《》]+", "", text)
    return text


def _default_alias_table_path() -> Path:
    return Path(__file__).resolve().parents[1] / "config" / "predicate_aliases.json"


def load_alias_table(alias_table_path: str | None = None) -> dict[str, Any]:
    """读取谓词 alias 表；无路径时使用 config/predicate_aliases.json。"""
    path = Path(alias_table_path).expanduser() if alias_table_path else _default_alias_table_path()
    key = str(path.resolve())
    if key not in _ALIAS_TABLE_CACHE:
        if path.is_file():
            _ALIAS_TABLE_CACHE[key] = json.loads(path.read_text(encoding="utf-8"))
        else:
            _ALIAS_TABLE_CACHE[key] = {}
    return _ALIAS_TABLE_CACHE[key]


def _detail(raw: str, normalized: str, mode: str, matched_by: str, alias_group: str = "", confidence: float = 0.0) -> dict[str, Any]:
    return {
        "raw": raw,
        "normalized": normalized,
        "mode": mode,
        "matched_by": matched_by,
        "alias_group": alias_group,
        "confidence": confidence,
    }


def _normalize_with_alias_table(predicate: object, mode: str, alias_table_path: str | None = None) -> dict[str, Any]:
    raw = normalize_text(predicate)
    if not raw:
        return _detail(raw, "", mode, "none", "", 0.0)
    compact = normalize_match_text(raw)
    strict = PREDICATE_ALIASES.get(raw, raw)
    if strict in STANDARD_PREDICATES:
        return _detail(raw, strict, mode, "exact", strict, 1.0)

    table = load_alias_table(alias_table_path)
    groups = [key for key in table.keys() if key != "__regex__"]

    exact_candidates: list[tuple[int, str, str]] = []
    for group in groups:
        for alias in table.get(group, []):
            alias_compact = normalize_match_text(alias)
            if compact == alias_compact:
                exact_candidates.append((len(alias_compact), group, alias))
    if exact_candidates:
        _, group, _ = sorted(exact_candidates, reverse=True)[0]
        return _detail(raw, group, mode, "alias", group, 0.98)

    regex_table = table.get("__regex__", {})
    for group in groups:
        for pattern in regex_table.get(group, []):
            pattern_compact = normalize_match_text(pattern).replace("\\.\\*", ".*")
            pattern_compact = pattern_compact.replace("...", ".*")
            try:
                if re.fullmatch(pattern_compact, compact) or re.search(pattern_compact, compact):
                    return _detail(raw, group, mode, "regex", group, 0.95)
            except re.error:
                continue

    contains_candidates: list[tuple[int, str, str]] = []
    for group in groups:
        for alias in table.get(group, []):
            alias_compact = normalize_match_text(alias)
            if len(alias_compact) < 2:
                continue
            if alias_compact in compact or compact in alias_compact:
                contains_candidates.append((len(alias_compact), group, alias))
    if contains_candidates:
        _, group, _ = sorted(contains_candidates, reverse=True)[0]
        return _detail(raw, group, mode, "contains", group, 0.9)

    relaxed = RELAXED_PREDICATE_ALIASES.get(PREDICATE_ALIASES.get(raw, raw), "")
    if relaxed and relaxed in STANDARD_PREDICATES:
        return _detail(raw, relaxed, mode, "fallback", relaxed, 0.75)
    return _detail(raw, strict, mode, "none", "", 0.0)


def normalize_predicate(
    predicate: object,
    mode: str = "strict",
    alias_table_path: str | None = None,
    return_detail: bool = False,
) -> str | dict[str, Any]:
    """返回归一化后的谓词；normalized 使用 alias table 同时服务 GT 与预测。"""
    text = normalize_text(predicate)
    if not text:
        detail = _detail(text, "", mode, "none", "", 0.0)
        return detail if return_detail else ""
    if mode == "strict":
        if text in OBJECT_PROPERTIES:
            detail = _detail(text, text, mode, "exact", text, 1.0)
        else:
            normalized = PREDICATE_ALIASES.get(text, text)
            detail = _detail(text, normalized, mode, "alias" if normalized != text else "none", normalized if normalized != text else "", 0.95 if normalized != text else 0.0)
        return detail if return_detail else detail["normalized"]
    if mode == "normalized":
        detail = _normalize_with_alias_table(text, mode=mode, alias_table_path=alias_table_path)
        return detail if return_detail else detail["normalized"]
    if mode != "relaxed":
        raise ValueError(f"未知 predicate 归一化模式：{mode}")
    strict = PREDICATE_ALIASES.get(text, text)
    if strict in RELAXED_PREDICATE_ALIASES:
        normalized = RELAXED_PREDICATE_ALIASES[strict]
        detail = _detail(text, normalized, mode, "alias", normalized, 0.85)
        return detail if return_detail else normalized
    if strict in OBJECT_PROPERTIES:
        detail = _detail(text, strict, mode, "exact", strict, 1.0)
        return detail if return_detail else strict
    normalized = RELAXED_PREDICATE_ALIASES.get(text, text)
    detail = _detail(text, normalized, mode, "fallback" if normalized != text else "none", normalized if normalized != text else "", 0.75 if normalized != text else 0.0)
    return detail if return_detail else normalized


def is_known_predicate(predicate: object, mode: str = "strict", alias_table_path: str | None = None) -> bool:
    """判断谓词归一化后是否落入当前本体 ObjectProperty。"""
    normalized = normalize_predicate(predicate, mode=mode, alias_table_path=alias_table_path)
    return str(normalized) in STANDARD_PREDICATES


def predicate_mapping_gap(predicate: object, mode: str = "strict", alias_table_path: str | None = None) -> Optional[dict]:
    """返回无法映射谓词的 gap 记录；已知谓词返回 None。"""
    original = normalize_text(predicate)
    if not original:
        return None
    detail = normalize_predicate(original, mode=mode, alias_table_path=alias_table_path, return_detail=True)
    normalized = str(detail["normalized"])
    if normalized in STANDARD_PREDICATES:
        return None
    return {
        "predicate": original,
        "normalized_predicate": normalized,
        "needs_manual_review": original in MANUAL_REVIEW_PREDICATES,
        "review_suggestions": ";".join(RELAXED_REVIEW_SUGGESTIONS.get(original, [])),
        "matched_by": detail.get("matched_by", ""),
        "alias_group": detail.get("alias_group", ""),
    }


def best_object_property_match(predicate: object) -> tuple[str, float]:
    """给人工复核提供一个弱提示，不用于自动强制归一化。"""
    text = normalize_text(predicate)
    if not text:
        return "", 0.0
    best = ""
    best_score = 0.0
    for candidate in OBJECT_PROPERTIES:
        score = SequenceMatcher(None, text, candidate).ratio()
        if score > best_score:
            best = candidate
            best_score = score
    return best, best_score
