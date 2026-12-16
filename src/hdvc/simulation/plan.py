"""The budget of the analysis year, as finance approved it before the year began.

Finance plans with the hospital's own planning model: the simulation of the same
hospital, run with the demand the planner expects and without changes decided after
the budget (config/finance.yaml, `budget`). The plan is the mean of several runs with
their own seeds, so it describes an expected year rather than one possible year. It
has two parts, as hospital budgets do:

    budget            cost plan: amount per month, cost centre and account
    budget_activity   activity plan: quantity per month, cost centre and driver
                      (patient days, visits, theatre minutes, tests, and the ward-stock
                      items used on the wards and in the emergency department, day care
                      unit and clinics)

The ERP holds both (layer L2); the decision platform compares them with the actual
year (layer L6, budget against actual). The planning runs are independent of the
actual run: they use their own seeds and do not read its results.
"""

from __future__ import annotations

import copy
import dataclasses

import pandas as pd

from ..config import Config


def _month(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.to_period("M").dt.start_time


def activity(t: dict[str, pd.DataFrame], cfg: Config) -> pd.DataFrame:
    """Activity drivers per month and clinical cost centre: month, cost_centre, driver, quantity."""
    out = []

    def add(df: pd.DataFrame, cc: str, driver: str, qty: str | None = None, cc_column: str | None = None) -> None:
        d = df.dropna(subset=["month"]).copy()
        d["cost_centre"] = d[cc_column] if cc_column else cc
        d["quantity"] = 1.0 if qty is None else d[qty].astype(float)
        d = d.groupby(["month", "cost_centre"], as_index=False)["quantity"].sum()
        d["driver"] = driver
        out.append(d)

    census = t["census"].assign(month=lambda d: _month(d["date"]))
    beds = census[census["unit"].isin([c for c, u in cfg.cost_centres.items() if u.kind in ("ward", "icu")])]
    add(beds, "", "patient_days", "midnight_census", cc_column="unit")
    add(beds, "CAT", "hospital_patient_days", "midnight_census")
    add(beds, "CLN", "hospital_patient_days", "midnight_census")

    stays = t["stays"]
    add(stays[stays["encounter_type"] == "daycase"].assign(month=lambda d: _month(d["admit_at"])), "DCU", "day_cases")
    add(t["ed_visits"].assign(month=lambda d: _month(d["arrival_at"])), "ED", "ed_visits")
    op = t["outpatient_visits"]
    add(op[op["status"] == "attended"].assign(month=lambda d: _month(d["start_at"])), "OPC", "clinic_visits")

    pr = t["procedures"].assign(month=lambda d: _month(d["in_room_at"]))
    orc = pr[pr["resource"] == "OR"].assign(
        minutes=lambda d: (d["out_room_at"] - d["in_room_at"]).dt.total_seconds() / 60)
    add(orc, "OR", "or_minutes", "minutes")
    add(orc, "ANA", "or_minutes", "minutes")
    for res in ("CATH", "ENDO"):
        add(pr[pr["resource"] == res], res, "procedures")
    add(stays[stays["admission_type"] == "birth"].assign(month=lambda d: _month(d["admit_at"])), "DEL", "deliveries")
    add(t["lab_results"].assign(month=lambda d: _month(d["resulted_at"])), "LAB", "lab_tests")
    add(t["imaging_exams"].assign(month=lambda d: _month(d["performed_at"])), "RAD", "exams")

    mu = t["material_use"]
    ws = mu[mu["use_type"].isin(["ward_stock", "service_stock"])].assign(month=lambda d: _month(d["date"]))
    ws = ws.groupby(["month", "cost_centre", "item_code"], as_index=False)["quantity"].sum()
    ws["driver"] = "item:" + ws["item_code"]
    out.append(ws.drop(columns=["item_code"]))
    return pd.concat(out, ignore_index=True)[["month", "cost_centre", "driver", "quantity"]]


def budget(cfg: Config, scale: str, simulate, log=print) -> dict[str, pd.DataFrame]:
    """Cost and activity plan of the analysis months: the mean of the planning runs."""
    b = cfg.finance["budget"]
    period = cfg.simulation["scales"][scale]
    a0, a1 = pd.Timestamp(period["analysis_start"]), pd.Timestamp(period["analysis_end"])
    costs, acts = [], []
    n = int(b["planning_runs"])
    for i in range(n):
        sim = copy.deepcopy(cfg.simulation)
        sim["seed"] = int(sim["seed"]) + int(b["seed_offset"]) + i
        sim["arrivals"]["emergency_trend_per_year"] = float(b["planned_emergency_trend"])
        if not b["include_programmes"]:
            sim["planted"]["appointment_reminders"]["multiplier"] = 1.0
        plan_cfg = dataclasses.replace(cfg, simulation=sim, _cache={})
        log(f"    planning run {i + 1} of {n} (seed {sim['seed']})")
        truth = simulate(plan_cfg, scale, log=lambda *_: None)
        led = truth.tables["ledger"]
        costs.append(led.groupby(["month", "cost_centre", "account"], as_index=False)["amount"].sum())
        acts.append(activity(truth.tables, plan_cfg))
        del truth
    cost = pd.concat(costs).groupby(["month", "cost_centre", "account"], as_index=False)["amount"].sum()
    cost["amount"] = (cost["amount"] / n).round(2)
    act = pd.concat(acts).groupby(["month", "cost_centre", "driver"], as_index=False)["quantity"].sum()
    act["quantity"] = (act["quantity"] / n).round(3)
    def keep(d: pd.DataFrame) -> pd.DataFrame:
        d = d[(d["month"] >= a0) & (d["month"] < a1)]
        return d.sort_values(list(d.columns[:3])).reset_index(drop=True)

    return {"budget": keep(cost), "budget_activity": keep(act)}
