#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
地学知识图谱抽取 — 入口脚本（对齐 extract_handoff/main.py extract 子命令）。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import shutil
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPT_VERSION = "2026-04-28-acceptance-v1"
PREDICATE_NORMALIZER_VERSION = "2026-04-28-relaxed-v1"
TABLE_EXTRACTION_VERSION = "2026-04-28-table-v1"
POSTPROCESS_VERSION = "2026-04-28-postprocess-v1"
RANDOM_SEED = 42
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ImportError:
        pass


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_filtered_tables_review_csv(path: Path, tables: list[dict]) -> None:
    """导出 C_review / C_skip 表格，便于人工复核过滤阈值。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "source_id",
                "source_file",
                "source_page",
                "table_index",
                "grade",
                "reasons",
                "num_cols",
                "data_rows",
                "numeric_ratio",
                "empty_ratio",
                "header_keyword_hits",
            ]
        )
        for t in tables:
            grade = t.get("table_grade")
            if grade not in {"C_review", "C_skip"}:
                continue
            metrics = ((t.get("table_quality") or {}).get("metrics") or {})
            w.writerow(
                [
                    t.get("source_id", ""),
                    t.get("source_file", ""),
                    t.get("source_page", ""),
                    t.get("table_index", ""),
                    grade,
                    ";".join(t.get("filter_reasons", []) or []),
                    metrics.get("num_cols", ""),
                    metrics.get("data_rows", ""),
                    metrics.get("numeric_ratio", ""),
                    metrics.get("empty_ratio", ""),
                    metrics.get("header_keyword_hits", ""),
                ]
            )


def write_triples_csv(path: Path, kg: dict) -> None:
    """从合并后 KG 导出可读三元组（含实体 label）；末尾列为来源扩展字段。"""
    ents = {e["id"]: e for e in kg.get("entities", [])}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "head_label",
                "relation_type",
                "tail_label",
                "source_entity_ids",
                "sources",
                "source_type",
                "source_file",
                "source_page",
                "source_table",
                "extract_path",
                "template_id",
            ]
        )
        for rel in sorted(
            kg.get("relations", []),
            key=lambda r: (
                str(r.get("source_file", "")),
                str(r.get("source_type", "")),
                str(r.get("relation_type", "")),
                str(r.get("source", "")),
                str(r.get("target", "")),
            ),
        ):
            hid = rel.get("source", "")
            tid = rel.get("target", "")
            hl = ents.get(hid, {}).get("label", "")
            tl = ents.get(tid, {}).get("label", "")
            sp = rel.get("source_page")
            w.writerow(
                [
                    hl,
                    rel.get("relation_type", ""),
                    tl,
                    f"{hid}|{tid}",
                    ";".join(rel.get("sources", []) or []),
                    rel.get("source_type", "text"),
                    rel.get("source_file", "") or "",
                    "" if sp is None else sp,
                    rel.get("source_table", "") or "",
                    rel.get("extract_path", "") or "",
                    rel.get("template_id", "") or "",
                ]
            )


def write_table_triples_csv(path: Path, kg: dict) -> None:
    """仅导出 source_type 为 table 的三元组，列与 triples.csv 一致。"""
    ents = {e["id"]: e for e in kg.get("entities", [])}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "head_label",
                "relation_type",
                "tail_label",
                "source_entity_ids",
                "sources",
                "source_type",
                "source_file",
                "source_page",
                "source_table",
                "extract_path",
                "template_id",
            ]
        )
        for rel in sorted(
            kg.get("relations", []),
            key=lambda r: (
                str(r.get("source_file", "")),
                str(r.get("source_table", "")),
                str(r.get("relation_type", "")),
                str(r.get("source", "")),
                str(r.get("target", "")),
            ),
        ):
            if rel.get("source_type") != "table":
                continue
            hid = rel.get("source", "")
            tid = rel.get("target", "")
            hl = ents.get(hid, {}).get("label", "")
            tl = ents.get(tid, {}).get("label", "")
            sp = rel.get("source_page")
            w.writerow(
                [
                    hl,
                    rel.get("relation_type", ""),
                    tl,
                    f"{hid}|{tid}",
                    ";".join(rel.get("sources", []) or []),
                    rel.get("source_type", "table"),
                    rel.get("source_file", "") or "",
                    "" if sp is None else sp,
                    rel.get("source_table", "") or "",
                    rel.get("extract_path", "") or "",
                    rel.get("template_id", "") or "",
                ]
            )


def main() -> None:
    _load_dotenv()
    random.seed(RANDOM_SEED)

    ap = argparse.ArgumentParser(description="地学知识图谱抽取（DeepSeek API）")
    ap.add_argument(
        "--input",
        "-i",
        default=str(ROOT / "sample_input"),
        help="输入目录（非递归，支持 .docx/.doc/.pdf/.txt）",
    )
    ap.add_argument(
        "--output-dir",
        "-o",
        default=str(ROOT / "output"),
        help="输出目录",
    )
    ap.add_argument(
        "--config",
        "-c",
        default=str(ROOT / "config" / "config.json"),
        help="配置文件路径",
    )
    ap.add_argument(
        "--skip-llm",
        action="store_true",
        help="不调用 LLM：仅解析 PDF/DOCX 表格并写入 extracted_tables.json（用于检查表格识别质量）",
    )
    ap.add_argument(
        "--llm-mode",
        choices=["deepseek", "fallback-only"],
        default="deepseek",
        help="抽取模式：deepseek 调用 API；fallback-only 不调用 LLM，仅使用表格规则保底结果",
    )
    ap.add_argument(
        "--enable-relation-fallback",
        action="store_true",
        help="启用关系型表格 fallback（当前默认开启；该参数用于显式记录实验意图）",
    )
    ap.add_argument(
        "--profile",
        choices=["acceptance", "balanced", "preview"],
        default=None,
        help="运行 profile：acceptance 完整性/一致性优先；balanced 质量速度均衡；preview 快速预检查",
    )
    ap.add_argument("--enable-cache", action="store_true", help="启用 LLM 请求缓存")
    ap.add_argument("--cache-dir", default="./.cache/llm_cache", help="LLM 缓存目录")
    ap.add_argument("--clear-cache", action="store_true", help="运行前清空缓存目录")
    ap.add_argument(
        "--speed-mode",
        choices=["normal", "fast", "ultra-fast"],
        default="normal",
        help="速度模式：normal 保持默认；fast 减少低价值 LLM 请求；ultra-fast 仅规则预检查",
    )
    ap.add_argument("--llm-concurrency", type=int, default=0, help="LLM 并发数，建议 1-4")
    ap.add_argument("--max-llm-calls-per-file", type=int, default=0, help="每文件最大 LLM 调用数，0 表示不限")
    ap.add_argument("--max-chunks-per-file", type=int, default=0, help="每文件最大正文 chunk 数，0 表示不限")
    ap.add_argument("--min-chunk-chars", type=int, default=0, help="短于该字符数的 chunk 跳过，0 表示不跳")
    ap.add_argument("--max-chars-per-chunk", type=int, default=0, help="发送 LLM 前截断 chunk 到指定长度，0 表示不截断")
    ap.add_argument("--geo-keyword-filter", action="store_true", help="跳过不含地质关键词的正文 chunk")
    ap.add_argument("--llm-c-review", action="store_true", help="允许 C_review 表格也进入 LLM")
    ap.add_argument("--skip-c-review-llm", action="store_true", default=True, help="C_review 表格不进 LLM，仅 fallback")
    ap.add_argument(
        "--prompt-version",
        choices=["default", "gt_constrained_v1"],
        default="default",
        help="Prompt 版本：default 保持旧行为；gt_constrained_v1 使用 GT 高频模板约束抽取",
    )
    ap.add_argument("--temperature", type=float, default=None, help="LLM temperature，交付验收默认 0")
    ap.add_argument("--random-seed", type=int, default=RANDOM_SEED, help="随机种子，交付验收默认 42")
    args = ap.parse_args()

    random.seed(args.random_seed)
    input_dir = Path(args.input)
    output_dir = Path(args.output_dir)
    t0 = time.time()
    summary: dict = {
        "ok": False,
        "input_dir": str(input_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "error": None,
        "traceback": None,
        "duration_seconds": None,
    }

    try:
        if not input_dir.exists():
            raise FileNotFoundError(
                f"输入路径不存在：{input_dir}。请将 demo 文本放入 sample_input 或指定 --input。"
            )

        from config import load_json_config, get_llm_settings, get_extract_settings
        from extraction_pipeline import ExtractionPipeline
        from io_utils import scan_document_files
        from schemas import load_ontology_schema

        cfg_path = Path(args.config)
        if not cfg_path.is_absolute():
            cfg_path = ROOT / cfg_path
        cfg = load_json_config(cfg_path)
        cfg["llm"] = get_llm_settings(cfg)
        if args.temperature is not None:
            cfg["llm"]["temperature"] = float(args.temperature)
        ex = get_extract_settings(cfg)
        cache_cleared_before_run = False
        cleared_cache_dirs: list[str] = []
        if args.clear_cache:
            try:
                from clear_cache import clear_llm_cache

                clear_result = clear_llm_cache(ROOT)
                cache_cleared_before_run = bool(clear_result.get("cleared_dirs"))
                cleared_cache_dirs = clear_result.get("cleared_dirs", [])
            except Exception:
                cache_path = Path(args.cache_dir)
                if cache_path.exists():
                    shutil.rmtree(cache_path)
                    cache_path.mkdir(parents=True, exist_ok=True)
                    cache_cleared_before_run = True
                    cleared_cache_dirs = [str(cache_path)]
        profile = args.profile or "custom"
        explicit_max_llm_calls = args.max_llm_calls_per_file > 0
        explicit_max_chunks = args.max_chunks_per_file > 0
        if args.profile == "acceptance":
            args.speed_mode = "normal"
            args.enable_cache = True
            args.enable_relation_fallback = True
            args.llm_concurrency = args.llm_concurrency or 1
            args.llm_c_review = True
            args.geo_keyword_filter = False
            args.max_llm_calls_per_file = args.max_llm_calls_per_file if explicit_max_llm_calls else 0
            args.max_chunks_per_file = args.max_chunks_per_file if explicit_max_chunks else 0
            cfg["llm"]["temperature"] = 0.0
        elif args.profile == "balanced":
            args.speed_mode = "fast"
            args.enable_cache = True
            args.llm_concurrency = args.llm_concurrency or 2
            args.max_llm_calls_per_file = args.max_llm_calls_per_file or 20
            args.max_chunks_per_file = args.max_chunks_per_file or 30
        elif args.profile == "preview":
            args.llm_mode = "fallback-only"
            args.speed_mode = "ultra-fast"
            args.enable_relation_fallback = True

        if args.llm_mode == "fallback-only":
            ex["use_llm"] = False
        else:
            ex["use_llm"] = True
        if args.speed_mode == "ultra-fast":
            ex["use_llm"] = False
        ex.update(
            {
                "enable_cache": args.enable_cache,
                "cache_dir": args.cache_dir,
                "speed_mode": args.speed_mode,
                "llm_concurrency": max(1, min(4, args.llm_concurrency or 1)),
                "max_llm_calls_per_file": args.max_llm_calls_per_file,
                "max_chunks_per_file": args.max_chunks_per_file,
                "min_chunk_chars": args.min_chunk_chars,
                "max_chars_per_chunk": args.max_chars_per_chunk,
                "geo_keyword_filter": args.geo_keyword_filter,
                "llm_c_review": args.llm_c_review,
                "skip_c_review_llm": not args.llm_c_review,
                "relation_fallback_enabled": bool(args.enable_relation_fallback),
                "prompt_version": args.prompt_version,
            }
        )
        cfg["extract"] = ex
        schema = load_ontology_schema(ex["schema_path_resolved"])
        ontology_hash = ""
        try:
            ontology_hash = hashlib.sha256(Path(ex["schema_path_resolved"]).read_bytes()).hexdigest()[:16]
        except Exception:
            ontology_hash = ""
        cfg["ontology_version"] = ontology_hash
        cfg["predicate_normalizer_version"] = PREDICATE_NORMALIZER_VERSION
        cfg["table_extraction_version"] = TABLE_EXTRACTION_VERSION
        cfg["postprocess_version"] = POSTPROCESS_VERSION

        files, input_scan = scan_document_files(input_dir)
        if not files:
            raise FileNotFoundError(
                "未检测到可抽取文档，请将 .docx、.doc、.pdf 或 .txt 文件放入 input 文件夹。"
            )

        output_dir.mkdir(parents=True, exist_ok=True)
        os.environ["DOC_CONVERT_DIR"] = str(output_dir / "_中间文件" / "converted_docs")
        out_sum = output_dir / "run_summary.json"
        out_tables = output_dir / "extracted_tables.json"
        out_review = output_dir / "filtered_tables_review.csv"

        if args.skip_llm:
            from extraction_pipeline import collect_table_blocks_only

            units, tstats = collect_table_blocks_only(input_dir, cfg)
            out_tables.write_text(
                json.dumps(units, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            write_filtered_tables_review_csv(out_review, units)
            summary.update(
                {
                    "ok": True,
                    "skip_llm": True,
                    "llm_mode": args.llm_mode,
                    "profile": profile,
                    "prompt_version": args.prompt_version,
                    "prompt_template_version": PROMPT_VERSION,
                    "ontology_version": ontology_hash,
                    "predicate_normalizer_version": PREDICATE_NORMALIZER_VERSION,
                    "table_extraction_version": TABLE_EXTRACTION_VERSION,
                    "postprocess_version": POSTPROCESS_VERSION,
                    "random_seed": args.random_seed,
                    "model": cfg["llm"].get("model"),
                    "temperature": cfg["llm"].get("temperature"),
                    "files_processed": tstats.get("files_scanned"),
                    "table_count": tstats.get("table_count"),
                    "table_grade_counts": tstats.get("table_grade_counts"),
                    "table_entity_count": 0,
                    "table_relation_count": 0,
                    "table_triple_count": 0,
                    "file_errors": tstats.get("file_errors"),
                    "input_files": tstats.get("input_files") or {
                        "total": input_scan.total,
                        "by_extension": input_scan.by_extension,
                        "processed": input_scan.total - len(tstats.get("file_errors") or []),
                        "failed": len(tstats.get("file_errors") or []),
                        "failed_files": [{"file": x.get("file", ""), "reason": x.get("error", "")} for x in (tstats.get("file_errors") or [])],
                    },
                    "outputs": {
                        "extracted_tables.json": str(out_tables),
                        "filtered_tables_review.csv": str(out_review),
                        "run_summary.json": str(out_sum),
                    },
                }
            )
            summary["duration_seconds"] = round(time.time() - t0, 3)
            out_sum.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            print(
                f"[skip-llm] 表格单元: {tstats.get('table_count')}  输出: {out_tables}"
            )
            print(f"输出目录: {output_dir}")
            return

        if cfg["extract"].get("use_llm", True) and not cfg["llm"].get("api_key_resolved"):
            raise ValueError(
                "未检测到可用的 API 密钥：云端 DeepSeek 请在 .env 中设置 DEEPSEEK_API_KEY；"
                "本地 OpenAI 兼容服务（Ollama / vLLM / LM Studio 等）请将 DEEPSEEK_BASE_URL 指向本机地址（如 http://127.0.0.1:11434/v1），"
                "或设置 LLM_LOCAL=1，无需真实密钥时可省略 DEEPSEEK_API_KEY。"
            )

        pipeline = ExtractionPipeline(cfg, schema)
        kg, chunk_records, run_stats, table_units = pipeline.process_batch(input_dir)

        out_json = output_dir / "extraction_results.json"
        out_kg = output_dir / "kg.json"
        out_entities = output_dir / "entities.csv"
        out_jsonl = output_dir / "extraction_results.jsonl"
        out_csv = output_dir / "triples.csv"
        out_tbl_csv = output_dir / "table_triples.csv"

        write_start = time.time()
        out_json.write_text(json.dumps(kg, ensure_ascii=False, indent=2), encoding="utf-8")
        out_kg.write_text(json.dumps(kg, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(out_entities, "w", encoding="utf-8-sig", newline="") as ef:
            ew = csv.writer(ef)
            ew.writerow(["id", "label", "class", "sources"])
            for ent in sorted(kg.get("entities", []), key=lambda e: (str(e.get("label", "")), str(e.get("id", "")))):
                ew.writerow(
                    [
                        ent.get("id", ""),
                        ent.get("label", ""),
                        ent.get("class", ""),
                        ";".join(ent.get("sources", []) or []),
                    ]
                )
        write_jsonl(out_jsonl, chunk_records)
        write_triples_csv(out_csv, kg)
        write_table_triples_csv(out_tbl_csv, kg)
        write_filtered_tables_review_csv(out_review, table_units)
        out_tables.write_text(
            json.dumps(table_units, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        write_seconds = round(time.time() - write_start, 6)
        timing = run_stats.setdefault("timing", {})
        stage_seconds = timing.setdefault("stage_seconds", {})
        stage_seconds["write_outputs"] = round(float(stage_seconds.get("write_outputs", 0.0)) + write_seconds, 6)

        postprocess_summary = {
            "enabled": True,
            "success": False,
            "clean_entity_count": 0,
            "clean_relation_count": 0,
            "review_entity_count": 0,
            "review_relation_count": 0,
            "error": None,
        }
        try:
            from postprocess.kg_cleaner import run_postprocess

            pmeta = run_postprocess(output_dir)
            postprocess_summary.update(
                {
                    "success": True,
                    "clean_entity_count": pmeta.get("clean_entity_count", 0),
                    "clean_relation_count": pmeta.get("clean_relation_count", 0),
                    "review_entity_count": pmeta.get("review_entity_count", 0),
                    "review_relation_count": pmeta.get("review_relation_count", 0),
                }
            )
        except Exception as pe:  # noqa: BLE001 - 后处理失败不影响原结果
            postprocess_summary["error"] = f"{type(pe).__name__}: {pe}"

        summary.update(
            {
                "ok": True,
                "skip_llm": False,
                "llm_mode": args.llm_mode,
                "profile": profile,
                "prompt_version": args.prompt_version,
                "prompt_template_version": PROMPT_VERSION,
                "ontology_version": ontology_hash,
                "predicate_normalizer_version": PREDICATE_NORMALIZER_VERSION,
                "table_extraction_version": TABLE_EXTRACTION_VERSION,
                "postprocess_version": POSTPROCESS_VERSION,
                "random_seed": args.random_seed,
                "model": cfg["llm"].get("model"),
                "temperature": cfg["llm"].get("temperature"),
                "files_processed": run_stats.get("files_processed"),
                "input_files": run_stats.get("input_files") or {
                    "total": input_scan.total,
                    "by_extension": input_scan.by_extension,
                    "processed": run_stats.get("files_processed", 0),
                    "failed": len(run_stats.get("file_errors") or []),
                    "failed_files": [{"file": x.get("file", ""), "reason": x.get("error", "")} for x in (run_stats.get("file_errors") or [])],
                },
                "chunks": run_stats.get("chunks"),
                "entity_count": run_stats.get("entity_count"),
                "relation_count": run_stats.get("relation_count"),
                "llm_parse_errors_count": run_stats.get("llm_parse_errors_count"),
                "table_count": run_stats.get("table_count"),
                "table_entity_count": run_stats.get("table_entity_count"),
                "table_relation_count": run_stats.get("table_relation_count"),
                "table_triple_count": run_stats.get("table_triple_count"),
                "table_grade_counts": run_stats.get("table_grade_counts"),
                "table_fallback_count": run_stats.get("table_fallback_count"),
                "table_filtered_count": run_stats.get("table_filtered_count"),
                "relation_fallback_enabled": run_stats.get("relation_fallback_enabled"),
                "relation_fallback_triple_count": run_stats.get("relation_fallback_triple_count"),
                "attribute_fallback_triple_count": run_stats.get("attribute_fallback_triple_count"),
                "relation_alignment": (kg.get("metadata", {}) or {}).get("relation_alignment", {}),
                "timing": run_stats.get("timing"),
                "cache": run_stats.get("cache"),
                "speed": run_stats.get("speed"),
                "file_warnings": run_stats.get("file_warnings", []),
                "outputs": {
                    "kg.json": str(out_kg),
                    "entities.csv": str(out_entities),
                    "extraction_results.json": str(out_json),
                    "extraction_results.jsonl": str(out_jsonl),
                    "triples.csv": str(out_csv),
                    "table_triples.csv": str(out_tbl_csv),
                    "extracted_tables.json": str(out_tables),
                    "filtered_tables_review.csv": str(out_review),
                    "clean_entities.csv": str(output_dir / "clean_entities.csv"),
                    "clean_triples.csv": str(output_dir / "clean_triples.csv"),
                    "review_entities.csv": str(output_dir / "review_entities.csv"),
                    "review_triples.csv": str(output_dir / "review_triples.csv"),
                    "kg_clean.json": str(output_dir / "kg_clean.json"),
                    "quality_report.md": str(output_dir / "quality_report.md"),
                    "run_summary.json": str(out_sum),
                },
                "postprocess": postprocess_summary,
            }
        )
        summary["cache"] = summary.get("cache") or {}
        summary["cache"]["cleared_before_run"] = cache_cleared_before_run
        summary["cache"]["cleared_dirs"] = cleared_cache_dirs
        summary["cache"]["cache_key_fields"] = (summary["cache"].get("cache_key_fields") or run_stats.get("cache_key_fields") or [])
        summary["duration_seconds"] = round(time.time() - t0, 3)
        if summary.get("timing"):
            summary["timing"]["total_seconds"] = summary["duration_seconds"]
        out_sum.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

        print(
            f"完成。实体: {kg['metadata']['entity_count']}  关系: {kg['metadata']['relation_count']}"
        )
        timing = summary.get("timing") or {}
        llm_calls = timing.get("llm_calls") or {}
        print(
            "耗时摘要：总耗时 {total}s，LLM 调用 {calls} 次，平均 {avg}s/次，缓存命中 {hits} 次".format(
                total=summary["duration_seconds"],
                calls=llm_calls.get("total_calls", 0),
                avg=llm_calls.get("avg_llm_seconds", 0),
                hits=(summary.get("cache") or {}).get("hit_count", 0),
            )
        )
        print(f"输出目录: {output_dir}")

    except Exception as e:
        summary["error"] = f"{type(e).__name__}: {e}"
        summary["traceback"] = traceback.format_exc()
        summary["duration_seconds"] = round(time.time() - t0, 3)
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "run_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"失败：{summary['error']}", file=sys.stderr)
        raise SystemExit(1) from e


if __name__ == "__main__":
    main()
