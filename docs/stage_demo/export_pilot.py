"""Export G84's field model (fitted on train), test case 139 and one case per other test program, as base64 float32 JSON.

The check rebuilds the posterior from the exported float32 arrays and must match the float64 estimator's buried peak
and RMS error on the shown case within 0.01 K.
Usage (from opentsense/): python docs/stage_demo/export_pilot.py <out.json> [case]
"""
import base64
import hashlib
import json
import sys

import numpy as np

sys.path.insert(0, ".")
from opentsense.bench.cases import CaseSet
from opentsense.bench.estimators import REGISTRY

CASES = "gates/g84/runs/main/host/cases.npz"   # the set G84's record hashes
TOL_K = 0.01


def b64(a):
    return base64.b64encode(np.ascontiguousarray(a, np.float32).tobytes()).decode()


def posterior_mean(mu, Phi, lam, resid, S, y, noise):
    """GaussianField.posterior's mean, in the precision the page uses."""
    Rinv = 1.0 / (noise ** 2 + resid[S])
    Ps = Phi[S]
    A = Ps.T @ (Ps * Rinv[:, None]) + np.diag(1.0 / lam)
    a = np.linalg.solve(A, Ps.T @ ((y - mu[S]) * Rinv))
    return mu + Phi @ a


def main(out, case=139):
    cs = CaseSet.load(CASES)
    tr = cs.idx("train")
    if cs.split[case] != "test":
        raise SystemExit(f"case {case} is not a test case")
    est = REGISTRY["field_model"]().fit(cs, tr)
    gf, S, shape = est.gf, est.S, cs.T.shape[1:]
    ref = est.predict(cs.public(np.array([case])))["T"][0]
    f32 = {k: np.asarray(v, np.float32).astype(np.float64) for k, v in
           (("mu", gf.mu), ("Phi", gf.Phi), ("lam", gf.lam), ("resid", gf.resid))}
    got = posterior_mean(f32["mu"], f32["Phi"], f32["lam"], f32["resid"], S, cs.readings[case], float(cs.noise_K))
    got = got.reshape(shape)
    b = list(cs.dies).index("bot")
    truth = cs.T[case, b]
    diff = {"peak_K": abs(float(got[b].max() - ref[b].max())),
            "rmse_K": abs(float(np.sqrt(((got[b] - truth) ** 2).mean()) - np.sqrt(((ref[b] - truth) ** 2).mean())))}
    if max(diff.values()) > TOL_K:
        raise SystemExit(f"float32 export moves case {case} by {diff} K")
    data = {"source": CASES, "case_set_sha256": cs.sha256(), "case": case, "dies": list(map(str, cs.dies)),
            "shape": list(shape), "rank": int(gf.r), "noise_K": float(cs.noise_K), "cell_um": float(cs.cell_um),
            "sensors": [int(s) for s in S], "mu": b64(gf.mu), "Phi": b64(gf.Phi), "lam": b64(gf.lam),
            "resid": b64(gf.resid), "readings": [float(v) for v in cs.readings[case]], "truth": b64(cs.T[case]),
            "check": {"field_model_bot_peak_K": float(ref[b].max()), "true_bot_peak_K": float(truth.max()),
                      "field_model_bot_rmse_K": float(np.sqrt(((ref[b] - truth) ** 2).mean())),
                      "float32_diff_K": diff}}
    te, hot = cs.idx("test"), cs.T[:, b].reshape(cs.N, -1).max(1)
    picks = [case] + [int(max((i for i in te if cs.group[i] == g), key=lambda i: hot[i]))
                      for g in sorted(set(cs.group[te])) if g != cs.group[case]]
    data["workloads"] = [{"case": i, "program": str(cs.group[i]), "readings": [float(v) for v in cs.readings[i]],
                          "truth": b64(cs.T[i])} for i in picks]
    txt = json.dumps(data)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(txt)
    check(out)
    print(json.dumps({"rank": data["rank"], "check": data["check"], "MB": round(len(txt) / 1e6, 2),
                      "sha256": hashlib.sha256(txt.encode()).hexdigest()}))


def check(path):
    """Rebuild the shown case from the exported file alone; its buried peak and RMS error must match the record."""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    dec = {k: np.frombuffer(base64.b64decode(d[k]), np.float32).astype(np.float64) for k in ("mu", "Phi", "lam", "resid", "truth")}
    shape, b = d["shape"], d["dies"].index("bot")
    got = posterior_mean(dec["mu"], dec["Phi"].reshape(len(dec["mu"]), d["rank"]), dec["lam"], dec["resid"],
                         np.array(d["sensors"]), np.array(d["readings"]), d["noise_K"]).reshape(shape)[b]
    truth = dec["truth"].reshape(shape)[b]
    diff = {"peak_K": abs(float(got.max()) - d["check"]["field_model_bot_peak_K"]),
            "rmse_K": abs(float(np.sqrt(((got - truth) ** 2).mean())) - d["check"]["field_model_bot_rmse_K"])}
    if not all(np.isfinite(v) and v <= TOL_K for v in diff.values()):
        raise SystemExit(f"{path} does not reproduce case {d['case']}: {diff} K")
    return diff


if __name__ == "__main__":
    main(sys.argv[1], *map(int, sys.argv[2:3]))
