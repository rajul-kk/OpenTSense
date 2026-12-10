"""Native steady solves on an already captured PACT matrix (no PACT run)."""
import numpy as np
import scipy.sparse.linalg as sla

from ..stack import to_pact
from .response import _solves
from .run import SUPERLU


def solver(stack, A, batch=64):
    """Factorise A once; returns solve(list of {die: (ny, nx) W}) -> (n, D, ny, nx) rise (K)."""
    stack.check_one_sink("PACT")
    nx, ny = stack.grid
    src = {l.name: i for i, (l, kind, _) in enumerate(stack.sublayers()) if kind == "src"}   # to_pact.write's numbering
    lu = sla.splu(A.tocsc(), **SUPERLU)
    dies = [d.name for d in stack.dies]

    def solve(powers):
        out = np.zeros((len(powers), len(dies), ny, nx))
        for k0, X in _solves(lu, stack, powers, src, A.shape[0], batch):
            for i, d in enumerate(dies):
                out[k0:k0 + X.shape[1], i] = to_pact.rows(X[src[d] * nx * ny:(src[d] + 1) * nx * ny].T.reshape(-1, ny, nx))
        return out
    return solve
