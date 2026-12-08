# -*- coding: utf-8 -*-
"""问答系统+RAG：Neo4j 图谱快照 + BGE-M3 向量 + Tavily 网络 + DeepSeek。"""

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
from vector_retriever import build_vector_retriever


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"), static_folder=str(BASE_DIR / "static"))
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
app.json.ensure_ascii = False

MAX_QUESTION_LEN = 500

_kg: LocalKGRetriever | None = None
_llm: DeepSeekClient | None = None
_tavily: TavilyClient | None = None
_vector = None
_vector_backend = "off"
_vector_note = ""
_vector_initialized = False


def setting(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def resolve_model_path(value: str, default: str) -> str:
    """把 .env 中的相对路径解析为脚本目录的绝对路径（U 盘换机可移植）。

    - 相对路径且本地存在（如 models\\bge-m3）→ 返回 BASE_DIR 下的绝对路径；
    - 绝对路径 → 原样返回；
    - HuggingFace 模型名（如 BAAI/bge-m3）→ 原样返回，由 FlagEmbedding 处理。
    """
    name = (value or default).strip()
    if not name:
        return default
    candidate = Path(name)
    if candidate.is_absolute():
        return str(candidate)
    local = BASE_DIR / name
    if local.exists():
        return str(local.resolve())
    return name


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
            model=setting("DEEPSEEK_MODEL", "deepseek-flash"),
        )
    return _llm


def deepseek_max_tokens() -> int:
    return int(setting("DEEPSEEK_MAX_TOKENS", "3000"))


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


def get_vector():
    """懒加载向量检索器；auto 模式在 BGE 不可用时回退 TF-IDF。"""
    global _vector, _vector_backend, _vector_note, _vector_initialized
    if not env_bool("VECTOR_ENABLED", True):
        _vector_backend = "off"
        _vector_note = "向量检索已关闭"
        return None
    if not _vector_initialized:
        _vector_initialized = True
        _vector, _vector_backend, _vector_note = build_vector_retriever(
            BASE_DIR / "graph_data.json",
            BASE_DIR,
            backend=setting("VECTOR_BACKEND", "auto"),
            use_fp16=env_bool("VECTOR_USE_FP16", False),
            model_name=resolve_model_path(setting("VECTOR_MODEL", "BAAI/bge-m3"), "BAAI/bge-m3"),
            reranker_name=resolve_model_path(setting("VECTOR_RERANKER", "BAAI/bge-reranker-v2-m3"), "BAAI/bge-reranker-v2-m3"),
            use_reranker=env_bool("VECTOR_RERANK", True),
        )
    return _vector


def warm_up() -> None:
    try:
        kg = get_kg()
        app.logger.info("本地图谱已加载：%d 个实例", len(kg.instances))
    except Exception as exc:  # noqa: BLE001
        app.logger.warning("图谱加载失败：%s", exc)
    try:
        get_vector()
        app.logger.info("向量检索：%s（%s）", _vector_backend, _vector_note)
    except Exception as exc:  # noqa: BLE001
        app.logger.warning("向量检索初始化失败：%s", exc)


def prepare_answer(question: str) -> dict[str, Any]:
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

    vector_results: list[dict[str, Any]] = []
    vector_error = ""
    vector = get_vector()
    if vector is None:
        if env_bool("VECTOR_ENABLED", True):
            vector_error = _vector_note or "向量检索不可用"
    else:
        try:
            vector_results = vector.search(
                question,
                top_k=int(setting("VECTOR_TOP_K", "20")),
                top_n=int(setting("VECTOR_TOP_N", "6")),
            )
        except Exception as exc:  # noqa: BLE001
            app.logger.exception("向量检索异常")
            vector_error = f"向量检索异常：{exc}"

    messages = build_messages(
        question,
        kg_result.context,
        web_results,
        web_error,
        vector_results=vector_results,
        vector_error=vector_error,
        vector_backend=_vector_backend,
    )
    no_context = (
        not kg_result.context.strip()
        and not vector_results
        and not web_results
    )
    return {
        "kg_result": kg_result,
        "web_query": web_query,
        "web_results": web_results,
        "web_error": web_error,
        "vector_results": vector_results,
        "vector_error": vector_error,
        "vector_note": _vector_note,
        "messages": messages,
        "no_context": no_context,
    }


def build_meta(prepared: dict[str, Any]) -> dict[str, Any]:
    kg_result = prepared["kg_result"]
    return {
        "sources": {
            "kg": kg_result.sources,
            "vector": prepared["vector_results"],
            "vector_backend": _vector_backend,
            "vector_note": prepared["vector_note"],
            "vector_error": prepared["vector_error"],
            "web": prepared["web_results"],
            "web_error": prepared["web_error"],
            "web_query": prepared["web_query"],
        },
        "stats": {
            **kg_result.stats,
            "kg_context_chars": len(kg_result.context),
            "vector_count": len(prepared["vector_results"]),
            "vector_backend": _vector_backend,
            "web_count": len(prepared["web_results"]),
            "web_error": prepared["web_error"],
            "web_query": prepared["web_query"],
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
    deepseek_model = setting("DEEPSEEK_MODEL", "deepseek-flash")
    deepseek_model_name = (
        "DeepSeek-V4.1-Flash" if deepseek_model == "deepseek-flash" else deepseek_model
    )
    tavily_key = setting("TAVILY_API_KEY")
    tavily_ready = bool(tavily_key) and env_bool("TAVILY_ENABLED", True)

    vector_enabled = env_bool("VECTOR_ENABLED", True)
    vector = get_vector() if vector_enabled else None
    vector_ready = bool(vector)
    vector_error = ""
    if vector_enabled and not vector_ready:
        vector_error = _vector_note or "向量检索不可用"

    status = "ok" if kg_ready and deepseek_ready else "degraded"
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
                "model": deepseek_model,
                "model_name": deepseek_model_name,
            },
            "tavily": {
                "configured": tavily_ready,
                "key_present": bool(tavily_key),
            },
            "vector": {
                "enabled": vector_enabled,
                "ready": vector_ready,
                "backend": _vector_backend,
                "note": _vector_note,
                "error": vector_error,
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
        prepared = prepare_answer(question)
        answer = NO_CONTEXT_ANSWER if prepared["no_context"] else get_llm().chat(
            prepared["messages"], max_tokens=deepseek_max_tokens()
        )
        meta = build_meta(prepared)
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
            prepared = prepare_answer(question)
            yield sse("meta", build_meta(prepared))

            if prepared["no_context"]:
                yield sse("delta", {"content": NO_CONTEXT_ANSWER})
                yield sse("done", {"ok": True})
                return

            for chunk in get_llm().stream_chat(
                prepared["messages"], max_tokens=deepseek_max_tokens()
            ):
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
    port = int(setting("FLASK_PORT", "5057"))
    debug = env_bool("FLASK_DEBUG", False)
    url = f"http://{host}:{port}"
    if not env_bool("NO_BROWSER", False):
        threading.Timer(1.3, lambda: webbrowser.open(url)).start()
    print(f"\n问答系统+RAG：{url}\n")
    app.run(host=host, port=port, debug=debug, threaded=True, use_reloader=False)
