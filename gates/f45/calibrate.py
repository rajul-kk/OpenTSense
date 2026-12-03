"""F45 registered arm (decisions row 21): continuous (R'', HTC) calibration from cal readings, bilinear blend of grid models."""
import numpy as np

from gates.f45 import worlds

LR = np.log([worlds.TIERS[b][0] for b in worlds.BONDS])[::-1]      # ascending log R''
LH = np.log(worlds.HTC_GRID)
GX, GY = np.meshgrid(np.linspace(LR[0], LR[-1], 401), np.linspace(LH[0], LH[-1], 281))


def name(i, j):
    return f"{worlds.BONDS[::-1][i]}_h{worlds.HTC_GRID[j]:g}"


def feats(x, y):
    return np.stack([np.ones_like(x), x, y, x * x, x * y, y * y], -1)


def theta(y_grid, y_w):
    """(log R'', log HTC) on the grid box where the quadratic surface through {grid world: mean readings} is nearest y_w."""
    ws = list(y_grid)
    X = feats(*np.array([np.log(worlds.GRID[w]) for w in ws]).T)
    coef = np.linalg.lstsq(X, np.array([y_grid[w] for w in ws]), rcond=None)[0]
    i = int((((feats(GX.ravel(), GY.ravel()) @ coef) - y_w) ** 2).sum(1).argmin())
    return GX.ravel()[i], GY.ravel()[i]


def weights(lr, lh):
    """{grid world: bilinear weight} of the cell bracketing (lr, lh), clipped to the grid; one world at a grid node."""
    lr, lh = np.clip(lr, LR[0], LR[-1]), np.clip(lh, LH[0], LH[-1])
    i = min(int(np.searchsorted(LR, lr, side="right")) - 1, len(LR) - 2)
    j = min(int(np.searchsorted(LH, lh, side="right")) - 1, len(LH) - 2)
    a, b = (lr - LR[i]) / (LR[i + 1] - LR[i]), (lh - LH[j]) / (LH[j + 1] - LH[j])
    w = {name(i, j): (1 - a) * (1 - b), name(i + 1, j): a * (1 - b), name(i, j + 1): (1 - a) * b, name(i + 1, j + 1): a * b}
    return {k: v for k, v in w.items() if v > 1e-12}


def shifted(pub, d):
    pub.readings = pub.readings - d
    return pub


def mix(fit, y_fit, wts, cs, idx, y_w):
    """T: weighted grid-model predictions; P: the same with readings re-centred on y_w per model's train mean."""
    T = sum(v * fit[k].predict(cs.public(idx))["T"] for k, v in wts.items())
    P = sum(v * fit[k].predict(shifted(cs.public(idx), y_w - y_fit[k]))["P"] for k, v in wts.items())
    return {"T": T, "P": P}
