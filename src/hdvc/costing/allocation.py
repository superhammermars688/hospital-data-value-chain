"""Allocation of indirect cost centres to final cost centres (innerbetriebliche
Leistungsverrechnung, InEK Kap. 5.2.1; Horngren, Datar & Rajan, 2015, ch. 15).

Notation. n indirect cost centres (senders) carry primary cost C (n x L: one column per
cost layer, for example per account, so that every euro keeps its origin). Each sender
i spreads its cost over receivers by a key: S[i, j] is the share of sender i's key held
by receiver j, over the n senders followed by the m final cost centres (direct and
outside-scope cost centres). S[i, i] = 0 and every row sums to 1.

    direct      senders serve only final cost centres: their shares are renormalised over
                the final columns (Anbauverfahren).
    step_down   senders are closed one after another in a given order; a closed sender
                receives nothing more (Stufenleiterverfahren).
    reciprocal  all relations count: the total cost x of the senders solves
                x = C + S_ss' x, that is (I - S_ss') x = C (Gleichungsverfahren).

Every method returns the flows F (n x m x L): the cost that final cost centre j receives
from sender i (its last step) in layer l. All three conserve cost: F summed over i and
j equals C summed over i, layer by layer.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

METHODS = ("direct", "step_down", "reciprocal")


@dataclass(frozen=True)
class Allocation:
    method: str
    senders: list[str]
    finals: list[str]
    layers: list[str]
    flows: np.ndarray          # senders x finals x layers
    totals: np.ndarray         # senders x layers: cost each sender passes on (primary + received)
    order: list[str]           # order of closing (step-down), else the senders as given

    def frame(self) -> pd.DataFrame:
        """Long table: method, sender, receiver, layer, amount (non-zero flows)."""
        i, j, k = np.nonzero(self.flows)
        return pd.DataFrame({"method": self.method,
                             "sender": np.asarray(self.senders, dtype=object)[i],
                             "receiver": np.asarray(self.finals, dtype=object)[j],
                             "layer": np.asarray(self.layers, dtype=object)[k],
                             "amount": self.flows[i, j, k]})


def key_matrix(keys: pd.DataFrame, senders: list[str], finals: list[str]) -> np.ndarray:
    """Share matrix S (n x (n + m)) from a long table of key quantities with columns
    sender, receiver and quantity. A sender never receives from itself; quantities must
    be non-negative and every sender needs a positive total."""
    cols = senders + finals
    pos = {c: k for k, c in enumerate(cols)}
    if len(pos) != len(cols):
        raise ValueError("a cost centre is listed twice among senders and final cost centres")
    S = np.zeros((len(senders), len(cols)))
    for r in keys.itertuples(index=False):
        if r.sender not in senders or r.receiver not in pos or r.receiver == r.sender:
            continue
        if r.quantity < 0 or not np.isfinite(r.quantity):
            raise ValueError(f"key of {r.sender}: quantity {r.quantity} for {r.receiver}")
        S[senders.index(r.sender), pos[r.receiver]] += r.quantity
    total = S.sum(axis=1)
    empty = [s for s, t in zip(senders, total, strict=True) if t <= 0]
    if empty:
        raise ValueError(f"no key quantity for {', '.join(empty)}")
    return S / total[:, None]


def direct(C: np.ndarray, S: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = C.shape[0]
    Sf = S[:, n:]
    tot = Sf.sum(axis=1)
    if (tot <= 0).any():
        raise ValueError("direct method: a sender serves no final cost centre")
    shares = Sf / tot[:, None]
    return np.einsum("il,ij->ijl", C, shares), C.copy()


def step_down(C: np.ndarray, S: np.ndarray, order: list[int]) -> tuple[np.ndarray, np.ndarray]:
    n, L = C.shape
    m = S.shape[1] - n
    if sorted(order) != list(range(n)):
        raise ValueError("step-down order must list every sender once")
    pool = C.astype(float).copy()
    flows = np.zeros((n, m, L))
    totals = np.zeros((n, L))
    open_ = np.ones(n, dtype=bool)
    for i in order:
        open_[i] = False
        row = S[i].copy()
        row[:n][~open_] = 0.0            # closed senders (and i itself) receive nothing more
        tot = row.sum()
        if tot <= 0:
            raise ValueError("step-down: a sender has no open receiver")
        row /= tot
        totals[i] = pool[i]
        pool[:n] += np.outer(row[:n], pool[i])
        flows[i] = np.outer(row[n:], pool[i])
        pool[i] = 0.0
    return flows, totals


def reciprocal(C: np.ndarray, S: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = C.shape[0]
    Sss, Ssf = S[:, :n], S[:, n:]
    if (Ssf.sum(axis=1) <= 0).all():
        raise ValueError("reciprocal: no sender serves a final cost centre")
    x = np.linalg.solve(np.eye(n) - Sss.T, C)
    return np.einsum("il,ij->ijl", x, Ssf), x


def allocate(C: np.ndarray, S: np.ndarray, method: str, senders: list[str], finals: list[str],
             layers: list[str], order: list[str] | None = None) -> Allocation:
    C = np.asarray(C, dtype=float).reshape(len(senders), len(layers))
    if method == "direct":
        flows, totals = direct(C, S)
        order = list(senders)
    elif method == "step_down":
        order = list(order or senders)
        flows, totals = step_down(C, S, [senders.index(s) for s in order])
    elif method == "reciprocal":
        flows, totals = reciprocal(C, S)
        order = list(senders)
    else:
        raise ValueError(f"unknown allocation method {method!r}")
    return Allocation(method, list(senders), list(finals), list(layers), flows, totals, order)


def order_by_cost(C: np.ndarray, senders: list[str]) -> list[str]:
    """Step-down order of InEK: the cost centre with the highest cost first (ties by code)."""
    tot = np.asarray(C, dtype=float).reshape(len(senders), -1).sum(axis=1)
    return [s for _, s in sorted(zip(-tot, senders, strict=True))]
