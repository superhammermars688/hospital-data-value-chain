"""D5 Trade-offs: what does shorter waiting cost, in money and in overtime?

The elective theatre capacity is set by two choices: how many sessions each surgical
specialty gets per week (n_s) and how full the hospital books a session (booking fill f,
one rule for all). More sessions cost money; fuller sessions cut waiting but run late
more often. No single setting is best on all three, so the module computes the Pareto
front with NSGA-II (Deb, Pratap, Agarwal and Meyarivan, 2002) in pymoo (Blank and Deb,
2020), and finds the shortest wait for each number of sessions exactly, by trying every
split over the specialties. The knee of the front (Das, 1999; Branke, Deb, Dierolf and
Osswald, 2004) is reported with the settings that lie almost as far out: where they span
several numbers of sessions, the knee is no recommendation (D-063).

Objectives per week, from a model calibrated on the platform's data (theatre.py):

    cost       n_s x cost of a session (capacity cost rates of the theatres and the
               anaesthesia department from the full-cost system, L5) + overtime minutes
               x the same rate x `overtime_cost_factor`
    waiting    demand-weighted mean wait for elective operations, days: the minimum
               notice + beta x rho / (1 - rho), rho = demand / (n_s x f x session
               minutes) (the heavy-traffic form of Kingman's approximation); beta is
               calibrated so that the hospital's current setting gives the waits the
               platform recorded
    overtime   hours per week: a share rho of the sessions is booked to f; the run time
               of a booked session (room time and changeover of its cases) is normal with
               the mean and variance of the recorded cases, and the expected overrun is
               the normal loss beyond the session end, times a factor that makes today's
               setting give the overtime the platform recorded (the theatre suite moves a
               case that has not started late in the afternoon to another day, so long
               overruns are rarer than the normal model expects)

Demand is counted as the booking counts it: planned minutes, anaesthesia allowance and
changeover of every elective case (D4), which is more than the room time the cases used.

These are approximations of a queue and a schedule, not a simulation; the scenario
module (D8) re-runs the hospital simulation for chosen settings to check them.
"""

from __future__ import annotations

import itertools

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from ..config import Config


def calibrate(cfg: Config, con: duckdb.DuckDBPyConnection, data: dict, a0, a1) -> dict:
    """Demand, case-time variability, minimum notice, the waiting-time scale beta and the
    overtime factor."""
    tr = cfg.decision["tradeoff"]
    S = data["specialties"]
    waits = con.execute("""
        select wl.department as specialty, e.encounter_class, wl.wait_days
        from marts.fct_waiting_list wl join marts.fct_encounter e on e.encounter_key = wl.encounter_key
        where wl.tci_date >= ? and wl.tci_date < ? order by 1, 2, 3""", [a0, a1]).df()
    waits = waits[waits["specialty"].isin(S)]
    floor = waits.groupby("encounter_class")["wait_days"].min()                 # minimum notice by class
    waits["floor"] = waits["encounter_class"].map(floor)
    by = waits.groupby("specialty").agg(wait=("wait_days", "mean"), floor=("floor", "mean"))
    lam = data["minutes_per_week"].reindex(S).to_numpy(dtype=float)
    cs = data["case_stats"].reindex(S)
    n_cur = data["rooms"] * 5 * lam / lam.sum()
    f_cur = float(tr["current_booking_fill"])
    rho = lam / (n_cur * f_cur * data["session_minutes"])
    excess = (by["wait"] - by["floor"]).reindex(S).to_numpy()
    beta = float(np.sum(lam * excess * (1 - rho) / rho) / lam.sum())
    # recorded overtime: last elective patient out of each room after the session end
    last = con.execute("""
        select case_date, room, max(timezone(?, timezone('UTC', patient_out_utc))) as last_out
        from core.or_case
        where suite = 'OR' and urgency in ('EL', 'DC') and case_date >= ? and case_date < ?
        group by 1, 2 order by 1, 2""", [data["tz"], a0, a1]).df()
    h, m = map(int, data["session_end"].split(":"))
    end = pd.to_datetime(last["case_date"]) + pd.Timedelta(hours=h, minutes=m)
    recorded = float(((last["last_out"] - end) / pd.Timedelta(minutes=1)).clip(lower=0).sum() / 60 / data["weeks"])
    c = {"lambda": lam, "case_mean": cs["booked_mean"].to_numpy(dtype=float),
         "used_mean": cs["used_mean"].to_numpy(dtype=float), "used_sd": cs["used_sd"].to_numpy(dtype=float),
         "floor": by["floor"].reindex(S).to_numpy(), "observed_wait": by["wait"].reindex(S).to_numpy(),
         "beta": beta, "n_current": n_cur, "f_current": f_cur, "rho_current": rho,
         "session": float(data["session_minutes"]), "session_cost": float(data["session_cost"]),
         "overtime_rate": float(data["session_cost"]) / data["session_minutes"] * float(tr["overtime_cost_factor"]),
         "overtime_recorded_h": recorded}
    c["overtime_scale"] = recorded / evaluate(n_cur, f_cur, c)["overtime_hours"]
    return c


def evaluate(n: np.ndarray, f: float, c: dict) -> dict:
    """Cost (EUR per week), mean wait (days), overtime (hours per week) and utilisation."""
    n = np.asarray(n, dtype=float)
    rho = c["lambda"] / (n * f * c["session"])
    ok = bool(np.all(rho < 1))
    wait_s = c["floor"] + c["beta"] * rho / np.clip(1 - rho, 1e-9, None)
    k = f * c["session"] / c["case_mean"]                                  # cases in a booked session
    sigma = np.sqrt(k) * c["used_sd"]
    z = (c["session"] - k * c["used_mean"]) / sigma
    loss = c.get("overtime_scale", 1.0) * sigma * (stats.norm.pdf(z) - z * stats.norm.sf(z))   # E[(S - session)+]
    over = np.sum(n * np.minimum(rho, 1.0) * loss)                         # minutes per week
    cost = float(np.sum(n) * c["session_cost"] + over * c["overtime_rate"])
    wait = float(np.sum(c["lambda"] * wait_s) / np.sum(c["lambda"]))
    return {"cost": cost, "wait": wait, "overtime_hours": float(over / 60), "feasible": ok,
            "utilisation": float(c["lambda"].sum() / (n.sum() * c["session"])), "rho_max": float(rho.max())}


def shortest_waits(lo: np.ndarray, hi: np.ndarray, fill: float, rho_max: float, c: dict) -> list[tuple[np.ndarray, dict]]:
    """For each weekly number of sessions, the split over the specialties with the shortest mean
    wait, by trying every split. The wait falls with the booking fill, so `fill` is the highest one."""
    best: dict[int, tuple[np.ndarray, dict]] = {}
    for split in itertools.product(*[range(int(a), int(b) + 1) for a, b in zip(lo, hi, strict=True)]):
        n = np.array(split)
        e = evaluate(n, fill, c)
        total = int(n.sum())
        if e["rho_max"] <= rho_max and (total not in best or e["wait"] < best[total][1]["wait"]):
            best[total] = (n, e)
    return [best[k] for k in sorted(best)]


def knee_distance(F: np.ndarray) -> np.ndarray:
    """Distance of each point of a front beyond the hyperplane through the extreme points,
    after scaling each objective to [0, 1] (Das, 1999)."""
    lo, hi = F.min(axis=0), F.max(axis=0)
    Z = (F - lo) / np.where(hi > lo, hi - lo, 1.0)
    E = Z[np.argmin(Z, axis=0)]
    try:
        a = np.linalg.solve(E, np.ones(Z.shape[1]))
        d = (1 - Z @ a) / np.linalg.norm(a)
    except np.linalg.LinAlgError:
        d = -np.linalg.norm(Z, axis=1)
    return d


def knee(F: np.ndarray) -> int:
    """Knee of a front: its farthest point (Das, 1999)."""
    return int(np.argmax(knee_distance(F)))


def run(cfg: Config, con: duckdb.DuckDBPyConnection, scale: str, data: dict | None,
        log=print) -> tuple[dict, dict[str, pd.DataFrame]]:
    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.problem import ElementwiseProblem
    from pymoo.optimize import minimize

    tr = cfg.decision["tradeoff"]
    if data is None:
        return {"skipped": "needs the theatre model of D4 (full scale)"}, {}
    period = cfg.simulation["scales"][scale]
    log("    D5: Pareto front of cost, waiting time and overtime (NSGA-II)")
    c = calibrate(cfg, con, data, period["analysis_start"], period["analysis_end"])
    S = data["specialties"]
    lo_n = np.ceil(c["lambda"] / (float(tr["fill_max"]) * c["session"]) * 1.0001).astype(int)
    hi_n = np.maximum(lo_n + 1, np.ceil(c["n_current"] * float(tr["max_sessions_factor"])).astype(int))

    class Problem(ElementwiseProblem):
        def __init__(self):
            super().__init__(n_var=len(S) + 1, n_obj=3, n_ieq_constr=1,
                             xl=np.r_[lo_n - 0.49, float(tr["fill_min"])], xu=np.r_[hi_n + 0.49, float(tr["fill_max"])])

        def _evaluate(self, x, out, *args, **kwargs):
            n = np.round(x[:-1])
            e = evaluate(n, float(x[-1]), c)
            out["F"] = [e["cost"], e["wait"], e["overtime_hours"]]
            out["G"] = [e["rho_max"] - float(tr["rho_max"])]

    algo = NSGA2(pop_size=int(tr["population"]), eliminate_duplicates=True)
    resu = minimize(Problem(), algo, ("n_gen", int(tr["generations"])), seed=int(tr["seed"]), verbose=False)

    def row(n: np.ndarray, fill: float, e: dict) -> dict:
        return {**{f"sessions_{s}": int(v) for s, v in zip(S, n, strict=True)}, "sessions": int(n.sum()),
                "booking_fill": round(fill, 4), **e}

    # The search finds good settings between the extremes; the shortest wait for each number of
    # sessions is small enough to be found exactly, and joins the front.
    exact = [row(n, float(tr["fill_max"]), e)
             for n, e in shortest_waits(lo_n, hi_n, float(tr["fill_max"]), float(tr["rho_max"]), c)]
    rows = list(exact)
    for x in np.atleast_2d(resu.X):
        n = np.round(x[:-1]).astype(int)
        rows.append(row(n, float(x[-1]), evaluate(n, float(x[-1]), c)))
    front = (pd.DataFrame(rows).drop_duplicates(subset=[f"sessions_{s}" for s in S] + ["booking_fill"])
             .sort_values(["cost", "wait", "overtime_hours"]).reset_index(drop=True))
    F = front[["cost", "wait", "overtime_hours"]].to_numpy()
    dominated = [bool(np.any(np.all(f >= F, axis=1) & np.any(f > F, axis=1))) for f in F]   # after rounding
    front = front[~np.array(dominated)].reset_index(drop=True)
    F = front[["cost", "wait", "overtime_hours"]].to_numpy()
    far = knee_distance(F)
    k = int(np.argmax(far))
    near = front.loc[far >= 0.95 * far[k], "sessions"]          # settings almost as far out as the knee
    front["knee"] = False
    front.loc[k, "knee"] = True
    cur = evaluate(c["n_current"], c["f_current"], c)
    kp = front.loc[k].to_dict()
    res = {"specialties": S, "beta_days": c["beta"], "minimum_notice_days": dict(zip(S, map(float, c["floor"]), strict=True)),
           "observed_wait_days": dict(zip(S, map(float, c["observed_wait"]), strict=True)),
           "current": {"sessions": float(np.sum(c["n_current"])), "booking_fill": c["f_current"], **cur},
           "knee": {k2: (float(v) if isinstance(v, (int, float, np.floating, np.integer)) else v)
                    for k2, v in kp.items()},
           "knee_near": {"settings": len(near), "sessions_min": int(near.min()), "sessions_max": int(near.max())},
           "front_size": len(front), "generations": int(tr["generations"]), "population": int(tr["population"]),
           "shortest_wait_by_sessions": [{a: b for a, b in r.items() if a != "feasible"} for r in exact],
           "rho_max_allowed": float(tr["rho_max"]),
           "session_cost": c["session_cost"], "overtime_rate_per_minute": c["overtime_rate"],
           "overtime_recorded_h": c["overtime_recorded_h"], "overtime_scale": c["overtime_scale"],
           "calibration": {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in c.items()}}
    return res, {"tradeoff_front": front}
