# -*- coding: utf-8 -*-
from __future__ import annotations

import re
from typing import Optional

from .config import ATTRIBUTE_PREDICATES, ATTRIBUTE_UNITS, HEADER_LIKE_PREDICATES


def parse_attribute_label(label: str) -> Optional[dict]:
    text = (label or "").strip()
    if "_" not in text:
        return None
    parts = [p.strip() for p in text.split("_", 2)]
    if len(parts) != 3:
        return None
    subject, attribute, value = parts
    if not subject or not attribute or not value:
        return None
    return {
        "subject": subject,
        "attribute": attribute,
        "value": value,
        "source_entity_label": text,
    }


def split_value_unit(value: str) -> tuple[str, str]:
    text = (value or "").strip()
    if not text:
        return "", ""
    for unit in sorted(ATTRIBUTE_UNITS, key=len, reverse=True):
        m = re.match(rf"^\s*([<>≈约~]?\s*[-+]?\d+(\.\d+)?)\s*{re.escape(unit)}\s*$", text, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip(), unit
        if text.endswith(unit):
            prefix = text[: -len(unit)].strip()
            if prefix:
                return prefix, unit
    return text, ""


def should_treat_predicate_as_attribute(predicate: str) -> bool:
    p = (predicate or "").strip()
    return p in ATTRIBUTE_PREDICATES or p in HEADER_LIKE_PREDICATES or p == "具有属性"

