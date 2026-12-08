# -*- coding: utf-8 -*-
"""本地 Neo4j 图谱快照检索器。

不依赖 Neo4j 服务：直接读取 graph_data.json（从 Neo4j 导出），
完成关键词召回、同名实例去重、相关属性/关系排序，并生成图谱证据上下文。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


STOP_PHRASES = sorted(
    {
        "是什么", "有哪些", "有什么", "为什么", "怎么样", "怎么", "如何",
        "多少", "是否", "以及", "请介绍", "介绍一下", "请问", "帮我",
        "告诉我", "之间的关系", "之间", "关系", "哪些", "什么",
        "用在", "用于", "采用", "使用", "属于", "位于", "分布在",
        "的", "了", "吗", "呢", "呀", "啊", "和", "与", "及", "或",
    },
    key=len,
    reverse=True,
)

PUNCT_RE = re.compile(r"[？?！!。，,；;：:、\n\r\t（）()\[\]【】《》\"'“”‘’]+")
TOKEN_RE = re.compile(r"[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9_\-\u4e00-\u9fff]*")

MAX_PROPERTIES = 28
MAX_RELATIONS = 12
MAX_CONTEXT_CHARS = 6500


@dataclass
class KGResult:
    context: str
    sources: dict[str, list[dict[str, Any]]]
    stats: dict[str, Any]
    terms: list[str] = field(default_factory=list)
    primary_names: list[str] = field(default_factory=list)

    def to_meta(self) -> dict[str, Any]:
        return {
            "context": self.context,
            "sources": self.sources,
            "stats": self.stats,
            "terms": self.terms,
        }


def _is_strong(term: str) -> bool:
    return len(term) >= 3 or bool(re.search(r"[A-Za-z0-9]", term))


class LocalKGRetriever:
    def __init__(self, json_path: str | Path):
        self.path = Path(json_path)
        with self.path.open("r", encoding="utf-8") as f:
            self.data = json.load(f)
        self.instances: list[dict[str, Any]] = self.data.get("instances", [])
        self.entities: list[dict[str, Any]] = self.data.get("entities", [])
        self._build_vocabulary()

    def _build_vocabulary(self) -> None:
        vocab: set[str] = set()
        for inst in self.instances:
            name = str(inst.get("name") or "").strip()
            entity = str(inst.get("entity") or "").strip()
            if 2 <= len(name) <= 24:
                vocab.add(name)
            if 2 <= len(entity) <= 24:
                vocab.add(entity)
            for key, _value in inst.get("properties") or []:
                key = str(key or "").strip()
                if 2 <= len(key) <= 24:
                    vocab.add(key)
            for rel in inst.get("relations") or []:
                relation = str(rel.get("relation") or rel.get("type") or "").strip()
                if 2 <= len(relation) <= 24:
                    vocab.add(relation)
        for entity in self.entities:
            name = str(entity.get("name") or "").strip()
            if 2 <= len(name) <= 24:
                vocab.add(name)
        self.vocabulary = sorted(vocab, key=len, reverse=True)

    # ------------------------------------------------------------------
    # 关键词
    # ------------------------------------------------------------------
    def extract_terms(self, question: str) -> list[str]:
        original = (question or "").strip()
        if not original:
            return []

        text = original
        for phrase in STOP_PHRASES:
            text = text.replace(phrase, " ")
        text = PUNCT_RE.sub(" ", text)

        terms: list[str] = []
        seen: set[str] = set()

        def add(token: str) -> None:
            token = str(token or "").strip("_-")[:24]
            if len(token) < 2:
                return
            key = token.lower()
            if key in seen:
                return
            seen.add(key)
            terms.append(token)

        for token in TOKEN_RE.findall(text):
            add(token)

        # 用图谱真实名称做词典匹配，解决“石炭系地层”这类复合词切不开的问题
        for word in self.vocabulary:
            if word in original:
                add(word)

        if not terms:
            add(PUNCT_RE.sub(" ", original).strip()[:32])
        return terms[:12]

    # ------------------------------------------------------------------
    # 打分
    # ------------------------------------------------------------------
    def _score_instance(
        self, instance: dict[str, Any], question: str, terms: list[str]
    ) -> dict[str, Any]:
        name = instance.get("name") or ""
        entity = instance.get("entity") or ""
        score = 0.0
        name_hit = False
        specific_name_hit = False
        entity_hit = False
        key_matches = 0
        strong_key_matches = 0
        value_matches = 0
        strong_value_matches = 0

        if name and name in question:
            score += 60
            name_hit = True
            specific_name_hit = True

        for term in terms:
            strong = _is_strong(term)
            if name == term:
                score += 50
                name_hit = True
                specific_name_hit = True
            elif name and term in name:
                score += 12 + min(len(term), 8) * 3
                name_hit = True
                if strong:
                    specific_name_hit = True

            if entity and term in entity:
                score += 8
                entity_hit = True

            for key, value in instance.get("properties") or []:
                key = str(key or "")
                value = str(value or "")
                if key and term in key:
                    score += 8 + min(len(term), 6)
                    key_matches += 1
                    if strong:
                        strong_key_matches += 1
                if value and term in value:
                    score += 1
                    value_matches += 1
                    if strong:
                        strong_value_matches += 1

            for rel in instance.get("relations") or []:
                if term in str(rel.get("target_name") or ""):
                    score += 4
                if term in str(rel.get("relation") or rel.get("type") or ""):
                    score += 3

        score += math.log1p(len(instance.get("properties") or [])) * 0.8
        return {
            "score": score,
            "name_hit": name_hit,
            "specific_name_hit": specific_name_hit,
            "entity_hit": entity_hit,
            "key_matches": key_matches,
            "strong_key_matches": strong_key_matches,
            "value_matches": value_matches,
            "strong_value_matches": strong_value_matches,
        }

    # ------------------------------------------------------------------
    # 检索主入口
    # ------------------------------------------------------------------
    def retrieve(self, question: str, max_instances: int = 7) -> KGResult:
        terms = self.extract_terms(question)
        candidates: list[dict[str, Any]] = []

        for instance in self.instances:
            info = self._score_instance(instance, question, terms)
            if info["score"] <= 0 and not info["name_hit"] and not info["entity_hit"]:
                continue

            name = instance.get("name") or ""
            entity = instance.get("entity") or ""
            exact_name = bool(name and name in question)
            entity_in_question = bool(entity and entity in question)

            if exact_name:
                priority = 3
            elif info["strong_key_matches"] > 0:
                priority = 2
            elif entity_in_question and (
                info["strong_value_matches"] > 0 or info["specific_name_hit"]
            ):
                priority = 2
            elif info["specific_name_hit"]:
                priority = 1
            elif entity_in_question:
                priority = 1
            elif info["value_matches"] > 0:
                priority = 1
            else:
                priority = 0

            candidates.append(
                {"instance": instance, "score": info["score"], "priority": priority}
            )

        if not candidates:
            return self._empty_result(terms)

        # 同名实例只保留得分/优先级最高的一个
        by_name: dict[str, dict[str, Any]] = {}
        for item in candidates:
            name = item["instance"].get("name") or item["instance"].get("uid")
            current = by_name.get(name)
            if current is None or (item["priority"], item["score"]) > (
                current["priority"],
                current["score"],
            ):
                by_name[name] = item

        ranked = sorted(
            by_name.values(), key=lambda x: (x["priority"], x["score"]), reverse=True
        )
        strong = [x for x in ranked if x["priority"] >= 2]
        weak = [x for x in ranked if x["priority"] == 1]
        selected = strong if len(strong) >= 3 else strong + weak[: 3 - len(strong)]
        if len(selected) < 3:
            for item in ranked:
                if item not in selected and len(selected) < 3:
                    selected.append(item)
        selected = selected[:max_instances]

        instances = [x["instance"] for x in selected]
        context, sources = self._build_context(instances, terms)
        primary_names = []
        for item in instances[:3]:
            name = str(item.get("name") or "").replace("\n", " ").strip()
            if name and len(name) <= 30:
                primary_names.append(name)
        return KGResult(
            context=context,
            sources=sources,
            stats={
                "instances": len(sources["instances"]),
                "properties": len(sources["properties"]),
                "relations": len(sources["relations"]),
                "context_chars": len(context),
                "terms": terms,
            },
            terms=terms,
            primary_names=primary_names,
        )

    def _empty_result(self, terms: list[str]) -> KGResult:
        return KGResult(
            context="",
            sources={"instances": [], "entities": [], "properties": [], "relations": []},
            stats={
                "instances": 0,
                "properties": 0,
                "relations": 0,
                "context_chars": 0,
                "terms": terms,
            },
            terms=terms,
        )

    # ------------------------------------------------------------------
    # 属性 / 关系排序
    # ------------------------------------------------------------------
    def _rank_properties(
        self, properties: list[list[str]], terms: list[str]
    ) -> list[dict[str, str]]:
        seen: set[tuple[str, str]] = set()
        scored: list[dict[str, Any]] = []

        for pair in properties or []:
            key = str(pair[0] if len(pair) > 0 else "").strip()
            value = str(pair[1] if len(pair) > 1 else "")
            if not key:
                continue
            pair_key = (key, value)
            if pair_key in seen:
                continue
            seen.add(pair_key)

            score = 0
            for term in terms:
                if term in key:
                    score += 20
                if term in value:
                    score += 1
            scored.append({"key": key, "value": value, "score": score})

        scored.sort(key=lambda x: (-x["score"], x["key"], x["value"]))
        result = [x for x in scored if x["score"] > 0]

        by_key: dict[str, int] = {}
        for item in sorted(scored, key=lambda x: (x["key"], x["value"])):
            if item["score"] > 0:
                continue
            count = by_key.get(item["key"], 0)
            if count >= 2:
                continue
            by_key[item["key"]] = count + 1
            result.append(item)
        return result

    def _rank_relations(
        self, relations: list[dict[str, Any]], terms: list[str]
    ) -> list[dict[str, str]]:
        seen: set[tuple[str, str, str, str]] = set()
        scored: list[dict[str, Any]] = []

        for rel in relations or []:
            relation = str(rel.get("relation") or rel.get("type") or "")
            target = str(rel.get("target_name") or "")
            target_entity = str(rel.get("target_entity") or "")
            direction = str(rel.get("direction") or "out")
            key = (relation, target, target_entity, direction)
            if key in seen:
                continue
            seen.add(key)

            score = 0
            haystack = " ".join([relation, target, target_entity])
            for term in terms:
                if term in haystack:
                    score += 5
            scored.append(
                {
                    "relation": relation,
                    "type": str(rel.get("type") or relation),
                    "direction": direction,
                    "target_uid": str(rel.get("target_uid") or ""),
                    "target_name": target,
                    "target_entity": target_entity,
                    "score": score,
                }
            )

        scored.sort(key=lambda x: (-x["score"], x["relation"], x["target_name"]))
        return scored

    # ------------------------------------------------------------------
    # 上下文与证据
    # ------------------------------------------------------------------
    def _build_context(
        self, instances: list[dict[str, Any]], terms: list[str]
    ) -> tuple[str, dict[str, list[dict[str, Any]]]]:
        blocks: list[str] = []
        sources: dict[str, list[dict[str, Any]]] = {
            "instances": [],
            "entities": [],
            "properties": [],
            "relations": [],
        }
        seen_entities: set[str] = set()
        seen_props: set[tuple[str, str]] = set()
        seen_rels: set[tuple[str, str, str, str]] = set()

        for instance in instances:
            name = instance.get("name") or ""
            entity = instance.get("entity") or ""
            props = self._rank_properties(instance.get("properties") or [], terms)[
                :MAX_PROPERTIES
            ]
            rels = self._rank_relations(instance.get("relations") or [], terms)[
                :MAX_RELATIONS
            ]

            lines = [f"【实例】{name}（类别：{entity}）"]
            if props:
                lines.append("属性：")
                for prop in props:
                    lines.append(f"- {prop['key']}: {prop['value']}")
            if rels:
                lines.append("关系：")
                for rel in rels:
                    if rel["direction"] == "out":
                        lines.append(
                            f"- {name} -[{rel['relation']}]-> "
                            f"{rel['target_name']}（{rel['target_entity']}）"
                        )
                    else:
                        lines.append(
                            f"- {rel['target_name']}（{rel['target_entity']}）"
                            f" -[{rel['relation']}]-> {name}"
                        )

            block = "\n".join(lines)
            if len("\n\n".join(blocks)) + len(block) > MAX_CONTEXT_CHARS:
                break
            blocks.append(block)

            sources["instances"].append(
                {
                    "name": name,
                    "entity": entity,
                    "property_count": len(props),
                    "relation_count": len(rels),
                }
            )
            if entity and entity not in seen_entities:
                seen_entities.add(entity)
                sources["entities"].append({"name": entity})
            for prop in props:
                key = (name, prop["key"])
                if key not in seen_props:
                    seen_props.add(key)
                    sources["properties"].append(
                        {"instance": name, "key": prop["key"], "value": prop["value"]}
                    )
            for rel in rels:
                key = (
                    name,
                    rel["relation"],
                    rel["target_name"],
                    rel["direction"],
                )
                if key not in seen_rels:
                    seen_rels.add(key)
                    sources["relations"].append(
                        {
                            "source": (
                                name
                                if rel["direction"] == "out"
                                else rel["target_name"]
                            ),
                            "relation": rel["relation"],
                            "target": (
                                rel["target_name"]
                                if rel["direction"] == "out"
                                else name
                            ),
                        }
                    )

        context = "\n\n".join(blocks)
        if len(context) > MAX_CONTEXT_CHARS:
            context = context[:MAX_CONTEXT_CHARS].rsplit("\n", 1)[0] + "\n……"
        return context, sources
