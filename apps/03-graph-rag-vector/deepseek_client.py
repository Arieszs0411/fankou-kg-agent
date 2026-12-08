# -*- coding: utf-8 -*-
"""DeepSeek OpenAI 兼容接口客户端（非流式 + SSE 流式）。"""

from __future__ import annotations

import json
from typing import Iterator

import requests


class DeepSeekError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class DeepSeekClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-flash",
        timeout: tuple[int, int] = (10, 120),
    ):
        if not api_key:
            raise ValueError("DEEPSEEK_API_KEY 为空，请检查 .env")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _payload(
        self,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int,
        stream: bool,
    ) -> dict:
        return {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }

    @staticmethod
    def _error_message(response: requests.Response) -> str:
        try:
            data = response.json()
            error = data.get("error") or {}
            message = error.get("message") or data.get("message") or ""
        except Exception:
            message = (response.text or "").strip()[:300]

        if response.status_code == 401:
            return "DeepSeek API Key 无效或已过期，请检查 .env 中的 DEEPSEEK_API_KEY"
        if response.status_code == 402:
            return "DeepSeek 账户余额不足，请充值后再试"
        if response.status_code == 429:
            return "DeepSeek 请求过于频繁，请稍后再试"
        if response.status_code >= 500:
            return "DeepSeek 服务暂时不可用，请稍后再试"
        return f"DeepSeek 请求失败（HTTP {response.status_code}）：{message or '未知错误'}"

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 3000,
    ) -> str:
        try:
            response = requests.post(
                self.endpoint,
                headers=self._headers(),
                json=self._payload(messages, temperature, max_tokens, False),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise DeepSeekError(f"无法连接 DeepSeek：{exc}") from exc

        if response.status_code != 200:
            raise DeepSeekError(self._error_message(response), response.status_code)

        data = response.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DeepSeekError("DeepSeek 返回格式异常") from exc

    def stream_chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 3000,
    ) -> Iterator[str]:
        try:
            response = requests.post(
                self.endpoint,
                headers=self._headers(),
                json=self._payload(messages, temperature, max_tokens, True),
                timeout=self.timeout,
                stream=True,
            )
        except requests.RequestException as exc:
            raise DeepSeekError(f"无法连接 DeepSeek：{exc}") from exc

        if response.status_code != 200:
            try:
                message = self._error_message(response)
            finally:
                response.close()
            raise DeepSeekError(message, response.status_code)

        try:
            for raw_line in response.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                line = raw_line.strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                choices = data.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                content = delta.get("content")
                if content:
                    yield content
        except requests.RequestException as exc:
            raise DeepSeekError(f"DeepSeek 流式响应中断：{exc}") from exc
        finally:
            response.close()
