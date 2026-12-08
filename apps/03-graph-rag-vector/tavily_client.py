# -*- coding: utf-8 -*-
"""Tavily 网络检索客户端。"""

from __future__ import annotations

import time
from typing import Any

import requests


class TavilyError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class TavilyClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.tavily.com",
        timeout: int = 60,
        search_depth: str = "advanced",
        max_results: int = 5,
    ):
        if not api_key:
            raise ValueError("TAVILY_API_KEY 为空，请检查 .env")
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.search_depth = search_depth
        self.max_results = max_results

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/search"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _error_message(response: requests.Response) -> str:
        try:
            data = response.json()
            detail = data.get("detail") or data.get("error") or data
            if isinstance(detail, dict):
                detail = detail.get("error") or detail.get("message") or str(detail)
        except Exception:
            detail = (response.text or "").strip()[:300]

        if response.status_code == 401:
            return "Tavily API Key 无效或已过期（401），请检查 TAVILY_API_KEY"
        if response.status_code == 429:
            return "Tavily 请求过于频繁或额度不足（429），请稍后再试"
        if response.status_code >= 500:
            return "Tavily 服务暂时不可用，请稍后再试"
        return f"Tavily 检索失败（HTTP {response.status_code}）：{detail or '未知错误'}"

    def search(self, query: str, max_results: int | None = None) -> list[dict[str, Any]]:
        query = (query or "").strip()
        if not query:
            return []

        payload = {
            "query": query[:400],
            "search_depth": self.search_depth,
            "max_results": max_results or self.max_results,
            "include_answer": False,
            "include_raw_content": False,
            "topic": "general",
        }

        # 慢网络下 advanced 可能偶发超时：先重试一次，再降级为 basic。
        depths = [self.search_depth]
        if self.search_depth != "basic":
            depths.append("basic")

        response: requests.Response | None = None
        last_error: Exception | None = None
        for attempt, depth in enumerate(depths):
            payload["search_depth"] = depth
            try:
                response = requests.post(
                    self.endpoint,
                    headers=self._headers(),
                    json=payload,
                    timeout=(10, self.timeout),
                )
            except requests.Timeout as exc:
                last_error = exc
                if attempt < len(depths) - 1:
                    time.sleep(0.8)
                    continue
                raise TavilyError(
                    "Tavily 网络检索超时（已重试），本次回答已回退到知识图谱。"
                    "可以稍后再试，或在 .env 中把 TAVILY_SEARCH_DEPTH 改为 basic。"
                ) from exc
            except requests.RequestException as exc:
                last_error = exc
                if attempt < len(depths) - 1:
                    time.sleep(0.8)
                    continue
                raise TavilyError(f"无法连接 Tavily：{exc}") from exc

            if response.status_code >= 500 and attempt < len(depths) - 1:
                time.sleep(0.8)
                continue
            break

        if response is None:
            raise TavilyError(f"Tavily 网络检索失败：{last_error}")
        if response.status_code != 200:
            raise TavilyError(self._error_message(response), response.status_code)

        try:
            data = response.json()
        except ValueError as exc:
            raise TavilyError("Tavily 返回格式异常") from exc

        results: list[dict[str, Any]] = []
        for item in data.get("results") or []:
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or url or "未命名网页").strip()
            content = str(item.get("content") or "").strip()
            if not url:
                continue
            results.append(
                {
                    "title": title,
                    "url": url,
                    "content": content[:1200],
                    "score": item.get("score", 0),
                    "published_date": item.get("published_date") or "",
                }
            )
        return results


def build_web_query(question: str, primary_names: list[str] | None = None) -> str:
    """把问题与图谱里的核心实例名拼成更适合网络检索的 query。"""
    parts = [question.strip()]
    for name in (primary_names or [])[:1]:
        name = " ".join(str(name or "").split()).strip()
        if name and name not in question and len(name) <= 30:
            parts.append(name)
    return " ".join(part for part in parts if part)[:400]
