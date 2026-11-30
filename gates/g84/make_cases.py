"""G84 case set: the G71 3D stack (TPU die on top, CPU die buried) driven by G81b whole-program activity.

Physics: the steady rise is G^-1 P with G = PACT's own conductance matrix, captured in G71 (`../g71/runs/main/3d/
operator/pact.A.npz`; G71 checked the operator against full solves). The matrix is factorised once here.
Plumbing check first: G71's seed-0 power solved with this factorisation must equal G71's stored PACT fields.

Power (G38/G71 layout: 1 mm active block at (1, 1) mm on each 3 x 3 mm die, 0.05 W/mm^2 dark power elsewhere):
- CPU die (buried): each G81b program's toggle timeline (4 x 4 regions per 1,000 cycles) is cut into SEGS segments;
  a segment's region shares are spread over the active block, and its block power is 1.07 W (G71's CPU block) x the
  program's mean dynamic power / the suite median x the segment's toggles / the program's mean toggles.
- TPU die (top): G72's TPU maps W1, W2, W3 resampled onto the block, scaled to 6.94 W (G71's TPU block) x their total
  relative to W1, times a seeded uniform factor in [0.9, 1.1]; the workload is drawn per case (seeded).
Sensors: 8 per die on a uniform grid of each die's source layer; readings = true rise + N(0, NOISE^2).
Splits by program (the protocol's grouping unit): seeded, 12 train, 4 cal, 4 test; idle is always in train.
Estimator knowledge: R, the response of each of 10 x 10 power bins per die (uniform power over a bin).

Usage:
  python gates/g84/make_cases.py <out.npz>
  python gates/g84/make_cases.py --v2 <out.npz> [--cpu-run <dir>]
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as sla

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.estimate.placement import uniform_grid  # noqa: E402
from opentsense.stack import model, to_pact  # noqa: E402
from opentsense.thermal import response  # noqa: E402

SEED, SEGS, NOISE, M_PER_DIE, NBIN = 84, 20, 0.1, 8, 10
G71 = os.path.join(ROOT, "gates", "g71")
CPU_BLOCK_W, TPU_BLOCK_W = 1.0719, 6.9360          # G71 seed-0 block powers (cpu_s0 - 0.4 W dark, tpu_s0 - 0.4 W dark)
G84_CASES_JSON_SHA = "7cfeaae460fca0b0db4cf061c1328f41e0cb0889d8428bea2515212fbea34add"
TPU_WORKLOADS = ("W1", "W2", "W3")
SPLITS = ("train", "cal", "test")


@dataclass(frozen=True)
class CaseSpec:
    name: str
    cpu_run_dir: str
    tpu_maps_path: str
    tpu_keys: tuple[str, str, str]
    split_mode: str                   # "seeded" (v1) or "pinned" (v2)
    split_pin_path: str | None
    normalisation: str                # "all" (v1) or "train" (v2)
    cpu_result_path: str | None = None
    split_pin_sha256: str | None = None


def spec_v1():
    return CaseSpec(
        name="v1",
        cpu_run_dir=os.path.join(ROOT, "gates/g81b/runs/main"),
        tpu_maps_path=os.path.join(ROOT, "gates/g72/runs/main/maps.npz"),
        tpu_keys=("tpu_W1", "tpu_W2", "tpu_W3"),
        split_mode="seeded",
        split_pin_path=None,
        normalisation="all",
        cpu_result_path=os.path.join(ROOT, "gates/g81b/record/result.json"),
    )


def spec_v2(cpu_run_dir=None):
    # shortcut: default v2 cpu_run_dir reads G81b FF/900 ps runs/main until D1 TT/1400 ps rerun lands; pass --cpu-run <tt_dir> then.
    return CaseSpec(
        name="v2",
        cpu_run_dir=os.path.join(ROOT, "gates/g81b/runs/main") if cpu_run_dir is None else os.fspath(cpu_run_dir),
        tpu_maps_path=os.path.join(ROOT, "gates/g100/record/tpu-800/maps.npz"),
        tpu_keys=("W1", "W2", "W3"),
        split_mode="pinned",
        split_pin_path=os.path.join(ROOT, "gates/g84/dry/cases.json"),
        normalisation="train",
        cpu_result_path=None,
        split_pin_sha256=G84_CASES_JSON_SHA,
    )


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel_label(path):
    ap = os.path.abspath(path)
    root_abs = os.path.abspath(ROOT)
    try:
        if os.path.commonpath([ap, root_abs]) == root_abs:
            return os.path.relpath(ap, root_abs).replace(os.sep, "/")
    except ValueError:
        pass
    return ap.replace(os.sep, "/")


def resolve_split_and_norm(progs, spec, rng):
    """Resolve program->split mapping and normalisation population, enforcing L23 / G109 bar 2 for v2."""
    if spec.split_mode not in ("seeded", "pinned"):
        raise ValueError(f"unknown split_mode {spec.split_mode!r}")
    if spec.normalisation not in ("all", "train"):
        raise ValueError(f"unknown normalisation {spec.normalisation!r}")
    if spec.name == "v2":
        if spec.split_mode != "pinned" or not spec.split_pin_path:
            raise ValueError("v2 spec requires split_mode='pinned' with a split_pin_path (bar 2 / A4)")
        if spec.normalisation != "train":
            raise ValueError("v2 spec requires train-only normalisation (bar 2 / L23)")

    if spec.split_mode == "seeded":
        others = [p for p in progs if p != "idle"]
        order = rng.permutation(others)
        split_of = (
            {p: "train" for p in order[:11]}
            | {p: "cal" for p in order[11:15]}
            | {p: "test" for p in order[15:19]}
            | {"idle": "train"}
        )
    else:
        if not spec.split_pin_path or not os.path.isfile(spec.split_pin_path):
            raise ValueError(f"missing pinned split file {spec.split_pin_path!r}")
        if spec.split_pin_sha256 is not None and _file_sha256(spec.split_pin_path) != spec.split_pin_sha256:
            raise ValueError(f"{spec.split_pin_path} differs from pinned split sha256")
        with open(spec.split_pin_path, encoding="utf-8") as fh:
            pinned = json.load(fh)["programs_by_split"]
        if set(pinned) != set(SPLITS) or any(not pinned[s] for s in SPLITS):
            raise ValueError("pinned programs_by_split must have nonempty train/cal/test splits")
        split_of = {}
        for s in SPLITS:
            for p in pinned[s]:
                if p in split_of:
                    raise ValueError(f"program {p!r} appears in multiple splits ({split_of[p]!r} and {s!r})")
                split_of[p] = s
        if set(split_of) != set(progs):
            raise ValueError(
                f"pinned split programs {sorted(split_of)} do not match CPU programs {sorted(progs)}"
            )
        rebuilt = {s: sorted(p for p, v in split_of.items() if v == s) for s in SPLITS}
        expected = {s: sorted(pinned[s]) for s in SPLITS}
        if rebuilt != expected:
            raise ValueError("resolved split differs from pinned programs_by_split")

    norm_progs = list(progs) if spec.normalisation == "all" else sorted(p for p in progs if split_of[p] == "train")

    # Bar 2 / L23 explicit checks (always run, including under python -O).
    if len(split_of) != len(progs) or set(split_of) != set(progs):
        raise ValueError("split mapping does not cover program inventory 1-to-1")
    if spec.normalisation == "train" or spec.name == "v2":
        non_train = {p for p, s in split_of.items() if s in ("cal", "test")}
        leaked = sorted(set(norm_progs) & non_train)
        if leaked:
            raise ValueError(f"L23 leak: cal/test programs entered normalisation: {leaked}")
        expected_train = sorted(p for p, s in split_of.items() if s == "train")
        if sorted(norm_progs) != expected_train or not norm_progs:
            raise ValueError("v2 normalisation must use the exact nonempty train split")
    return split_of, norm_progs


def factor():
    stack = model.load(os.path.join(ROOT, "configs", "stacks", "g71_3d.yaml"))
    nx, ny = stack.grid
    with tempfile.TemporaryDirectory() as td:
        _, src = to_pact.write(stack, {d.name: np.zeros((ny, nx)) for d in stack.dies}, td)
    A = sp.load_npz(os.path.join(G71, "runs/main/3d/operator/pact.A.npz")).tocsc()
    lu = sla.splu(A, permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.001, options=dict(Fact="DOFACT", Equil=False, SymmetricMode=True))
    dies = [d.name for d in stack.dies]

    def solve(powers):
        """powers: list of {die: (ny, nx) W} -> (n, D, ny, nx) rise."""
        B = np.zeros((A.shape[0], len(powers)))
        for j, p in enumerate(powers):
            r = response.rhs(stack, p, src); B[:len(r), j] = r
        X = lu.solve(B)
        out = np.zeros((len(powers), len(dies), ny, nx))
        for i, d in enumerate(dies):
            out[:, i] = X[src[d] * nx * ny:(src[d] + 1) * nx * ny].T.reshape(-1, ny, nx)[:, ::-1]
        return out
    return stack, dies, solve


def resample(M, n):
    """Area-weighted resample of a square map M to (n, n), keeping its total."""
    k = M.shape[0]
    e = np.kron(M, np.ones((n, n))) / (n * n)          # (k n, k n), same total; then sum k x k blocks -> (n, n)
    return e.reshape(n, k, n, k).sum((1, 3))


def main(out, spec=None, *, solver_fn=None, g71_dir=G71, check_plumbing=True):
    spec = spec_v1() if spec is None else spec
    if len(spec.tpu_keys) != len(TPU_WORKLOADS):
        raise ValueError(f"tpu_keys must give {len(TPU_WORKLOADS)} keys for {TPU_WORKLOADS}")
    rng = np.random.default_rng(SEED)
    inputs_sha = {}
    if solver_fn is None:
        stack, dies, solve = factor()
        inputs_sha[_rel_label(os.path.join(ROOT, "configs/stacks/g71_3d.yaml"))] = _file_sha256(
            os.path.join(ROOT, "configs/stacks/g71_3d.yaml")
        )
        inputs_sha[_rel_label(os.path.join(g71_dir, "runs/main/3d/operator/pact.A.npz"))] = _file_sha256(
            os.path.join(g71_dir, "runs/main/3d/operator/pact.A.npz")
        )
    else:
        stack, dies, solve = solver_fn()
    nx, ny = stack.grid
    g71_maps_path = os.path.join(g71_dir, "inputs", "maps.npz")
    inputs_sha[_rel_label(g71_maps_path)] = _file_sha256(g71_maps_path)
    Z = np.load(g71_maps_path)
    act = Z["act3"]
    (r0, c0), (r1, c1) = np.argwhere(act).min(0), np.argwhere(act).max(0) + 1
    bs = r1 - r0
    dark = np.where(act, 0.0, 0.4 / (~act).sum())

    # plumbing: G71 seed 0 through this factorisation against G71's stored PACT fields
    plumb = None
    if check_plumbing:
        key = {"top": "tpu", "bot": "cpu"}
        T0 = solve([{d: Z[f"{key[d]}_s0"] for d in dies}])[0]
        fields_path = os.path.join(g71_dir, "runs/main/3d_fields.npz")
        inputs_sha[_rel_label(fields_path)] = _file_sha256(fields_path)
        F = np.load(fields_path)
        plumb = {d: float(np.abs(T0[i] - F[f"s0_{d}_pact"]).max()) for i, d in enumerate(dies)}
        print("plumbing vs G71 PACT (max |dT| K):", plumb, flush=True)

    # CPU segments from spec.cpu_run_dir (G81b format: result.json + <prog>/timeline.csv)
    cpu_res_path = spec.cpu_result_path or os.path.join(spec.cpu_run_dir, "result.json")
    inputs_sha[_rel_label(cpu_res_path)] = _file_sha256(cpu_res_path)
    with open(cpu_res_path, encoding="utf-8") as fh:
        g81b = json.load(fh)["programs"]
    progs = sorted(p for p in g81b if p != "idle_pass1" and "dyn_W" in g81b[p])

    tl = {}
    for p in progs:
        tl_path = os.path.join(spec.cpu_run_dir, p, "timeline.csv")
        inputs_sha[_rel_label(tl_path)] = _file_sha256(tl_path)
        tl[p] = np.loadtxt(tl_path, delimiter=",")[:, 1:]

    inputs_sha[_rel_label(spec.tpu_maps_path)] = _file_sha256(spec.tpu_maps_path)
    tz = np.load(spec.tpu_maps_path)
    tpu = {w: resample(tz[k], bs) for w, k in zip(TPU_WORKLOADS, spec.tpu_keys, strict=True)}
    tpu_rel = {w: tpu[w].sum() / tpu["W1"].sum() for w in tpu}

    if spec.split_pin_path is not None:
        inputs_sha[_rel_label(spec.split_pin_path)] = _file_sha256(spec.split_pin_path)
    split_of, norm_progs = resolve_split_and_norm(progs, spec, rng)
    med = np.median([g81b[p]["dyn_W"]["mean"] for p in norm_progs])
    inputs_sha[_rel_label(__file__)] = _file_sha256(__file__)

    powers, P_bins, meta = [], [], []
    for p in progs:
        X = tl[p]
        segs = np.array_split(np.arange(len(X)), SEGS)
        mean_tog = X.sum(1).mean()
        for s in segs:
            share = X[s].sum(0).reshape(4, 4)
            share = share / share.sum() if share.sum() > 0 else np.full((4, 4), 1 / 16)   # idle asleep: no toggles, 0 W
            cpu_block = CPU_BLOCK_W * g81b[p]["dyn_W"]["mean"] / med * X[s].sum(1).mean() / mean_tog
            cpu = dark.copy(); cpu[r0:r1, c0:c1] += np.kron(share, np.ones((bs // 4, bs // 4))) / (bs // 4) ** 2 * cpu_block
            w = TPU_WORKLOADS[rng.integers(3)]
            t = dark.copy(); t[r0:r1, c0:c1] += tpu[w] / tpu[w].sum() * TPU_BLOCK_W * tpu_rel[w] * rng.uniform(0.9, 1.1)
            powers.append({"top": t, "bot": cpu})
            P_bins.append([M.reshape(NBIN, ny // NBIN, NBIN, nx // NBIN).sum((1, 3)).ravel() for M in (t, cpu)])
            meta.append((p, w))
    print(f"{len(powers)} cases from {len(progs)} programs; solving", flush=True)
    T = np.concatenate([solve(powers[k:k + 100]) for k in range(0, len(powers), 100)])

    # bin operator: uniform power over each 6 x 6-cell bin of each die
    basis = []
    for d in dies:
        for b in range(NBIN * NBIN):
            M = np.zeros((ny, nx)); bi, bj = divmod(b, NBIN); h = ny // NBIN
            M[bi * h:(bi + 1) * h, bj * h:(bj + 1) * h] = 1.0 / (h * h)
            basis.append({dd: (M if dd == d else np.zeros((ny, nx))) for dd in dies})
    R = np.concatenate([solve(basis[k:k + 100]) for k in range(0, len(basis), 100)])

    sens = np.concatenate([[(i, *divmod(int(s), nx)) for s in uniform_grid((ny, nx), M_PER_DIE, offset=0.5)] for i in range(len(dies))])
    readings = T[:, sens[:, 0], sens[:, 1], sens[:, 2]] + rng.normal(0, NOISE, (len(T), len(sens)))
    group = np.array([m[0] for m in meta]); split = np.array([split_of[g] for g in group])
    cs = CaseSet(dict(T=T.astype(np.float32), P=np.array(P_bins, np.float32), R=R.astype(np.float32), readings=readings,
                      sensors=sens, noise_K=NOISE, split=split, group=group, tag=np.where(split == "test", "unseen-workload", "seen-group"),
                      tpu_workload=np.array([m[1] for m in meta]), dies=np.array(dies), buried=np.array([d == "bot" for d in dies]),
                      cell_um=float(stack.size_um[0] / nx), stack_id="g71_3d"))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    cs.save(out)
    spec_record = asdict(spec)
    spec_record["cpu_run_dir"] = _rel_label(spec.cpu_run_dir)
    spec_record["tpu_maps_path"] = _rel_label(spec.tpu_maps_path)
    spec_record["tpu_keys"] = list(spec.tpu_keys)
    if spec.split_pin_path is not None:
        spec_record["split_pin_path"] = _rel_label(spec.split_pin_path)
    if spec.cpu_result_path is not None:
        spec_record["cpu_result_path"] = _rel_label(spec.cpu_result_path)
    info = {
        "sha256": cs.sha256(),
        "cases": cs.N,
        "split": {s: int((split == s).sum()) for s in SPLITS},
        "programs_by_split": {s: sorted(p for p, v in split_of.items() if v == s) for s in SPLITS},
        "normalisation_programs": list(norm_progs),
        "normalisation_median_W": float(med),
        "spec": spec_record,
        "inputs_sha256": dict(sorted(inputs_sha.items())),
        "plumbing_max_dT_K": plumb,
        "seed": SEED,
        "noise_K": NOISE,
        "sensors_per_die": M_PER_DIE,
        "bins_per_die": NBIN * NBIN,
        "peak_rise_K": {d: [float(T[:, i].max((1, 2)).min()), float(T[:, i].max((1, 2)).max())] for i, d in enumerate(dies)},
    }
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(info, fh, indent=1, allow_nan=False)
        fh.write("\n")
    print(json.dumps(info, indent=1))
    return info


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Build G84 (v1) or G109 3D (v2) benchmark case set.")
    ap.add_argument("out", help="output .npz path")
    ap.add_argument("--v2", action="store_true", help="build G109 v2 (G100 TT TPU, pinned G84 split, train-only norm)")
    ap.add_argument("--cpu-run", default=None, help="CPU activity run dir (G81b format; v2 only)")
    args = ap.parse_args(argv)
    if args.cpu_run is not None and not args.v2:
        ap.error("--cpu-run requires --v2")
    return args


if __name__ == "__main__":
    cli = parse_args()
    main(cli.out, spec_v2(cli.cpu_run) if cli.v2 else spec_v1())
