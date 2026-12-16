"""Decision platform (layer L6): the estimators, the optimisation models and the process
mining on small inputs whose answers are known. The run on a built warehouse is tested
in test_platform.py."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy import integrate, stats

from hdvc.decision import causal, forecast, process, scenarios, theatre, tradeoff
from hdvc.decision.stats import ClusteredOLS, design

# ---------------------------------------------------------------- inference, few clusters

def panel(effect: float, seed: int, units: int = 12, periods: int = 12) -> pd.DataFrame:
    """Units x periods with unit and period effects, a shock shared within a unit and
    half of the units treated in the second half."""
    rng = np.random.default_rng(seed)
    u = np.repeat(np.arange(units), periods)
    t = np.tile(np.arange(periods), units)
    treated = (u < units // 2) & (t >= periods // 2)
    y = (rng.normal(0, 1, units)[u] + rng.normal(0, 0.5, periods)[t] + effect * treated
         + rng.normal(0, 0.3, units)[u] * (t >= periods // 2) + rng.normal(0, 0.3, u.size))
    return pd.DataFrame({"unit": u, "period": t, "d": treated.astype(float), "y": y})


def fit(p: pd.DataFrame, replications: int = 999, seed: int = 1) -> ClusteredOLS:
    X, names = design(p, ["d"], ["unit", "period"])
    return ClusteredOLS(X, p["y"].to_numpy(), p["unit"].to_numpy(), names, replications, seed)


def test_design_drops_the_first_level_of_each_fixed_effect():
    p = panel(0.0, 0, units=4, periods=3)
    X, names = design(p, ["d"], ["unit", "period"])
    assert names == ["d", "const", "unit=1", "unit=2", "unit=3", "period=1", "period=2"]
    assert X.shape == (12, 7) and np.linalg.matrix_rank(X) == 7


def test_cr1_matches_statsmodels():
    import statsmodels.api as sm

    p = panel(0.4, 3)
    m = fit(p)
    ref = sm.OLS(p["y"], m.X).fit(cov_type="cluster", cov_kwds={"groups": p["unit"]})
    assert np.allclose(m.beta, ref.params.to_numpy())
    assert m.se(0) == pytest.approx(float(ref.bse.iloc[0]), rel=1e-10)


def test_bootstrap_test_and_interval():
    m = fit(panel(0.8, 5))
    j = m.index("d")
    assert m.pvalue([j], m.beta[j]) == pytest.approx(1.0)       # the estimate itself is never rejected
    lo, hi = m.ci(j)
    assert lo < m.beta[j] < hi
    assert m.pvalue([j], lo) == pytest.approx(0.05, abs=0.01)  # the interval inverts the test
    assert m.pvalue([j], 0.0) < 0.05                           # a large effect is found
    # the same seed gives the same weights, so the same answer
    assert fit(panel(0.8, 5)).ci(j) == (lo, hi)


def test_bootstrap_size_with_few_clusters():
    """Under the null the restricted wild cluster bootstrap rejects close to 5 per cent."""
    rejections = [fit(panel(0.0, s), replications=399, seed=s).pvalue([0], 0.0) < 0.05 for s in range(200)]
    assert 0.01 <= np.mean(rejections) <= 0.10


def test_joint_wald_test_of_two_coefficients():
    p = panel(0.0, 11)
    p["z"] = np.random.default_rng(2).normal(size=len(p))
    X, names = design(p, ["d", "z"], ["unit", "period"])
    m = ClusteredOLS(X, p["y"].to_numpy(), p["unit"].to_numpy(), names, 999, 0)
    F, pv = m.wald_cr1([0, 1])
    assert F > 0 and 0 <= pv <= 1
    assert 0 <= m.pvalue([0, 1], [0.0, 0.0]) <= 1


def test_periods_leave_out_the_transition():
    a0, a1 = pd.Timestamp("2025-01-01"), pd.Timestamp("2026-01-01")
    months = causal._periods(a0, a1, pd.Timestamp("2025-07-01"), "month")
    assert len(months) == 12 and months["post"].sum() == 6
    months = causal._periods(a0, a1, pd.Timestamp("2025-07-15"), "month")
    assert len(months) == 11 and pd.Timestamp("2025-07-01") not in set(months["period"])
    assert months["post"].sum() == 5
    weeks = causal._periods(a0, a1, pd.Timestamp("2025-07-02"), "week")
    assert (weeks["period"].dt.day_of_week == 0).all()
    assert pd.Timestamp("2025-06-30") not in set(weeks["period"])     # the week of the start
    assert weeks.loc[weeks["post"] == 1, "period"].min() == pd.Timestamp("2025-07-07")


def clinics(effect: float, seed: int, age_gap: float = 0.0) -> pd.DataFrame:
    """Appointments of ten clinics per day and age group for 2025, as the platform counts them:
    6% are missed, and `effect` is added in clinics 0 to 3 from 1 July."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2025-01-01", "2025-12-31")
    rows = []
    for i, size in enumerate((70, 45, 40, 50, 12, 80, 40, 80, 100, 60)):
        for older, part in ((False, 0.7), (True, 0.3)):
            n = rng.poisson(size * part, len(days))
            share = 0.06 + (age_gap if older else 0.0) + np.where((i < 4) & (days >= "2025-07-01"), effect, 0.0)
            rows.append(pd.DataFrame({"clinic": f"C{i}", "date": days, "older": older, "appointments": n,
                                      "missed": rng.binomial(n, share), "lead_days_sum": 30 * n}))
    return pd.concat(rows, ignore_index=True)


REMINDERS = {"start": "2025-07-01", "clinics": ["C0", "C1", "C2", "C3"]}
BOOT = {"replications": 499, "seed": 1}


def monthly(appts: pd.DataFrame, freq: str = "month") -> pd.DataFrame:
    return causal.clinic_panel(appts, REMINDERS, "2025-01-01", "2026-01-01", freq)


def test_weighted_panel_equals_the_regression_on_single_appointments():
    import statsmodels.api as sm

    p = monthly(clinics(-0.015, 1))
    one = p.loc[p.index.repeat(p["appointments"])].reset_index(drop=True)
    rank = one.groupby(["clinic", "period"]).cumcount()
    X, names = design(one, ["treated_post"], ["clinic", "period"])
    ref = sm.OLS((rank < one["missed"]).to_numpy(dtype=float), X).fit()
    assert causal.did(p, BOOT)["effect"] == pytest.approx(float(ref.params[names.index("treated_post")]), abs=1e-10)


def test_reminder_effect_is_recovered_without_bias():
    """Over 100 hospitals with a known effect the estimate is right on average and nine in ten
    or more of the 95% intervals contain it; without an effect few intervals exclude zero."""
    for effect in (0.0, -0.015):
        est = [causal.did(monthly(clinics(effect, s)), BOOT) for s in range(100)]
        assert np.mean([e["effect"] for e in est]) == pytest.approx(effect, abs=0.001)
        assert np.mean([e["ci_low"] <= effect <= e["ci_high"] for e in est]) >= 0.88


def test_synthetic_control_compares_every_choice_of_clinics():
    series, placebo, s = causal.synthetic_control(monthly(clinics(-0.03, 2), "week"))
    assert len(placebo) == s["choices"] == 210 and placebo["reminders"].sum() == 1     # 4 of 10 clinics
    assert s["effect"] == pytest.approx(-0.03, abs=0.01) and s["p_value"] < 0.05
    assert sum(s["weights"].values()) == pytest.approx(1.0, abs=0.03)
    assert np.allclose(series["actual"] - series["synthetic"], series["gap"])


def test_checks_for_patients_look_at_booking_time_and_age():
    checks = {c["indicator"]: c for c in causal.patient_checks(clinics(-0.02, 3, age_gap=0.02), REMINDERS,
                                                               "2025-01-01", "2026-01-01", BOOT)}
    assert checks["days_from_booking_to_appointment"]["effect"] == pytest.approx(0.0, abs=1e-8)
    assert checks["missed_rate_older_patients"]["treated_pre_mean"] == pytest.approx(0.08, abs=0.01)
    assert all(c["no_harm"] for c in checks.values())


# ---------------------------------------------------------------- forecasting

def test_seasonal_naive_repeats_the_last_week():
    assert forecast.seasonal_naive(np.arange(14.0), 10).tolist() == [7, 8, 9, 10, 11, 12, 13, 7, 8, 9]


def test_tcn_is_deterministic():
    pytest.importorskip("torch")
    days = pd.date_range("2025-01-01", periods=60, freq="D")
    d = pd.DataFrame({"date": days, "holiday": 0, "y": 50 + 10 * np.sin(np.arange(60) * 2 * np.pi / 7)})
    tcfg = {"lookback": 14, "channels": 4, "kernel": 2, "dilations": [1, 2], "epochs": 5,
            "learning_rate": 0.01, "weight_decay": 0.0}
    fut = pd.DataFrame({"date": pd.date_range(days[-1] + pd.Timedelta(days=1), periods=7), "holiday": 0})
    job = forecast.tcn_job(d, "y", fut, tcfg)
    assert job["X"].shape == (60 - 14 - 7 + 1, 6, 14)
    a, b = forecast.tcn_train(job, 1), forecast.tcn_train(job, 1)
    assert a.shape == (7,) and np.array_equal(a, b)


# ---------------------------------------------------------------- theatre schedule

def toy_theatre(rooms: int = 2) -> dict:
    """Two specialties, each with its own ward; patients stay three nights (k = 0, 1, 2)."""
    q = pd.DataFrame({"specialty": ["A"] * 3 + ["B"] * 2, "unit": ["U1"] * 3 + ["U2"] * 2,
                      "k": [0, 1, 2, 0, 1], "nights_per_patient": [1.0, 1.0, 1.0, 1.0, 1.0]})
    return {"specialties": ["A", "B"], "units": ["U1", "U2"], "rooms": rooms,
            "sessions": pd.Series({"A": 5, "B": 3}), "patients_per_week": pd.Series({"A": 20, "B": 9}),
            "q": q, "baseline": pd.DataFrame(np.full((2, 7), 4.0), index=["U1", "U2"]),
            "beds": pd.Series({"U1": 20, "U2": 12})}


def test_load_matrix_wraps_around_the_week():
    data = toy_theatre()
    L = theatre.load_matrix(data)
    assert L.shape == (2, 5, 2, 7)
    # one A session brings 4 patients; a Friday session (d = 4) fills Fri, Sat, Sun
    assert L[0, 4, 0, 4] == L[0, 4, 0, 5] == L[0, 4, 0, 6] == pytest.approx(4.0)
    assert L[0, 4, 0, 0] == 0
    # nights per patient times patients: a week of sessions adds 20 patients x 3 nights
    assert L[0].sum() == pytest.approx(20 * 3)
    assert L[0, :, 1].sum() == 0                                  # specialty A does not use U2


def test_master_surgical_schedule_levels_the_peaks():
    pytest.importorskip("highspy")
    data = toy_theatre()
    L = theatre.load_matrix(data)
    x, info = theatre.solve_mss(data, L, max_per_day=2, time_limit=10)
    assert info["status"] == "Optimal"
    assert (x.sum(axis=1) == [5, 3]).all() and (x.sum(axis=0) <= data["rooms"]).all() and x.max() <= 2
    peak = theatre.census(x, data, L).max(axis=1) / data["beds"].to_numpy()
    assert info["objective"] == pytest.approx(peak.sum())
    naive = np.array([[2, 2, 1, 0, 0], [0, 0, 1, 2, 0]], dtype=float)
    assert peak.sum() <= (theatre.census(naive, data, L).max(axis=1) / data["beds"].to_numpy()).sum() + 1e-9


# ---------------------------------------------------------------- cost against waiting time

def toy_calibration() -> dict:
    return {"lambda": np.array([3000.0, 1500.0]), "case_mean": np.array([120.0, 90.0]),
            "used_mean": np.array([100.0, 80.0]), "used_sd": np.array([40.0, 30.0]),
            "floor": np.array([10.0, 12.0]), "beta": 4.0, "session": 510.0,
            "session_cost": 3000.0, "overtime_rate": 9.0}


def test_overtime_is_the_normal_loss():
    c = {k: (v[:1] if isinstance(v, np.ndarray) else v) for k, v in toy_calibration().items()}
    f, n = 0.85, np.array([10.0])
    r = tradeoff.evaluate(n, f, c)
    k = f * c["session"] / c["case_mean"][0]
    mu, sd = k * c["used_mean"][0], np.sqrt(k) * c["used_sd"][0]
    loss = integrate.quad(lambda s: (s - c["session"]) * stats.norm.pdf(s, mu, sd), c["session"], np.inf)[0]
    rho = c["lambda"][0] / (n[0] * f * c["session"])
    assert r["overtime_hours"] == pytest.approx(n[0] * rho * loss / 60, rel=1e-6)
    assert r["wait"] == pytest.approx(c["floor"][0] + c["beta"] * rho / (1 - rho))


def test_more_sessions_cost_more_and_shorten_the_wait():
    c = toy_calibration()
    a = tradeoff.evaluate(np.array([10.0, 5.0]), 0.85, c)
    b = tradeoff.evaluate(np.array([12.0, 6.0]), 0.85, c)
    assert b["cost"] > a["cost"] and b["wait"] < a["wait"] and b["utilisation"] < a["utilisation"]
    full = tradeoff.evaluate(np.array([6.0, 3.0]), 0.85, c)
    assert not full["feasible"] and full["rho_max"] >= 1
    # fuller sessions: shorter waits for the same sessions, more overtime
    hi = tradeoff.evaluate(np.array([10.0, 5.0]), 0.95, c)
    assert hi["wait"] < a["wait"] and hi["overtime_hours"] > a["overtime_hours"]


def test_knee_of_a_front():
    F = np.array([[0.0, 1.0], [0.1, 0.5], [0.25, 0.25], [0.5, 0.1], [1.0, 0.0]])
    assert tradeoff.knee(F) == 2
    F = np.array([[0.0, 1.0], [0.05, 0.3], [0.6, 0.2], [1.0, 0.0]])
    assert tradeoff.knee(F) == 1


def test_shortest_waits_try_every_split():
    c = {"lambda": np.array([1800.0, 900.0]), "session": 480.0, "floor": np.array([14.0, 14.0]), "beta": 0.6,
         "case_mean": np.array([90.0, 60.0]), "used_mean": np.array([80.0, 55.0]), "used_sd": np.array([25.0, 20.0]),
         "session_cost": 5000.0, "overtime_rate": 15.0}
    lo, hi = np.array([4, 2]), np.array([7, 5])
    best = {int(n.sum()): e["wait"] for n, e in tradeoff.shortest_waits(lo, hi, 0.95, 0.99, c)}
    waits = list(best.values())
    assert list(best) == sorted(best) and waits == sorted(waits, reverse=True)     # more sessions, shorter wait
    for total, wait in best.items():
        for a in range(4, 8):
            e = tradeoff.evaluate(np.array([a, total - a]), 0.95, c) if 2 <= total - a <= 5 else None
            assert e is None or e["rho_max"] > 0.99 or e["wait"] >= wait - 1e-12


# ---------------------------------------------------------------- process mining

def toy_log() -> pd.DataFrame:
    t0 = pd.Timestamp("2025-03-01 08:00", tz="UTC")
    cases = {
        "c1": ["Admission", "Ward", "Discharge", "Letter signed", "Coded", "Claim submitted", "Claim paid"],
        "c2": ["Admission", "Ward", "Discharge", "Coded", "Claim submitted"],           # coded before the letter
        "c3": ["Admission", "Ward", "Discharge", "Letter signed"],                      # not finished yet
        "c4": ["Admission", "Day care", "Discharge", "Letter signed", "Coded", "Claim submitted", "Claim paid"],
    }
    pathway = {"c1": "elective admission", "c2": "elective admission", "c3": "elective admission",
               "c4": "day case"}
    rows = []
    for cid, acts in cases.items():
        for i, a in enumerate(acts):
            rows.append({"case_id": cid, "activity": a, "timestamp_utc": t0 + pd.Timedelta(hours=10 * i),
                         "pathway": pathway[cid]})
    log = pd.DataFrame(rows)
    log.loc[log["case_id"] == "c3", "timestamp_utc"] += pd.Timedelta(days=60)
    return log


def test_directly_follows_graph():
    g = process.dfg(toy_log()).set_index(["source", "target"])
    assert g.loc[("Admission", "Ward"), "cases"] == 3
    assert g.loc[("Discharge", "Coded"), "cases"] == 1
    assert g.loc[("Ward", "Discharge"), "median_hours"] == pytest.approx(10.0)
    assert g.loc[("Coded", "Claim submitted"), "stage"] == "administration"
    assert g.loc[("Admission", "Ward"), "stage"] == "care"
    assert process.stage("Triage", "Admission") == "emergency department"


def test_conformance_against_the_designed_pathway():
    log = toy_log()
    conf, dev = process.conformance(log, pd.Timestamp("2025-04-01", tz="UTC"))
    c = conf.set_index("pathway")
    assert c.loc["elective admission", "cases"] == 2                 # c3 is still open
    assert c.loc["elective admission", "fitting_cases"] == 1         # c2 skips the signed letter
    assert c.loc["day case", "fitness"] == 1.0
    d = dev.set_index(["pathway", "source", "target"])
    assert d.loc[("elective admission", "Discharge", "Coded"), "cases"] == 1
    v = process.variants(log)
    assert v.groupby("pathway")["share_of_pathway"].sum().round(12).eq(1).all()


def test_designed_pathways():
    start, end, steps = process.design_model("emergency admission")
    assert start == {"ED arrival"} and ("Triage", "Admission") in steps
    start, _, steps = process.design_model("day case")
    assert start == {"Admission"} and ("Day care", "Discharge") in steps and ("Admission", "Ward") not in steps


# ---------------------------------------------------------------- scenarios

def test_scenario_changes_leave_the_configuration_alone(cfg):
    rooms = cfg.hospital["resources"]["or_rooms"]
    medians = [g["los"]["median"] for g in cfg.casemix["inpatient"]]
    new = scenarios.apply(cfg, {"hospital.resources.or_rooms": rooms + 1,
                                "casemix.inpatient.*.los.median": {"factor": 0.9}})
    assert new.hospital["resources"]["or_rooms"] == rooms + 1
    assert [g["los"]["median"] for g in new.casemix["inpatient"]] == pytest.approx([0.9 * m for m in medians])
    assert cfg.hospital["resources"]["or_rooms"] == rooms
    assert [g["los"]["median"] for g in cfg.casemix["inpatient"]] == medians


def test_configured_scenarios_apply(cfg):
    for s in cfg.decision["scenarios"]["list"]:
        scenarios.apply(cfg, s.get("changes", {}))
