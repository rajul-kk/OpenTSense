"""F77: G84's pilot with default-activity training cases, scored on G84's real-activity cal or test cases.

Arms (train cases only; every other case stays G84's):
- def_shape: each case's real block power, spread with the default-activity map (G72 `ibex_def` coarsened to G84's
  4 x 4 CPU regions; `tpu_def` resampled like the real TPU maps). Isolates the flattened pattern.
- def_full: every train case at the default map and the default level (CPU block x G75's 3.02, TPU block x
  tpu_def / tpu_W1 as G84 scales workloads), as a default-activity benchmark would give.
Fields are T_dark + Rb @ P_block (Rb from F76's `build.response`), checked against one full solve; G84's
first train case must decompose the same way (dark field + Rb @ its block power).
Readings keep G84's noise draws. Writes <out>/cases_<arm>.npz and <out>/score_<split>.json.

Usage: build.py <out dir> <Rb.npy> <split>
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from gates.f76 import build as f76, score_arms  # noqa: E402
from gates.g84 import make_cases as g84  # noqa: E402
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.score import means, score  # noqa: E402

G72_MAPS = os.path.join(ROOT, "gates/g72/runs/main/maps.npz")
G75_IBEX_RATIO = 3.019416207468171      # gates/g75/record/result.json asap7_ibex ratio_to_mean_real
PLUMB_TOL_K = 1e-6
PARITY_TOL_K, PARITY_TOL_REL = 1e-4, 1e-3                 # G84 stores T as float32


def shapes(bs):
    """Unit-sum (bs, bs) default-activity block maps {die: map}."""
    z = np.load(G72_MAPS)
    cpu = np.kron(g84.resample(z["ibex_def"], 4), np.ones((bs // 4, bs // 4)))
    tpu = g84.resample(z["tpu_def"], bs)
    return {"top": tpu / tpu.sum(), "bot": cpu / cpu.sum()}, float(z["tpu_def"].sum() / z["tpu_W1"].sum())


def bins(m):
    """(NBIN * NBIN,) power per G84 bin of a (ny, nx) map."""
    ny, nx = m.shape
    return m.reshape(g84.NBIN, ny // g84.NBIN, g84.NBIN, nx // g84.NBIN).sum((1, 3)).ravel()


def invalid(out, failed, detail):
    """Write an INVALID F77 result.json and stop."""
    with open(os.path.join(out, "result.json"), "w") as fh:
        json.dump({"gate": "F77", "verdict": "INVALID", "failed": failed, "detail": detail}, fh, indent=1)
    raise RuntimeError(f"F77 INVALID, {failed}: {detail}")


def main(out, rb_path, split):
    os.makedirs(out, exist_ok=True)
    lin = CaseSet.load(f76.CASES)
    dies = [str(d) for d in lin.dies]
    act = np.load(os.path.join(g84.G71, "inputs", "maps.npz"))["act3"]
    dark = np.where(act, 0.0, 0.4 / (~act).sum())
    bs = f76.BLOCK.stop - f76.BLOCK.start
    unit, tpu_def_rel = shapes(bs)
    Rb = np.load(rb_path)
    _, sdies, solve = g84.factor()
    if [str(d) for d in sdies] != dies:
        raise RuntimeError(f"solver dies {list(sdies)} differ from the case set's {dies}")
    T_dark = solve([{d: dark for d in dies}])[0].ravel()
    block_W = lin.P.sum(2) - dark.sum()                       # (N, D) real block power per case
    tr = lin.idx("train")
    pb, *_ = np.linalg.lstsq(Rb, lin.T[tr[0]].ravel() - T_dark, rcond=None)
    fit = {d: dark.copy() for d in dies}
    for di, d in enumerate(dies):
        fit[d][f76.BLOCK, f76.BLOCK] += pb.reshape(len(dies), bs, bs)[di]
    parity = {"field_max_K": float(np.abs(Rb @ pb + T_dark - lin.T[tr[0]].ravel()).max()),
              "bin_W_rel": float(np.abs(np.array([bins(fit[d]) for d in dies]) - lin.P[tr[0]]).max() / lin.P[tr[0]].max())}
    if parity["field_max_K"] > PARITY_TOL_K or parity["bin_W_rel"] > PARITY_TOL_REL:
        invalid(out, "parity_ok", {"case": int(tr[0]), **parity})
    level = {"top": g84.TPU_BLOCK_W * tpu_def_rel, "bot": g84.CPU_BLOCK_W * G75_IBEX_RATIO}
    arms = {"def_shape": lambda i, d: block_W[i, dies.index(d)], "def_full": lambda i, d: level[d]}
    noise = lin.readings - lin.T.reshape(lin.N, -1)[:, lin.flat_sensors]
    log = {"cases_sha256": lin.sha256(), "parity_g84": parity, "levels_W": level, "real_block_W_train_mean": dict(zip(dies, block_W[tr].mean(0).tolist())), "arms": {}}
    for arm, w in arms.items():
        T, P = lin.T.reshape(lin.N, -1).astype(np.float64), lin.P.astype(np.float64)
        for i in tr:
            maps = {d: dark.copy() for d in dies}
            for d in dies:
                maps[d][f76.BLOCK, f76.BLOCK] += unit[d] * w(i, d)
            pb = np.concatenate([maps[d][f76.BLOCK, f76.BLOCK].ravel() for d in dies])
            T[i] = T_dark + Rb @ pb
            P[i] = [bins(maps[d]) for d in dies]
            if i == tr[0]:
                full = solve([maps])[0].ravel()
                err = float(np.abs(full - T[i]).max())
                if err > PLUMB_TOL_K:
                    invalid(out, "plumb_ok", {"arm": arm, "plumb_max_K": err})
                log["arms"][arm] = {"plumb_max_K": err}
        cs = CaseSet(dict(lin.a, T=T.reshape(lin.T.shape).astype(lin.T.dtype), P=P.astype(lin.P.dtype),
                          readings=(T[:, lin.flat_sensors] + noise).astype(lin.readings.dtype)))
        cs.save(os.path.join(out, f"cases_{arm}.npz"))
        log["arms"][arm]["score"] = means(score(cs, score_arms.NAMES, split, n_boot=1)[0])
        print(arm, json.dumps(log["arms"][arm]["score"]["field_model"]), flush=True)
    log["linear"] = means(score(lin, score_arms.NAMES, split, n_boot=1)[0])
    with open(os.path.join(out, f"score_{split}.json"), "w") as fh:
        json.dump(log, fh, indent=1)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3])
