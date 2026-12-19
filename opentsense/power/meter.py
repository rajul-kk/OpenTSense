"""APOLLO-style linear power meter: shared signal selection, per-output refit, weight quantisation."""
import numpy as np


def distinct_columns(X):
    """Indices of the first copy of each distinct non-constant column of X (n_samples, n_features)."""
    varying = np.flatnonzero(X.max(axis=0) != X.min(axis=0))
    _, first = np.unique(X[:, varying], axis=1, return_index=True)
    return varying[np.sort(first)]


def select_shared(X, Y, n, n_alphas=60, eps=1e-3):
    """Pick n columns of X for all outputs Y (n_samples, n_outputs) with the multi-task Lasso path."""
    mu, sd = X.mean(axis=0), X.std(axis=0)
    if np.any(sd == 0):
        raise ValueError("constant column passed to select_shared; filter with distinct_columns first")
    Xs = (X - mu) / sd
    Ys = Y - Y.mean(axis=0)
    from sklearn.linear_model import lasso_path
    _, coefs, _ = lasso_path(Xs, Ys, n_alphas=n_alphas, eps=eps)   # (n_outputs, n_features, n_alphas)
    chosen = []
    for k in range(coefs.shape[2]):
        norms = np.linalg.norm(coefs[:, :, k], axis=0)
        new = [j for j in np.argsort(-norms) if norms[j] > 0 and j not in chosen]
        chosen.extend(new[: n - len(chosen)])
        if len(chosen) == n:
            return np.asarray(chosen)
    raise ValueError(f"lasso path reached only {len(chosen)} active columns, wanted {n}")


def fit_linear(X, Y):
    """Least-squares intercept and weights per output: Y ~ b + X W. Returns (b (n_out,), W (n_feat, n_out))."""
    A = np.hstack([np.ones((X.shape[0], 1)), X])
    coef, *_ = np.linalg.lstsq(A, Y, rcond=None)
    return coef[0], coef[1:]


def predict(X, b, W):
    return b + X @ W


def quantise(W, bits):
    """Symmetric per-output quantisation of W to signed `bits`-bit integers; returns the dequantised weights."""
    top = 2 ** (bits - 1) - 1
    scale = np.abs(W).max(axis=0) / top
    scale[scale == 0] = 1.0
    return np.round(W / scale) * scale
