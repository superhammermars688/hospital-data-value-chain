"""True costs and working hours (the finance and HR "truth").

Costs follow activity where they do in practice (materials, drugs, reagents, food,
laundry), staff cost follows the staff register, and the rest are fixed costs, energy
and depreciation. The truth ledger is by month, cost centre and account. The ERP and
HR emulators (layer L2) later report it with their own codes, timing and errors.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams
from ..timeutil import Clock

MATERIAL_ACCOUNT = {"ward_stock": "6620", "service_stock": "6620", "procedure_set": "6630",
                    "implant": "6610", "imaging": "6650"}


def _months(clock: Clock) -> pd.DatetimeIndex:
    return pd.date_range(clock.start.to_period("M").to_timestamp(), clock.analysis_end - pd.Timedelta(days=1), freq="MS")


def _month_of(dates: pd.Series) -> pd.Series:
    return pd.to_datetime(dates).dt.to_period("M").dt.to_timestamp()


def roster_hours(cfg: Config, staff: pd.DataFrame, clock: Clock, streams: Streams) -> pd.DataFrame:
    """True hours worked per employee, month and cost centre."""
    rng = streams.get("finance.roster")
    fin = cfg.finance
    per_month = fin["contract_hours_per_fte_year"] / 12 * fin["productive_share"]
    split_cfg = fin["physician_time_split"]
    rows = []
    for m in _months(clock):
        for e in staff.itertuples(index=False):
            hours = per_month * e.fte * float(rng.normal(1.0, 0.06))
            if isinstance(e.department, str):
                split = {}
                for cc, share in split_cfg[e.department].items():
                    if cc == "wards":
                        wards = cfg.wards_of(e.department)
                        beds = np.array([cfg.wards[w].beds for w in wards], dtype=float)
                        for w, b in zip(wards, beds, strict=True):
                            split[w] = split.get(w, 0) + share * b / beds.sum()
                    else:
                        split[cc] = split.get(cc, 0) + share
                noise = rng.dirichlet(np.array(list(split.values())) * 60)
                for (cc, _), s in zip(split.items(), noise, strict=True):
                    rows.append((m, e.employee_id, cc, round(hours * s, 2)))
            else:
                rows.append((m, e.employee_id, e.home_cost_centre, round(hours, 2)))
    return pd.DataFrame(rows, columns=["month", "employee_id", "cost_centre", "hours"])


def payroll(cfg: Config, staff: pd.DataFrame, clock: Clock, streams: Streams) -> pd.DataFrame:
    """Monthly payroll per employee: gross pay and employer social contributions."""
    rng = streams.get("finance.payroll")
    fin = cfg.finance
    social = fin["employer_social_share"]
    rows = []
    for m in _months(clock):
        for e in staff.itertuples(index=False):
            cost = e.annual_employer_cost / 12 * float(rng.normal(1.0, 0.02))
            rows.append((m, e.employee_id, e.home_cost_centre, e.staff_group,
                         round(cost * (1 - social), 2), round(cost * social, 2)))
    return pd.DataFrame(rows, columns=["month", "employee_id", "cost_centre", "staff_group", "gross_pay",
                                       "employer_social"])


def truth_ledger(cfg: Config, clock: Clock, streams: Streams, pay: pd.DataFrame, materials: pd.DataFrame,
                 medication: pd.DataFrame, ward_drugs: pd.DataFrame, labs: pd.DataFrame,
                 census: pd.DataFrame) -> pd.DataFrame:
    rng = streams.get("finance.ledger")
    fin = cfg.finance
    months = _months(clock)
    first, last = months[0], months[-1]
    parts: list[pd.DataFrame] = []

    # Personnel (from payroll) -------------------------------------------------------------
    acc_of = {v["staff_group"]: a for a, v in fin["accounts"].items() if v.get("staff_group")}
    g = pay.groupby(["month", "cost_centre", "staff_group"], as_index=False)[["gross_pay", "employer_social"]].sum()
    gross = g.assign(account=g["staff_group"].map(acc_of), amount=g["gross_pay"], source="payroll")
    soc = g.assign(account="6100", amount=g["employer_social"], source="payroll")
    parts.append(pd.concat([gross, soc])[["month", "cost_centre", "account", "amount", "source"]])

    # Materials ------------------------------------------------------------------------
    mat = materials.copy()
    mat["month"] = _month_of(mat["date"])
    mat["amount"] = mat["quantity"] * mat["unit_price"]
    mat["account"] = mat["use_type"].map(MATERIAL_ACCOUNT)
    mat = mat.groupby(["month", "cost_centre", "account"], as_index=False)["amount"].sum()
    mat["source"] = "materials"
    parts.append(mat)

    # Drugs ------------------------------------------------------------------------------
    drugs = cfg.catalogues["drugs"]
    med = medication.copy()
    med["month"] = _month_of(med["date"])
    med["amount"] = med["doses"] * med["drug_code"].map(lambda d: drugs[d]["cost"])
    med["account"] = np.where(med["drug_code"] == "D034", "6601", "6600")
    med["cost_centre"] = med["unit"].where(med["unit"].isin(list(cfg.cost_centres)), "PHA")
    med = med.groupby(["month", "cost_centre", "account"], as_index=False)["amount"].sum()
    med["source"] = "drugs"
    parts.append(med)
    wd = ward_drugs.copy()
    wd["month"] = _month_of(wd["date"])
    wd["amount"] = wd["quantity"] * wd["drug_code"].map(lambda d: drugs[d]["cost"])
    wd = wd.groupby(["month", "cost_centre"], as_index=False)["amount"].sum()
    wd["account"], wd["source"] = "6600", "ward_drugs"
    parts.append(wd)

    # Laboratory reagents ------------------------------------------------------------------
    tests = cfg.catalogues["lab_tests"]
    lab = labs[["ordered_at_ts", "loinc"]].copy()
    lab["month"] = _month_of(lab["ordered_at_ts"])
    lab["amount"] = lab["loinc"].map(lambda c: tests[c]["cost"])
    lab = lab.groupby("month", as_index=False)["amount"].sum()
    lab["cost_centre"], lab["account"], lab["source"] = "LAB", "6640", "lab"
    parts.append(lab)

    # Food and laundry per patient-day ---------------------------------------------------
    pdays = census[census["unit"] != "DCU"].copy()
    pdays["month"] = _month_of(pdays["date"])
    pdays = pdays.groupby("month", as_index=False)["bed_days"].sum()
    for cc, acc, rate in (("CAT", "6500", fin["food_per_patient_day"]), ("CLN", "6800", fin["laundry_per_patient_day"])):
        f = pdays.copy()
        f["amount"] = f["bed_days"] * rate * rng.normal(1.0, 0.03, len(f))
        f["cost_centre"], f["account"], f["source"] = cc, acc, "per_patient_day"
        parts.append(f[["month", "cost_centre", "account", "amount", "source"]])

    # Fixed annual costs --------------------------------------------------------------------
    rows = []
    for item in fin["fixed_annual_costs"]:
        for m in months:
            rows.append((m, item["cost_centre"], item["account"], item["amount"] / 12 * float(rng.normal(1.0, 0.05)),
                          "fixed"))
    parts.append(pd.DataFrame(rows, columns=["month", "cost_centre", "account", "amount", "source"]))

    # Energy (true consumption per cost centre; booked centrally to facilities) -----------------
    en = energy_truth(cfg, clock, streams)
    e = en.groupby("month", as_index=False).agg(electricity_kwh=("electricity_kwh", "sum"), heat_kwh=("heat_kwh", "sum"))
    rows = []
    for r in e.itertuples(index=False):
        rows.append((r.month, "FAC", "6700", r.electricity_kwh * fin["energy"]["electricity_price"], "energy"))
        rows.append((r.month, "FAC", "6710", r.heat_kwh * fin["energy"]["heating_price"], "energy"))
    parts.append(pd.DataFrame(rows, columns=["month", "cost_centre", "account", "amount", "source"]))

    # Depreciation --------------------------------------------------------------------------
    parts.append(depreciation(cfg, months))

    ledger = pd.concat(parts, ignore_index=True)
    ledger = ledger[(ledger["month"] >= first) & (ledger["month"] <= last)]
    ledger = ledger.groupby(["month", "cost_centre", "account", "source"], as_index=False, sort=True)["amount"].sum()
    ledger["amount"] = ledger["amount"].round(2)
    return ledger


def asset_register(cfg: Config) -> pd.DataFrame:
    fin = cfg.finance
    rows = []
    n = 0
    total_area = sum(c.area_m2 for c in cfg.cost_centres.values())
    n += 1
    rows.append({"asset_id": f"FA{n:05d}", "asset": "Hospital buildings", "cost_centre": "FAC",
                 "acquisition_cost": round(total_area * fin["building_cost_per_m2"], 2),
                 "life_years": fin["building_life_years"], "account": "7600"})
    for eq in fin["equipment"]:
        if eq.get("per_bed"):
            for code, w in cfg.wards.items():
                n += 1
                rows.append({"asset_id": f"FA{n:05d}", "asset": eq["asset"], "cost_centre": code,
                             "acquisition_cost": float(eq["unit_cost"] * w.beds), "life_years": eq["life_years"],
                             "account": eq.get("account", "7610")})
            continue
        for _ in range(eq["count"]):
            n += 1
            rows.append({"asset_id": f"FA{n:05d}", "asset": eq["asset"], "cost_centre": eq["cost_centre"],
                         "acquisition_cost": float(eq["unit_cost"]), "life_years": eq["life_years"],
                         "account": eq.get("account", "7610")})
    return pd.DataFrame(rows)


def depreciation(cfg: Config, months: pd.DatetimeIndex) -> pd.DataFrame:
    reg = asset_register(cfg)
    rows = []
    for m in months:
        for a in reg.itertuples(index=False):
            rows.append((m, a.cost_centre, a.account, a.acquisition_cost / a.life_years / 12, "depreciation"))
    return pd.DataFrame(rows, columns=["month", "cost_centre", "account", "amount", "source"])


def energy_truth(cfg: Config, clock: Clock, streams: Streams) -> pd.DataFrame:
    rng = streams.get("finance.energy")
    en = cfg.finance["energy"]
    rows = []
    for m in _months(clock):
        prof = en["heating_monthly_profile"][m.month - 1]
        for code, cc in cfg.cost_centres.items():
            elec = en["electricity_overrides"].get(code, en["electricity_kwh_per_m2"][cc.kind])
            rows.append((m, code, cc.area_m2 * elec / 12 * float(rng.normal(1.0, 0.04)),
                         cc.area_m2 * en["heating_kwh_per_m2"] * prof / 12 * float(rng.normal(1.0, 0.05))))
    return pd.DataFrame(rows, columns=["month", "cost_centre", "electricity_kwh", "heat_kwh"])
