# -*- coding: utf-8 -*-
"""
DeepSeek Chat Completions：在 extract_handoff llm_client 基础上增加重试、超时、可选 JSON 模式。
"""
from __future__ import annotations

import json
import random
import re
import time
from typing import Any, Dict, Optional

import httpx

# DeepSeek-R1 等：思考内容可能在 content 中以多种标签包裹（含 Ollama / 部分网关变体）。
_THINK_BLOCKS: tuple[re.Pattern[str], ...] = (
    # think / reasoning 标签在不同发行版中写法不一，用 \x3c/\x3e 避免工具或渲染吃掉尖括号
    re.compile(r"\x3cthink\x3e.*?\x3c/think\x3e", re.DOTALL | re.IGNORECASE),
    re.compile(
        r"\x3credacted_reasoning\x3e.*?\x3c/redacted_reasoning\x3e",
        re.DOTALL | re.IGNORECASE,
    ),
    re.compile(
        r"\x3credacted_thinking\x3e.*?\x3c/redacted_thinking\x3e",
        re.DOTALL | re.IGNORECASE,
    ),
    re.compile(r"\x3cthinking\x3e.*?\x3c/thinking\x3e", re.DOTALL | re.IGNORECASE),
)


def strip_think_tags(text: str) -> str:
    """
    去除推理模型返回的 think / redacted_thinking 块（可多块；逐块删除以减轻错误嵌套的影响）。
    """
    s = text or ""
    changed = True
    while changed:
        changed = False
        for pat in _THINK_BLOCKS:
            ns, n = pat.subn("", s, count=1)
            if n:
                s = ns
                changed = True
                break
    return s.strip()


def clean_llm_json_response(text: str) -> str:
    """
    清洗 LLM 返回、准备 json.loads 的文本：
    1. 去除思考标签
    2. 去除 markdown ``` / ```json 围栏
    3. 从首个 { 或 [ 起截取（去掉前置说明文字）

    对已仅为合法 JSON 的字符串应接近幂等，不影响 DeepSeek-Chat 等直接 JSON 输出。
    """
    s = strip_think_tags(text or "")
    s = re.sub(r"```(?:json)?\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"```", "", s)
    s = s.strip()
    for i, c in enumerate(s):
        if c in "{[":
            return s[i:]
    return s


def normalize_base_url(url: str) -> str:
    u = (url or "").strip().rstrip("/")
    if not u:
        raise ValueError(
            "未配置 API 根地址：请在 config/config.json 的 api.base_url 中填写（或与官方兼容的 OpenAI 风格 base URL）。"
        )
    if not u.endswith("/v1"):
        return u + "/v1"
    return u


def chat_completions_with_stats(
    api_key: str,
    base_url: str,
    model: str,
    prompt: str,
    *,
    temperature: float,
    max_tokens: int,
    timeout: float,
    retries: int,
) -> tuple[str, Dict[str, Any]]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    url = f"{normalize_base_url(base_url)}/chat/completions"
    use_json_object = True
    last_err: Optional[BaseException] = None
    started = time.time()
    attempts = 0

    for attempt in range(max(1, retries)):
        attempts += 1
        data: Dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if use_json_object:
            data["response_format"] = {"type": "json_object"}

        try:
            with httpx.Client(timeout=timeout) as client:
                r = client.post(url, headers=headers, json=data)
                if r.status_code == 400 and use_json_object:
                    use_json_object = False
                    time.sleep(0.2)
                    continue
                if r.status_code == 401:
                    raise RuntimeError(
                        "API 鉴权失败：请检查 DEEPSEEK_API_KEY；若为本机服务，可设置 LLM_LOCAL=1 或调整 LLM_LOCAL_API_KEY。"
                    )
                r.raise_for_status()
                out = r.json()
                raw_content = out["choices"][0]["message"]["content"]
                content = clean_llm_json_response(str(raw_content))
                return content, {
                    "seconds": round(time.time() - started, 6),
                    "attempts": attempts,
                    "retry_calls": max(0, attempts - 1),
                    "success": True,
                }
        except RuntimeError:
            raise
        except (httpx.TimeoutException, httpx.TransportError) as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(min(3.0, 0.5 * (2**attempt)) + random.random() * 0.15)
                continue
            raise RuntimeError(
                "请求超时或网络异常，请检查网络、代理，或增大 config 中 timeout_seconds。"
            ) from e
        except httpx.HTTPStatusError as e:
            last_err = e
            try:
                body = e.response.text[:800]
            except Exception:
                body = ""
            if attempt < retries - 1 and e.response.status_code in (429, 500, 502, 503, 504):
                time.sleep(min(5.0, 0.8 * (2**attempt)))
                continue
            raise RuntimeError(f"DeepSeek API HTTP 错误 {e.response.status_code}：{body}") from e
        except (KeyError, json.JSONDecodeError) as e:
            raise RuntimeError(f"DeepSeek API 返回结构异常：{e}") from e

    raise RuntimeError(str(last_err) if last_err else "未知错误")


def chat_completions(
    api_key: str,
    base_url: str,
    model: str,
    prompt: str,
    *,
    temperature: float,
    max_tokens: int,
    timeout: float,
    retries: int,
) -> str:
    response, _stats = chat_completions_with_stats(
        api_key,
        base_url,
        model,
        prompt,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout,
        retries=retries,
    )
    return response


class DeepSeekClient:
    """与 extract_handoff DeepSeekClient 一致：invoke(prompt, temperature, max_tokens)"""

    def __init__(
        self,
        api_key: Optional[str],
        model: str = "deepseek-chat",
        base_url: str = "https://api.deepseek.com/v1",
        timeout: float = 120.0,
        retries: int = 3,
    ):
        self.api_key = api_key or ""
        self.model = model
        self.base_url = base_url
        self.timeout = timeout
        self.retries = retries
        if not self.api_key:
            raise ValueError(
                "未配置 DEEPSEEK_API_KEY：云端请在 .env 写入密钥；本地 OpenAI 兼容服务请设置 DEEPSEEK_BASE_URL 为本机地址或 LLM_LOCAL=1"
            )

    def invoke(self, prompt: str, temperature: float = 0.7, max_tokens: int = 4096) -> str:
        return chat_completions(
            self.api_key,
            self.base_url,
            self.model,
            prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=self.timeout,
            retries=self.retries,
        )

    def invoke_with_stats(
        self, prompt: str, temperature: float = 0.7, max_tokens: int = 4096
    ) -> tuple[str, Dict[str, Any]]:
        return chat_completions_with_stats(
            self.api_key,
            self.base_url,
            self.model,
            prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=self.timeout,
            retries=self.retries,
        )
