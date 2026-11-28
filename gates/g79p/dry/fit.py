"""G79p dry fit (train + cal only): APOLLO-style regional meter against baselines and controls (draft.md).

Usage: python gates/g79p/dry/fit.py <extract dir> <out json>
Reads <extract dir>/{labels.json,toggles/<prog>.npz,manifest.json} and G81b's timeline.csv per program.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from gates.g81b.windows import LEN as WINDOW_CYCLES
from opentsense.power import meter

G81B_RUN = ROOT / "gates" / "g81b" / "runs" / "main"
N_GRID = (8, 16, 32, 64)
BITS = (8, 4)
QUAD = [[(iy // 2) * 2 + ix // 2 for ix in range(4)] for iy in range(4)]   # as gates/g81b/evaluate.py
TO_QUAD = np.eye(4)[[QUAD[r // 4][r % 4] for r in range(16)]]   # (16 regions, 4 quadrants) summing matrix


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def timeline(path):
    """{end cycle: 16 region toggle counts} from a G81b timeline.csv (partial footer row skipped)."""
    out = {}
    for line in Path(path).read_text().split():
        v = [int(x) for x in line.split(",")]
        if v[0] > 0:
            out[v[0]] = np.asarray(v[1:17], dtype=float)
    return out


def load(extract_dir):
    """Per program: split, X (windows, signals), Y (windows, 16) in mW, region counters C (windows, 16), starts."""
    labels = json.loads((extract_dir / "labels.json").read_text())
    data = {}
    for prog, rec in labels["programs"].items():
        if rec["split"] not in ("train", "cal"):
            raise ValueError(f"{prog}: split {rec['split']} is sealed for the dry fit")
        z = np.load(extract_dir / "toggles" / f"{prog}.npz")
        wins = rec["windows"]
        starts = [w["start_cycle"] for w in wins]
        if list(z["start_cycles"]) != starts:
            raise ValueError(f"{prog}: toggle and label windows differ")
        tl = timeline(G81B_RUN / prog / "timeline.csv")
        data[prog] = {
            "split": rec["split"],
            "X": z["toggles"].astype(float),
            "Y": np.asarray([np.ravel(w["regions_4x4_W"]) for w in wins]) * 1e3,
            "C": np.stack([tl[s + WINDOW_CYCLES] for s in starts]),
            "starts": np.asarray(starts)}
    return data


def stack(data, progs, key):
    return np.vstack([data[p][key] for p in progs])


def scores(Y, P, groups):
    """RMSE (mW) per region pooled, relative to mean region power; total and quadrant RMSE; per-program region RMSE."""
    E = P - Y
    out = {"region_rmse_mW": float(np.sqrt(np.mean(E ** 2))),
               "region_rel": float(np.sqrt(np.mean(E ** 2)) / Y.mean()),
               "quadrant_rmse_mW": float(np.sqrt(np.mean((E @ TO_QUAD) ** 2))),
               "total_rmse_mW": float(np.sqrt(np.mean((P.sum(1) - Y.sum(1)) ** 2))),
               "total_rel": float(np.sqrt(np.mean((P.sum(1) - Y.sum(1)) ** 2)) / Y.sum(1).mean())}
    out["per_program_region_rmse_mW"] = {g: float(np.sqrt(np.mean(E[groups == g] ** 2))) for g in np.unique(groups)}
    return out


class Meter:
    """Selection and refit on one training set; predict for any windows of the same signal table."""

    def __init__(self, X, Y, sel, bits=None):
        self.sel = sel
        self.b, self.W = meter.fit_linear(X[:, sel], Y)
        if bits:
            self.W = meter.quantise(self.W, bits)

    def __call__(self, X):
        return meter.predict(X[:, self.sel], self.b, self.W)


def fit_counters(C, Y):
    """B1: per-region univariate fit of region power on that region's toggle count."""
    coefs = [np.polyfit(C[:, r], Y[:, r], 1) for r in range(16)]
    return lambda Cq: np.stack([np.polyval(coefs[r], Cq[:, r]) for r in range(16)], axis=1)


def fit_total(X, Y):
    """B2: total power on the total toggle count, split by the train-mean region shares."""
    a = np.polyfit(X.sum(1), Y.sum(1), 1)
    share = Y.sum(0) / Y.sum()
    return lambda Xq: np.outer(np.polyval(a, Xq.sum(1)), share)


def entry_order(X, Y):
    """Columns of X in the order they enter the shared Lasso path, max(N_GRID) of them; selection for N is [:N]."""
    cols = meter.distinct_columns(X)
    return cols[meter.select_shared(X[:, cols], Y, max(N_GRID))]


def lopo(data, train):
    """Leave-one-program-out on train: per held-out program, the entry order fitted on the other programs."""
    orders = {}
    for held in train:
        rest = [p for p in train if p != held]
        orders[held] = entry_order(stack(data, rest, "X"), stack(data, rest, "Y"))
    return orders


def run(extract_dir, out_path):
    t0 = time.perf_counter()
    data = load(extract_dir)
    train = sorted(p for p in data if data[p]["split"] == "train")
    cal = sorted(p for p in data if data[p]["split"] == "cal")
    Xt, Yt, Ct = (stack(data, train, k) for k in "XYC")
    Xc, Yc, Cc = (stack(data, cal, k) for k in "XYC")
    gt = np.concatenate([[p] * len(data[p]["Y"]) for p in train])
    gc = np.concatenate([[p] * len(data[p]["Y"]) for p in cal])

    res = {"gate": "G79p", "stage": "dry-fit", "train": train, "cal": cal, "n_grid": list(N_GRID),
               "windows": {"train": len(Yt), "cal": len(Yc)},
               "candidates": {"signals": int(Xt.shape[1]), "distinct_varying_on_train": len(meter.distinct_columns(Xt))},
               "inputs": {str(p.relative_to(extract_dir)): sha256(p)
                       for p in [extract_dir / "labels.json", extract_dir / "manifest.json"]
                       + sorted((extract_dir / "toggles").glob("*.npz"))}}

    orders = lopo(data, train)
    lopo_res = {}
    for n in N_GRID:
        P = np.vstack([Meter(stack(data, [q for q in train if q != p], "X"),
                             stack(data, [q for q in train if q != p], "Y"), orders[p][:n])(data[p]["X"])
                       for p in train])
        sets = [set(orders[p][:n].tolist()) for p in train]
        jacc = [len(a & b) / len(a | b) for i, a in enumerate(sets) for b in sets[i + 1:]]
        lopo_res[n] = dict(scores(Yt, P, gt), selection_jaccard_mean=float(np.mean(jacc)))
    res["lopo_train"] = {str(n): v for n, v in lopo_res.items()}
    n_best = min(N_GRID, key=lambda n: lopo_res[n]["region_rmse_mW"])
    res["n_chosen_by_lopo"] = n_best

    # Baselines, LOPO on train and fitted on all train for cal.
    b1_lopo = np.vstack([fit_counters(stack(data, [q for q in train if q != p], "C"),
                                      stack(data, [q for q in train if q != p], "Y"))(data[p]["C"]) for p in train])
    b2_lopo = np.vstack([fit_total(stack(data, [q for q in train if q != p], "X"),
                                   stack(data, [q for q in train if q != p], "Y"))(data[p]["X"]) for p in train])
    b0_lopo = np.vstack([np.tile(stack(data, [q for q in train if q != p], "Y").mean(0), (len(data[p]["Y"]), 1))
                         for p in train])
    res["lopo_train_baselines"] = {"B0_constant": scores(Yt, b0_lopo, gt), "B1_region_counters": scores(Yt, b1_lopo, gt),
                                       "B2_total_toggles": scores(Yt, b2_lopo, gt)}

    order_all = entry_order(Xt, Yt)
    cal_res = {}
    for n in N_GRID:
        for bits in (None,) + BITS:
            m = Meter(Xt, Yt, order_all[:n], bits)
            cal_res[f"N{n}_{'float' if bits is None else f'int{bits}'}"] = scores(Yc, m(Xc), gc)
    b1, b2 = fit_counters(Ct, Yt), fit_total(Xt, Yt)
    cal_res["B0_constant"] = scores(Yc, np.tile(Yt.mean(0), (len(Yc), 1)), gc)
    cal_res["B1_region_counters"] = scores(Yc, b1(Cc), gc)
    cal_res["B2_total_toggles"] = scores(Yc, b2(Xc), gc)
    res["cal"] = cal_res

    best = Meter(Xt, Yt, order_all[:n_best])
    Pm, Pb1 = best(Xc), b1(Cc)
    d = np.sqrt(np.mean((Pm - Yc) ** 2, axis=1)) - np.sqrt(np.mean((Pb1 - Yc) ** 2, axis=1))
    res["cal_paired_meter_minus_B1"] = {
        "n": n_best, "mean_mW": float(d.mean()), "sd_mW": float(d.std(ddof=1)), "windows": len(d),
        "per_program_mean_mW": {p: float(d[gc == p].mean()) for p in cal}}

    # C1: inputs from the next program in the same split (cyclic), labels unchanged.
    if len(cal) < 2:
        raise ValueError("C1 needs at least two cal programs; with one, the permutation is the identity")
    perm = {p: cal[(i + 1) % len(cal)] for i, p in enumerate(cal)}
    Xperm = np.vstack([data[perm[p]]["X"][np.arange(len(data[p]["X"])) % len(data[perm[p]]["X"])] for p in cal])
    res["control_C1_program_permutation_cal"] = scores(Yc, best(Xperm), gc)
    # C2: idle held out (its LOPO fold), inputs shifted by one window in time.
    idle = data["idle"]
    order = np.argsort(idle["starts"])
    held = Meter(stack(data, [p for p in train if p != "idle"], "X"), stack(data, [p for p in train if p != "idle"], "Y"),
                 orders["idle"][:n_best])
    Yi, Xi = idle["Y"][order], idle["X"][order]
    res["control_C2_idle_shift"] = {"aligned": scores(Yi[1:], held(Xi[1:]), np.array(["idle"] * (len(Yi) - 1))),
                                        "shifted": scores(Yi[1:], held(Xi[:-1]), np.array(["idle"] * (len(Yi) - 1)))}

    R = Pm - Yc
    res["cal_error_model"] = {
        "n": n_best, "units": "mW per region, region r = iy*4+ix from the die's lower edge",
        "bias_mW": R.mean(0).tolist(), "sd_mW": R.std(0, ddof=1).tolist(),
        "rel_sd": (R.std(0, ddof=1) / Yc.mean(0)).tolist(),
        "corr": np.corrcoef(R.T).round(4).tolist(), "windows": len(R)}
    res["selected_signals_all_train"] = best.sel.tolist()
    res["wall_s"] = round(time.perf_counter() - t0, 1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8", newline="\n")
    return res


def main(argv):
    if len(argv) != 2:
        raise SystemExit(__doc__)
    run(Path(argv[0]), Path(argv[1]))


if __name__ == "__main__":
    main(sys.argv[1:])
