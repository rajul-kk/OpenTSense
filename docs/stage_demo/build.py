"""Inline the extracted JSON, the G84 pilot (if given) and the G73/F46 records into page.src.html -> one page.

Usage: python build.py data.json out.html [pilot.json]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
ARMS = ("pooled", "dwr_pool", "dwr_gmax", "act_class", "ctrl_median")


def records():
    """G73's DFS rows and F46's coverage per tag and arm, copied from their committed records."""
    g73 = json.loads(read(os.path.join(ROOT, "gates/g73/record/result.json")))
    f46 = json.loads(read(os.path.join(ROOT, "gates/f46/record/gated/result.json")))
    return {"g73": {"spearman": g73["spearman_dfs_err"],
                    "rows": [{k: r[k] for k in ("bond", "K", "die", "dfs", "err", "dfs_equal_power")} for r in g73["rows"]]},
            "f46": {"bar": f46["bar"],
                    "scores": {t: {a: {k: s["arms"][a][k] for k in ("group_mean", "group_min", "half_width_K")} for a in ARMS}
                               for t, s in f46["scores"].items()}}}


def inline(text):
    return text.replace("</", "<\\/")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


if __name__ == "__main__":
    pilot = read(sys.argv[3]) if len(sys.argv) > 3 else "null"
    out = (read(os.path.join(HERE, "page.src.html")).replace("__DATA__", inline(read(sys.argv[1])))
           .replace("__PILOT__", inline(pilot)).replace("__RECORDS__", inline(json.dumps(records()))))
    with open(sys.argv[2], "w", encoding="utf-8") as fh:
        fh.write(out)
