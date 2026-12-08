# -*- coding: utf-8 -*-
"""
批量抽取管线：与 extract_handoff/src/extraction/batch_extract.py 逻辑对齐，
输出扩展为 jsonl / csv / summary（由 run_extract 写文件）。

双通道：正文分块抽取 + 表格按单元抽取，结果合并进入同一后处理。
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from tqdm import tqdm
except ImportError:

    def tqdm(x, **kwargs):  # type: ignore
        return x


from chunking import normalize_for_match, split_table_block_into_units, split_text
from deepseek_client import DeepSeekClient, clean_llm_json_response
from io_utils import extract_tables_for_path, read_document_text, scan_document_files
from postprocess import resolve_relations_to_kg
from prompts import build_extraction_prompt, build_table_extraction_prompt
from table_processing import (
    fallback_table_result,
    merge_extraction_results,
    prepare_table_blocks,
    should_send_to_llm,
)

_RAW_PREVIEW_LEN = 800
PROMPT_TEMPLATE_VERSION = "2026-04-28-acceptance-v1"
TABLE_EXTRACTION_VERSION = "2026-04-28-table-v1"
POSTPROCESS_VERSION = "2026-04-28-postprocess-v1"
GEO_TEXT_KEYWORDS = [
    "地层",
    "岩性",
    "矿",
    "构造",
    "断裂",
    "褶皱",
    "侵入",
    "火山",
    "变质",
    "蚀变",
    "样品",
    "分析",
    "元素",
    "异常",
    "Cu",
    "Au",
    "Mo",
]
STAGE_KEYS = [
    "load_docs",
    "chunking",
    "table_extraction",
    "table_filtering",
    "llm_entity_relation_extraction",
    "llm_table_extraction",
    "fallback_extraction",
    "postprocess",
    "write_outputs",
]


def collect_table_blocks_only(input_dir: Path, cfg: dict) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """仅解析表格（不切 LLM），用于质检表格识别。"""
    ex = cfg.get("extract") or {}
    min_r = int(ex.get("table_min_rows", 2))
    min_c = int(ex.get("table_min_cols", 2))
    max_r = int(ex.get("table_max_data_rows_per_unit", 50))
    files, scan_stats = scan_document_files(input_dir)
    all_units: List[Dict[str, Any]] = []
    file_errors: List[dict] = []
    for doc_file in files:
        try:
            raw = extract_tables_for_path(doc_file, min_rows=min_r, min_cols=min_c)
            for t in prepare_table_blocks(raw):
                all_units.extend(split_table_block_into_units(t, max_r))
        except Exception as e:
            file_errors.append({"file": str(doc_file), "error": str(e)})
    stats = {
        "table_count": len(all_units),
        "files_scanned": len(files),
        "file_errors": file_errors,
        "table_grade_counts": {},
        "input_files": {
            "total": scan_stats.total,
            "by_extension": scan_stats.by_extension,
            "processed": len(files) - len(file_errors),
            "failed": len(file_errors),
            "failed_files": [{"file": f.get("file", ""), "reason": f.get("error", "")} for f in file_errors],
        },
    }
    for unit in all_units:
        grade = str(unit.get("table_grade") or "unknown")
        stats["table_grade_counts"][grade] = stats["table_grade_counts"].get(grade, 0) + 1
    return all_units, stats


class ExtractionPipeline:
    """对齐 BatchExtractionPipeline：实体合并键、关系对齐、chunk source 命名。"""

    def __init__(self, config: dict, schema: dict):
        self.config = config
        self._schema = schema
        self.llm_config = config.get("llm") or {}
        self.extract_config = config.get("extract") or {}
        self.use_llm = config.get("extract", {}).get("use_llm", True)
        self._llm: Optional[DeepSeekClient] = None
        self.speed_mode = str(self.extract_config.get("speed_mode", "normal"))
        self.llm_concurrency = max(1, min(4, int(self.extract_config.get("llm_concurrency", 1))))
        self.enable_cache = bool(self.extract_config.get("enable_cache", False))
        self.cache_dir = Path(self.extract_config.get("cache_dir", ".cache/llm_cache"))
        self.llm_c_review = bool(self.extract_config.get("llm_c_review", False))
        self.skip_c_review_llm = bool(self.extract_config.get("skip_c_review_llm", True))
        self.relation_fallback_enabled = bool(self.extract_config.get("relation_fallback_enabled", False))
        self.prompt_version = str(self.extract_config.get("prompt_version", "default"))
        self.max_llm_calls_per_file = int(self.extract_config.get("max_llm_calls_per_file", 0) or 0)
        self.max_chunks_per_file = int(self.extract_config.get("max_chunks_per_file", 0) or 0)
        self.min_chunk_chars = int(self.extract_config.get("min_chunk_chars", 0) or 0)
        self.max_chars_per_chunk = int(self.extract_config.get("max_chars_per_chunk", 0) or 0)
        self.geo_keyword_filter = bool(self.extract_config.get("geo_keyword_filter", False))
        if self.speed_mode == "fast":
            self.min_chunk_chars = self.min_chunk_chars or 100
            self.max_chars_per_chunk = self.max_chars_per_chunk or 2500
            self.max_llm_calls_per_file = self.max_llm_calls_per_file or 20
            self.max_chunks_per_file = self.max_chunks_per_file or 30
            self.geo_keyword_filter = True if "geo_keyword_filter" not in self.extract_config else self.geo_keyword_filter
        elif self.speed_mode == "ultra-fast":
            self.use_llm = False
            self.min_chunk_chars = self.min_chunk_chars or 100
            self.max_chunks_per_file = self.max_chunks_per_file or 8
        self._lock = threading.Lock()
        self.timing: Dict[str, Any] = {
            "total_seconds": 0.0,
            "file_seconds": {},
            "stage_seconds": {key: 0.0 for key in STAGE_KEYS},
            "llm_calls": {
                "total_calls": 0,
                "success_calls": 0,
                "failed_calls": 0,
                "retry_calls": 0,
                "total_llm_seconds": 0.0,
                "avg_llm_seconds": 0.0,
            },
            "llm_call_records": [],
        }
        self.cache_stats = {
            "enabled": self.enable_cache,
            "cache_dir": str(self.cache_dir),
            "hit_count": 0,
            "miss_count": 0,
            "hit_rate": 0.0,
            "cache_key_fields": [
                "input_hash",
                "prompt_version",
                "prompt_template_version",
                "model",
                "temperature",
                "ontology_version",
                "predicate_normalizer_version",
                "table_extraction_version",
                "postprocess_version",
            ],
        }
        if self.enable_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    @property
    def entity_types(self) -> List[str]:
        return self._schema.get("entity_types", [])

    @property
    def relation_types(self) -> List[str]:
        return self._schema.get("relation_types", [])

    def _get_llm(self) -> DeepSeekClient:
        if self._llm is None:
            llm = self.llm_config
            self._llm = DeepSeekClient(
                api_key=llm.get("api_key_resolved"),
                model=llm.get("model", "deepseek-chat"),
                base_url=llm.get("base_url", "https://api.deepseek.com/v1"),
                timeout=float(llm.get("timeout_seconds", 120)),
                retries=int(llm.get("retries", 3)),
            )
        return self._llm

    def _add_stage_seconds(self, stage: str, seconds: float) -> None:
        with self._lock:
            stages = self.timing["stage_seconds"]
            stages[stage] = round(float(stages.get(stage, 0.0)) + seconds, 6)

    def _cache_key(self, *, prompt: str, source: str, llm_kind: str) -> str:
        payload = {
            "model": self.llm_config.get("model", "deepseek-chat"),
            "prompt_template_version": PROMPT_TEMPLATE_VERSION,
            "prompt_version": self.prompt_version,
            "ontology_version": self.config.get("ontology_version", ""),
            "predicate_normalizer_version": self.config.get("predicate_normalizer_version", ""),
            "table_extraction_version": self.config.get("table_extraction_version", TABLE_EXTRACTION_VERSION),
            "postprocess_version": self.config.get("postprocess_version", POSTPROCESS_VERSION),
            "temperature": float(self.llm_config.get("temperature", 0.0)),
            "input_hash": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "source": source,
            "llm_kind": llm_kind,
            "llm_mode": "deepseek" if self.use_llm else "fallback-only",
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _invoke_llm_cached(
        self,
        *,
        prompt: str,
        source: str,
        llm_kind: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        cache_key = self._cache_key(prompt=prompt, source=source, llm_kind=llm_kind)
        cache_path = self.cache_dir / f"{cache_key}.json"
        started = time.time()
        if self.enable_cache and cache_path.is_file():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            seconds = time.time() - started
            with self._lock:
                self.cache_stats["hit_count"] += 1
                calls = self.timing["llm_calls"]
                calls["total_calls"] += 1
                calls["success_calls"] += 1
                self.timing["llm_call_records"].append(
                    {
                        "source": source,
                        "llm_kind": llm_kind,
                        "seconds": round(seconds, 6),
                        "cache_hit": True,
                        "success": True,
                        "retry_calls": 0,
                    }
                )
            return str(data.get("response", ""))

        if self.enable_cache:
            with self._lock:
                self.cache_stats["miss_count"] += 1

        llm = self._get_llm()
        try:
            response, stats = llm.invoke_with_stats(
                prompt, temperature=temperature, max_tokens=max_tokens
            )
            if self.enable_cache:
                cache_path.write_text(
                    json.dumps(
                        {
                            "cache_key": cache_key,
                            "source": source,
                            "llm_kind": llm_kind,
                            "model": self.llm_config.get("model", "deepseek-chat"),
                            "response": response,
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
            with self._lock:
                calls = self.timing["llm_calls"]
                calls["total_calls"] += 1
                calls["success_calls"] += 1
                calls["retry_calls"] += int(stats.get("retry_calls", 0))
                calls["total_llm_seconds"] += float(stats.get("seconds", 0.0))
                self.timing["llm_call_records"].append(
                    {
                        "source": source,
                        "llm_kind": llm_kind,
                        "seconds": round(float(stats.get("seconds", 0.0)), 6),
                        "cache_hit": False,
                        "success": True,
                        "retry_calls": int(stats.get("retry_calls", 0)),
                    }
                )
            return response
        except Exception:
            seconds = time.time() - started
            with self._lock:
                calls = self.timing["llm_calls"]
                calls["total_calls"] += 1
                calls["failed_calls"] += 1
                calls["total_llm_seconds"] += seconds
                self.timing["llm_call_records"].append(
                    {
                        "source": source,
                        "llm_kind": llm_kind,
                        "seconds": round(seconds, 6),
                        "cache_hit": False,
                        "success": False,
                        "retry_calls": 0,
                    }
                )
            raise

    def _finalize_timing(self, total_seconds: float) -> None:
        with self._lock:
            calls = self.timing["llm_calls"]
            calls["total_llm_seconds"] = round(float(calls.get("total_llm_seconds", 0.0)), 6)
            calls["avg_llm_seconds"] = round(
                calls["total_llm_seconds"] / calls["total_calls"], 6
            ) if calls["total_calls"] else 0.0
            self.timing["total_seconds"] = round(total_seconds, 6)
            total_cache = self.cache_stats["hit_count"] + self.cache_stats["miss_count"]
            self.cache_stats["hit_rate"] = round(
                self.cache_stats["hit_count"] / total_cache, 6
            ) if total_cache else 0.0

    def _should_skip_chunk(self, chunk: str, seen: List[str]) -> Optional[str]:
        text = (chunk or "").strip()
        if self.min_chunk_chars and len(text) < self.min_chunk_chars:
            return "too_short"
        if self.geo_keyword_filter and not any(k in text for k in GEO_TEXT_KEYWORDS):
            return "no_geo_keyword"
        if seen:
            from difflib import SequenceMatcher

            if SequenceMatcher(None, seen[-1], text).ratio() >= 0.92:
                return "near_duplicate"
        return None

    @staticmethod
    def _source_meta(
        *,
        source_type: str,
        source_file: str,
        source_page: Optional[int],
        source_table: Optional[str],
    ) -> Dict[str, Any]:
        return {
            "source_type": source_type,
            "source_file": source_file or "",
            "source_page": source_page,
            "source_table": source_table,
        }

    def _finalize_llm_result(
        self,
        result: Dict[str, Any],
        source: str,
        meta: Dict[str, Any],
    ) -> Dict[str, Any]:
        if "triples" in result and "relations" not in result:
            entities: Dict[tuple[str, str], dict] = {}
            relations: List[dict] = []
            for triple in result.get("triples", []) or []:
                if not isinstance(triple, dict):
                    continue
                subject = str(triple.get("subject", "") or "").strip()
                predicate = str(triple.get("predicate", "") or "").strip()
                obj = str(triple.get("object", "") or "").strip()
                if not subject or not predicate or not obj:
                    continue
                subject_type = str(triple.get("subject_type", "") or "Unknown").strip() or "Unknown"
                object_type = str(triple.get("object_type", "") or "Unknown").strip() or "Unknown"
                entities[(subject, subject_type)] = {"name": subject, "type": subject_type, "properties": {}}
                entities[(obj, object_type)] = {"name": obj, "type": object_type, "properties": {}}
                relations.append(
                    {
                        "head": subject,
                        "relation": predicate,
                        "tail": obj,
                        "confidence": triple.get("confidence"),
                        "evidence": triple.get("evidence", ""),
                        "template_id": triple.get("template_id", ""),
                    }
                )
            result["entities"] = list(entities.values())
            result["relations"] = relations
        result["source"] = source
        result.update(meta)
        return result

    def extract_chunk(
        self,
        text: str,
        source: str,
        *,
        source_type: str = "text",
        source_file: str = "",
        source_page: Optional[int] = None,
        source_table: Optional[str] = None,
    ) -> Dict[str, Any]:
        meta = self._source_meta(
            source_type=source_type,
            source_file=source_file,
            source_page=source_page,
            source_table=source_table,
        )
        if not self.use_llm:
            return self._finalize_llm_result(
                {
                    "entities": [],
                    "relations": [],
                    "note": "use_llm_false",
                },
                source,
                meta,
            )
        prompt = build_extraction_prompt(
            text,
            self.entity_types,
            self.relation_types,
            prompt_version=self.prompt_version,
        )
        temp = float(self.llm_config.get("temperature", 0.3))
        max_tokens = int(self.llm_config.get("max_tokens", 4096))
        response: str | None = None
        body_for_parse = ""
        try:
            response = self._invoke_llm_cached(
                prompt=prompt,
                source=source,
                llm_kind="text",
                temperature=temp,
                max_tokens=max_tokens,
            )
            body_for_parse = clean_llm_json_response(response or "")
            result = json.loads(body_for_parse)
            return self._finalize_llm_result(result, source, meta)
        except json.JSONDecodeError as e:
            preview = (body_for_parse or response or "")[:_RAW_PREVIEW_LEN]
            return self._finalize_llm_result(
                {
                    "entities": [],
                    "relations": [],
                    "parse_error": {
                        "error_type": "JSONDecodeError",
                        "error_message": str(e),
                        "raw_response_preview": preview,
                    },
                },
                source,
                meta,
            )
        except Exception as e:
            preview = (response or "")[:_RAW_PREVIEW_LEN]
            return self._finalize_llm_result(
                {
                    "entities": [],
                    "relations": [],
                    "parse_error": {
                        "error_type": type(e).__name__,
                        "error_message": str(e),
                        "raw_response_preview": preview,
                    },
                },
                source,
                meta,
            )

    def extract_table_block(self, table_block: Dict[str, Any]) -> Dict[str, Any]:
        source = str(table_block.get("source_id", "table_unknown"))
        sf = str(table_block.get("source_file", ""))
        page_raw = table_block.get("source_page")
        page: Optional[int]
        if page_raw is None:
            page = None
        elif isinstance(page_raw, int):
            page = page_raw
        else:
            try:
                page = int(page_raw)
            except (TypeError, ValueError):
                page = None
        stbl = str(table_block.get("table_index", ""))
        meta = self._source_meta(
            source_type="table",
            source_file=sf,
            source_page=page,
            source_table=stbl,
        )

        fallback = fallback_table_result(table_block)
        c_review_llm = (
            table_block.get("table_grade") == "C_review"
            and self.use_llm
            and self.llm_c_review
            and not self.skip_c_review_llm
        )
        if not should_send_to_llm(table_block) and not c_review_llm:
            if table_block.get("table_grade") == "C_review" and (
                not self.use_llm or not self.llm_c_review or self.skip_c_review_llm
            ):
                return self._finalize_llm_result(
                    {
                        **fallback,
                        "note": "table_review_fallback",
                        "table_grade": table_block.get("table_grade"),
                        "table_quality": table_block.get("table_quality", {}),
                    },
                    source,
                    meta,
                )
            result = {
                "entities": [],
                "relations": [],
                "note": "table_filtered",
                "table_grade": table_block.get("table_grade"),
                "filter_reasons": table_block.get("filter_reasons", []),
                "table_quality": table_block.get("table_quality", {}),
            }
            return self._finalize_llm_result(result, source, meta)

        if not self.use_llm:
            return self._finalize_llm_result(
                {
                    **fallback,
                    "note": "use_llm_false_table_fallback",
                    "table_grade": table_block.get("table_grade"),
                    "table_quality": table_block.get("table_quality", {}),
                },
                source,
                meta,
            )
        prompt = build_table_extraction_prompt(
            table_block,
            self.entity_types,
            self.relation_types,
            prompt_version=self.prompt_version,
        )
        temp = float(self.llm_config.get("temperature", 0.3))
        max_tokens = int(self.llm_config.get("max_tokens", 4096))
        response: str | None = None
        body_for_parse = ""
        try:
            response = self._invoke_llm_cached(
                prompt=prompt,
                source=source,
                llm_kind="table",
                temperature=temp,
                max_tokens=max_tokens,
            )
            body_for_parse = clean_llm_json_response(response or "")
            result = json.loads(body_for_parse)
            if not isinstance(result, dict):
                raise ValueError("表格 LLM 输出不是 JSON 对象")
            result = merge_extraction_results(
                result,
                fallback,
                include_relation_fallback=self.relation_fallback_enabled,
            )
            result["table_grade"] = table_block.get("table_grade")
            result["table_quality"] = table_block.get("table_quality", {})
            result["table_template"] = table_block.get("table_template")
            return self._finalize_llm_result(result, source, meta)
        except json.JSONDecodeError as e:
            preview = (body_for_parse or response or "")[:_RAW_PREVIEW_LEN]
            result = self._finalize_llm_result(
                {
                    "entities": [],
                    "relations": [],
                    "parse_error": {
                        "error_type": "JSONDecodeError",
                        "error_message": str(e),
                        "raw_response_preview": preview,
                    },
                },
                source,
                meta,
            )
            return merge_extraction_results(
                result,
                fallback,
                include_relation_fallback=self.relation_fallback_enabled,
            )
        except Exception as e:
            preview = (response or "")[:_RAW_PREVIEW_LEN]
            result = self._finalize_llm_result(
                {
                    "entities": [],
                    "relations": [],
                    "parse_error": {
                        "error_type": type(e).__name__,
                        "error_message": str(e),
                        "raw_response_preview": preview,
                    },
                },
                source,
                meta,
            )
            return merge_extraction_results(
                result,
                fallback,
                include_relation_fallback=self.relation_fallback_enabled,
            )

    def process_document(
        self, doc_path: Path
    ) -> Tuple[List[Dict[str, Any]], int, List[Dict[str, Any]], List[Dict[str, str]]]:
        """
        单文档：正文块 + 表格单元依次抽取。
        返回 (chunk/table 记录列表, 表格单元数, 表格单元快照供 extracted_tables.json)。
        """
        ex = self.config.get("extract") or {}
        chunk_size = int(ex.get("chunk_size", 1500))
        overlap = int(ex.get("chunk_overlap", 200))
        min_r = int(ex.get("table_min_rows", 2))
        min_c = int(ex.get("table_min_cols", 2))
        max_rows = int(ex.get("table_max_data_rows_per_unit", 50))

        file_start = time.time()
        out: List[Dict[str, Any]] = []
        doc_warnings: List[Dict[str, str]] = []
        t = time.time()
        text = read_document_text(doc_path)
        self._add_stage_seconds("load_docs", time.time() - t)
        if doc_path.suffix.lower() == ".pdf" and not text.strip():
            doc_warnings.append({"file": str(doc_path), "reason": "该 PDF 可能为扫描件，未能提取有效文本。"})
        if text.strip():
            t = time.time()
            chunks = split_text(text, chunk_size, overlap)
            self._add_stage_seconds("chunking", time.time() - t)
            emitted_chunks = 0
            seen_chunks: List[str] = []
            llm_calls_for_file = 0
            for i, chunk in enumerate(chunks):
                if self.max_chunks_per_file and emitted_chunks >= self.max_chunks_per_file:
                    out.append(
                        self._finalize_llm_result(
                            {"entities": [], "relations": [], "note": "chunk_skipped:max_chunks_per_file"},
                            f"{doc_path.name}_chunk_{i}",
                            self._source_meta(
                                source_type="text",
                                source_file=doc_path.name,
                                source_page=None,
                                source_table=None,
                            ),
                        )
                    )
                    continue
                skip_reason = self._should_skip_chunk(chunk, seen_chunks)
                if skip_reason:
                    out.append(
                        self._finalize_llm_result(
                            {"entities": [], "relations": [], "note": f"chunk_skipped:{skip_reason}"},
                            f"{doc_path.name}_chunk_{i}",
                            self._source_meta(
                                source_type="text",
                                source_file=doc_path.name,
                                source_page=None,
                                source_table=None,
                            ),
                        )
                    )
                    continue
                if self.max_chars_per_chunk and len(chunk) > self.max_chars_per_chunk:
                    chunk = chunk[: self.max_chars_per_chunk]
                if self.max_llm_calls_per_file and llm_calls_for_file >= self.max_llm_calls_per_file:
                    out.append(
                        self._finalize_llm_result(
                            {"entities": [], "relations": [], "note": "chunk_skipped:max_llm_calls_per_file"},
                            f"{doc_path.name}_chunk_{i}",
                            self._source_meta(
                                source_type="text",
                                source_file=doc_path.name,
                                source_page=None,
                                source_table=None,
                            ),
                        )
                    )
                    continue
                emitted_chunks += 1
                seen_chunks.append(chunk)
                if self.use_llm:
                    llm_calls_for_file += 1
                t = time.time()
                out.append(
                    self.extract_chunk(
                        chunk,
                        f"{doc_path.name}_chunk_{i}",
                        source_type="text",
                        source_file=doc_path.name,
                        source_page=None,
                        source_table=None,
                    )
                )
                self._add_stage_seconds("llm_entity_relation_extraction", time.time() - t)

        t = time.time()
        raw_tables = extract_tables_for_path(
            doc_path, min_rows=min_r, min_cols=min_c
        )
        self._add_stage_seconds("table_extraction", time.time() - t)
        table_snapshots: List[Dict[str, Any]] = []
        t = time.time()
        prepared_tables = prepare_table_blocks(raw_tables)
        self._add_stage_seconds("table_filtering", time.time() - t)
        for table in prepared_tables:
            for unit in split_table_block_into_units(table, max_rows):
                table_snapshots.append(copy.deepcopy(unit))
                will_llm = self.use_llm and (
                    should_send_to_llm(unit) or (unit.get("table_grade") == "C_review" and self.llm_c_review)
                )
                if self.max_llm_calls_per_file and will_llm and llm_calls_for_file >= self.max_llm_calls_per_file:
                    out.append(
                        self._finalize_llm_result(
                            {"entities": [], "relations": [], "note": "table_skipped:max_llm_calls_per_file"},
                            str(unit.get("source_id", "table_unknown")),
                            self._source_meta(
                                source_type="table",
                                source_file=str(unit.get("source_file", "")),
                                source_page=unit.get("source_page"),
                                source_table=str(unit.get("table_index", "")),
                            ),
                        )
                    )
                    continue
                if will_llm:
                    llm_calls_for_file += 1
                t = time.time()
                out.append(self.extract_table_block(unit))
                self._add_stage_seconds(
                    "llm_table_extraction" if will_llm else "fallback_extraction",
                    time.time() - t,
                )

        with self._lock:
            self.timing["file_seconds"][doc_path.name] = round(time.time() - file_start, 6)
        return out, len(table_snapshots), table_snapshots, doc_warnings

    @staticmethod
    def _provenance_from_result(result: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "source_type": result.get("source_type", "text"),
            "source_file": result.get("source_file", "") or "",
            "source_page": result.get("source_page"),
            "source_table": result.get("source_table"),
            "source_id": result.get("source", "") or "",
        }

    def process_batch(
        self, input_dir: Path
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]:
        """返回 (merged_kg, chunk_records, run_stats, extracted_table_units)。"""
        batch_start = time.time()
        files, scan_stats = scan_document_files(input_dir)
        if not files:
            raise FileNotFoundError(f"输入路径不存在或无可读文件：{input_dir}")

        all_entities: Dict[str, dict] = {}
        all_relations: List[dict] = []
        llm_parse_errors: List[dict] = []
        chunk_records: List[Dict[str, Any]] = []
        file_errors: List[dict] = []
        file_warnings: List[dict] = []
        table_unit_total = 0
        extracted_table_units: List[Dict[str, Any]] = []
        table_grade_counts: Dict[str, int] = {}
        table_fallback_count = 0
        table_filtered_count = 0
        relation_fallback_triple_count = 0
        attribute_fallback_triple_count = 0

        def _process_one(doc_file: Path):
            try:
                return doc_file, self.process_document(doc_file), None
            except Exception as e:  # pragma: no cover - 汇总到 file_errors
                return doc_file, None, e

        processed: List[tuple[Path, Any, Any]] = []
        if self.llm_concurrency > 1 and self.use_llm:
            with ThreadPoolExecutor(max_workers=self.llm_concurrency) as pool:
                future_map = {pool.submit(_process_one, doc_file): doc_file for doc_file in files}
                for fut in tqdm(as_completed(future_map), total=len(future_map), desc="抽取中"):
                    processed.append(fut.result())
            order = {path.name: idx for idx, path in enumerate(files)}
            processed.sort(key=lambda item: order.get(item[0].name, 0))
        else:
            for doc_file in tqdm(files, desc="抽取中"):
                processed.append(_process_one(doc_file))

        for doc_file, payload, err in processed:
            if err is not None:
                file_errors.append({"file": str(doc_file), "error": str(err)})
                continue
            try:
                results, tcount, table_snaps, doc_warnings = payload
                file_warnings.extend(doc_warnings)
                table_unit_total += tcount
                extracted_table_units.extend(table_snaps)
                for snap in table_snaps:
                    grade = str(snap.get("table_grade") or "unknown")
                    table_grade_counts[grade] = table_grade_counts.get(grade, 0) + 1
                for result in results:
                    chunk_records.append(result)
                    if result.get("fallback_generated"):
                        table_fallback_count += 1
                    relation_fallback_triple_count += int(
                        result.get("relation_fallback_triple_count") or 0
                    )
                    attribute_fallback_triple_count += int(
                        result.get("attribute_fallback_triple_count") or 0
                    )
                    if result.get("note") == "table_filtered":
                        table_filtered_count += 1
                    if "parse_error" in result:
                        pe = result["parse_error"]
                        llm_parse_errors.append(
                            {
                                "source": result.get("source", ""),
                                "error_type": pe.get("error_type", ""),
                                "error_message": pe.get("error_message", ""),
                                "raw_response_preview": pe.get(
                                    "raw_response_preview", ""
                                ),
                            }
                        )
                    prov = self._provenance_from_result(result)
                    for entity in result.get("entities", []):
                        raw_name = entity.get("name", "")
                        norm = normalize_for_match(raw_name)
                        if not norm:
                            continue
                        if norm not in all_entities:
                            all_entities[norm] = {
                                "id": self._generate_id(norm),
                                "label": norm,
                                "class": entity.get("type", "Unknown"),
                                "properties": entity.get("properties", {}),
                                "sources": [result.get("source", "")],
                                "provenance": [prov],
                            }
                        else:
                            src = result.get("source", "")
                            if src and src not in all_entities[norm]["sources"]:
                                all_entities[norm]["sources"].append(src)
                            plist = all_entities[norm].setdefault("provenance", [])
                            if not any(
                                p.get("source_id") == prov.get("source_id")
                                and p.get("source_type") == prov.get("source_type")
                                for p in plist
                            ):
                                plist.append(prov)
                    for rel in result.get("relations", []):
                        head_raw = rel.get("head", "")
                        tail_raw = rel.get("tail", "")
                        all_relations.append(
                            {
                                "head": normalize_for_match(head_raw),
                                "tail": normalize_for_match(tail_raw),
                                "head_raw": head_raw,
                                "tail_raw": tail_raw,
                                "relation_type": rel.get("relation", ""),
                                "source": result.get("source", ""),
                                "source_type": result.get("source_type", "text"),
                                "source_file": result.get("source_file", "") or "",
                                "source_page": result.get("source_page"),
                                "source_table": result.get("source_table"),
                                "extract_path": rel.get("extract_path", ""),
                                "template_id": rel.get("template_id", ""),
                            }
                        )
            except Exception as e:
                file_errors.append({"file": str(doc_file), "error": str(e)})

        t = time.time()
        entities = sorted(all_entities.values(), key=lambda e: (str(e.get("label", "")), str(e.get("id", ""))))
        unique_relations, rel_stats = resolve_relations_to_kg(
            all_entities, all_relations, generate_id=self._generate_id
        )
        unique_relations = sorted(
            unique_relations,
            key=lambda r: (
                str(r.get("source_file", "")),
                str(r.get("source_type", "")),
                str(r.get("relation_type", "")),
                str(r.get("source", "")),
                str(r.get("target", "")),
            ),
        )
        self._add_stage_seconds("postprocess", time.time() - t)

        def _entity_from_table(e: dict) -> bool:
            for p in e.get("provenance") or []:
                if p.get("source_type") == "table":
                    return True
            return False

        table_entity_count = sum(1 for e in entities if _entity_from_table(e))
        table_relation_count = sum(
            1 for r in unique_relations if r.get("source_type") == "table"
        )
        table_triple_count = table_relation_count

        kg = {
            "metadata": {
                "name": "duobaoshan_deepseek_extract_pack",
                "version": "1.0",
                "created": datetime.now().isoformat(),
                "entity_count": len(entities),
                "relation_count": len(unique_relations),
                "table_count": table_unit_total,
                "table_entity_count": table_entity_count,
                "table_relation_count": table_relation_count,
                "table_triple_count": table_triple_count,
                "table_grade_counts": table_grade_counts,
                "table_fallback_count": table_fallback_count,
                "table_filtered_count": table_filtered_count,
                "relation_fallback_enabled": self.relation_fallback_enabled,
                "relation_fallback_triple_count": relation_fallback_triple_count,
                "attribute_fallback_triple_count": attribute_fallback_triple_count,
                "relation_alignment": {
                    "accepted": rel_stats["accepted"],
                    "dropped_duplicate": rel_stats["dropped_duplicate"],
                    "dropped_missing_endpoint": rel_stats["dropped_missing_endpoint"],
                    "dropped_noise_endpoint": rel_stats.get("dropped_noise_endpoint", 0),
                    "auto_added_endpoint_entities": rel_stats.get("auto_added_endpoint_entities", 0),
                    "moved_to_review_missing_endpoint": rel_stats.get("moved_to_review_missing_endpoint", 0),
                    "unresolved_relations": rel_stats["unresolved_relations"],
                },
                "llm_parse_errors": llm_parse_errors,
                "file_errors": file_errors,
            },
            "entities": entities,
            "relations": unique_relations,
        }
        self._finalize_timing(time.time() - batch_start)
        run_stats = {
            "files_processed": len(files),
            "chunks": len(chunk_records),
            "entity_count": len(entities),
            "relation_count": len(unique_relations),
            "llm_parse_errors_count": len(llm_parse_errors),
            "file_errors": file_errors,
            "file_warnings": file_warnings,
            "table_count": table_unit_total,
            "table_entity_count": table_entity_count,
            "table_relation_count": table_relation_count,
            "table_triple_count": table_triple_count,
            "table_grade_counts": table_grade_counts,
            "table_fallback_count": table_fallback_count,
            "table_filtered_count": table_filtered_count,
            "relation_fallback_enabled": self.relation_fallback_enabled,
            "relation_fallback_triple_count": relation_fallback_triple_count,
            "attribute_fallback_triple_count": attribute_fallback_triple_count,
            "input_files": {
                "total": scan_stats.total,
                "by_extension": scan_stats.by_extension,
                "processed": len(files) - len(file_errors),
                "failed": len(file_errors),
                "failed_files": [{"file": f.get("file", ""), "reason": f.get("error", "")} for f in file_errors],
            },
            "timing": self.timing,
            "cache": self.cache_stats,
            "speed": {
                "speed_mode": self.speed_mode,
                "llm_concurrency": self.llm_concurrency,
                "max_llm_calls_per_file": self.max_llm_calls_per_file,
                "max_chunks_per_file": self.max_chunks_per_file,
                "min_chunk_chars": self.min_chunk_chars,
                "max_chars_per_chunk": self.max_chars_per_chunk,
                "geo_keyword_filter": self.geo_keyword_filter,
                "llm_c_review": self.llm_c_review,
                "skip_c_review_llm": self.skip_c_review_llm,
                "relation_fallback_enabled": self.relation_fallback_enabled,
            },
        }
        return kg, chunk_records, run_stats, extracted_table_units

    @staticmethod
    def _generate_id(name: str) -> str:
        return hashlib.md5(name.encode("utf-8")).hexdigest()[:12]


def build_pipeline_from_files() -> Tuple[ExtractionPipeline, Dict[str, Any]]:
    from config import get_extract_settings, get_llm_settings, load_json_config
    from schemas import load_ontology_schema

    cfg = load_json_config()
    cfg["llm"] = get_llm_settings(cfg)
    ex = get_extract_settings(cfg)
    cfg["extract"] = ex
    schema = load_ontology_schema(ex["schema_path_resolved"])
    return ExtractionPipeline(cfg, schema), cfg
