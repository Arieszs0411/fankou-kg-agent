#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DeepSeek API 连接检查。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = "在此填入你的DeepSeek API Key"


def _windows_utf8_stdio() -> None:
    """避免 Windows 下重定向到文件时使用 GBK，导致 type 查看为乱码。"""
    if sys.platform != "win32":
        return
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


def load_config() -> dict:
    path = ROOT / "config" / "config.json"
    if not path.is_file():
        raise FileNotFoundError("未找到 config/config.json")
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_base_url(url: str) -> str:
    """与 deepseek_client 一致：补全 /v1；不以官方地址作为空值默认（须由配置明确填写）。"""
    u = (url or "").strip().rstrip("/")
    if not u:
        raise ValueError("base_url 为空")
    return u if u.endswith("/v1") else u + "/v1"


def main() -> int:
    _windows_utf8_stdio()
    ap = argparse.ArgumentParser(description="检查 DeepSeek API Key")
    ap.add_argument("--check-key-only", action="store_true", help="只检查 Key 是否已配置，不发起网络请求")
    args = ap.parse_args()
    cfg = load_config()
    api = cfg.get("api") or {}
    key = (api.get("api_key") or "").strip()
    if not key or key == PLACEHOLDER or key.startswith("在此填入"):
        print("API Key 未配置：请打开 config/config.json 填写 api.api_key。")
        return 2
    if args.check_key_only:
        print("API Key 已配置。")
        return 0
    base_raw = (api.get("base_url") or "").strip()
    if not base_raw or base_raw.startswith("在此填入"):
        print("API 地址未配置：请打开 config/config.json 填写 api.base_url（内网 OpenAI 兼容服务的根地址，可带或不带 /v1）。")
        return 2
    try:
        url = normalize_base_url(base_raw) + "/chat/completions"
    except ValueError as e:
        print(f"API 地址无效：{e}")
        return 2
    payload = {
        "model": api.get("model", "deepseek-chat"),
        "messages": [{"role": "user", "content": "请只回复 OK"}],
        "temperature": 0,
        "max_tokens": 8,
    }
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=30) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code == 401:
                snippet = ""
                try:
                    snippet = (resp.text or "").strip().replace("\n", " ")[:400]
                except Exception:
                    pass
                print("API 鉴权失败（HTTP 401）：config\\config.json 里的 api.api_key 未被服务端接受。")
                if snippet:
                    print(f"服务端提示：{snippet}")
                print(
                    "请核对：① 若用官方 DeepSeek，请到 https://platform.deepseek.com 申请/刷新 API Key；"
                    "② 若用 Ollama 等本机模型，请将 api.base_url 改为 http://127.0.0.1:11434/v1（或内网 Ollama 地址），api_key 可填任意非空字符串（如 ollama）。"
                )
                return 3
            if resp.status_code == 403:
                snippet = ""
                try:
                    snippet = (resp.text or "").strip().replace("\n", " ")[:400]
                except Exception:
                    pass
                print(f"API 拒绝访问（HTTP 403）。" + (f" 详情：{snippet}" if snippet else ""))
                return 3
            resp.raise_for_status()
        print("API 连接正常。")
        return 0
    except Exception as exc:  # noqa: BLE001 - 面向交付版输出清晰错误
        print(f"API 检查失败：{type(exc).__name__}: {exc}")
        return 4


if __name__ == "__main__":
    sys.exit(main())
