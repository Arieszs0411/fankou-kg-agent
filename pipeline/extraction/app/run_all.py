#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import queue
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from config import package_root_from_app_file
from output_organizer import organize_output

ALLOW_EXTS = {".docx", ".doc", ".pdf", ".txt"}
INPUT_HINT_FILES = {"请把待抽取文档放在这里.txt"}


def _has_input_files(input_dir: Path) -> bool:
    for p in input_dir.iterdir():
        if p.is_file() and p.name not in INPUT_HINT_FILES and p.suffix.lower() in ALLOW_EXTS:
            return True
    return False


def _scan_input_files(input_dir: Path) -> tuple[list[Path], list[Path]]:
    supported: list[Path] = []
    ignored: list[Path] = []
    for p in sorted(input_dir.iterdir()):
        if not p.is_file() or p.name in INPUT_HINT_FILES:
            continue
        lower_name = p.name.lower()
        if lower_name.startswith("~$") or p.suffix.lower() in {".tmp", ".bak"}:
            ignored.append(p)
            continue
        if p.suffix.lower() in ALLOW_EXTS and p.stat().st_size > 0:
            supported.append(p)
        else:
            ignored.append(p)
    return supported, ignored


def _run_and_log(command: list[str], log_file: Path) -> int:
    progress_re = re.compile(r"抽取中.*?(\d+)/(\d+)")
    with open(log_file, "w", encoding="utf-8") as f:
        f.write("Command: " + " ".join(command) + "\n")
        f.write("=" * 80 + "\n")
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        assert proc.stdout is not None
        q: queue.Queue[str] = queue.Queue()

        def _reader() -> None:
            for line in proc.stdout:  # type: ignore[union-attr]
                q.put(line)

        threading.Thread(target=_reader, daemon=True).start()
        start = time.time()
        last_heartbeat = start
        latest_progress = "已启动"
        while True:
            try:
                line = q.get(timeout=1.0)
                print(line, end="")
                f.write(line)
                m = progress_re.search(line)
                if m:
                    latest_progress = f"已处理 {m.group(1)}/{m.group(2)} 个文件"
            except queue.Empty:
                now = time.time()
                if proc.poll() is not None and q.empty():
                    break
                if now - last_heartbeat >= 8:
                    elapsed = int(now - start)
                    hb = f"[运行中] 当前阶段：抽取执行中，{latest_progress}，已运行 {elapsed} 秒\n"
                    print(hb, end="")
                    f.write(hb)
                    last_heartbeat = now
        return proc.wait()


def main() -> int:
    pkg_root = package_root_from_app_file(Path(__file__))
    app_dir = Path(__file__).resolve().parent
    input_dir = pkg_root / "input"
    output_dir = pkg_root / "output"
    cache_dir = pkg_root / "cache" / "llm_cache"
    logs_dir = pkg_root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    supported, ignored = _scan_input_files(input_dir)
    if not supported:
        print("未检测到可抽取文档，请将 .docx、.doc、.pdf 或 .txt 文件放入 input 文件夹。")
        return 2
    print(f"检测到可处理文档 {len(supported)} 个。")
    if ignored:
        print(f"以下文件暂不处理（格式不支持），共 {len(ignored)} 个：")
        for p in ignored[:20]:
            print(f"- {p.name}")
        if len(ignored) > 20:
            print(f"- ... 其余 {len(ignored) - 20} 个已省略")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = logs_dir / f"run_all_{ts}.log"
    cmd = [
        sys.executable,
        "-u",
        str(app_dir / "core" / "run_extract.py"),
        "--input",
        str(input_dir),
        "--output-dir",
        str(output_dir),
        "--config",
        str(app_dir / "config" / "config.json"),
        "--enable-cache",
        "--cache-dir",
        str(cache_dir),
    ]
    code = _run_and_log(cmd, log_file)
    if code != 0:
        print(f"\n运行失败，请查看日志：{log_file}")
        return code

    organize_output(output_dir)
    print(f"\n运行完成，结果目录：{output_dir}")
    print(f"运行日志：{log_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

