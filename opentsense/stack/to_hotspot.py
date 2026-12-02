"""Stack -> HotSpot 7 grid-model input (config, layer configuration file, one floorplan per layer, power trace)."""
import os

import numpy as np

LINE_SIZE = 1048576
MAX_UNITS = 8192  # units per floorplan and per power trace (flp.h, hotspot.c)
C_FACTOR = 0.333


def rectangles(labels):
    """Cover an (ny, nx) label array with rectangles of one label each: [(i0, j0, h, w)], greedy, rows first."""
    ny, nx = labels.shape
    free = np.ones((ny, nx), bool)
    out = []
    for i0 in range(ny):
        for j0 in range(nx):
            if not free[i0, j0]:
                continue
            v, w = labels[i0, j0], 1
            while j0 + w < nx and free[i0, j0 + w] and labels[i0, j0 + w] == v:
                w += 1
            h = 1
            while i0 + h < ny and free[i0 + h, j0:j0 + w].all() and (labels[i0 + h, j0:j0 + w] == v).all():
                h += 1
            free[i0:i0 + h, j0:j0 + w] = False
            out.append((i0, j0, h, w))
    return out


def _props(m):
    """HotSpot's "<volumetric heat capacity>\t<resistivity>" for material m, cv divided by C_FACTOR (see above)."""
    return f"{m.cv / C_FACTOR:.6e}\t{1 / m.k:.6e}"


def _units(stack, layer, P=None):
    """Rectangles (i0, j0, h, w) of equal material and, on a source layer, equal power in every slot (P: (n, ny, nx))."""
    nx, ny = stack.grid
    key = np.unique(stack.material_map(layer), return_inverse=True)[1].reshape(ny, nx)[None]
    if P is not None:
        key = np.concatenate([key, P])
    rects = rectangles(np.unique(key.reshape(len(key), -1).T, axis=0, return_inverse=True)[1].reshape(ny, nx))
    if len(rects) > MAX_UNITS:
        raise ValueError(f"layer {layer.name}: {len(rects)} units exceed HotSpot's MAX_UNITS ({MAX_UNITS}); "
                         "use a coarser grid")
    return rects


def _flp(path, stack, layer, prefix, rects, P=None):
    """One unit per rectangle. Returns (unit names, (n_slots, n_units) unit powers) for a source layer."""
    nx, ny = stack.grid
    cx, cy = stack.size_um[0] * 1e-6 / nx, stack.size_um[1] * 1e-6 / ny
    M = stack.material_map(layer)
    out, names, watts = ["# <unit> <width> <height> <left-x> <bottom-y> <volumetric heat capacity> <resistivity>"], [], []
    for i0, j0, h, w in rects:
        m, name = stack.materials[M[i0, j0]], f"{prefix}{i0}_{j0}"
        out.append(f"{name}\t{w * cx:.9e}\t{h * cy:.9e}\t{j0 * cx:.9e}\t{i0 * cy:.9e}\t{_props(m)}")
        names.append(name)
        if P is not None:
            watts.append(P[:, i0:i0 + h, j0:j0 + w].sum((1, 2)))
    open(path, "w", newline="\n").write("\n".join(out) + "\n")
    return names, (np.array(watts).T if P is not None else None)


def write(stack, power, workdir, transient=None):
    """power: {die layer name: (ny, nx) array in W}, or (n_slots, ny, nx) with transient = (step_s, slot_s)."""
    if transient is None:
        stack.check_steady(power)
        power = {k: np.asarray(v)[None] for k, v in power.items()}
    else:
        stack.check_transient(power)
    stack.check_one_sink("HotSpot")
    workdir = os.path.abspath(workdir)
    os.makedirs(workdir, exist_ok=True)
    nx, ny = stack.grid
    L, W = stack.size_um[0] * 1e-6, stack.size_um[1] * 1e-6
    side = 1.001 * max(L, W)
    lcf, src, names, rows, li, passive = [], {}, [], [], 0, {}
    for l, kind, th in stack.sublayers():
        m = stack.materials[l.material]
        flp = f"L{li}.flp"
        P = power[l.name] if kind == "src" else None
        if P is not None:
            rects = _units(stack, l, P)
        else:                                                    # a layer's passive sublayers share one floorplan
            if l.name not in passive:
                passive[l.name] = _units(stack, l)
            rects = passive[l.name]
        unit_names, watts = _flp(os.path.join(workdir, flp), stack, l, f"L{li}_", rects, P)
        lcf += [f"# {l.name} {kind}".rstrip(), str(li), "Y", "Y" if kind == "src" else "N",
                *_props(m).split("\t"), f"{th * 1e-6:.9e}", flp, ""]
        if kind == "src":
            src[l.name] = li
            names += unit_names
            rows.append(watts)
        li += 1
    if len(names) > MAX_UNITS:
        raise ValueError(f"{len(names)} power units in the trace exceed HotSpot's MAX_UNITS ({MAX_UNITS}); "
                         "use a coarser grid")
    cfg = {
        "ambient": f"{stack.ambient_K:.3f}", "init_temp": f"{stack.ambient_K:.3f}",
        "grid_rows": ny, "grid_cols": nx, "grid_map_mode": "avg",
        "s_sink": f"{side:.9e}", "t_sink": "1e-9", "k_sink": "400.0", "p_sink": "3.45e6",
        "s_spreader": f"{side:.9e}", "t_spreader": "1e-9", "k_spreader": "400.0", "p_spreader": "3.45e6",
        "r_convec": f"{(2 / 3) / (stack.htc * side * side):.9e}", "c_convec": "1e-12",
        "model_secondary": 0, "leakage_used": 0, "package_model_used": 0,
    }
    if transient is not None:
        cfg["sampling_intvl"] = f"{transient[1]:.9e}"
    paths = {k: os.path.join(workdir, f) for k, f in (("config", "hotspot.config"), ("lcf", "stack.lcf"), ("ptrace", "power.ptrace"))}
    open(paths["config"], "w", newline="\n").write("".join(f"\t\t-{k}\t{v}\n" for k, v in cfg.items()))
    open(paths["lcf"], "w", newline="\n").write("\n".join(lcf))
    lines = ["\t".join(names)] + ["\t".join(f"{v:.9e}" for v in r) for r in np.hstack(rows)]
    longest = max(len(l) for l in lines)
    if longest + 1 >= LINE_SIZE:
        raise ValueError(f"HotSpot power trace line of {longest} characters exceeds HotSpot's LINE_SIZE ({LINE_SIZE}); "
                         "use a coarser grid or fewer source layers")
    open(paths["ptrace"], "w", newline="\n").write("\n".join(lines) + "\n")
    return paths, src
