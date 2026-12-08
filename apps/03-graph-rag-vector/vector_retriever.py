# -*- coding: utf-8 -*-
"""向量检索：BGE-M3 + bge-reranker-v2-m3，带本地 TF-IDF 回退。

- bge：真实 BGE-M3 稠密向量 + FAISS + Cross-Encoder 重排；
- local_tfidf：未安装 PyTorch/FlagEmbedding 时仍可运行的轻量向量召回；
- off：关闭向量检索。
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


class VectorUnavailable(RuntimeError):
    pass


def _clean(value: Any) -> str:
    return str(value or "").replace("\x00", "").strip()


def make_chunks(data: dict[str, Any], max_props: int = 12, max_rels: int = 10) -> list[dict[str, Any]]:
    """把图谱实例拆成可检索的文本块。"""
    chunks: list[dict[str, Any]] = []

    for inst in data.get("instances") or []:
        uid = _clean(inst.get("uid"))
        name = _clean(inst.get("name"))
        entity = _clean(inst.get("entity"))
        if not uid or not name:
            continue

        header = f"【实例】{name}（类别：{entity}）"
        props = [
            (_clean(pair[0]), _clean(pair[1]))
            for pair in (inst.get("properties") or [])
            if len(pair) >= 2 and _clean(pair[0])
        ]
        rels = [
            {
                "relation": _clean(rel.get("relation") or rel.get("type")),
                "target_name": _clean(rel.get("target_name")),
                "target_entity": _clean(rel.get("target_entity")),
            }
            for rel in (inst.get("relations") or [])
            if _clean(rel.get("target_name"))
        ]

        if not props and not rels:
            chunks.append(
                {
                    "id": f"{uid}:summary",
                    "uid": uid,
                    "name": name,
                    "entity": entity,
                    "type": "summary",
                    "text": header,
                }
            )
            continue

        for index in range(0, len(props), max_props):
            group = props[index : index + max_props]
            lines = [header, "属性："]
            lines.extend(f"- {key}: {value}" for key, value in group)
            chunks.append(
                {
                    "id": f"{uid}:p{index // max_props}",
                    "uid": uid,
                    "name": name,
                    "entity": entity,
                    "type": "property",
                    "text": "\n".join(lines),
                }
            )

        for index in range(0, len(rels), max_rels):
            group = rels[index : index + max_rels]
            lines = [header, "关系："]
            for rel in group:
                lines.append(
                    f"- {name} -[{rel['relation']}]-> "
                    f"{rel['target_name']}（{rel['target_entity']}）"
                )
            chunks.append(
                {
                    "id": f"{uid}:r{index // max_rels}",
                    "uid": uid,
                    "name": name,
                    "entity": entity,
                    "type": "relation",
                    "text": "\n".join(lines),
                }
            )

    return chunks


def _format_results(rows: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
    output = []
    for row in rows[:top_n]:
        output.append(
            {
                "id": row.get("id", ""),
                "uid": row.get("uid", ""),
                "name": row.get("name", ""),
                "entity": row.get("entity", ""),
                "type": row.get("type", ""),
                "text": row.get("text", ""),
                "vector_score": round(float(row.get("vector_score", 0)), 4),
                "rerank_score": (
                    round(float(row["rerank_score"]), 4)
                    if "rerank_score" in row
                    else None
                ),
            }
        )
    return output


class LocalTFIDFRetriever:
    """不依赖 GPU/PyTorch 的轻量向量召回，用于 BGE 未安装时的回退。"""

    backend = "local_tfidf"

    def __init__(self, chunks: list[dict[str, Any]]):
        if not chunks:
            raise VectorUnavailable("没有可检索的图谱文本块")
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
        except ImportError as exc:
            raise VectorUnavailable("缺少 scikit-learn，无法启用本地向量检索") from exc

        self.chunks = chunks
        self.vectorizer = TfidfVectorizer(
            analyzer="char",
            ngram_range=(1, 3),
            min_df=1,
            max_features=60000,
            sublinear_tf=True,
        )
        self.matrix = self.vectorizer.fit_transform([c["text"] for c in chunks])

    def search(self, query: str, top_k: int = 20, top_n: int = 6) -> list[dict[str, Any]]:
        from sklearn.metrics.pairwise import cosine_similarity

        qv = self.vectorizer.transform([query])
        scores = cosine_similarity(qv, self.matrix).ravel()
        order = scores.argsort()[::-1][:top_k]
        rows = []
        for idx in order:
            if scores[idx] <= 0:
                continue
            row = dict(self.chunks[int(idx)])
            row["vector_score"] = float(scores[idx])
            rows.append(row)
        return _format_results(rows, top_n)


class BGEVectorRetriever:
    """BGE-M3 召回 + bge-reranker-v2-m3 重排。"""

    backend = "bge_m3"

    def __init__(
        self,
        chunks_path: Path,
        index_path: Path,
        model_name: str = "BAAI/bge-m3",
        reranker_name: str = "BAAI/bge-reranker-v2-m3",
        use_fp16: bool = False,
        use_reranker: bool = True,
    ):
        try:
            import faiss
            import numpy as np
            from FlagEmbedding import BGEM3FlagModel, FlagReranker
        except ImportError as exc:
            raise VectorUnavailable(
                "缺少 BGE 依赖，请安装 FlagEmbedding、faiss-cpu 和 torch"
            ) from exc

        if not chunks_path.exists():
            raise VectorUnavailable(f"缺少向量文本块：{chunks_path}")
        if not index_path.exists():
            raise VectorUnavailable(
                f"缺少 BGE 索引：{index_path}，请先运行 build_bge_index.py"
            )

        self.faiss = faiss
        self.np = np
        self.model = BGEM3FlagModel(model_name, use_fp16=use_fp16)
        self.reranker = (
            FlagReranker(reranker_name, use_fp16=use_fp16)
            if use_reranker
            else None
        )
        # 与 build_bge_index.py 对应：用 bytes 读写，绕开 FAISS 对中文路径的限制。
        self.index = faiss.deserialize_index(
            np.frombuffer(index_path.read_bytes(), dtype="uint8")
        )
        self.chunks = [
            json.loads(line)
            for line in chunks_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.top_k = 20
        self.top_n = 6

    def search(self, query: str, top_k: int = 20, top_n: int = 6) -> list[dict[str, Any]]:
        qvec = self.model.encode(
            [query],
            max_length=256,
            return_dense=True,
            return_sparse=False,
            return_colbert_vecs=False,
        )["dense_vecs"]
        qvec = self.np.asarray(qvec, dtype="float32")
        self.faiss.normalize_L2(qvec)

        scores, ids = self.index.search(qvec, top_k)
        candidates = []
        for score, idx in zip(scores[0], ids[0]):
            if idx < 0 or idx >= len(self.chunks):
                continue
            row = dict(self.chunks[int(idx)])
            row["vector_score"] = float(score)
            candidates.append(row)

        if not candidates:
            return []

        # 没有 reranker 时直接按向量相似度排序；CPU 上更快。
        if self.reranker is None:
            candidates.sort(key=lambda x: x["vector_score"], reverse=True)
            return _format_results(candidates, top_n)

        pairs = [[query, row["text"][:2000]] for row in candidates]
        rerank_scores = self.reranker.compute_score(
            pairs,
            normalize=True,
            max_length=512,
        )
        if isinstance(rerank_scores, float):
            rerank_scores = [rerank_scores]

        for row, score in zip(candidates, rerank_scores):
            row["rerank_score"] = float(score)
        candidates.sort(key=lambda x: x["rerank_score"], reverse=True)

        filtered = [row for row in candidates if row["rerank_score"] >= 0.30]
        return _format_results(filtered or candidates, top_n)


def build_vector_retriever(
    graph_data_path: Path,
    base_dir: Path,
    backend: str = "auto",
    use_fp16: bool = False,
    model_name: str = "BAAI/bge-m3",
    reranker_name: str = "BAAI/bge-reranker-v2-m3",
    use_reranker: bool = True,
) -> tuple[Any | None, str, str]:
    """
    返回 (retriever, backend, note)。

    auto：优先 BGE；BGE 依赖/索引缺失时自动回退 local_tfidf；
    bge：强制 BGE，失败则返回 None 和错误；
    local：只使用 TF-IDF；
    off：关闭。
    """
    backend = (backend or "auto").lower().strip()
    if backend == "off":
        return None, "off", "向量检索已关闭"

    data = json.loads(Path(graph_data_path).read_text(encoding="utf-8"))
    chunks = make_chunks(data)

    if backend in {"bge", "auto"}:
        try:
            retriever = BGEVectorRetriever(
                base_dir / "kg_chunks.jsonl",
                base_dir / "kg_bge_m3.faiss",
                model_name=model_name,
                reranker_name=reranker_name,
                use_fp16=use_fp16,
                use_reranker=use_reranker,
            )
            note = (
                "BGE-M3 + bge-reranker-v2-m3 已启用"
                if use_reranker
                else "BGE-M3 已启用（CPU 模式，未加载 reranker）"
            )
            return retriever, "bge_m3", note
        except Exception as exc:  # noqa: BLE001
            if backend == "bge":
                return None, "bge_m3", f"BGE 初始化失败：{exc}"
            note = f"BGE 未就绪，回退本地 TF-IDF：{exc}"
    else:
        note = "使用本地 TF-IDF 向量召回"

    try:
        return LocalTFIDFRetriever(chunks), "local_tfidf", note
    except Exception as exc:  # noqa: BLE001
        return None, "off", f"向量检索不可用：{exc}"
