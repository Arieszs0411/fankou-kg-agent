#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from postprocess.kg_cleaner import run_postprocess


def main() -> None:
    ap = argparse.ArgumentParser(description="Run postprocess cleaner only")
    ap.add_argument("--output-dir", default="output", help="raw output directory")
    args = ap.parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    meta = run_postprocess(output_dir)
    print("postprocess done:", meta)


if __name__ == "__main__":
    main()

