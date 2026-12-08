# -*- coding: utf-8 -*-
from __future__ import annotations

import re

from .config import ELEMENT_SYMBOLS, ENTITY_TYPE_MAP, OXIDE_NAMES
from .noise_filter import detect_noise_reason


def normalize_entity(entity: dict) -> tuple[dict, str | None]:
    out = dict(entity)
    label = str(out.get("label", "") or "").strip()
    out["label"] = label

    noise_reason = detect_noise_reason(label)
    if noise_reason:
        return out, noise_reason

    cls = str(out.get("class", "") or "Unknown").strip()
    cls = ENTITY_TYPE_MAP.get(cls, cls)
    if re.fullmatch(r"M\d+", label):
        cls = "地球物理/遥感异常"
    elif re.fullmatch(r"(Ht|Hs|Ag|Au|Cu|Pb|Zn|Mo)-?\d+", label, re.IGNORECASE):
        cls = "化探异常"
    if re.search(r"(断裂|断层|褶皱|剪切带|构造带)", label):
        cls = "构造"
    elif re.search(r"(组|统|段|层)", label) and len(label) <= 30:
        cls = "地层"
    elif re.search(r"(花岗岩|闪长岩|安山岩|凝灰岩|玄武岩|砂岩|泥岩|岩)", label):
        cls = "岩石"
    elif re.search(r"(异常)", label) and re.search(r"(Ht|Hs|Ag|Au|Mo|Bi|As|Sb|Hg|W|Cu|Pb|Zn|M\d+)", label, re.IGNORECASE):
        cls = "化探异常"
    elif re.search(r"(航磁|重力|遥感)", label):
        cls = "地球物理/遥感异常"
    if label in ELEMENT_SYMBOLS:
        cls = "化学元素"
    elif label in OXIDE_NAMES:
        cls = "地球化学指标"
    out["class"] = cls
    return out, None

