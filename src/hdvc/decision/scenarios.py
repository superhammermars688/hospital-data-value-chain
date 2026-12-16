"""D8 Scenarios: what if the hospital had more theatre time, or shorter stays?

A scenario changes parameters of the hospital (config/decision.yaml, `scenarios`) and
re-runs the simulation of layer L1 for the analysis year. Each scenario runs with the
same seeds as the baseline (common random numbers), so the difference to the baseline
is measured pair by pair and its 95% interval uses the t distribution over the pairs
(Law, 2015, sections 10.2 and 11.2). The outcomes are read from the simulation itself: re-running the
whole chain (source systems, platform, costing) for every replication would take about
seven minutes each and add nothing to these operational measures.

    discharges          inpatient stays ended in the year
    occupancy           midnight census over beds, wards and intensive care
    days at 95%+        share of unit-days with a census of at least 95% of the beds
    ED within 4 hours   admitted emergency patients who left the department within
                        four hours of arrival; and the share who waited more than an
                        hour for a bed after the decision to admit
    elective wait       referral to admission, planned stays and day cases (mean, 90th
                        percentile); operations in the main theatres
    cancellations       planned admissions and operations cancelled by the hospital
    theatre overtime    minutes past the end of the elective session, per week
    cost                ledger cost of the year (personnel is fixed in the model, so this
                        moves with materials, drugs, food and laundry)

The theatre scenarios also check the approximation of D5: its predicted wait and
overtime for the same number of sessions are set beside the simulated ones. Where the
load of the booked demand reaches the capacity (rho >= 1) the queue has no steady state
and D5 predicts no finite wait.
"""

from __future__ import annotations

import copy
import dataclasses
import time

import numpy as np
import pandas as pd
from scipy import stats

from ..config import Config

MIN = pd.Timedelta(minutes=1)


def apply(cfg: Config, changes: dict) -> Config:
    """A copy of the configuration with the scenario's changes. Keys are dotted paths;
    `*` runs over a list; a value {factor: x} multiplies the current value."""
    parts = {f.name: copy.deepcopy(getattr(cfg, f.name)) for f in dataclasses.fields(cfg)
             if f.name not in ("root", "_cache")}

    def setp(node, path: list[str], value) -> None:
        head, rest = path[0], path[1:]
        if head == "*":
            for item in node:
                setp(item, rest, value)
            return
        if not rest:
            node[head] = node[head] * float(value["factor"]) if isinstance(value, dict) else value
            return
        setp(node[head], rest, value)

    for key, value in changes.items():
        top, *path = key.split(".")
        setp(parts[top], path, value)
    return dataclasses.replace(cfg, **parts, _cache={})


def outcomes(cfg: Config, t: dict[str, pd.DataFrame], a0: pd.Timestamp, a1: pd.Timestamp) -> dict:
    res = cfg.hospital["resources"]
    h1, m1 = map(int, res["or_session"]["end"].split(":"))
    st = t["stays"]
    inp = st[(st["encounter_type"] == "inpatient") & (st["discharge_at"] >= a0) & (st["discharge_at"] < a1)]
    beds = {c: cc.beds for c, cc in cfg.cost_centres.items() if cc.kind in ("ward", "icu")}
    cen = t["census"]
    cen = cen[cen["unit"].isin(list(beds)) & (cen["date"] >= a0) & (cen["date"] < a1)].copy()
    cen["beds"] = cen["unit"].map(beds)
    ed = t["ed_visits"]
    ed = ed[(ed["arrival_at"] >= a0) & (ed["arrival_at"] < a1) & (ed["disposition"] == "admitted")]
    ed_h = (ed["departure_at"] - ed["arrival_at"]) / pd.Timedelta(hours=1)
    board = (ed["departure_at"] - ed["decision_at"]) / pd.Timedelta(hours=1)
    pl = st[st["admission_type"].isin(["elective", "daycase"]) & st["referral_at"].notna()
            & (st["admit_at"] >= a0) & (st["admit_at"] < a1)]
    wait = (pl["admit_at"] - pl["referral_at"]) / pd.Timedelta(days=1)
    or_depts = sorted(t["procedures"].merge(st[["encounter_id", "department"]], on="encounter_id")
                      .query("resource == 'OR' and urgency in ('elective', 'daycase')")["department"].unique())
    wait_or = wait[pl["department"].isin(or_depts)]
    pr = t["procedures"]
    el = pr[(pr["resource"] == "OR") & pr["urgency"].isin(["elective", "daycase"])
            & (pr["in_room_at"] >= a0) & (pr["in_room_at"] < a1)].copy()
    el["day"] = el["in_room_at"].dt.normalize()
    last = el.groupby(["day", "room"])["out_room_at"].max().reset_index()
    end = last["day"] + pd.Timedelta(hours=h1, minutes=m1)
    over = ((last["out_room_at"] - end) / MIN).clip(lower=0)
    weeks = (a1 - a0).days / 7
    ca = t["cancellations"]
    ca = ca[(ca["cancelled_at"] >= a0) & (ca["cancelled_at"] < a1)]
    led = t["ledger"]
    led = led[(led["month"] >= a0) & (led["month"] < a1)]
    return {"discharges": float(len(inp)),
            "occupancy": float(cen["midnight_census"].sum() / cen["beds"].sum()),
            "unit_days_95": float((cen["midnight_census"] >= 0.95 * cen["beds"]).mean()),
            "ed_admitted_within_4h": float((ed_h <= 4).mean()),
            "ed_bed_wait_over_1h": float((board > 1).mean()),
            "elective_wait_mean_d": float(wait.mean()), "elective_wait_p90_d": float(wait.quantile(0.9)),
            "theatre_specialty_wait_mean_d": float(wait_or.mean()),
            "elective_operations": float(len(el)), "cancellations": float(len(ca)),
            "theatre_overtime_h_week": float(over.sum() / 60 / weeks),
            "ledger_cost": float(led["amount"].sum())}


def _replicate(args: tuple) -> dict:
    cfg, key, seed, scale = args
    from ..simulation.run import simulate

    sim = copy.deepcopy(cfg.simulation)
    sim["seed"] = int(seed)
    c = dataclasses.replace(cfg, simulation=sim, _cache={})
    t0 = time.time()
    truth = simulate(c, scale, log=lambda *_: None)
    a0, a1 = pd.Timestamp(sim["scales"][scale]["analysis_start"]), pd.Timestamp(sim["scales"][scale]["analysis_end"])
    out = outcomes(c, truth.tables, a0, a1)
    return {"scenario": key, "seed": int(seed), **out, "seconds": round(time.time() - t0, 1)}


MEASURES = ["discharges", "occupancy", "unit_days_95", "ed_admitted_within_4h", "ed_bed_wait_over_1h",
            "elective_wait_mean_d", "elective_wait_p90_d", "theatre_specialty_wait_mean_d", "elective_operations",
            "cancellations", "theatre_overtime_h_week", "ledger_cost"]


def run_scenarios(cfg: Config, scale: str, d5: dict | None = None, log=print) -> tuple[dict, dict[str, pd.DataFrame]]:
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor

    sc = cfg.decision["scenarios"]
    seeds = [int(cfg.simulation["seed"]) + int(sc["seed_offset"]) + i for i in range(int(sc["replications"]))]
    configs = {s["key"]: apply(cfg, s.get("changes") or {}) for s in sc["list"]}
    tasks = [(configs[k], k, seed, scale) for k in configs for seed in seeds]
    log(f"[{scale}] D8 scenarios: {len(configs)} settings x {len(seeds)} replications "
        f"({len(tasks)} simulation runs, {int(sc['workers'])} at a time)")
    with ProcessPoolExecutor(max_workers=int(sc["workers"]), mp_context=mp.get_context("spawn")) as ex:
        runs = pd.DataFrame(list(ex.map(_replicate, tasks)))
    runs = runs.sort_values(["scenario", "seed"]).reset_index(drop=True)
    base = runs[runs["scenario"] == "baseline"].set_index("seed")
    rows = []
    for s in sc["list"]:
        r = runs[runs["scenario"] == s["key"]].set_index("seed")
        for m in MEASURES:
            d = (r[m] - base[m]).to_numpy()
            n = len(d)
            half = float(stats.t.ppf(0.975, n - 1) * d.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")
            rows.append({"scenario": s["key"], "label": s["label"], "measure": m, "mean": float(r[m].mean()),
                         "sd": float(r[m].std(ddof=1)) if n > 1 else 0.0, "difference": float(d.mean()),
                         "ci_low": float(d.mean() - half), "ci_high": float(d.mean() + half)})
    summary = pd.DataFrame(rows)
    check = []
    if d5 and "calibration" in d5:
        from .tradeoff import evaluate

        c = {k: (np.asarray(v) if isinstance(v, list) else v) for k, v in d5["calibration"].items()}
        for s in sc["list"]:
            rooms = configs[s["key"]].hospital["resources"]
            n_sessions = (int(rooms["or_rooms"]) - int(rooms["or_emergency_rooms_24h"])) * 5
            n = n_sessions * c["lambda"] / c["lambda"].sum()
            fill = float(configs[s["key"]].simulation["process"]["booking"]["fill"]["OR"])
            pred = evaluate(n, fill, c)

            def simulated(m, key=s["key"]):
                return float(summary[(summary["scenario"] == key) & (summary["measure"] == m)]["mean"].iloc[0])

            check.append({"scenario": s["key"], "sessions_per_week": n_sessions, "booking_fill": fill,
                          "load": pred["rho_max"],
                          "d5_predicted_wait_d": pred["wait"] if pred["feasible"] else None,
                          "simulated_wait_d": simulated("theatre_specialty_wait_mean_d"),
                          "d5_predicted_overtime_h": pred["overtime_hours"],
                          "simulated_overtime_h": simulated("theatre_overtime_h_week")})
    res = {"replications": len(seeds), "seeds": seeds,
           "scenarios": [{"key": s["key"], "label": s["label"], "changes": s.get("changes") or {}} for s in sc["list"]],
           "summary": summary.to_dict(orient="records"), "d5_check": check,
           "run_seconds": float(runs["seconds"].sum())}
    return res, {"scenario_runs": runs.drop(columns="seconds"), "scenario_summary": summary}
