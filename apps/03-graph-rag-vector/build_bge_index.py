# -*- coding: utf-8 -*-
"""构建 BGE-M3 + FAISS 索引。

运行前（建议 Python 3.10/3.11 独立环境）：
    pip install FlagEmbedding faiss-cpu torch
    python build_bge_index.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vector_retriever import make_chunks


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="graph_data.json")
    parser.add_argument("--chunks", default="kg_chunks.jsonl")
    parser.add_argument("--index", default="kg_bge_m3.faiss")
    parser.add_argument("--model", default="BAAI/bge-m3")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--max-length", type=int, default=512)
    parser.add_argument("--fp16", action="store_true", help="GPU 上启用半精度")
    args = parser.parse_args()

    import faiss
    import numpy as np
    from FlagEmbedding import BGEM3FlagModel

    base = Path(__file__).resolve().parent
    data_path = (base / args.data).resolve()
    chunks_path = (base / args.chunks).resolve()
    index_path = (base / args.index).resolve()

    data = json.loads(data_path.read_text(encoding="utf-8"))
    chunks = make_chunks(data)
    if not chunks:
        raise SystemExit("没有生成任何文本块")

    chunks_path.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in chunks) + "\n",
        encoding="utf-8",
    )
    print(f"文本块：{len(chunks)} -> {chunks_path}")

    model = BGEM3FlagModel(args.model, use_fp16=args.fp16)
    vectors = model.encode(
        [c["text"] for c in chunks],
        batch_size=args.batch_size,
        max_length=args.max_length,
        return_dense=True,
        return_sparse=False,
        return_colbert_vecs=False,
    )["dense_vecs"]

    vectors = np.asarray(vectors, dtype="float32")
    faiss.normalize_L2(vectors)
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)

    # Windows 下 FAISS 的 C++ FileIOWriter 不能可靠处理中文路径，
    # 先序列化为 bytes，再用 Python 写文件，避免 “could not open ... for writing”。
    serialized = faiss.serialize_index(index)
    index_path.write_bytes(serialized.tobytes())

    print(f"向量维度：{vectors.shape[1]}")
    print(f"索引：{index_path}")
    print("下一步：把 .env 的 VECTOR_BACKEND 改为 bge，然后重启。")


if __name__ == "__main__":
    main()
