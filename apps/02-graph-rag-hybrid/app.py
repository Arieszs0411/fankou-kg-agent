# -*- coding: utf-8 -*-
"""问答系统综合版：Neo4j 图谱快照 + Tavily 网络检索 + DeepSeek 回答。"""

from __future__ import annotations

import json
import os
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from deepseek_client import DeepSeekClient, DeepSeekError
from kg_retriever import LocalKGRetriever
from prompts import NO_CONTEXT_ANSWER, build_messages
from tavily_client import TavilyClient, TavilyError, build_web_query


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"), static_folder=str(BASE_DIR / "static"))
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
app.json.ensure_ascii = False

MAX_QUESTION_LEN = 500

_kg: LocalKGRetriever | None = None
_llm: DeepSeekClient | None = None
_tavily: TavilyClient | None = None


def setting(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def env_bool(name: str, default: bool = False) -> bool:
    value = setting(name, "1" if default else "0").lower()
    return value in {"1", "true", "yes", "on"}


def get_kg() -> LocalKGRetriever:
    global _kg
    if _kg is None:
        _kg = LocalKGRetriever(BASE_DIR / "graph_data.json")
    return _kg


def get_llm() -> DeepSeekClient:
    global _llm
    if _llm is None:
        _llm = DeepSeekClient(
            api_key=setting("DEEPSEEK_API_KEY"),
            base_url=setting("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            model=setting("DEEPSEEK_MODEL", "deepseek-chat"),
        )
    return _llm


def get_tavily() -> TavilyClient | None:
    """Tavily 未配置时返回 None，系统仍可用纯图谱模式。"""
    global _tavily
    if not env_bool("TAVILY_ENABLED", True):
        return None
    key = setting("TAVILY_API_KEY")
    if not key:
        return None
    if _tavily is None:
        _tavily = TavilyClient(
            api_key=key,
            base_url=setting("TAVILY_BASE_URL", "https://api.tavily.com"),
            search_depth=setting("TAVILY_SEARCH_DEPTH", "advanced"),
            max_results=int(setting("TAVILY_MAX_RESULTS", "5")),
            timeout=int(setting("TAVILY_TIMEOUT", "60")),
        )
    return _tavily


def warm_up() -> None:
    try:
        kg = get_kg()
        app.logger.info("本地图谱已加载：%d 个实例", len(kg.instances))
    except Exception as exc:  # noqa: BLE001
        app.logger.warning("图谱加载失败：%s", exc)


def prepare_answer(
    question: str,
) -> tuple[Any, str, list[dict[str, Any]], str, list[dict[str, str]], bool]:
    """返回 (kg_result, web_query, web_results, web_error, messages)。"""
    kg_result = get_kg().retrieve(question)
    web_query = build_web_query(question, kg_result.primary_names)
    web_results: list[dict[str, Any]] = []
    web_error = ""

    tavily = get_tavily()
    if tavily is None:
        web_error = "未配置 Tavily API Key，当前仅使用知识图谱回答"
    else:
        try:
            web_results = tavily.search(web_query)
        except TavilyError as exc:
            web_error = str(exc)
        except Exception as exc:  # noqa: BLE001
            app.logger.exception("Tavily 检索异常")
            web_error = f"Tavily 网络检索异常：{exc}"

    messages = build_messages(question, kg_result.context, web_results, web_error)
    no_context = not kg_result.context.strip() and not web_results
    return kg_result, web_query, web_results, web_error, messages, no_context


def build_meta(
    kg_result: Any,
    web_query: str,
    web_results: list[dict[str, Any]],
    web_error: str,
) -> dict[str, Any]:
    return {
        "sources": {
            "kg": kg_result.sources,
            "web": web_results,
            "web_error": web_error,
            "web_query": web_query,
        },
        "stats": {
            **kg_result.stats,
            "kg_context_chars": len(kg_result.context),
            "web_count": len(web_results),
            "web_error": web_error,
            "web_query": web_query,
        },
        "context": kg_result.context,
        "terms": kg_result.terms,
    }


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    try:
        kg = get_kg()
        kg_count = len(kg.instances)
        kg_meta = kg.data.get("meta", {})
        kg_ready = True
        kg_error = ""
    except Exception as exc:  # noqa: BLE001
        kg_count = 0
        kg_meta = {}
        kg_ready = False
        kg_error = str(exc)

    deepseek_ready = bool(setting("DEEPSEEK_API_KEY"))
    tavily_key = setting("TAVILY_API_KEY")
    tavily_ready = bool(tavily_key) and env_bool("TAVILY_ENABLED", True)

    status = "ok" if kg_ready and deepseek_ready and tavily_ready else "degraded"
    return jsonify(
        {
            "status": status,
            "kg": {
                "ready": kg_ready,
                "instances": kg_count,
                "entities": int(kg_meta.get("entities") or 0),
                "properties": int(kg_meta.get("properties") or 0),
                "relations": int(kg_meta.get("relations") or 0),
                "error": kg_error,
            },
            "deepseek": {
                "ready": deepseek_ready,
                "model": setting("DEEPSEEK_MODEL", "deepseek-chat"),
            },
            "tavily": {
                "configured": tavily_ready,
                "key_present": bool(tavily_key),
            },
            "time": int(time.time()),
        }
    )


def parse_question() -> tuple[str | None, tuple[Response, int] | None]:
    payload = request.get_json(silent=True) or {}
    question = str(payload.get("question") or "").strip()
    if not question:
        return None, (jsonify({"error": "问题不能为空"}), 400)
    if len(question) > MAX_QUESTION_LEN:
        return None, (jsonify({"error": f"问题过长，请控制在 {MAX_QUESTION_LEN} 字以内"}), 400)
    return question, None


@app.post("/api/chat")
def chat():
    question, error = parse_question()
    if error:
        return error

    try:
        kg_result, web_query, web_results, web_error, messages, no_context = prepare_answer(question)
        answer = NO_CONTEXT_ANSWER if no_context else get_llm().chat(messages)
        meta = build_meta(kg_result, web_query, web_results, web_error)
        return jsonify({"answer": answer, **meta})
    except DeepSeekError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:  # noqa: BLE001
        app.logger.exception("问答失败")
        return jsonify({"error": f"服务暂时不可用：{exc}"}), 500


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/chat/stream")
def chat_stream():
    question, error = parse_question()
    if error:
        return error

    def generate():
        try:
            kg_result, web_query, web_results, web_error, messages, no_context = prepare_answer(question)
            yield sse("meta", build_meta(kg_result, web_query, web_results, web_error))

            if no_context:
                yield sse("delta", {"content": NO_CONTEXT_ANSWER})
                yield sse("done", {"ok": True})
                return

            for chunk in get_llm().stream_chat(messages):
                yield sse("delta", {"content": chunk})
            yield sse("done", {"ok": True})
        except DeepSeekError as exc:
            yield sse("error", {"message": str(exc)})
        except Exception as exc:  # noqa: BLE001
            app.logger.exception("流式问答失败")
            yield sse("error", {"message": f"服务暂时不可用：{exc}"})

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "请求体过大"}), 413


@app.after_request
def security_headers(response: Response) -> Response:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; img-src 'self' data:; connect-src 'self'",
    )
    return response


warm_up()


if __name__ == "__main__":
    host = setting("FLASK_HOST", "127.0.0.1")
    port = int(setting("FLASK_PORT", "5055"))
    debug = env_bool("FLASK_DEBUG", False)
    url = f"http://{host}:{port}"
    if not env_bool("NO_BROWSER", False):
        threading.Timer(1.3, lambda: webbrowser.open(url)).start()
    print(f"\n问答系统综合版：{url}\n")
    app.run(host=host, port=port, debug=debug, threaded=True, use_reloader=False)
