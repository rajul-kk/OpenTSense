"""Memory-die energy per time window and bank from a DRAM command trace (G81e step 4)."""
from dataclasses import asdict, dataclass

import numpy as np

# why: docs/code/power.md, dramenergy.py `PER_BANK`
PER_BANK = {"ACT": "act", "PRE": "pre", "RD": "rd", "WR": "wr", "REF_AB": "refa", "BG_PRE": "closed"}
# Interface terms, per window: coefficient -> feature (rd and wr summed over banks).
IO = {"io_cycle": "length", "io_cmd": "ncmd", "io_rd": "rd", "io_wr": "wr"}
# Workload-driven terms (commands and data bursts); the rest is background (banks closed or held open, refresh,
# interface per cycle). Refresh's own commands (PREA, REFA) and the banks PREA closes are not dynamic.
DYNAMIC = ("act", "pre", "rd", "wr", "io_cmd", "io_rd", "io_wr")


@dataclass
class Model:
    act: float = 0.0       # J per ACT
    pre: float = 0.0       # J per bank precharged (PRE, or PREA closing an open bank)
    rd: float = 0.0        # J per read burst (core)
    wr: float = 0.0        # J per write burst (core)
    refa: float = 0.0      # J per REFA, per bank
    closed: float = 0.0    # J per cycle with no bank open, per bank
    any_open: float = 0.0  # J per cycle with at least one bank open, for the device
    io_cycle: float = 0.0  # J per cycle, interface (controller + DRAM)
    io_cmd: float = 0.0    # J per command of any kind, interface
    io_rd: float = 0.0     # J per read burst, interface
    io_wr: float = 0.0     # J per write burst, interface

    def as_dict(self):
        return asdict(self)


assert set(DYNAMIC) <= set(Model.__dataclass_fields__), "every DYNAMIC term must be a Model coefficient"


def _open_intervals(tr, nb):
    """Per bank, the (start, end) cycles it is open, and every precharge of an open bank as (time, bank, by PREA)."""
    end = int(tr.time[tr.cmd == "END"][0]) if (tr.cmd == "END").any() else int(tr.time[-1])
    start = [None] * nb
    iv = [[] for _ in range(nb)]
    closes = []
    for t, c, b in zip(tr.time.tolist(), tr.cmd.tolist(), tr.bank.tolist()):
        if c == "ACT":
            start[b] = t
        elif c in ("PRE", "PREA"):
            for k in (range(nb) if c == "PREA" else [b]):
                if start[k] is not None:
                    iv[k].append((start[k], t))
                    closes.append((t, k, c == "PREA"))
                    start[k] = None
    for k in range(nb):
        if start[k] is not None:
            iv[k].append((start[k], end))
    return iv, closes, end


def _overlap(intervals, edges):
    """Cycles each window overlaps a list of disjoint intervals."""
    edges = np.asarray(edges, float)
    if not intervals:
        return np.zeros(len(edges) - 1)
    s, e = np.array(sorted(intervals), float).T
    done = np.concatenate([[0.0], np.cumsum(e - s)])
    k = np.searchsorted(s, edges, side="right")
    j = np.maximum(k - 1, 0)
    cover = np.where(k > 0, done[j] + np.clip(np.minimum(edges, e[j]) - s[j], 0, None), 0.0)
    return np.diff(cover)


def _union(iv_lists):
    pts = sorted([(a, 1) for iv in iv_lists for a, _ in iv] + [(b, -1) for iv in iv_lists for _, b in iv])
    out, depth, start = [], 0, None
    for t, d in pts:
        if depth == 0 and d == 1:
            start = t
        depth += d
        if depth == 0 and start is not None:
            if t > start:
                out.append((start, t))
            start = None
    return out


def features(tr, edges=None):
    """Counts and durations per window (rows) and bank."""
    nb, rfc = tr.banks, tr.spec["t"]["RFCab"]
    iv, closes, end = _open_intervals(tr, nb)
    refresh = [(int(t), int(t) + rfc) for t in tr.time[tr.cmd == "REFA"].tolist()]
    edges = np.array([0, end], float) if edges is None else np.asarray(edges, float)
    if len(tr.time) and (tr.time.min() < edges[0] or tr.time.max() > edges[-1]):
        raise ValueError(f"windows [{edges[0]:g}, {edges[-1]:g}] do not cover the trace [{tr.time.min()}, {tr.time.max()}]")
    nw = len(edges) - 1

    def window_of(t):
        return np.clip(np.searchsorted(edges, t, side="right") - 1, 0, nw - 1)

    win = window_of(tr.time)
    f = {k: np.zeros((nw, nb)) for k in ("act", "pre", "rd", "wr", "open")}
    for name, key in (("ACT", "act"), ("RD", "rd"), ("WR", "wr")):
        sel = tr.cmd == name
        np.add.at(f[key], (win[sel], tr.bank[sel]), 1)
    f["pre_refresh"] = np.zeros((nw, nb))
    if closes:
        ct, cb, by_prea = np.array(closes, np.int64).T
        np.add.at(f["pre"], (window_of(ct), cb), 1)
        np.add.at(f["pre_refresh"], (window_of(ct[by_prea == 1]), cb[by_prea == 1]), 1)
    refa = np.zeros(nw)
    np.add.at(refa, win[tr.cmd == "REFA"], 1)
    for k in range(nb):
        f["open"][:, k] = _overlap(iv[k], edges)
    open_union = _overlap(_union(iv), edges)
    any_open = _overlap(_union(iv + [refresh]), edges)
    length = np.diff(edges)
    ncmd, ncmd_refresh = np.zeros(nw), np.zeros(nw)
    np.add.at(ncmd, win[tr.cmd != "END"], 1)
    np.add.at(ncmd_refresh, win[np.isin(tr.cmd, ("PREA", "REFA"))], 1)
    return {**f, "refa": refa, "any_open": any_open, "open_union": open_union, "closed": length - any_open, "length": length, "ncmd": ncmd,
            "ncmd_refresh": ncmd_refresh}


def _per_bank(f, key):
    """Feature `key` as (nw, nb); a per-device feature counts in full for every bank."""
    x = f[key]
    return np.broadcast_to(x if x.ndim == 2 else x[:, None], f["open"].shape)


def _io_columns(f):
    """(nw, len(IO)) interface features, in IO's order."""
    return np.stack([f[k].sum(1) if f[k].ndim == 2 else f[k] for k in IO.values()], axis=1)


def _energy(f, m):
    """Core energy per window and bank, the shared active background, and interface energy."""
    core = sum(getattr(m, key) * _per_bank(f, key) for key in PER_BANK.values())
    io = _io_columns(f) @ np.array([getattr(m, c) for c in IO])
    return core, m.any_open * f["any_open"], io


def fit(runs):
    """Least-squares coefficients from DRAMPower runs: [(trace, DRAMPower JSON dict)]."""
    rows = {k: ([], []) for k in list(PER_BANK) + ["bg_act", "io"]}
    for tr, out in runs:
        f = features(tr)
        banks = out["CoreEnergy"]["BankEnergy"]
        for field, key in PER_BANK.items():
            for k in range(tr.banks):
                rows[field][0].append([_per_bank(f, key)[0, k]])
                rows[field][1].append(banks[k][field])
        rows["bg_act"][0].append([f["any_open"][0]]); rows["bg_act"][1].append(out["CoreEnergy"]["E_bg_act_shared"])
        io = out["InterfaceEnergy"]
        rows["io"][0].append(_io_columns(f)[0])
        rows["io"][1].append(io["controller"]["dynamicEnergy"] + io["dram"]["dynamicEnergy"])
    coef, resid = {}, {}
    for field, (X, y) in rows.items():
        X, y = np.asarray(X, float), np.asarray(y, float)
        c = np.linalg.lstsq(X, y, rcond=None)[0] if np.any(X) else np.zeros(X.shape[1])
        coef[field] = c
        rel = np.abs(X @ c - y) / np.maximum(np.abs(y), 1e-30)
        resid[field] = float(rel[np.abs(y) > 0].max()) if np.any(np.abs(y) > 0) else 0.0
    m = Model(any_open=coef["bg_act"][0], **{key: coef[field][0] for field, key in PER_BANK.items()},
              **{c: coef["io"][i] for i, c in enumerate(IO)})
    return m, resid


def windows(tr, model, edges):
    """Energy (J) per window: per-bank core, interface, total, and their dynamic parts."""
    nb = tr.banks
    f = features(tr, edges)
    core, _, io = _energy(f, model)
    dyn = Model(**{k: (v if k in DYNAMIC else 0.0) for k, v in model.as_dict().items()})
    dyn_bank, _, dyn_io = _energy(f, dyn)
    dyn_bank = dyn_bank - model.pre * f["pre_refresh"]           # refresh's commands are background
    dyn_io = dyn_io - model.io_cmd * f["ncmd_refresh"]
    by_open = model.any_open * f["open_union"]
    refresh_only = model.any_open * (f["any_open"] - f["open_union"])
    share = np.divide(f["open"], f["open"].sum(1, keepdims=True), out=np.full_like(f["open"], 1.0 / nb),
                      where=f["open"].sum(1, keepdims=True) > 0)
    bank = core + by_open[:, None] * share + refresh_only[:, None] / nb
    return {"bank": bank, "io": io, "total": bank.sum(1) + io, "dyn_bank": dyn_bank, "dyn_io": dyn_io}


def predict_totals(tr, model):
    """Whole-trace prediction in DRAMPower's terms, for checking a fitted model."""
    core, bg, io = (x[0] for x in _energy(features(tr), model))
    return {"bank_core": core, "bg_act": bg, "io": io, "total": core.sum() + bg + io}
