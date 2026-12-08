# -*- coding: utf-8 -*-
from __future__ import annotations

import re

from .config import CORE_RELATION_WHITELIST, ELEMENT_SYMBOLS, HEADER_LIKE_PREDICATES, OXIDE_NAMES

_PURE_NUMERIC = re.compile(r"^\d+([.\-_/]\d+)?$")
_ROMAN = re.compile(r"^[IVXLCMⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+$")


def normalize_predicate(predicate: str) -> tuple[str, dict, str | None]:
    pred = (predicate or "").strip()
    props: dict = {}
    if not pred:
        return "具有属性", {"attribute": "unknown"}, "empty_predicate"
    if pred in CORE_RELATION_WHITELIST:
        return pred, props, None
    if pred in ELEMENT_SYMBOLS or pred in OXIDE_NAMES or _PURE_NUMERIC.match(pred) or _ROMAN.match(pred):
        return "具有属性", {"attribute": pred}, "non_core_predicate"
    if pred in HEADER_LIKE_PREDICATES:
        return "具有属性", {"attribute": pred}, "header_like_predicate"
    return pred, props, "needs_review"

