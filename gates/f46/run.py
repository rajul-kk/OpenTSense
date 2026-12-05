"""F46 (G89) sealed run: group-level conformal margins for ridge_map's buried-die map error on unseen shifts.

Calibration (draft section 8 items 2-3): ridge_map is fitted on G109's train+cal split (16 groups) of each stack (g71
`bot`, s2 `base`). For each of the 3 dry fold seeds, the conformity scores s_cal are the out-of-fold max-over-map
errors over those 16 groups (4 grouped folds), and every arm's half-width q comes from them (dry/probe.py
`_fit_arms`, alpha = 0.10). A test case is covered when its max-over-map error is <= q. A tag's coverage is the
equal-weight mean of its groups' covered fractions, averaged over the 3 seeds.

Bars (registration.md; draft section 8 items 8-9; dry/bar-details.md):
  bar(tag) = max(0.75, 0.90 - sqrt(alpha (1 - alpha) / K_test) - 3 x the dry dwr_pool seed SD of the tag's stack)
  primary  dwr_pool coverage >= bar on g71_workload and s2_workload (the unseen-workload tags)
  control  ctrl_median coverage < bar on both workload tags, else INCONCLUSIVE (reported on every tag; on ihp or
           hotspot a passing ctrl_median makes that tag's secondary (b) INCONCLUSIVE; cva6 is report-only)
  verdict  PASS iff every control holds and both primary conjuncts hold; any refusal or crash is a FAIL record
Secondary bars (outside the verdict): (a) dwr_gmax and act_class on the workload tags; (b) dwr_pool on g71_ihp and
g71_hotspot; (c) the held-out guard on the workload tags at 1% and 5% (seed-averaged per-case unthrottled shares;
paired E - R interval from 10,000 whole-group bootstrap draws, rng 89, linear percentiles). Secondary (a) uses the
stack's dwr_pool delta. The oracle guard sweep, G109's own test split (already unsealed, a continuity check) and
g71_ring are reported or absent, never verdict inputs. delta keeps the owner's single-seed 3 x SD although the
statistic is a 3-seed mean: the looser choice, disclosed.
Usage (from opentsense/): python gates/f46/run.py <cases dir> <out dir>   (record: gates/f46/record/gated)
"""
import json
import shutil
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gates.f46.dry import probe
from gates.g110.run import _sanitise_json, _write_json_atomic
from opentsense import manifest
from opentsense.bench.cases import CaseSet
from opentsense.bench.learned import REGISTRY

ALPHA, FLOOR, N_FOLDS, SEEDS = probe.ALPHA, 0.75, probe.N_FOLDS, probe.SEEDS
BOOT, BOOT_SEED = 10000, 89
DRY = "gates/f46/dry/probe-v2.json"
STACKS = {"g71": ("gates/g109/runs/gated/g71.npz", 1, "g71_ideal"),
          "s2": ("gates/g109/runs/gated/s2.npz", 8, "s2_ideal")}
# tag -> (stack, groups, cases); counts from build_cases.py's registered recipe
TAGS = {"g71_workload": ("g71", 5, 100), "s2_workload": ("s2", 5, 100), "g71_ihp": ("g71", 5, 100),
        "g71_cva6": ("g71", 2, 40), "g71_hotspot": ("g71", 8, 160)}
PRIMARY = ("g71_workload", "s2_workload")
RECORD = ROOT / "gates/f46/record/gated"          # fixed: a non-empty record means F46 has run
SECONDARY_B = ("g71_ihp", "g71_hotspot")
GUARD_SLACK = {0.01: 0.015, 0.05: 0.02}          # (c): E's violation <= target + this
GUARD_VS_R = 0.005                               # (c): E's violation <= R's + 0.5 pp
PINNED = {                                       # registration section 2; the case sets from build.json
    "gates/f46/dry/probe.py": "f7e3c2a51e507ba4f1895297e7859170409b867169a5c3d7f3bef121770277dc",
    "gates/f46/dry/probe-v2.json": "5e62a8c1ba1595c3654662bbbf74a768c1c534694bd5677e8b951f99f83a425b",
    "opentsense/estimate/calibrate.py": "e7bca9379531e9398c248d4e62d2fbfdcec51b4b49623900c60fe82612bb3737",
    "opentsense/bench/learned.py": "5ed51be5f04f0dfbf3b6e66dfa9c7970ac4719eaa0be50a64bd41d23085a798d",
    "opentsense/bench/cases.py": "ba4322c2c4859b2a1aad36aae7ae1e6af8b85da862f02316ad32b4d201b0ebbe",
    "gates/g109/runs/gated/g71.npz": "b4aae7dcfa19cd3fb75c6cbbd3ed3372600883855657366c4a2c493a7e26500d",
    "gates/g109/runs/gated/s2.npz": "909a042db8c04be8f4f06e224df5d6441534ee85913614dfc258d6140c73d50e",
}
CASE_SHA = {                                     # CaseSet.sha256() of each built test set (cases/v1/build.json)
    "g71_workload": "d0b0f4300f289490770f568c0ede45fd7e0df2326a17870f6fe3ae984a2d3f4b",
    "s2_workload": "987199d61d08503e44c5ce60a60423747b659ea39035e590b564d2923bcad2bf",
    "g71_ihp": "faf64765b7d55cb55bb0c7363ba8fb1283d185bdf9b7a25a128566c834d46042",
    "g71_cva6": "f68054da2b73055bdfa990f368131892293aaed611e2f9b9b9cd218476b853ca",
    "g71_hotspot": "32143c03af64c5d6e26fdf16dfe5f609f1fe2205592a3ecdcd61b71f0202f360",
}


def check_pinned():
    bad = [p for p, h in PINNED.items() if manifest.file_sha256(str(ROOT / p)) != h]
    if bad:
        sys.exit(f"inputs differ from the registration: {bad}")


def dry_floors(dry):
    """Per stack: the dry dwr_pool seed SD of group-mean coverage, and the held-out guard E - R seed SD per target."""
    out = {}
    for stack, (_, _, tag) in STACKS.items():
        s = dry["tags"][tag]["summary"]
        out[stack] = {"cov_sd": s["arms"]["dwr_pool"]["coverage_group_mean"]["sd"],
                      "guard_sd": {v: s["guard"][f"v{round(v * 100)}"]["held_out"]["E_minus_R"]["sd"]
                                   for v in probe.TARGET_VIOLS}}
    return out


def bar(k_groups, cov_sd):
    return float(max(FLOOR, 1.0 - ALPHA - (np.sqrt(ALPHA * (1.0 - ALPHA) / k_groups) + 3.0 * cov_sd)))


def check_test_set(name, cs, train):
    """The built tag is all test, has the registered group and case counts, shares no group with train+cal, and
    has G109's sensors, R, dies and map shape."""
    _, k, n = TAGS[name]
    groups = set(cs.group.tolist())
    problems = [
        set(cs.split.tolist()) != {"test"} and "split is not all test",
        (len(groups), cs.N) != (k, n) and f"{len(groups)} groups / {cs.N} cases, registered {k} / {n}",
        groups & set(train.group[train.split != "test"].tolist()) and "a group is also in train+cal",
        not np.array_equal(cs.sensors, train.sensors) and "sensor sites differ from G109's",
        not np.array_equal(cs.R, train.R) and "R differs from G109's",
        list(cs.dies) != list(train.dies) and "dies differ from G109's",
        cs.T.shape[1:] != train.T.shape[1:] and "map shape differs from G109's",
        CASE_SHA[name] != cs.sha256() and "case set differs from build.json's",
    ]
    problems = [p for p in problems if p]
    if problems:
        sys.exit(f"{name}: " + "; ".join(problems))


def calibrate(cs, tc, die, seed):
    """Out-of-fold max-over-map errors and predicted buried peaks over train+cal (whole groups per fold)."""
    s_cal, hat_pk = np.full(len(tc), np.nan), np.full(len(tc), np.nan)
    for fi, ev in probe.group_splits(cs.group[tc], N_FOLDS, seed):
        th = REGISTRY["ridge_map"]().fit(cs, tc[fi]).predict(cs.public(tc[ev]))["T"][:, die]
        s_cal[ev] = np.abs(cs.T[tc[ev], die] - th).max((1, 2))
        hat_pk[ev] = th.max((1, 2))
    if not (np.isfinite(s_cal).all() and np.isfinite(hat_pk).all()):
        sys.exit(f"seed {seed}: out-of-fold calibration left non-finite scores")
    return s_cal, hat_pk


def coverage(s, q, groups):
    cov = (s <= q).astype(np.float64)
    per = {g: float(cov[groups == g].mean()) for g in sorted(set(groups.tolist()))}
    return {"group_mean": float(np.mean(list(per.values()))), "overall": float(cov.mean()),
            "group_min": min(per.values()), "half_width_K": float(np.mean(q)), "per_group": per}


def mean_over_seeds(per_seed):
    keys = ("group_mean", "overall", "group_min", "half_width_K")
    return {**{k: float(np.mean([r[k] for r in per_seed])) for k in keys},
            "per_seed": {k: [r[k] for r in per_seed] for k in keys},
            "per_group": {g: float(np.mean([r["per_group"][g] for r in per_seed])) for g in per_seed[0]["per_group"]}}


def bootstrap_ci(diff, groups, rng):
    """95% group-bootstrap interval of the mean per-case difference (whole groups resampled with replacement)."""
    uniq = sorted(set(groups.tolist()))
    by_g = [diff[groups == g] for g in uniq]
    stats = [np.concatenate([by_g[i] for i in rng.integers(len(uniq), size=len(uniq))]).mean() for _ in range(BOOT)]
    return [float(np.quantile(stats, 0.025)), float(np.quantile(stats, 0.975))]


def score_tag(cs, die, fit, cals, ctx):
    """Arms' coverage on one test set (mean over seeds) and the held-out guard: margins chosen on the train+cal OOF
    predictions, applied to the test predictions of the model fitted on all train+cal."""
    g_tc, feat_tc, true_tc, raw_tc, t_lim = ctx.group, ctx.feat, ctx.true_pk, ctx.raw_pk, ctx.t_lim
    th = fit.predict(cs.public(np.arange(cs.N)))["T"][:, die]
    s = np.abs(cs.T[:, die] - th).max((1, 2))
    hat_pk, true_pk = th.max((1, 2)), cs.T[:, die].max((1, 2))
    raw_pk = cs.readings[:, cs.sensors[:, 0] == die].max(1)
    feat = probe.activity_feature(cs.readings, cs.sensors, die)
    if not all(np.isfinite(x).all() for x in (s, hat_pk, true_pk, raw_pk, feat)):
        sys.exit("non-finite test predictions, maps or readings")
    per_arm, methods = {a: [] for a in probe.ARMS}, []
    masks = {v: {"E": [], "R": []} for v in probe.TARGET_VIOLS}
    for s_cal, hat_cal in cals:
        q, m = probe._fit_arms(s_cal, g_tc, feat_tc, feat, ALPHA)
        bad = [a for a in probe.ARMS if not np.isfinite(q[a]).all()]
        if bad:
            sys.exit(f"non-finite half-width for {bad}")
        methods.append(m)
        for a in probe.ARMS:
            per_arm[a].append(coverage(s, q[a], cs.group))
        for v in probe.TARGET_VIOLS:
            m_e = probe.matched_violation_throughput(true_tc, hat_cal, t_lim, v)["margin_K"]
            m_r = probe.matched_violation_throughput(true_tc, raw_tc, t_lim, v)["margin_K"]
            masks[v]["E"].append(probe.unthrottled_at(hat_pk, t_lim, m_e))
            masks[v]["R"].append(probe.unthrottled_at(raw_pk, t_lim, m_r))
    exc = true_pk > t_lim
    guard = {}
    for v in probe.TARGET_VIOLS:
        u = {p: np.mean(masks[v][p], axis=0) for p in ("E", "R")}   # per-case unthrottled share over the seeds
        guard[f"v{round(v * 100)}"] = {
            "target_viol": v, "t_lim_K": t_lim, "exceed_frac": float(exc.mean()),
            **{f"viol_{p}": float((u[p] * exc).mean()) for p in u},
            **{f"throughput_{p}": float(u[p].mean()) for p in u},
            "E_minus_R": float((u["E"] - u["R"]).mean()),
            "E_minus_R_ci95": bootstrap_ci(u["E"] - u["R"], cs.group, np.random.default_rng(BOOT_SEED)),
            "oracle": {p: probe.matched_violation_throughput(true_pk, pk, t_lim, v)   # swept on these cases: report only
                       for p, pk in (("E", hat_pk), ("R", raw_pk))}}
    return {"arms": {a: mean_over_seeds(r) for a, r in per_arm.items()}, "guard": guard,
            "act_class_bin_methods": methods, "cases": cs.N, "groups": sorted(set(cs.group.tolist()))}


def train_context(tr, die):
    """Train+cal rows (never test) and what calibration and the guard read from them."""
    tc = np.flatnonzero(tr.split != "test")
    true_pk = tr.T[tc, die].max((1, 2))
    return SimpleNamespace(idx=tc, group=tr.group[tc], feat=probe.activity_feature(tr.readings[tc], tr.sensors, die),
                           true_pk=true_pk, raw_pk=tr.readings[tc][:, tr.sensors[:, 0] == die].max(1),
                           t_lim=float(np.quantile(true_pk, 0.70)))


def bars(scores, floors):
    """Primary, control and secondary checks from the scored tags (the module docstring)."""
    b = {t: bar(TAGS[t][1], floors[TAGS[t][0]]["cov_sd"]) for t in TAGS}
    cov = {t: {a: scores[t]["arms"][a]["group_mean"] for a in probe.ARMS} for t in TAGS}
    primary = {t: cov[t]["dwr_pool"] >= b[t] for t in PRIMARY}
    ctrl_fails = {t: cov[t]["ctrl_median"] < b[t] for t in TAGS}       # reported on every tag, cva6 included
    control = {t: ctrl_fails[t] for t in PRIMARY}                       # only the gated tags decide INCONCLUSIVE
    sec_a = {f"{t}/{a}": cov[t][a] >= b[t] for t in PRIMARY for a in ("dwr_gmax", "act_class")}
    sec_b = {t: (cov[t]["dwr_pool"] >= b[t]) if ctrl_fails[t] else "INCONCLUSIVE" for t in SECONDARY_B}
    sec_c = {}
    for t in PRIMARY:
        for v in probe.TARGET_VIOLS:
            g = scores[t]["guard"][f"v{round(v * 100)}"]
            sd = floors[TAGS[t][0]]["guard_sd"][v]
            sec_c[f"{t}/v{round(v * 100)}"] = {
                "ci_lower_gt_0": g["E_minus_R_ci95"][0] > 0, "ge_3sd": g["E_minus_R"] >= 3 * sd,
                "viol_E_le_target": g["viol_E"] <= v + GUARD_SLACK[v],
                "viol_E_le_R": g["viol_E"] <= g["viol_R"] + GUARD_VS_R, "dry_sd": sd}
    for c in sec_c.values():
        c["pass"] = all(c[k] for k in ("ci_lower_gt_0", "ge_3sd", "viol_E_le_target", "viol_E_le_R"))
    verdict = ("INCONCLUSIVE" if not all(control.values()) else "PASS" if all(primary.values()) else "FAIL")
    return {"bar": b, "primary": primary, "control": control, "ctrl_median_fails": ctrl_fails, "verdict": verdict,
            "secondary": {"a": sec_a, "b": sec_b, "c": sec_c}}


def write_record(result, out):
    _write_json_atomic(_sanitise_json(result), out / "result.json")
    manifest.write(str(out / "manifest.json"), {"script": "gates/f46/run.py", "pinned": PINNED, "case_sha256": CASE_SHA})
    RECORD.mkdir(parents=True, exist_ok=True)
    for f in ("result.json", "manifest.json"):
        shutil.copyfile(out / f, RECORD / f)


def score(cases_dir):
    floors = dry_floors(json.loads((ROOT / DRY).read_text(encoding="utf-8")))
    trains = {s: CaseSet.load(str(ROOT / p)) for s, (p, _, _) in STACKS.items()}
    tests = {}
    for t, (stack, _, _) in TAGS.items():                     # every pre-test control before any score
        tests[t] = CaseSet.load(str(Path(cases_dir) / f"{t}.npz"))
        check_test_set(t, tests[t], trains[stack])
    scores, continuity = {}, {}
    for stack, (_, die, _) in STACKS.items():
        tr = trains[stack]
        ctx = train_context(tr, die)
        fit = REGISTRY["ridge_map"]().fit(tr, ctx.idx)
        cals = [calibrate(tr, ctx.idx, die, seed) for seed in SEEDS]
        for t in (t for t in TAGS if TAGS[t][0] == stack):
            scores[t] = score_tag(tests[t], die, fit, cals, ctx)
            print(t, "scored", flush=True)
        g109_test = CaseSet(dict(tr.a, **{k: tr.a[k][tr.split == "test"] for k in
                                          ("T", "P", "readings", "split", "group", "tag", "tpu_workload")}))
        continuity[stack] = score_tag(g109_test, die, fit, cals, ctx)
    return {"dry_floors": floors, "scores": scores, "g109_test_continuity": continuity, **bars(scores, floors)}


def main(cases_dir, out_dir):
    t_start = time.time()
    out = Path(out_dir)
    for d in (out, RECORD):                     # the fixed record makes the run once-only
        if d.exists() and any(d.iterdir()):
            sys.exit(f"{d} is not empty: F46 runs once, from fresh output and record directories")
    out.mkdir(parents=True, exist_ok=True)
    result = {"gate": "F46", "verdict": "FAIL", "failed_control": None}
    try:
        check_pinned()
        result.update(score(cases_dir))
    except (SystemExit, Exception) as e:      # a refusal or crash after the test read is a FAIL too
        result["verdict"] = "FAIL"
        result["failed_control"] = str(e.code) if isinstance(e, SystemExit) else repr(e)
        write_record(result, out)
        raise
    result["wall_s"] = round(time.time() - t_start, 1)
    peak = getattr(psutil.Process().memory_info(), "peak_wset", None)
    result["peak_rss_GB"] = None if peak is None else round(peak / 2**30, 3)
    write_record(result, out)
    print("verdict", result["verdict"], json.dumps({"primary": result["primary"], "control": result["control"]}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
