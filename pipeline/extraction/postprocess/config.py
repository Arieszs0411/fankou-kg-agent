# -*- coding: utf-8 -*-
from __future__ import annotations

ENTITY_TYPE_MAP = {
    "地质要素-化学元素": "化学元素",
    "地质实体-岩石": "岩石",
    "地质实体-地层": "地层",
    "地质实体-矿物": "矿物",
    "地质实体-构造": "构造",
}

ELEMENT_SYMBOLS = {
    "H", "Li", "Be", "B", "C", "N", "O", "F", "Na", "Mg", "Al", "Si", "P", "S", "K", "Ca",
    "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Rb", "Sr",
    "Y", "Zr", "Nb", "Mo", "Ag", "Cd", "Sn", "Sb", "Ba", "La", "Ce", "Pr", "Nd", "Sm", "Eu",
    "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf", "Ta", "W", "Au", "Hg", "Pb", "Bi",
    "Th", "U",
}

OXIDE_NAMES = {
    "SiO2", "TiO2", "Al2O3", "Fe2O3", "FeO", "MgO", "CaO", "Na2O", "K2O", "P2O5", "MnO",
}

CORE_RELATION_WHITELIST = {
    "位于", "属于", "包含", "形成于", "发育于", "控制", "切割", "侵入", "富集于", "伴生",
    "下伏", "上覆", "具有岩性", "具有特征", "测得", "具有属性",
}

HEADER_LIKE_PREDICATES = {
    "事件 序号", "火山喷发 旋回", "航磁初步 推断及建议", "序号", "规模", "面积", "备注",
    "地质年代", "同位素年龄", "异常 编号", "异常分类", "总规模", "排序", "综合异常编号",
    "断裂 序号", "断层位置", "断层走向", "主要特征", "地理坐标", "航磁异常特征",
}

ATTRIBUTE_PREDICATES = {
    "规模",
    "断层走向",
    "断裂序号",
    "断裂 序号",
    "主要特征",
    "地质年代",
    "岩浆事件",
    "构造事件",
    "变质事件",
    "异常编号",
    "异常 编号",
    "异常特征",
    "航磁异常特征",
    "航磁初步推断及建议",
    "航磁初步 推断及建议",
    "面积",
    "平均值",
    "极大值",
    "下限",
    "备注",
    "序号",
    "排序",
    "评序",
    "上限",
}

ATTRIBUTE_UNITS = ["km2", "km", "m", "Ma", "μg/g", "ng/g", "%", "nT", "°"]

MAX_ENTITY_LABEL_LENGTH = 120
POSTPROCESS_VERSION = "2026-04-28-postprocess-v1"

