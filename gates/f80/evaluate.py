"""F80 verdict from a periodic.py output: validity, then bar 1 (proven >= 75% of runaway) and bar 2 (step counts within 5%).
Usage (repo root): python -B gates/f80/evaluate.py <run.json> <result.json>
"""
import itertools
import json
import sys

WINDOWS, PERIODS, STEPS, DUTIES = ("k0", "k2", "k3"), (0.01, 0.1), (40, 80), (0.5, 0.25)
BAR1, BAR2 = 0.75, 0.05


def verdict(doc):
    """(result dict); INVALID when the rows differ from the plan, a pin moved, a side of a proof is missing, or a proven
    scale leaves its steady peak-to-average bracket (the proof would be wrong)."""
    rows = {(r["window"], r["period_s"], r["steps"], r["duty"]): r for r in doc["rows"]}
    plan = set(itertools.product(WINDOWS, PERIODS, STEPS, DUTIES))
    why = []
    if set(rows) != plan or len(rows) != len(doc["rows"]):
        why.append("rows differ from the plan")
    if not doc.get("pins_unchanged"):
        why.append("a pinned file changed during the run")
    for key in sorted(plan & set(rows)):
        r = rows[key]
        if r["periodic_safe"] is None or r["periodic_runaway"] is None:
            why.append(f"{key}: missing a side of the proof")
        elif not r["steady_peak"][0] <= r["periodic_safe"] <= r["steady_average"][1]:
            why.append(f"{key}: proven scale outside its steady bracket")
    if why:
        return {"verdict": "INVALID", "why": why}
    ratio = {"/".join(map(str, k)): r["periodic_safe"] / r["periodic_runaway"] for k, r in rows.items()}
    step = {f"{w}/{p}/{d}": rows[(w, p, 80, d)]["periodic_safe"] / rows[(w, p, 40, d)]["periodic_safe"] - 1
            for w, p, d in itertools.product(WINDOWS, PERIODS, DUTIES)}
    b1 = all(v >= BAR1 for v in ratio.values())
    b2 = all(abs(v) <= BAR2 for v in step.values())
    return {"verdict": "PASS" if b1 and b2 else "FAIL", "bar1_pass": b1, "bar2_pass": b2,
            "bar1_min_ratio": min(ratio.values()), "bar2_max_abs_change": max(map(abs, step.values())),
            "proven_over_runaway": ratio, "step_change": step}


def main(run, out):
    res = verdict(json.load(open(run, encoding="utf-8")))
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1, allow_nan=False)
        f.write("\n")
    print(res["verdict"])


if __name__ == "__main__":
    main(*sys.argv[1:3])
