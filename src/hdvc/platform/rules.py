"""Rule monitor: metric temporal logic over the event log, with time robustness.

A rule is a formula of metric temporal logic (MTL; Koymans, 1990) checked offline on
timed event traces, one trace per entity (a visit, an order line, a theatre case, a bed,
a message delivery). Quantifying over the entity is what makes the rules first-order in
the sense of Basin, Klaedtke, Mueller & Zalinescu (2015): "for every visit v, every
discharge of v is preceded by an admission of v". Monitoring the recorded trace after
the fact is runtime verification in its offline form (Leucker & Schallhart, 2009).

Syntax (atoms are event names; times in m, h or d, or inf):

    phi ::= atom | first | !phi | phi & phi | phi | phi | phi -> phi | (phi)
          | O[a,b] atom      once: the atom occurred between a and b before now
          | F[a,b] atom      eventually: the atom occurs between a and b after now
          | O[a,b](p | q)    shorthand for O[a,b] p | O[a,b] q (likewise F)
          | Y atom           the previous event of the entity is the atom
    rule ::= G(phi)          phi holds at every event of every entity

Quantitative semantics: time robustness (Donze & Maler, 2010), in minutes. For O[a,b] p
at an event at time t, each p-event at time t' gives the margin min(d - a, b - d) with
d = t - t' (for F, d = t' - t): positive when t' lies inside the window, and then the
distance it could move before leaving it; negative when it lies outside, and then the
distance it would have to move to enter it. A window that starts at the trigger (a = 0)
has no lower edge to leave, so there only the far edge counts: G(sent -> F[0,15m] ack)
has robustness 15 - d, the minutes to spare before the deadline, and an unbounded window
(O[0,inf]) gives +inf when satisfied. The robustness of O[a,b] p is the best margin; with
no p-event at all it is minus infinity. Atoms are +inf or -inf; negation
flips the sign; conjunction and disjunction take min and max (Fainekos & Pappas, 2009).
A rule instance is violated when its robustness is negative; its value says by how many
minutes. The same idea, for signals and with first-order quantification over data, is
developed in Chalupa, Henzinger, Sarac & Yu (2026).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

INF = np.inf
UNITS = {"m": 1.0, "h": 60.0, "d": 1440.0}


# ----------------------------------------------------------------------------- syntax

@dataclass(frozen=True)
class Atom:
    name: str


@dataclass(frozen=True)
class Not:
    arg: object


@dataclass(frozen=True)
class And:
    left: object
    right: object


@dataclass(frozen=True)
class Or:
    left: object
    right: object


@dataclass(frozen=True)
class Implies:
    left: object
    right: object


@dataclass(frozen=True)
class Once:
    a: float
    b: float
    atom: str


@dataclass(frozen=True)
class Eventually:
    a: float
    b: float
    atom: str


@dataclass(frozen=True)
class Previous:
    atom: str


TOKEN = re.compile(r"\s*(->|[()!&|,\[\]]|[A-Za-z_][A-Za-z_0-9]*|[0-9.]+[mhd]?|inf)")


def _tokens(text: str) -> list[str]:
    pos, out = 0, []
    text = text.strip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise ValueError(f"cannot parse rule at: {text[pos:]!r}")
        out.append(m.group(1))
        pos = m.end()
    return out


def _duration(tok: str) -> float:
    if tok == "inf":
        return INF
    if tok[-1] in UNITS:
        return float(tok[:-1]) * UNITS[tok[-1]]
    return float(tok)


class _Parser:
    def __init__(self, text: str):
        self.t = _tokens(text)
        self.i = 0

    def peek(self) -> str | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self, expected: str | None = None) -> str:
        tok = self.peek()
        if tok is None or (expected is not None and tok != expected):
            raise ValueError(f"expected {expected!r}, found {tok!r}")
        self.i += 1
        return tok

    def rule(self):
        self.take("G")
        self.take("(")
        phi = self.implication()
        self.take(")")
        if self.peek() is not None:
            raise ValueError("unexpected text after the rule")
        return phi

    def implication(self):
        left = self.disjunction()
        if self.peek() == "->":
            self.take()
            return Implies(left, self.implication())
        return left

    def disjunction(self):
        left = self.conjunction()
        while self.peek() == "|":
            self.take()
            left = Or(left, self.conjunction())
        return left

    def conjunction(self):
        left = self.unary()
        while self.peek() == "&":
            self.take()
            left = And(left, self.unary())
        return left

    def window(self) -> tuple[float, float]:
        self.take("[")
        a = _duration(self.take())
        self.take(",")
        b = _duration(self.take())
        self.take("]")
        if a < 0 or b < a:
            raise ValueError("a window [a,b] needs 0 <= a <= b")
        return a, b

    def unary(self):
        tok = self.peek()
        if tok == "!":
            self.take()
            return Not(self.unary())
        if tok == "(":
            self.take()
            phi = self.implication()
            self.take(")")
            return phi
        if tok in ("O", "F"):
            self.take()
            a, b = self.window()
            op = Once if tok == "O" else Eventually
            if self.peek() == "(":
                # O[a,b](p | q) = O[a,b] p | O[a,b] q: the operators distribute over "or"
                self.take("(")
                node = op(a, b, self.take())
                while self.peek() == "|":
                    self.take()
                    node = Or(node, op(a, b, self.take()))
                self.take(")")
                return node
            return op(a, b, self.take())
        if tok == "Y":
            self.take()
            return Previous(self.take())
        return Atom(self.take())


def parse(text: str):
    """Parse a rule G(phi) and return phi."""
    return _Parser(text).rule()


# ----------------------------------------------------------------------------- semantics

def _window_margin(d: np.ndarray, a: float, b: float) -> np.ndarray:
    """Margin of a witness at distance d (minutes, in the operator's direction) for the
    window [a, b]. A window that starts at the trigger (a = 0) has no lower edge to
    leave: a witness at or after the trigger only has the far edge b to respect, and one
    on the wrong side misses by its distance."""
    d = np.asarray(d, dtype=float)
    lo = d - a if a > 0 else np.where(d >= 0, INF, d)
    hi = b - d if np.isfinite(b) else np.full_like(d, INF)
    return np.minimum(lo, hi)


def robustness(phi, trace: pd.DataFrame) -> np.ndarray:
    """Time robustness of phi at every event of the trace.

    trace: columns entity (int), t (minutes, float), event (str), sorted by entity, t and
    a tie-breaking order; one row per event.
    """
    n = len(trace)
    if isinstance(phi, Atom):
        if phi.name == "first":
            first = trace["entity"].ne(trace["entity"].shift()).to_numpy()
            return np.where(first, INF, -INF)
        return np.where(trace["event"].to_numpy() == phi.name, INF, -INF)
    if isinstance(phi, Not):
        return -robustness(phi.arg, trace)
    if isinstance(phi, And):
        return np.minimum(robustness(phi.left, trace), robustness(phi.right, trace))
    if isinstance(phi, Or):
        return np.maximum(robustness(phi.left, trace), robustness(phi.right, trace))
    if isinstance(phi, Implies):
        return np.maximum(-robustness(phi.left, trace), robustness(phi.right, trace))
    if isinstance(phi, (Once, Eventually)):
        pos = pd.DataFrame({"entity": trace["entity"].to_numpy(), "t": trace["t"].to_numpy(), "i": np.arange(n)})
        wit = pos[trace["event"].to_numpy() == phi.atom][["entity", "t"]].rename(columns={"t": "tw"})
        pairs = pos.merge(wit, on="entity", how="inner")
        d = (pairs["t"] - pairs["tw"]).to_numpy() if isinstance(phi, Once) else (pairs["tw"] - pairs["t"]).to_numpy()
        pairs["margin"] = _window_margin(d, phi.a, phi.b)
        best = pairs.groupby("i")["margin"].max()
        out = np.full(n, -INF)
        out[best.index.to_numpy()] = best.to_numpy()
        return out
    if isinstance(phi, Previous):
        ent = trace["entity"].to_numpy()
        t = trace["t"].to_numpy()
        ev = trace["event"].to_numpy()
        out = np.full(n, -INF)
        prev_same = np.r_[False, ent[1:] == ent[:-1]]
        prev_is = prev_same & np.r_[False, ev[:-1] == phi.atom]
        out[prev_is] = (t - np.r_[np.nan, t[:-1]])[prev_is]
        # Otherwise: how far this event would have to move later for the next p-event of
        # the entity to come before it.
        nxt = pd.DataFrame({"entity": ent, "t": t, "i": np.arange(n)})
        wit = nxt[ev == phi.atom].rename(columns={"t": "tw", "i": "iw"})
        pairs = nxt[~prev_is].merge(wit, on="entity")
        pairs = pairs[(pairs["tw"] >= pairs["t"]) & (pairs["iw"] != pairs["i"])]
        if len(pairs):
            gap = pairs.groupby("i").apply(lambda g: (g["tw"] - g["t"]).min(), include_groups=False)
            out[gap.index.to_numpy()] = -gap.to_numpy()
        return out
    raise TypeError(f"unknown formula node {phi!r}")


def _antecedent_atoms(phi) -> set[str]:
    """Atoms on the left of implications: the events at which a rule has something to check."""
    if isinstance(phi, Implies):
        return _atoms(phi.left)
    if isinstance(phi, (And, Or)):
        return _antecedent_atoms(phi.left) | _antecedent_atoms(phi.right)
    return set()


def _atoms(phi) -> set[str]:
    if isinstance(phi, Atom):
        return {phi.name}
    if isinstance(phi, Not):
        return _atoms(phi.arg)
    if isinstance(phi, (And, Or, Implies)):
        return _atoms(phi.left) | _atoms(phi.right)
    if isinstance(phi, (Once, Eventually, Previous)):
        return {phi.atom}
    return set()


def _ordered(events: pd.DataFrame) -> pd.DataFrame:
    """Events in trace order: entity, time, then the tie-break rank (e.g. a bed is released
    before it is occupied at the same instant), event name and reference."""
    ev = events if "tie" in events.columns else events.assign(tie=0)
    return ev.sort_values(["entity_id", "time_utc", "tie", "event", "ref_key"], kind="stable").reset_index(drop=True)


def future_reach(phi) -> float:
    """How far into the future the formula looks (the largest b of its F operators)."""
    if isinstance(phi, Eventually):
        return phi.b
    if isinstance(phi, Not):
        return future_reach(phi.arg)
    if isinstance(phi, (And, Or, Implies)):
        return max(future_reach(phi.left), future_reach(phi.right))
    return 0.0


def monitor(rule_text: str, events: pd.DataFrame, horizon: pd.Timestamp | None = None) -> pd.DataFrame:
    """Check G(phi) on an event log with columns entity_id, event, time_utc, ref_key (and
    optionally tie). Returns one row per rule instance (an event at which the rule has
    something to check) with its robustness in minutes and a verdict. An instance whose
    future window reaches past the end of the log (the extract) and is not yet satisfied
    is inconclusive, not violated: the trace is a prefix (three-valued semantics, Bauer,
    Leucker & Schallhart, 2011)."""
    phi = parse(rule_text)
    ev = _ordered(events)
    codes, uniques = pd.factorize(ev["entity_id"], sort=True)
    t0 = ev["time_utc"].min()
    trace = pd.DataFrame({"entity": codes, "t": (ev["time_utc"] - t0) / pd.Timedelta(minutes=1),
                          "event": ev["event"].astype(str)})
    rho = robustness(phi, trace)
    triggers = _antecedent_atoms(phi) or _atoms(phi)
    keep = ev["event"].isin(triggers).to_numpy()
    out = ev.loc[keep, ["entity_id", "event", "time_utc", "ref_key"]].copy()
    r = rho[keep]
    out["robustness_min"] = np.where(np.isfinite(r), np.round(r, 2), np.nan)
    out["no_witness"] = np.isneginf(r)
    out["violated"] = r < 0
    out["verdict"] = np.where(r >= 0, "satisfied", "violated")
    reach = future_reach(phi)
    if horizon is not None and reach > 0:
        open_end = (out["time_utc"] + pd.to_timedelta(reach, unit="m")) > horizon
        out.loc[open_end & out["violated"], "verdict"] = "inconclusive"
        out.loc[open_end, "violated"] = False
    return out.reset_index(drop=True)


def brute_force(rule_text: str, events: pd.DataFrame) -> pd.DataFrame:
    """Reference implementation that evaluates every instance with plain loops; used by
    the tests to check the vectorised monitor."""
    phi = parse(rule_text)
    ev = _ordered(events)
    t = ((ev["time_utc"] - ev["time_utc"].min()) / pd.Timedelta(minutes=1)).to_numpy()
    ent = ev["entity_id"].to_numpy()
    name = ev["event"].to_numpy()

    def rho(f, i: int) -> float:
        same = [j for j in range(len(ev)) if ent[j] == ent[i]]
        if isinstance(f, Atom):
            if f.name == "first":
                return INF if same[0] == i else -INF
            return INF if name[i] == f.name else -INF
        if isinstance(f, Not):
            return -rho(f.arg, i)
        if isinstance(f, And):
            return min(rho(f.left, i), rho(f.right, i))
        if isinstance(f, Or):
            return max(rho(f.left, i), rho(f.right, i))
        if isinstance(f, Implies):
            return max(-rho(f.left, i), rho(f.right, i))
        if isinstance(f, (Once, Eventually)):
            best = -INF
            for j in same:
                if name[j] != f.atom:
                    continue
                d = t[i] - t[j] if isinstance(f, Once) else t[j] - t[i]
                lo = d - f.a if f.a > 0 else (INF if d >= 0 else d)
                best = max(best, min(lo, (f.b - d) if np.isfinite(f.b) else INF))
            return best
        if isinstance(f, Previous):
            k = same.index(i)
            if k > 0 and name[same[k - 1]] == f.atom:
                return t[i] - t[same[k - 1]]
            later = [t[j] - t[i] for j in same if name[j] == f.atom and t[j] >= t[i] and j != i]
            return -min(later) if later else -INF
        raise TypeError(f)

    triggers = _antecedent_atoms(phi) or _atoms(phi)
    rows = [(i, rho(phi, i)) for i in range(len(ev)) if name[i] in triggers]
    out = ev.loc[[i for i, _ in rows], ["entity_id", "event", "time_utc", "ref_key"]].copy()
    r = np.array([v for _, v in rows], dtype=float)
    out["robustness_min"] = np.where(np.isfinite(r), np.round(r, 2), np.nan)
    out["no_witness"] = np.isneginf(r)
    out["violated"] = r < 0
    return out.reset_index(drop=True)


def check_all(rules: list[dict], events: pd.DataFrame, horizon: pd.Timestamp | None = None) -> pd.DataFrame:
    """Run every configured rule on the events of its entity type."""
    parts = []
    for r in rules:
        ev = events[events["entity_type"] == r["entity"]]
        if ev.empty:
            continue
        res = monitor(r["formula"], ev, horizon)
        res.insert(0, "rule_id", r["id"])
        parts.append(res)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
