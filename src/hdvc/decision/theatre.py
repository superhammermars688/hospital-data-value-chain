"""D4 Capacity: a master surgical schedule that levels the beds.

Elective theatre sessions decide when surgical patients arrive on the wards: a specialty
that operates on Thursday and Friday fills its ward over the weekend. A cyclic master
surgical schedule assigns each specialty a number of sessions on each weekday so that
the resulting bed occupancy is level (Belien and Demeulemeester, 2007; review: Cardoen,
Demeulemeester and Belien, 2010). The model is a small mixed-integer programme solved
with HiGHS (Huangfu and Hall, 2018).

Everything the model needs comes from the data platform (analysis year):

    sessions n_s       booked theatre minutes of specialty s per week (inpatient and day
                       cases) over the session minutes at the target fill, rounded; a case
                       books its planned minutes, the anaesthesia allowance and the
                       changeover (procedure catalogue, dim_procedure), as the booking does
    patients c_s       elective inpatient operations per week per session of s
    bed profile q      midnights per elective patient on each unit, by day relative to
                       the operation (from the ward stays: pre-operative nights, ward,
                       intensive care), so k = 0 is the night after the operation
    baseline B_u,t     midnight census of unit u on weekday t from all other patients
                       (census minus the elective patients), averaged over the year

    expected census    E_u,t = B_u,t + sum_s sum_d x_s,d c_s sum_k q_s,u(k) [d + k = t mod 7]

    min   sum_u peak_u / beds_u
    s.t.  peak_u >= E_u,t                for every unit u and weekday t
          sum_d x_s,d = n_s              sessions of each specialty
          sum_s x_s,d <= rooms           elective rooms on each weekday
          x_s,d <= max_per_day, integer

The current pattern (the share of each specialty's elective operations on each weekday,
applied to the same sessions) is evaluated with the same model; the model's census for
the current pattern is checked against the census the platform recorded.
"""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from ..config import Config

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def theatre_data(cfg: Config, con: duckdb.DuckDBPyConnection, a0, a1, tz: str) -> dict:
    """Specialties, sessions, bed profiles and baseline census from the platform."""
    th = cfg.decision["theatre"]
    res = cfg.hospital["resources"]
    session = _minutes(res["or_session"]["end"]) - _minutes(res["or_session"]["start"])
    rooms = int(res["or_rooms"]) - int(res["or_emergency_rooms_24h"])
    days = (pd.Timestamp(a1) - pd.Timestamp(a0)).days
    weeks = days / 7.0
    allow = th["booking_allowance"]
    cases = con.execute("""
        select e.department as specialty, o.encounter_key, o.case_date, o.urgency, o.room_minutes,
               e.encounter_class,
               p.planned_minutes + case when p.anaesthesia is not null then ? else ? end + p.changeover_minutes
                   as booked_minutes,
               o.room_minutes + p.changeover_minutes as used_minutes
        from marts.fct_or_case o
        join marts.fct_encounter e on e.encounter_key = o.encounter_key
        join marts.dim_procedure p on p.procedure_code = o.procedure_code
        where o.suite = 'OR' and o.urgency in ('EL', 'DC') and o.case_date >= ? and o.case_date < ?
        order by o.encounter_key, o.case_date, o.room_minutes""",
        [float(allow["anaesthesia_minutes"]), float(allow["other_minutes"]), a0, a1]).df()
    specialties = sorted(cases["specialty"].unique())
    minutes = cases.groupby("specialty")["booked_minutes"].sum() / weeks
    sessions = (minutes / (session * float(th["target_fill"]))).round().astype(int).clip(lower=1)
    inpatient = cases[cases["encounter_class"] == "inpatient"].sort_values(["encounter_key", "case_date"])
    first = inpatient.drop_duplicates("encounter_key")
    per_week = first.groupby("specialty").size() / weeks
    first = first.assign(case_date=pd.to_datetime(first["case_date"]))
    weekday_share = (first.assign(d=first["case_date"].dt.day_of_week)
                     .groupby(["specialty", "d"]).size().unstack(fill_value=0)
                     .reindex(columns=range(5), fill_value=0))
    weekday_share = weekday_share.div(weekday_share.sum(axis=1), axis=0)

    # midnights of the elective patients by unit and date
    con.register("elective_first", first[["encounter_key", "specialty", "case_date"]])
    nights = con.execute(f"""
        with s as (
            select w.encounter_key, w.unit,
                   timezone('{tz}', timezone('UTC', w.start_utc)) as s_local,
                   timezone('{tz}', timezone('UTC', w.end_utc)) as e_local
            from core.ward_stay w where w.unit_kind in ('ward', 'icu') and w.end_utc is not null
        )
        select f.specialty, s.unit, d.date, datediff('day', cast(f.case_date as date), cast(d.date as date)) as k
        from s join elective_first f on f.encounter_key = s.encounter_key
        join marts.dim_date d on s.s_local < cast(d.date + 1 as timestamp) and s.e_local >= cast(d.date + 1 as timestamp)
        order by f.specialty, s.unit, d.date, k""").df()
    con.unregister("elective_first")
    nights["date"] = pd.to_datetime(nights["date"])
    n_first = first.groupby("specialty").size()
    q = nights.groupby(["specialty", "unit", "k"]).size().rename("nights").reset_index()
    q["nights_per_patient"] = q["nights"] / q["specialty"].map(n_first)
    units = sorted(nights["unit"].unique())

    census = con.execute("""select unit, date, midnight_census, beds from marts.fct_bed_census
                            where date >= ? and date < ? order by unit, date""", [a0, a1]).df()
    census["date"] = pd.to_datetime(census["date"])
    census = census[census["unit"].isin(units)]
    el = (nights[(nights["date"] >= pd.Timestamp(a0)) & (nights["date"] < pd.Timestamp(a1))]
          .groupby(["unit", "date"]).size().rename("elective").reset_index())
    census = census.merge(el, on=["unit", "date"], how="left").fillna({"elective": 0})
    census["t"] = census["date"].dt.day_of_week
    baseline = (census.assign(other=census["midnight_census"] - census["elective"])
                .groupby(["unit", "t"])["other"].mean().unstack().reindex(columns=range(7)))
    observed = census.groupby(["unit", "t"])["elective"].mean().unstack().reindex(columns=range(7))
    beds = census.groupby("unit")["beds"].first()
    rate = con.execute("""select sum(rate_per_minute) from marts.mart_cost_centre
                          where cost_centre_code in ('OR', 'ANA')""").fetchone()[0]
    case_stats = cases.groupby("specialty").agg(booked_mean=("booked_minutes", "mean"),
                                                used_mean=("used_minutes", "mean"), used_sd=("used_minutes", "std"),
                                                room_mean=("room_minutes", "mean"), cases=("room_minutes", "size"))
    return {"specialties": specialties, "units": units, "rooms": rooms, "session_minutes": session,
            "session_end": res["or_session"]["end"], "tz": tz,
            "weeks": weeks, "minutes_per_week": minutes, "sessions": sessions, "patients_per_week": per_week,
            "weekday_share": weekday_share, "q": q, "baseline": baseline, "observed_elective": observed,
            "beds": beds, "session_cost": float(rate) * session, "case_stats": case_stats}


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def load_matrix(data: dict) -> np.ndarray:
    """L[s, d, u, t]: expected midnight census on unit u, weekday t, from one session of
    specialty s on weekday d (cyclic week)."""
    S, U = data["specialties"], data["units"]
    L = np.zeros((len(S), 5, len(U), 7))
    for (s, u), g in data["q"].groupby(["specialty", "unit"]):
        i, j = S.index(s), U.index(u)
        c = data["patients_per_week"][s] / data["sessions"][s]
        for d in range(5):
            for k, v in zip(g["k"], g["nights_per_patient"], strict=True):
                L[i, d, j, (d + int(k)) % 7] += c * v
    return L


def census(x: np.ndarray, data: dict, L: np.ndarray) -> np.ndarray:
    """Expected midnight census E[u, t] for sessions x[s, d]."""
    return data["baseline"].loc[data["units"]].to_numpy() + np.einsum("sd,sdut->ut", x, L)


def solve_mss(data: dict, L: np.ndarray, max_per_day: int, time_limit: float) -> tuple[np.ndarray, dict]:
    import highspy

    S, U = data["specialties"], data["units"]
    n = data["sessions"]
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("random_seed", 0)
    h.setOptionValue("threads", 1)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("mip_rel_gap", 0.0)
    x = [[h.addIntegral(lb=0, ub=max_per_day) for _ in range(5)] for _ in S]
    peak = [h.addVariable(lb=0) for _ in U]
    base = data["baseline"].loc[U].to_numpy()
    for i, s in enumerate(S):
        h.addConstr(sum(x[i]) == int(n[s]))
    for d in range(5):
        h.addConstr(sum(x[i][d] for i in range(len(S))) <= data["rooms"])
    for j in range(len(U)):
        for t in range(7):
            h.addConstr(peak[j] - sum(float(L[i, d, j, t]) * x[i][d] for i in range(len(S)) for d in range(5)
                                      if L[i, d, j, t] != 0) >= float(base[j, t]))
    beds = data["beds"].loc[U].to_numpy(dtype=float)
    h.minimize(sum(peak[j] * (1.0 / beds[j]) for j in range(len(U))))
    sol = np.array([[round(h.val(x[i][d])) for d in range(5)] for i in range(len(S))], dtype=float)
    info = h.getInfo()
    return sol, {"status": h.modelStatusToString(h.getModelStatus()), "objective": h.getObjectiveValue(),
                 "mip_gap": float(info.mip_gap), "nodes": int(info.mip_node_count)}


def prepare(cfg: Config, con: duckdb.DuckDBPyConnection, scale: str) -> dict | None:
    """The theatre model's data, or None when the period is too short for bed profiles."""
    from ..platform.ingest import extract_time

    period = cfg.simulation["scales"][scale]
    a0, a1 = period["analysis_start"], period["analysis_end"]
    if (pd.Timestamp(a1) - pd.Timestamp(a0)).days < int(cfg.decision["theatre"]["min_days"]):
        return None
    return theatre_data(cfg, con, a0, a1, extract_time(cfg, scale)[1])


def run(cfg: Config, con: duckdb.DuckDBPyConnection, scale: str, data: dict | None,
        log=print) -> tuple[dict, dict[str, pd.DataFrame]]:
    th = cfg.decision["theatre"]
    if data is None:
        return {"skipped": f"the bed profiles need at least {th['min_days']} days of operations; "
                           "run the full scale"}, {}
    log("    D4: master surgical schedule (mixed-integer programme, HiGHS)")
    L = load_matrix(data)
    S, U = data["specialties"], data["units"]
    n = data["sessions"].reindex(S).to_numpy(dtype=float)
    current = data["weekday_share"].reindex(S).to_numpy() * n[:, None]
    best, info = solve_mss(data, L, int(th["max_sessions_per_day"]), float(th["time_limit_s"]))
    beds = data["beds"].loc[U].to_numpy(dtype=float)
    e_cur, e_opt = census(current, data, L), census(best, data, L)
    obs = data["baseline"].loc[U].to_numpy() + data["observed_elective"].loc[U].to_numpy()
    rows = []
    for j, u in enumerate(U):
        for t in range(7):
            rows.append({"unit": u, "weekday": WEEKDAYS[t], "weekday_no": t + 1, "beds": beds[j],
                         "baseline": float(data["baseline"].loc[u, t]), "observed": float(obs[j, t]),
                         "current_model": float(e_cur[j, t]), "optimised": float(e_opt[j, t])})
    occ = pd.DataFrame(rows)
    sched = []
    for i, s in enumerate(S):
        for d in range(5):
            sched.append({"specialty": s, "weekday": WEEKDAYS[d], "weekday_no": d + 1,
                          "current_sessions": float(current[i, d]), "optimised_sessions": int(best[i, d])})
    units = []
    for j, u in enumerate(U):
        units.append({"unit": u, "beds": int(beds[j]),
                      "peak_current": float(e_cur[j].max()), "peak_optimised": float(e_opt[j].max()),
                      "occupancy_peak_current": float(e_cur[j].max() / beds[j]),
                      "occupancy_peak_optimised": float(e_opt[j].max() / beds[j]),
                      "swing_current": float(e_cur[j].max() - e_cur[j].min()),
                      "swing_optimised": float(e_opt[j].max() - e_opt[j].min()),
                      "beds_for_target_current": int(np.ceil(e_cur[j].max() / float(th["target_occupancy"]))),
                      "beds_for_target_optimised": int(np.ceil(e_opt[j].max() / float(th["target_occupancy"])))})
    fit = float(np.mean(np.abs(e_cur - obs)))
    res = {"specialties": S, "units": U, "elective_rooms": data["rooms"], "session_minutes": data["session_minutes"],
           "target_fill": float(th["target_fill"]),
           "sessions_needed": {s: int(data["sessions"][s]) for s in S},
           "booked_minutes_per_case": {s: float(data["case_stats"].loc[s, "booked_mean"]) for s in S},
           "used_minutes_per_case": {s: float(data["case_stats"].loc[s, "used_mean"]) for s in S},
           "sessions_staffed": data["rooms"] * 5,
           "booked_minutes_per_week": {s: float(data["minutes_per_week"][s]) for s in S},
           "elective_inpatients_per_week": {s: float(data["patients_per_week"][s]) for s in S},
           "session_cost": data["session_cost"], "solver": info,
           "model_check_mae_beds": fit, "units_result": units,
           "objective_current": float(np.sum(e_cur.max(axis=1) / beds)),
           "objective_optimised": float(np.sum(e_opt.max(axis=1) / beds))}
    return res, {"theatre_schedule": pd.DataFrame(sched), "theatre_bed_profile": occ}
