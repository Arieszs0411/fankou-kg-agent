# -*- coding: utf-8 -*-
"""按 50 题题库逐题测试“问答系统+RAG”。

一题一轮：每题一次 POST /api/chat，不共享对话上下文。
结果写入 rag50_raw.json。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import requests
from openpyxl import load_workbook

BASE = Path(__file__).resolve().parent
BANK = BASE / ".." / "dsh" / "大创" / "eval_kit_v1" / "凡口矿图谱问答_50题题库.xlsx"
BANK = BANK.resolve()
OUT = BASE / "rag50_raw.json"
API = "http://127.0.0.1:5057/api/chat"


def load_questions() -> list[dict]:
    wb = load_workbook(BANK, data_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = []
    for r in range(2, ws.max_row + 1):
        qid = ws.cell(r, 1).value
        if not qid:
            continue
        rows.append(
            {
                "id": str(qid).strip(),
                "group": str(ws.cell(r, 2).value or "").strip(),
                "type": str(ws.cell(r, 3).value or "").strip(),
                "question": str(ws.cell(r, 4).value or "").strip(),
                "focus": str(ws.cell(r, 5).value or "").strip(),
                "rubric": str(ws.cell(r, 6).value or "").strip(),
                "has_answer": str(ws.cell(r, 7).value or "").strip(),
            }
        )
    return rows


def main() -> None:
    health = requests.get("http://127.0.0.1:5057/api/health", timeout=10).json()
    questions = load_questions()
    print("questions", len(questions), "vector", health.get("vector"), flush=True)

    results = []
    for idx, q in enumerate(questions, 1):
        started = time.perf_counter()
        try:
            response = requests.post(API, json={"question": q["question"]}, timeout=300)
            elapsed = time.perf_counter() - started
            if response.status_code != 200:
                results.append({**q, "answer": "", "error": f"HTTP {response.status_code}: {response.text[:300]}", "elapsed_s": round(elapsed, 2)})
                print(idx, q["id"], "HTTP", response.status_code, flush=True)
                continue
            data = response.json()
            sources = data.get("sources") or {}
            kg = sources.get("kg") or {}
            web = sources.get("web") or []
            vec = sources.get("vector") or []
            row = {
                **q,
                "answer": data.get("answer") or "",
                "evidence_total": len(kg.get("instances") or []) + len(vec) + len(web),
                "kg_instances": len(kg.get("instances") or []),
                "vector_count": len(vec),
                "vector_backend": sources.get("vector_backend") or "",
                "vector_note": sources.get("vector_note") or "",
                "web_count": len(web),
                "web_error": sources.get("web_error") or "",
                "web_sources": [{"title": x.get("title"), "url": x.get("url")} for x in web],
                "vector_sources": [
                    {"name": x.get("name"), "entity": x.get("entity"), "type": x.get("type"), "score": x.get("rerank_score") or x.get("vector_score")}
                    for x in vec
                ],
                "elapsed_s": round(elapsed, 2),
                "stats": data.get("stats") or {},
                "error": "",
            }
            results.append(row)
            print(idx, q["id"], f"{row['elapsed_s']}s", f"ev={row['evidence_total']}", f"vec={row['vector_count']}", (row["answer"][:45].replace("\n", " ") if row["answer"] else "EMPTY"), flush=True)
        except Exception as exc:  # noqa: BLE001
            elapsed = time.perf_counter() - started
            results.append({**q, "answer": "", "error": f"{type(exc).__name__}: {exc}", "elapsed_s": round(elapsed, 2)})
            print(idx, q["id"], "ERR", exc, flush=True)
        time.sleep(0.8)

    payload = {
        "meta": {
            "system": "问答系统+RAG",
            "api": API,
            "model": health.get("deepseek"),
            "vector": health.get("vector"),
            "tested_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "protocol": "50 题题库，一题一轮，逐题调用 /api/chat",
        },
        "results": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("saved", OUT, "count", len(results), flush=True)


if __name__ == "__main__":
    main()
