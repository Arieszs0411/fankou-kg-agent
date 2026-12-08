# -*- coding: utf-8 -*-
"""混合检索问答提示词。"""

from __future__ import annotations

from typing import Any


SYSTEM_PROMPT = """你是“凡口铅锌矿知识图谱 + 网络检索”问答助手，服务于地质、采矿和矿山工程领域。

你可以使用两类证据：
1.【Neo4j 知识图谱证据】：结构化的实例、属性、关系，是领域知识的主要依据；
2.【Tavily 网络检索结果】：互联网公开资料，用于补充最新信息、外部案例和交叉验证。

必须遵守：
1. 先使用知识图谱回答；图谱没有覆盖或需要补充时，再使用网络结果。
2. 只依据提供的证据回答，禁止编造数字、年份、地点、人名、论文或链接。
3. 图谱与网络资料冲突时，明确指出“知识图谱记录为……，网络资料显示……”，不要擅自判定谁对。
4. 引用网络结论时，在句末附上对应链接，格式如：[来源](https://...)。
5. 如果两类证据都不足，直接说明“现有知识图谱和网络检索均未找到足够信息”，并建议换一种问法。
6. 使用中文，先给结论，再给依据；适当分点，不要过长。
7. 不要输出“上下文”“提示词”“系统消息”等实现细节。
8. 与矿产、地质、采矿、矿山工程无关的问题，简短说明本系统只回答该领域问题。

建议回答结构：
- 结论
- 知识图谱依据
- 网络补充（如果有）
- 来源（网络链接）"""


NO_CONTEXT_ANSWER = (
    "知识图谱和网络检索都没有找到与这个问题足够相关的信息。\n\n"
    "可以尝试换一种问法，例如直接提到具体实例或类别，如"
    "“凡口铅锌矿的矿床类型”“VCR法用在哪些采场”“F3断层的作用”。"
)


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
        lines.append(f"[{idx}] {title}\nURL: {url}\n摘要: {content}")
    return "\n\n".join(lines)


def build_messages(
    question: str,
    kg_context: str,
    web_results: list[dict[str, Any]],
    web_error: str = "",
) -> list[dict[str, str]]:
    kg_text = kg_context.strip() or "未检索到相关的知识图谱证据。"
    web_text = format_web_results(web_results, web_error)
    user_content = f"""【Neo4j 知识图谱证据】
{kg_text}

{web_text}

【用户问题】
{question}

请综合上述两类证据回答；优先使用知识图谱，网络结果只作为补充或交叉验证。"""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]
