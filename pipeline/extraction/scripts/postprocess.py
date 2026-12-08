# -*- coding: utf-8 -*-
"""
关系对齐到实体表：直接自 extract_handoff/src/postprocess/result_validator.py 迁移，
仅将 import 改为本包 chunking.normalize_for_match。
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable, Dict, List, Tuple

from chunking import normalize_for_match


def _default_generate_id(name: str) -> str:
    return hashlib.md5(name.encode("utf-8")).hexdigest()[:12]


_PURE_NUMERIC = re.compile(r"^\d+([.\-_/]\d+)?$")
_UNIT_FRAGMENT = re.compile(r"^\d+(m|km|cm|mm|ma|ga|ka|μg/g|ng/g|nt|km2)$", re.IGNORECASE)
_NOISE_SENTENCE = re.compile(r"(推测|说明|异常形态|重现性|地质背景)")


def _is_noise_endpoint(label: str) -> bool:
    text = str(label or "").strip()
    if not text:
        return True
    if len(text) > 60:
        return True
    if _PURE_NUMERIC.match(text) or _UNIT_FRAGMENT.match(text):
        return True
    if _NOISE_SENTENCE.search(text):
        return True
    if re.fullmatch(r"[IVXLCMⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+", text):
        return True
    return False


def _guess_endpoint_class(label: str) -> str | None:
    text = str(label or "").strip()
    if not text:
        return None
    if re.fullmatch(r"M\d+", text):
        return "地球物理/遥感异常"
    if re.fullmatch(r"(Ht|Hs|Ag|Au|Cu|Pb|Zn|Mo)-?\d+", text, re.IGNORECASE):
        return "化探异常"
    if re.fullmatch(r"[A-Z][a-z]?", text):
        return "化学元素"
    if re.search(r"(断裂|断层|褶皱|剪切带|构造带)", text):
        return "构造"
    if re.search(r"(组|统|段|层)", text) and len(text) <= 30:
        return "地层"
    if re.search(r"(花岗岩|闪长岩|安山岩|凝灰岩|玄武岩|砂岩|泥岩|岩)", text):
        return "岩石"
    if re.fullmatch(r"(Au|Mo|Bi|As|Sb|Hg|W|Cu|Pb|Zn|Ag|Cd|Ni|Co|Mn|Fe|Ti|Zr|Nb|La|Ce|Nd|Dy|Er|Eu|Ga|Th|U)", text):
        return "化学元素"
    if re.search(r"(异常)", text) and re.search(r"(Au|Ag|Cu|Pb|Zn|Mo|Bi|As|Sb|Hg|W|Ht|Hs|M\d+)", text, re.IGNORECASE):
        return "化探异常"
    if re.search(r"(航磁|重力|遥感)", text):
        return "地球物理/遥感异常"
    if re.search(r"(影像数据|航磁异常|重力异常)", text):
        return "地球物理/遥感异常"
    if re.search(r"(旋回|阶段|期)", text):
        return "地质过程"
    if re.search(r"(样品|样号)", text):
        return "样品"
    if re.search(r"(工作区|幅|东部|西部|南部|北部|河|岸|附近)", text):
        return "地区"
    if len(text) <= 20:
        return "地质实体"
    return None


def resolve_relations_to_kg(
    entities_by_normalized_label: Dict[str, dict],
    raw_relations: List[dict],
    generate_id: Callable[[str], str] | None = None,
) -> Tuple[List[dict], Dict[str, Any]]:
    gen = generate_id or _default_generate_id
    seen: set[tuple[str, str, str]] = set()
    unique: List[dict] = []
    unresolved: List[dict] = []
    moved_to_review: List[dict] = []
    dropped_duplicate = 0
    dropped_noise_endpoint = 0
    auto_added_count = 0

    for rel in raw_relations:
        head_raw = rel.get("head_raw", rel.get("head", ""))
        tail_raw = rel.get("tail_raw", rel.get("tail", ""))
        hn = normalize_for_match(rel.get("head", ""))
        tn = normalize_for_match(rel.get("tail", ""))
        pred = rel.get("relation_type") or rel.get("relation") or ""
        pred = normalize_for_match(pred) if pred else ""
        src = rel.get("source", "")

        base_record = {
            "head_raw": str(head_raw) if head_raw is not None else "",
            "tail_raw": str(tail_raw) if tail_raw is not None else "",
            "head_normalized": hn,
            "tail_normalized": tn,
            "predicate": pred,
            "source": src,
            "source_type": rel.get("source_type", "text"),
            "source_file": rel.get("source_file", "") or "",
            "source_page": rel.get("source_page"),
            "source_table": rel.get("source_table"),
            "extract_path": rel.get("extract_path", ""),
            "template_id": rel.get("template_id", ""),
        }

        if not hn or not tn:
            unresolved.append({**base_record, "reason": "empty_endpoint_after_normalize"})
            continue

        for side_name, norm_name, raw_name in (("head", hn, head_raw), ("tail", tn, tail_raw)):
            if norm_name in entities_by_normalized_label:
                continue
            raw_text = str(raw_name or "").strip()
            if _is_noise_endpoint(raw_text):
                dropped_noise_endpoint += 1
                unresolved.append({**base_record, "reason": f"{side_name}_noise_endpoint"})
                break
            guessed = _guess_endpoint_class(raw_text)
            if not guessed:
                moved_to_review.append({**base_record, "reason": f"{side_name}_missing_endpoint_unresolved"})
                break
            entities_by_normalized_label[norm_name] = {
                "id": gen(norm_name),
                "label": raw_text,
                "class": guessed,
                "properties": {
                    "source": "auto_added_from_relation_endpoint",
                    "confidence": "medium",
                    "need_review": True,
                },
                "sources": [src] if src else [],
                "provenance": [
                    {
                        "source_type": rel.get("source_type", "text"),
                        "source_file": rel.get("source_file", "") or "",
                        "source_page": rel.get("source_page"),
                        "source_table": rel.get("source_table"),
                        "source_id": src,
                    }
                ],
            }
            auto_added_count += 1
        if hn not in entities_by_normalized_label or tn not in entities_by_normalized_label:
            continue

        key = (hn, pred, tn)
        if key in seen:
            dropped_duplicate += 1
            continue
        seen.add(key)

        e_h = entities_by_normalized_label[hn]
        e_t = entities_by_normalized_label[tn]
        unique.append(
            {
                "id": gen(f"{hn}_{pred}_{tn}"),
                "source": e_h["id"],
                "target": e_t["id"],
                "relation_type": pred,
                "sources": [src] if src else [],
                "source_type": rel.get("source_type", "text"),
                "source_file": rel.get("source_file", "") or "",
                "source_page": rel.get("source_page"),
                "source_table": rel.get("source_table"),
                "extract_path": rel.get("extract_path", ""),
                "template_id": rel.get("template_id", ""),
            }
        )

    stats: Dict[str, Any] = {
        "accepted": len(unique),
        "dropped_duplicate": dropped_duplicate,
        "dropped_missing_endpoint": len(unresolved),
        "dropped_noise_endpoint": dropped_noise_endpoint,
        "auto_added_endpoint_entities": auto_added_count,
        "moved_to_review_missing_endpoint": len(moved_to_review),
        "unresolved_relations": unresolved + moved_to_review,
    }
    return unique, stats
