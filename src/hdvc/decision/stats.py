"""Least squares with fixed effects and inference with few clusters.

The causal question of the decision platform compares a handful of clinics, so the errors
are clustered by clinic and there are few clusters (10). Cluster-robust t tests then reject
too often; the restricted wild cluster bootstrap keeps the size close to the nominal
level (Cameron, Gelbach and Miller, 2008), and Webb's six-point weights avoid the coarse
distribution of the Rademacher weights with so few clusters (Webb, 2023; MacKinnon,
Nielsen and Webb, 2023). Bootstrap statistics are computed from cluster-level sums, so a
bootstrap replication costs a few operations on G x G matrices (Roodman, MacKinnon,
Nielsen and Webb, 2019). Confidence intervals invert the bootstrap test.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

WEBB = np.array([-np.sqrt(1.5), -1.0, -np.sqrt(0.5), np.sqrt(0.5), 1.0, np.sqrt(1.5)])


def design(df: pd.DataFrame, regressors: list[str], fixed_effects: list[str]) -> tuple[np.ndarray, list[str]]:
    """Regressors, then an intercept and a dummy per fixed-effect level (first level dropped)."""
    cols = [df[r].to_numpy(dtype=float) for r in regressors] + [np.ones(len(df))]
    names = list(regressors) + ["const"]
    for fe in fixed_effects:
        levels = sorted(df[fe].unique())
        codes = pd.Categorical(df[fe], categories=levels).codes
        for i, lev in enumerate(levels[1:], start=1):
            cols.append((codes == i).astype(float))
            names.append(f"{fe}={lev}")
    return np.column_stack(cols), names


@dataclass
class ClusteredOLS:
    """OLS with cluster-robust (CR1) covariance and a restricted wild cluster bootstrap."""

    X: np.ndarray
    y: np.ndarray
    groups: np.ndarray            # cluster code per row, 0..G-1
    names: list[str]
    replications: int = 9999
    seed: int = 0

    def __post_init__(self) -> None:
        n, k = self.X.shape
        self.G = int(self.groups.max()) + 1
        self.H = np.zeros((n, self.G))
        self.H[np.arange(n), self.groups] = 1.0
        self.A = np.linalg.pinv(self.X.T @ self.X) @ self.X.T          # k x n
        self.beta = self.A @ self.y
        resid = self.y - self.X @ self.beta
        rank = np.linalg.matrix_rank(self.X)
        self.factor = self.G / (self.G - 1) * (n - 1) / (n - rank)
        S = (self.A * resid) @ self.H                                  # k x G cluster scores
        self.vcov = self.factor * S @ S.T
        rng = np.random.default_rng(self.seed)
        self.W = WEBB[rng.integers(0, 6, size=(self.replications, self.G))]

    def index(self, name: str) -> int:
        return self.names.index(name)

    def se(self, j: int) -> float:
        return float(np.sqrt(self.vcov[j, j]))

    def pvalue(self, idx: list[int], r0) -> float:
        """Bootstrap p-value of H0: beta[idx] = r0 (Wald statistic; t squared for one)."""
        idx = list(idx)
        r0 = np.atleast_1d(np.asarray(r0, dtype=float))
        others = [j for j in range(self.X.shape[1]) if j not in idx]
        Xr = self.X[:, others]
        yr = self.y - self.X[:, idx] @ r0
        ur = yr - Xr @ np.linalg.lstsq(Xr, yr, rcond=None)[0]           # restricted residuals
        AS = self.A[idx]                                                 # q x n
        C = (AS * ur) @ self.H                                           # q x G
        U = ur[:, None] * self.H                                         # n x G
        K = U - self.X @ (self.A @ U)                                    # M U, without the n x n M
        Q = np.einsum("kn,ng,nh->kgh", AS, self.H, K)                    # q x G x G
        D = self.W @ C.T                                                 # B x q: beta* - r0
        S = np.einsum("bh,kgh->bgk", self.W, Q)                          # B x G x q
        V = self.factor * np.einsum("bgk,bgl->bkl", S, S)
        d = self.beta[idx] - r0
        Vhat = self.vcov[np.ix_(idx, idx)]
        stat = float(d @ np.linalg.solve(Vhat, d))
        if len(idx) == 1:
            star = D[:, 0] ** 2 / V[:, 0, 0]
        else:
            star = np.einsum("bk,bk->b", D, np.linalg.solve(V, D[:, :, None])[:, :, 0])
        return float(np.mean(star >= stat - 1e-12 * abs(stat)))

    def ci(self, j: int, level: float = 0.95, tol: float = 1e-6) -> tuple[float, float]:
        """Confidence interval of beta[j] by inverting the bootstrap test (bisection)."""
        alpha = 1 - level
        b, s = float(self.beta[j]), self.se(j)

        def edge(direction: int) -> float:
            inside, step = b, 2 * s
            outside = b + direction * step
            while self.pvalue([j], outside) > alpha:
                inside, step = outside, step * 2
                outside = b + direction * step
            while abs(outside - inside) > tol:
                mid = (inside + outside) / 2
                if self.pvalue([j], mid) > alpha:
                    inside = mid
                else:
                    outside = mid
            return (inside + outside) / 2

        return edge(-1), edge(+1)

    def ci_cr1(self, j: int, level: float = 0.95) -> tuple[float, float]:
        """Cluster-robust interval with t(G - 1) critical values."""
        from scipy import stats

        t = stats.t.ppf(1 - (1 - level) / 2, self.G - 1)
        return float(self.beta[j] - t * self.se(j)), float(self.beta[j] + t * self.se(j))

    def wald_cr1(self, idx: list[int]) -> tuple[float, float]:
        """Joint test of beta[idx] = 0 with the CR1 covariance: F statistic and p-value,
        F(q, G - 1) reference distribution."""
        from scipy import stats

        d = self.beta[idx]
        q = len(idx)
        F = float(d @ np.linalg.solve(self.vcov[np.ix_(idx, idx)], d)) / q
        return F, float(stats.f.sf(F, q, self.G - 1))
