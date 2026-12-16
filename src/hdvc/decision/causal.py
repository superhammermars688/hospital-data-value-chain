"""D6 Causal evaluation: did the appointment reminders help patients keep their appointments?

From 1 July 2025 some outpatient clinics send a text message before the appointment
(config/decision.yaml, `causal.programme`: what the hospital's own documentation says about
the clinics and the start date). The question is causal: how many appointments would those
clinics' patients have missed without it? The other clinics, which carried on as before,
stand in for the missing comparison.

    outcome      share of the appointments that were missed, by clinic and month. Effects are
                 differences of shares (percentage points): a small clinic can have a week
                 without a missed appointment, so logarithms do not work
    DiD          two-way fixed effects (clinic, month) with treated x post (Angrist and
                 Pischke, 2009, ch. 5), weighted by the number of appointments, which gives
                 the same estimate as a regression on the single appointments; errors
                 clustered by clinic; 95% interval from the restricted wild cluster bootstrap
                 with Webb weights (stats.py)
    event study  treated x month relative to the start (the month before is the reference);
                 the coefficients before the start test parallel trends jointly, and a linear
                 trend test checks for a drift before the start
    synthetic    the reminder clinics together against a weighted mix of the others, fitted on
    control      the weeks before the start (Abadie, Diamond and Hainmueller, 2010) on series
                 demeaned over those weeks (Ferman and Pinto, 2021). Permutation test: the
                 same calculation for every other choice of as many clinics
    checks       did patients lose out elsewhere: the days between booking and appointment;
    for patients and did older and younger patients both gain: the same design on each group

A month or week in which the programme starts part-way is left out (transition).
The S6 check compares the estimate with the effect planted in the simulation
(config/simulation.yaml), which the estimation itself never reads.
"""

from __future__ import annotations

import itertools

import duckdb
import numpy as np
import pandas as pd
from scipy import optimize

from ..config import Config
from .stats import ClusteredOLS, design


def _periods(a0: pd.Timestamp, a1: pd.Timestamp, start: pd.Timestamp, freq: str) -> pd.DataFrame:
    """Months, or Monday-to-Sunday weeks, inside the analysis period with the post flag; a
    period in which the programme starts part-way is left out."""
    if freq == "month":
        firsts = pd.date_range(a0, a1 - pd.Timedelta(days=1), freq="MS")
        ends = firsts + pd.offsets.MonthEnd(0)
    else:
        first = a0 + pd.Timedelta(days=(7 - a0.weekday()) % 7)
        firsts = pd.date_range(first, a1 - pd.Timedelta(days=7), freq="7D")
        ends = firsts + pd.Timedelta(days=6)
    w = pd.DataFrame({"period": firsts, "period_end": ends})
    w["post"] = (w["period"] >= start).astype(int)
    transition = (w["period"] < start) & (w["period_end"] >= start)
    return w[~transition].drop(columns="period_end").reset_index(drop=True)


def appointments(con: duckdb.DuckDBPyConnection, older_from: int) -> pd.DataFrame:
    """Appointments with a known outcome per clinic, day and age group: number, missed, and
    the sum of the days between booking and appointment."""
    return con.execute("""
        select a.department as clinic, a.appointment_date as date,
               year(a.appointment_date) - p.birth_year >= ? as older,
               count(*) as appointments, count(*) filter (where a.status = 'no-show') as missed,
               sum(a.lead_days) as lead_days_sum
        from marts.fct_appointment a left join marts.dim_patient p on p.patient_key = a.patient_key
        where a.status in ('attended', 'no-show')
        group by 1, 2, 3 order by 1, 2, 3""", [older_from]).df()


def clinic_panel(appts: pd.DataFrame, prog: dict, a0, a1, freq: str = "month") -> pd.DataFrame:
    """Clinic x month (or week) panel: appointments, missed appointments and their share, and
    the mean days between booking and appointment. Periods without appointments are left out."""
    start = pd.Timestamp(prog["start"])
    periods = _periods(pd.Timestamp(a0), pd.Timestamp(a1), start, freq)
    d = appts.copy()
    day = pd.to_datetime(d["date"])
    d["period"] = (day.dt.to_period("M").dt.start_time if freq == "month"
                   else day - pd.to_timedelta(day.dt.day_of_week, unit="D"))
    p = d.groupby(["clinic", "period"], as_index=False)[["appointments", "missed", "lead_days_sum"]].sum()
    p = p.merge(periods, on="period")
    p["missed_rate"] = p["missed"] / p["appointments"]
    p["lead_days"] = p["lead_days_sum"] / p["appointments"]
    p["treated"] = p["clinic"].isin(prog["clinics"]).astype(int)
    p["treated_post"] = p["treated"] * p["post"]
    p["rel_month"] = ((p["period"].dt.year - start.year) * 12 + p["period"].dt.month - start.month).astype(int)
    return p.drop(columns="lead_days_sum").sort_values(["clinic", "period"]).reset_index(drop=True)


def _fit(p: pd.DataFrame, outcome: str, regressors: list[str], boot: dict) -> ClusteredOLS:
    """Two-way fixed effects, weighted by the number of appointments, clustered by clinic."""
    X, names = design(p, regressors, ["clinic", "period"])
    root = np.sqrt(p["appointments"].to_numpy(dtype=float))
    groups = pd.Categorical(p["clinic"], categories=sorted(p["clinic"].unique())).codes.astype(int)
    return ClusteredOLS(X * root[:, None], p[outcome].to_numpy(dtype=float) * root, groups, names,
                        int(boot["replications"]), int(boot["seed"]))


def _mean(p: pd.DataFrame, outcome: str, treated: int, post: int) -> float:
    x = p[(p["treated"] == treated) & (p["post"] == post)]
    return float(np.average(x[outcome], weights=x["appointments"]))


def did(p: pd.DataFrame, boot: dict, outcome: str = "missed_rate") -> dict:
    m = _fit(p, outcome, ["treated_post"], boot)
    j = m.index("treated_post")
    lo, hi = m.ci(j)
    clo, chi = m.ci_cr1(j)
    return {"method": "difference-in-differences (two-way fixed effects, weighted by appointments)",
            "effect": float(m.beta[j]), "ci_low": lo, "ci_high": hi,
            "ci": "restricted wild cluster bootstrap, Webb weights", "p_value": m.pvalue([j], [0.0]),
            "cr1_ci_low": clo, "cr1_ci_high": chi, "se": m.se(j), "observations": len(p), "clusters": m.G,
            "appointments": int(p["appointments"].sum()),
            "treated_clinics": int(p.loc[p["treated"] == 1, "clinic"].nunique()),
            "periods_pre": int(p.loc[p["post"] == 0, "period"].nunique()),
            "periods_post": int(p.loc[p["post"] == 1, "period"].nunique())}


def event_study(p: pd.DataFrame, boot: dict) -> tuple[pd.DataFrame, dict]:
    p = p.copy()
    ks = sorted(k for k in p["rel_month"].unique() if k != -1)
    regs = []
    for k in ks:
        col = f"k{k:+d}"
        p[col] = ((p["rel_month"] == k) & (p["treated"] == 1)).astype(int)
        regs.append(col)
    m = _fit(p, "missed_rate", regs, boot)
    rows = []
    start = pd.Timestamp(p.loc[p["post"] == 1, "period"].min()).to_period("M")
    for k in sorted([*ks, -1]):
        month = (start + int(k)).start_time
        if k == -1:
            rows.append({"rel_month": k, "month": month, "effect": 0.0, "ci_low": 0.0, "ci_high": 0.0, "reference": True})
            continue
        j = m.index(f"k{k:+d}")
        lo, hi = m.ci_cr1(j)
        rows.append({"rel_month": k, "month": month, "effect": float(m.beta[j]), "ci_low": lo, "ci_high": hi,
                     "reference": False})
    pre = [m.index(f"k{k:+d}") for k in ks if k < -1]
    F, p_cr1 = m.wald_cr1(pre)
    # linear drift of the gap before the start: treated x months, months before the start only
    b = p[p["post"] == 0].copy()
    b["treated_trend"] = b["treated"] * b["rel_month"]
    mt = _fit(b, "missed_rate", ["treated_trend"], boot)
    jt = mt.index("treated_trend")
    lo, hi = mt.ci(jt)
    test = {"pre_coefficients": len(pre), "p_value_bootstrap": m.pvalue(pre, np.zeros(len(pre))),
            "F_cr1": F, "p_value_cr1": p_cr1,
            "trend_per_month": float(mt.beta[jt]), "trend_ci_low": lo, "trend_ci_high": hi,
            "trend_p_value": mt.pvalue([jt], [0.0])}
    return pd.DataFrame(rows), test


def _sc_weights(target: np.ndarray, donors: np.ndarray, size: np.ndarray) -> np.ndarray:
    """Non-negative weights summing to one that fit the target's series before the start;
    weeks count by their number of appointments."""
    n = donors.shape[1]
    s = size / size.sum()
    scale = float(np.sum(s * target ** 2)) or 1.0          # keeps the objective near one for the solver
    res = optimize.minimize(lambda w: float(np.sum(s * (target - donors @ w) ** 2)) / scale, np.full(n, 1.0 / n),
                            jac=lambda w: -2.0 * donors.T @ (s * (target - donors @ w)) / scale,
                            bounds=[(0.0, 1.0)] * n, constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1.0}],
                            method="SLSQP", options={"ftol": 1e-12, "maxiter": 500})
    w = np.clip(res.x, 0.0, None)
    return w / w.sum()


def synthetic_control(p: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """The reminder clinics taken together against a weighted mix of the others, and the same
    calculation for every other choice of as many clinics (permutation test)."""
    n = p.pivot(index="period", columns="clinic", values="appointments").sort_index()
    missed = p.pivot(index="period", columns="clinic", values="missed").sort_index()
    full = n.notna().all(axis=1)                           # weeks in which every clinic worked
    n, missed = n[full], missed[full]
    post = p.groupby("period")["post"].first().reindex(n.index).to_numpy() == 1
    clinics = list(n.columns)
    treated = sorted(p.loc[p["treated"] == 1, "clinic"].unique())

    def level(x: np.ndarray, size: np.ndarray) -> float:
        return float(np.average(x[~post], weights=size[~post]))

    def fit(group: list[str]) -> dict:
        donors = [c for c in clinics if c not in group]
        size = n[group].sum(axis=1).to_numpy(dtype=float)
        y = missed[group].sum(axis=1).to_numpy(dtype=float) / size
        base = level(y, size)
        Y = np.column_stack([(missed[c] / n[c]).to_numpy(dtype=float) for c in donors])
        Y = Y - np.array([level(Y[:, i], n[c].to_numpy(dtype=float)) for i, c in enumerate(donors)])
        w = _sc_weights(y[~post] - base, Y[~post], size[~post])
        synthetic = Y @ w + base
        gap = y - synthetic
        return {"weights": dict(zip(donors, w, strict=True)), "actual": y, "synthetic": synthetic, "gap": gap,
                "effect": float(np.average(gap[post], weights=size[post])),
                "pre_rmspe": float(np.sqrt(np.average(gap[~post] ** 2, weights=size[~post])))}

    own = fit(treated)
    choices = [list(c) for c in itertools.combinations(clinics, len(treated))]
    placebo = pd.DataFrame([{"clinics": "+".join(c), "reminders": c == treated,
                             "effect": own["effect"] if c == treated else fit(c)["effect"]} for c in choices])
    p_value = float((placebo["effect"].abs() >= abs(own["effect"]) - 1e-12).mean())
    series = pd.DataFrame({"week": n.index, "post": post.astype(int), "actual": own["actual"],
                           "synthetic": own["synthetic"], "gap": own["gap"]})
    summary = {"method": "synthetic control (demeaned, weekly), the reminder clinics together",
               "effect": own["effect"], "weeks_pre": int((~post).sum()), "weeks_post": int(post.sum()),
               "p_value": p_value, "choices": len(choices), "pre_rmspe": own["pre_rmspe"],
               "weights": {k: round(float(v), 4) for k, v in own["weights"].items() if v >= 0.005}}
    return series, placebo, summary


def patient_checks(appts: pd.DataFrame, prog: dict, a0, a1, boot: dict) -> list[dict]:
    """Same design on the booking time and on older and younger patients."""
    out = []
    for name, outcome, sub, unit in (
            ("days_from_booking_to_appointment", "lead_days", appts, "days"),
            ("missed_rate_older_patients", "missed_rate", appts[appts["older"]], "share"),
            ("missed_rate_younger_patients", "missed_rate", appts[~appts["older"]], "share")):
        p = clinic_panel(sub, prog, a0, a1, "month")
        e = did(p, boot, outcome)
        out.append({"indicator": name, "unit": unit, "effect": e["effect"], "ci_low": e["ci_low"],
                    "ci_high": e["ci_high"], "p_value": e["p_value"], "treated_pre_mean": _mean(p, outcome, 1, 0),
                    "appointments": e["appointments"], "clinics": e["clusters"],
                    "no_harm": bool(e["ci_low"] <= 0)})            # no significant increase
    return out


def run(cfg: Config, con: duckdb.DuckDBPyConnection, scale: str, log=print) -> tuple[dict, dict[str, pd.DataFrame]]:
    c = cfg.decision["causal"]
    prog, boot, older_from = c["programme"], c["bootstrap"], int(c["older_from_age"])
    period = cfg.simulation["scales"][scale]
    a0, a1 = pd.Timestamp(period["analysis_start"]), pd.Timestamp(period["analysis_end"])
    start = pd.Timestamp(prog["start"])
    if not (a0 + pd.Timedelta(days=int(c["min_days_each_side"])) <= start
            <= a1 - pd.Timedelta(days=int(c["min_days_each_side"]))):
        return {"skipped": f"the programme start {start.date()} needs {c['min_days_each_side']} days of data "
                           f"on each side inside the analysis period ({a0.date()} to {a1.date()}); "
                           "run the full scale"}, {}
    log("    D6: difference-in-differences, event study, synthetic control, checks for patients")
    appts = appointments(con, older_from)
    appts["older"] = appts["older"].fillna(False).astype(bool)
    p = clinic_panel(appts, prog, a0, a1, "month")
    est = did(p, boot)
    es, pretest = event_study(p, boot)
    sc_series, placebo, sc = synthetic_control(clinic_panel(appts, prog, a0, a1, "week"))
    checks = patient_checks(appts, prog, a0, a1, boot)

    # What the estimate means for patients: the share that would have been missed without the
    # reminders, and the appointments kept because of them.
    after = p[(p["treated"] == 1) & (p["post"] == 1)]
    reminded = int(after["appointments"].sum())
    actual = float(after["missed"].sum() / reminded)
    plain = {"appointments": reminded, "missed_share": actual, "missed_share_without": actual - est["effect"],
             "relative_effect": est["effect"] / (actual - est["effect"]), "kept": -est["effect"] * reminded,
             "kept_low": -est["ci_high"] * reminded, "kept_high": -est["ci_low"] * reminded}

    planted = cfg.simulation["planted"]["appointment_reminders"]
    true_effect = float(cfg.simulation["times"]["outpatient_no_show"]) * (float(planted["multiplier"]) - 1.0)
    s6 = {"true_effect": true_effect, "true_relative_effect": float(planted["multiplier"]) - 1.0,
          "estimate": est["effect"], "ci_low": est["ci_low"], "ci_high": est["ci_high"],
          "pass": bool(est["ci_low"] <= true_effect <= est["ci_high"]),
          "checks_without_harm": all(g["no_harm"] for g in checks)}
    means = [{"treated": t, "post": q, "mean": _mean(p, "missed_rate", t, q)} for t in (0, 1) for q in (0, 1)]
    res = {"programme": {k: prog[k] for k in ("name", "start", "clinics")},
           "comparison_clinics": sorted(p.loc[p["treated"] == 0, "clinic"].unique().tolist()),
           "outcome": "share of the appointments that were missed, by clinic and month",
           "older_from_age": older_from, "raw_means": means, "did": est, "plain": plain,
           "parallel_trends": pretest, "synthetic_control": sc, "checks": checks, "s6": s6}
    tables = {"causal_panel": p, "causal_event_study": es, "causal_synthetic_control": sc_series,
              "causal_placebo": placebo,
              "causal_estimates": pd.DataFrame([
                  {"method": "difference-in-differences", "effect": est["effect"], "ci_low": est["ci_low"],
                   "ci_high": est["ci_high"], "p_value": est["p_value"]},
                  {"method": "synthetic control", "effect": sc["effect"], "ci_low": None, "ci_high": None,
                   "p_value": sc["p_value"]},
                  {"method": "planted true effect", "effect": true_effect, "ci_low": None, "ci_high": None,
                   "p_value": None}]),
              "causal_checks": pd.DataFrame(checks)}
    return res, tables
