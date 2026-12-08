# -*- coding: utf-8 -*-
from __future__ import annotations

import re
from typing import Optional

from .config import MAX_ENTITY_LABEL_LENGTH

_PURE_NUMERIC = re.compile(r"^\d+([.\-_/]\d+)?$")
_UNIT_FRAGMENT = re.compile(r"^\d+(\.\d+)?(m|km|cm|mm|ma|ga|ka|μg/g|ng/g|nT|km2)$", re.IGNORECASE)
_ROMAN = re.compile(r"^[IVXLCMⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+$")
_MEANINGLESS = re.compile(r"^[\W_]+$")
_NARRATIVE_HINT = re.compile(r"(推测|说明|异常形态|重现性|地质背景)")
_ATTR_FIELD_VALUE = re.compile(r"^(序号|排序|评序|下限|上限|平均值|极大值|极小值|面积|规模)$")
_AGE_FRAGMENT = re.compile(r"(^|[^A-Za-z])\d+(\.\d+)?\s*Ma\b", re.IGNORECASE)


def is_noise_value(label: str) -> bool:
    text = (label or "").strip()
    return bool(_PURE_NUMERIC.match(text) or _UNIT_FRAGMENT.match(text) or _ROMAN.match(text))


def detect_noise_reason(label: str) -> Optional[str]:
    text = (label or "").strip()
    if not text:
        return "empty_label"
    if _MEANINGLESS.match(text):
        return "meaningless_symbol"
    if _PURE_NUMERIC.match(text):
        return "pure_numeric"
    if _UNIT_FRAGMENT.match(text):
        return "unit_fragment"
    if _AGE_FRAGMENT.search(text):
        return "age_unit_fragment"
    if _ROMAN.match(text):
        return "roman_or_table_order"
    if "_" in text:
        return "subject_attribute_value_entity"
    if _NARRATIVE_HINT.search(text) and len(text) > 60:
        return "long_narrative_sentence"
    if _ATTR_FIELD_VALUE.match(text):
        return "attribute_field_name"
    if len(text) > MAX_ENTITY_LABEL_LENGTH:
        return "label_too_long_sentence_like"
    return None

