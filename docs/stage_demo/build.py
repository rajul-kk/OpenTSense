"""Inline the extracted JSON (and the G84 pilot, if given) into page.src.html -> one self-contained page.

Usage: python build.py data.json out.html [pilot.json]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def inline(path):
    return open(path, encoding="utf-8").read().replace("</", "<\\/") if path else "null"


src = open(os.path.join(HERE, "page.src.html"), encoding="utf-8").read()
out = src.replace("__DATA__", inline(sys.argv[1])).replace("__PILOT__", inline(sys.argv[3] if len(sys.argv) > 3 else None))
open(sys.argv[2], "w", encoding="utf-8").write(out)
