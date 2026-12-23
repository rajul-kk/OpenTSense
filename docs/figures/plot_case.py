"""Plot one test case of a case set: true rise, field_model estimate, error. Usage: plot_case.py <cases.npz> <out.png>"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from opentsense.bench.cases import CaseSet  # noqa: E402
from opentsense.bench.estimators import REGISTRY  # noqa: E402
from opentsense.estimate import field_model  # noqa: E402

field_model.GRAM_MAX = 0     # thin SVD of the training fields: same model as the scorer, much faster here
cs = CaseSet.load(sys.argv[1])
est = REGISTRY["field_model"]()
est.fit(cs, cs.idx("train"))
te = cs.idx("test")
hat = est.predict(cs.public(te))["T"]
peak = np.abs(hat.max((2, 3)) - cs.T[te].max((2, 3)))[:, -1]
k = int(np.argsort(peak)[len(peak) // 2])          # the median test case on the last die, not a picked best one
true, hat = cs.T[te][k], hat[k]

D = len(cs.dies)
fig, ax = plt.subplots(D, 3, figsize=(9, 2.8 * D), squeeze=False, layout="constrained")
for d, die in enumerate(cs.dies):
    lim = dict(vmin=min(true[d].min(), hat[d].min()), vmax=max(true[d].max(), hat[d].max()), cmap="inferno")
    err = hat[d] - true[d]
    e = np.abs(err).max()
    panels = ((true[d], lim, "true rise (K)"), (hat[d], lim, "estimate (K)"),
              (err, dict(vmin=-e, vmax=e, cmap="RdBu_r"), "estimate - true (K)"))
    for a, (M, kw, title) in zip(ax[d], panels):
        fig.colorbar(a.imshow(M, origin="lower", **kw), ax=a, shrink=0.8)
        a.set_title(f"{die}{' (buried)' if cs.buried[d] else ''}: {title}", fontsize=9)
        a.set_xticks([])
        a.set_yticks([])
    s = cs.sensors[cs.sensors[:, 0] == d]
    ax[d, 0].plot(s[:, 2], s[:, 1], "o", ms=5, mfc="white", mec="black")   # sensor sites
fig.savefig(sys.argv[2], dpi=110)
