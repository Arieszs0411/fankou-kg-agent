# -*- coding: utf-8 -*-
"""表格抽取评测指标与三元组匹配逻辑。"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any, Mapping
import json
from pathlib import Path

try:
    from predicate_normalizer import normalize_predicate
except ImportError:  # pragma: no cover - 兼容包方式导入
    from .predicate_normalizer import normalize_predicate


def normalize_value(value: object) -> str:
    """统一三元组字段的基础比较文本。"""
    return "" if value is None else str(value).strip()


def text_match_score(left: object, right: object) -> float:
    """精确、包含、SequenceMatcher 的组合相似度。"""
    a = normalize_value(left)
    b = normalize_value(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.95
    return SequenceMatcher(None, a, b).ratio()


def _maybe_normalize_entity(value: object, entity_normalizer: Any = None) -> str:
    if entity_normalizer is None:
        return normalize_value(value)
    return str(entity_normalizer.normalize(str(value or "")))


def _load_inverse_pairs(path: str | None) -> dict[str, str]:
    if not path:
        return {}
    p = Path(path)
    if not p.is_file():
        return {}
    return json.loads(p.read_text(encoding="utf-8")).get("inverse_pairs", {})


def match_triple_detail(
    pred_triple: Mapping[str, object],
    gt_triple: Mapping[str, object],
    fuzzy_threshold: float = 0.8,
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
    entity_normalizer: Any = None,
    allow_inverse: bool = False,
    inverse_pairs: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    pred_subject = _maybe_normalize_entity(pred_triple.get("subject"), entity_normalizer)
    gt_subject = _maybe_normalize_entity(gt_triple.get("subject"), entity_normalizer)
    pred_object = _maybe_normalize_entity(pred_triple.get("object"), entity_normalizer)
    gt_object = _maybe_normalize_entity(gt_triple.get("object"), entity_normalizer)
    pred_predicate = str(normalize_predicate(
        pred_triple.get("predicate"),
        mode=predicate_mode,
        alias_table_path=predicate_alias_table,
    ))
    gt_predicate = str(normalize_predicate(
        gt_triple.get("predicate"),
        mode=predicate_mode,
        alias_table_path=predicate_alias_table,
    ))
    subject_score = text_match_score(pred_subject, gt_subject)
    object_score = text_match_score(pred_object, gt_object)
    direct_match = (
        subject_score >= fuzzy_threshold
        and object_score >= fuzzy_threshold
        and bool(pred_predicate and pred_predicate == gt_predicate)
    )
    direct_score = round((subject_score + 1.0 + object_score) / 3.0, 6) if direct_match else 0.0

    inverse_match = False
    inverse_score = 0.0
    inv_subject_score = 0.0
    inv_object_score = 0.0
    if allow_inverse and inverse_pairs:
        inverse_predicate = inverse_pairs.get(pred_predicate)
        inv_subject_score = text_match_score(pred_subject, gt_object)
        inv_object_score = text_match_score(pred_object, gt_subject)
        inverse_match = (
            bool(inverse_predicate and inverse_predicate == gt_predicate)
            and inv_subject_score >= fuzzy_threshold
            and inv_object_score >= fuzzy_threshold
        )
        inverse_score = round((inv_subject_score + 1.0 + inv_object_score) / 3.0, 6) if inverse_match else 0.0

    if direct_score >= inverse_score and direct_match:
        return {
            "is_match": True,
            "match_score": direct_score,
            "match_type": "direct",
            "subject_score": subject_score,
            "object_score": object_score,
            "pred_normalized_predicate": pred_predicate,
            "gt_normalized_predicate": gt_predicate,
        }
    if inverse_match:
        return {
            "is_match": True,
            "match_score": inverse_score,
            "match_type": "inverse",
            "subject_score": inv_subject_score,
            "object_score": inv_object_score,
            "pred_normalized_predicate": pred_predicate,
            "gt_normalized_predicate": gt_predicate,
        }
    return {
        "is_match": False,
        "match_score": 0.0,
        "match_type": "none",
        "subject_score": max(subject_score, inv_subject_score),
        "object_score": max(object_score, inv_object_score),
        "pred_normalized_predicate": pred_predicate,
        "gt_normalized_predicate": gt_predicate,
    }


def match_triple(
    pred_triple: Mapping[str, object],
    gt_triple: Mapping[str, object],
    fuzzy_threshold: float = 0.8,
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
    entity_normalizer: Any = None,
    allow_inverse: bool = False,
    inverse_pairs: Mapping[str, str] | None = None,
) -> tuple[bool, float]:
    """匹配一条预测三元组与一条 GT 三元组。

    规则：
    1. subject 精确或包含匹配，或相似度达到阈值；
    2. predicate 经过本体归一化后匹配；
    3. object 精确、包含或模糊匹配。
    """
    detail = match_triple_detail(
        pred_triple,
        gt_triple,
        fuzzy_threshold=fuzzy_threshold,
        predicate_mode=predicate_mode,
        predicate_alias_table=predicate_alias_table,
        entity_normalizer=entity_normalizer,
        allow_inverse=allow_inverse,
        inverse_pairs=inverse_pairs,
    )
    return bool(detail["is_match"]), float(detail["match_score"])


def calc_prf(gt_total: int, pred_total: int, matched_total: int) -> dict[str, float | int]:
    """计算 P/R/F1，零分母时返回 0。"""
    precision = matched_total / pred_total if pred_total else 0.0
    recall = matched_total / gt_total if gt_total else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
    return {
        "gt_total": gt_total,
        "pred_total": pred_total,
        "matched_total": matched_total,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def evaluate_triples(
    gt_rows: list[dict[str, Any]],
    pred_rows: list[dict[str, Any]],
    fuzzy_threshold: float = 0.8,
    predicate_mode: str = "strict",
    predicate_alias_table: str | None = None,
    entity_normalizer: Any = None,
    allow_inverse: bool = False,
    inverse_table: str | None = None,
) -> dict[str, Any]:
    """对 GT 与预测三元组做一对一离线匹配。"""
    inverse_pairs = _load_inverse_pairs(inverse_table) if allow_inverse else {}
    candidates: list[dict[str, Any]] = []
    for pred_idx, pred in enumerate(pred_rows):
        for gt_idx, gt in enumerate(gt_rows):
            detail = match_triple_detail(
                pred,
                gt,
                fuzzy_threshold=fuzzy_threshold,
                predicate_mode=predicate_mode,
                predicate_alias_table=predicate_alias_table,
                entity_normalizer=entity_normalizer,
                allow_inverse=allow_inverse,
                inverse_pairs=inverse_pairs,
            )
            if detail["is_match"]:
                candidates.append(
                    {
                        "pred_idx": pred_idx,
                        "gt_idx": gt_idx,
                        "match_score": detail["match_score"],
                        "match_type": detail["match_type"],
                        "subject_score": detail["subject_score"],
                        "object_score": detail["object_score"],
                    }
                )

    candidates.sort(key=lambda row: (-row["match_score"], row["pred_idx"], row["gt_idx"]))
    used_pred: set[int] = set()
    used_gt: set[int] = set()
    matches: list[dict[str, Any]] = []
    for candidate in candidates:
        pred_idx = candidate["pred_idx"]
        gt_idx = candidate["gt_idx"]
        if pred_idx in used_pred or gt_idx in used_gt:
            continue
        used_pred.add(pred_idx)
        used_gt.add(gt_idx)
        matches.append(
            {
                "pred_idx": pred_idx,
                "gt_idx": gt_idx,
                "match_score": candidate["match_score"],
                "match_type": candidate.get("match_type", "direct"),
                "subject_score": candidate.get("subject_score", 0.0),
                "object_score": candidate.get("object_score", 0.0),
                "pred": pred_rows[pred_idx],
                "gt": gt_rows[gt_idx],
            }
        )

    unmatched_gt = [
        {**row, "gt_idx": idx}
        for idx, row in enumerate(gt_rows)
        if idx not in used_gt
    ]
    false_positives = [
        {**row, "pred_idx": idx}
        for idx, row in enumerate(pred_rows)
        if idx not in used_pred
    ]
    return {
        "matches": matches,
        "unmatched_gt": unmatched_gt,
        "false_positives": false_positives,
        "overall": calc_prf(len(gt_rows), len(pred_rows), len(matches)),
    }
