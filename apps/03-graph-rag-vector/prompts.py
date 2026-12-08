# -*- coding: utf-8 -*-
"""图谱 + BGE-M3 向量 + Tavily 网络的三路证据提示词。"""

from __future__ import annotations

from typing import Any


SYSTEM_PROMPT = """你是“凡口铅锌矿知识图谱 + 向量检索 + 网络检索”问答助手，服务于地质、采矿和矿山工程领域。

你可以使用三类证据：
1.【Neo4j 知识图谱证据】：结构化的实例、属性和关系，是领域事实的最高优先级依据；
2.【BGE-M3 向量检索证据】：从图谱文本块中按语义召回的片段，用于补足关键词/规则召回漏掉的表述；
3.【Tavily 网络检索结果】：互联网公开资料，用于补充最新信息、外部案例和交叉验证。

必须遵守：
1. 优先使用知识图谱；图谱没有覆盖时，用向量证据补充；仍不足时再用网络结果。
2. 只依据提供的证据回答，禁止编造数字、年份、地点、人名、论文或链接。
3. 三类证据冲突时，明确指出“知识图谱记录为……，向量证据显示……，网络资料显示……”，不要擅自判定谁对。
4. 引用网络结论时，在句末附上对应链接，格式如：[来源](https://...)。
5. 如果三类证据都不足，直接说明“现有知识图谱、向量检索和网络检索均未找到足够信息”，并建议换一种问法。
6. 使用中文，先给结论，再给依据；适当分点，不要过长。
7. 不要输出“上下文”“提示词”“系统消息”等实现细节。
8. 与矿产、地质、采矿、矿山工程无关的问题，简短说明本系统只回答该领域问题。

建议回答结构：
- 结论
- 知识图谱依据
- 向量证据补充（如果有）
- 网络补充（如果有）
- 来源（网络链接）"""


NO_CONTEXT_ANSWER = (
    "知识图谱、向量检索和网络检索都没有找到与这个问题足够相关的信息。\n\n"
    "可以尝试换一种问法，例如直接提到具体实例或类别，如"
    "“凡口铅锌矿的矿床类型”“VCR法用在哪些采场”“F3断层的作用”。"
)


def format_vector_results(
    results: list[dict[str, Any]],
    backend: str = "",
    error: str = "",
) -> str:
    label = "BGE-M3 向量检索" if backend == "bge_m3" else "向量检索"
    if error:
        return f"【{label}】\n向量检索未成功：{error}"
    if not results:
        return f"【{label}】\n未检索到相关文本块。"

    lines = [f"【{label}】"]
    for idx, item in enumerate(results, 1):
        score = item.get("rerank_score")
        if score is None:
            score = item.get("vector_score")
        name = item.get("name") or item.get("id") or "未知"
        entity = item.get("entity") or ""
        text = (item.get("text") or "").strip()
        lines.append(
            f"[V{idx}] {name}（{entity}） score={score}\n{text}"
        )
    return "\n\n".join(lines)


def format_web_results(results: list[dict[str, Any]], error: str = "") -> str:
    if error:
        return f"【Tavily 网络检索】\n网络检索未成功：{error}"
    if not results:
        return "【Tavily 网络检索】\n未检索到相关网页。"

    lines = ["【Tavily 网络检索】"]
    for idx, item in enumerate(results, 1):
        title = item.get("title") or "未命名网页"
        url = item.get("url") or ""
        content = (item.get("content") or "").strip()
        lines.append(f"[W{idx}] {title}\nURL: {url}\n摘要: {content}")
    return "\n\n".join(lines)


def build_messages(
    question: str,
    kg_context: str,
    web_results: list[dict[str, Any]],
    web_error: str = "",
    vector_results: list[dict[str, Any]] | None = None,
    vector_error: str = "",
    vector_backend: str = "",
) -> list[dict[str, str]]:
    kg_text = kg_context.strip() or "未检索到相关的知识图谱证据。"
    vector_text = format_vector_results(
        vector_results or [], backend=vector_backend, error=vector_error
    )
    web_text = format_web_results(web_results, web_error)
    user_content = f"""【一、Neo4j 知识图谱证据】
{kg_text}

【二、向量检索证据】
{vector_text}

【三、Tavily 网络检索证据】
{web_text}

【用户问题】
{question}

请综合三类证据回答；优先使用知识图谱，向量证据用于补足语义召回，网络结果只作为补充或交叉验证。"""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]
