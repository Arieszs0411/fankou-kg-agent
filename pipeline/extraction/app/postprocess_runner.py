#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

from config import package_root_from_app_file
from output_organizer import organize_output


def main() -> int:
    pkg_root = package_root_from_app_file(Path(__file__))
    app_dir = Path(__file__).resolve().parent
    output_dir = pkg_root / "output"
    logs_dir = pkg_root / "logs"
    output_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = logs_dir / f"postprocess_{ts}.log"
    cmd = [
        sys.executable,
        str(app_dir / "core" / "run_postprocess.py"),
        "--output-dir",
        str(output_dir),
    ]
    with open(log_file, "w", encoding="utf-8") as f:
        f.write("Command: " + " ".join(cmd) + "\n")
        f.write("=" * 80 + "\n")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="")
            f.write(line)
        code = proc.wait()
    if code != 0:
        print(f"\n后处理失败，请查看日志：{log_file}")
        return code

    organize_output(output_dir)
    print(f"\n后处理完成，结果目录：{output_dir}")
    print(f"运行日志：{log_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

