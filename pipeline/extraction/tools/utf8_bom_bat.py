# -*- coding: utf-8 -*-
"""
Normalize project *.bat for Windows cmd.exe:
- UTF-8 BOM (so Chinese lines parse correctly on Win10+)
- CRLF line endings (LF-only breaks caret-continuation lines; 'python' may become 'ython')
"""
from __future__ import annotations

import codecs
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# ??????.bat is handled by normalize_oneclick_utf8_nobom_crlf() (UTF-8 without BOM).
NAMES = [
    "\u4e00\u81f4\u6027\u81ea\u68c0.bat",
    "\u6e05\u9664\u7f13\u5b58.bat",
    "\u68c0\u67e5API.bat",
    "\u5b89\u88c5\u73af\u5883.bat",
    "\u4e00\u952e\u8bc4\u6d4b.bat",
]


def _decode_body(body: bytes) -> str:
    for enc in ("utf-8", "gbk", "cp936"):
        try:
            return body.decode(enc)
        except UnicodeDecodeError:
            continue
    return body.decode("utf-8", errors="replace")


def normalize_oneclick_utf8_nobom_crlf() -> None:
    """oneclick bat: UTF-8 no BOM, CRLF only."""
    p = ROOT / "\u4e00\u952e\u62bd\u53d6.bat"
    if not p.is_file():
        return
    data = p.read_bytes()
    if data.startswith(codecs.BOM_UTF8):
        data = data[3:]
    text = _decode_body(data)
    lines = text.splitlines()
    while lines and lines[-1] == "":
        lines.pop()
    out = "\r\n".join(lines) + "\r\n"
    p.write_bytes(out.encode("utf-8"))
    print("utf-8-no-bom+crlf", "oneclick")


def main() -> None:
    for name in NAMES:
        p = ROOT / name
        if not p.is_file():
            continue
        data = p.read_bytes()
        if data.startswith(codecs.BOM_UTF8):
            body = data[3:]
        else:
            body = data
        text = _decode_body(body)
        lines = text.splitlines()
        while lines and lines[-1] == "":
            lines.pop()
        out = "\r\n".join(lines) + "\r\n"
        p.write_bytes(codecs.BOM_UTF8 + out.encode("utf-8"))
        print("bom+crlf", name)
    normalize_oneclick_utf8_nobom_crlf()


if __name__ == "__main__":
    main()
