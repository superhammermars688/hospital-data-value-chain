"""Evaluation of the full-cost system (success criterion S5 and the method comparisons).

    S5            per method: ledger = cases + unused capacity + not attributable, to the
                  cent (mart_cost_reconciliation)
    step 1        personnel and energy moves against what really happened: the simulation
                  knows the true hours of every employee on every cost centre and the true
                  energy use of every cost centre (truth/), which the costing never reads.
                  The measure is the share of cost placed on the wrong cost centre (half
                  the sum of absolute differences of the cost shares)
    allocation    how far the three methods move the full cost of the final cost centres
    cases         per-diem against bottom-up costing (Tan et al., 2009); TDABC against
                  InEK; the disease groups that make up the cost, and the hospital's unit
                  costs against the national reference unit costs behind the DRG weights
"""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from ..config import Config
from ..io import RunPaths
from . import model as cm


def misplaced(est: pd.Series, true: pd.Series) -> float:
    """Share of cost on the wrong cost centre: total variation distance of the shares."""
    idx = est.index.union(true.index)
    e = est.reindex(idx, fill_value=0.0)
    t = true.reindex(idx, fill_value=0.0)
    return float(0.5 * (e / e.sum() - t / t.sum()).abs().sum())


def _period(cfg: Config, scale: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    s = cfg.simulation["scales"][scale]
    return pd.Timestamp(s["analysis_start"]), pd.Timestamp(s["analysis_end"])


def _personnel(cfg: Config, paths: RunPaths, con, a0, a1) -> dict:
    groups = cfg.costing["personnel"]["staff_groups"]
    staff = pd.read_parquet(paths.truth / "staff.parquet")[["employee_id", "staff_group"]]
    pay = pd.read_parquet(paths.truth / "payroll.parquet")
    hrs = pd.read_parquet(paths.truth / "roster_hours.parquet")
    pay = pay[(pay["month"] >= a0) & (pay["month"] < a1) & pay["staff_group"].isin(groups)]
    pay = pay.assign(cost=pay["gross_pay"] + pay["employer_social"])
    hrs = hrs[(hrs["month"] >= a0) & (hrs["month"] < a1)].merge(staff, on="employee_id")
    hrs = hrs[hrs["staff_group"].isin(groups)]
    hrs = hrs.assign(share=hrs["hours"] / hrs.groupby(["month", "employee_id"])["hours"].transform("sum"))
    t = hrs.merge(pay[["month", "employee_id", "cost"]], on=["month", "employee_id"])
    t["amount"] = t["share"] * t["cost"]
    truth = t.groupby("cost_centre")["amount"].sum()
    booked = pay.groupby("cost_centre")["cost"].sum()

    led = con.execute("select * from costing.cost_ledger").df()
    pkey = con.execute("select * from costing.cost_personnel_key").df()
    ekey = con.execute("select * from costing.cost_energy_key").df()
    dim = con.execute("select * from marts.dim_cost_centre").df()
    code = cm.CostCentres(dim).code

    def clinical(df: pd.DataFrame) -> pd.Series:
        x = df[df["staff_group"].isin(groups)]
        return x.groupby(x["cost_centre"].map(code))["amount"].sum()

    corrected = clinical(con.execute("select * from costing.cost_centre_primary").df())
    as_booked = clinical(cm.primary(led, pkey, ekey, dim, cfg.costing, cfg.finance, personnel_weight="payroll_cost_booked"))
    phys = t[t["staff_group"] == "physician"].groupby("cost_centre")["amount"].sum()
    est_all = con.execute("select * from costing.cost_centre_primary where staff_group = 'physician'").df()
    est_phys = est_all.groupby(est_all["cost_centre"].map(code))["amount"].sum()
    pb = pay[pay["staff_group"] == "physician"].groupby("cost_centre")["cost"].sum()
    rows = []
    for cc in sorted(set(phys.index) | set(est_phys.index) | set(pb.index)):
        rows.append({"cost_centre": cc, "booked": round(float(pb.get(cc, 0.0)), 2),
                     "costing": round(float(est_phys.get(cc, 0.0)), 2), "truth": round(float(phys.get(cc, 0.0)), 2)})
    return {"misplaced_as_paid": round(misplaced(booked, truth), 6),
            "misplaced_hours_as_booked": round(misplaced(as_booked, truth), 6),
            "misplaced_hours_corrected": round(misplaced(corrected, truth), 6),
            "physicians": rows}


def _energy(cfg: Config, paths: RunPaths, con, a0, a1) -> dict:
    en = cfg.finance["energy"]
    t = pd.read_parquet(paths.truth / "energy.parquet")
    t = t[(t["month"] >= a0) & (t["month"] < a1)]
    truth = (t["electricity_kwh"] * en["electricity_price"] + t["heat_kwh"] * en["heating_price"]).groupby(t["cost_centre"]).sum()
    dim = con.execute("select * from marts.dim_cost_centre").df()
    code = cm.CostCentres(dim).code
    accounts = list(cfg.costing["energy"]["accounts"])
    p = con.execute("select cost_centre, account, amount from costing.cost_centre_primary").df()
    p = p[p["account"].isin(accounts)]
    est = p.groupby(p["cost_centre"].map(code))["amount"].sum()
    area = dim.set_index(dim["units"])["area_m2"].astype(float)
    return {"misplaced_zone_meters": round(misplaced(est, truth), 6),
            "misplaced_floor_area": round(misplaced(area, truth), 6),
            "cost_centres": len(truth)}


def _reference_unit_costs(cfg: Config, con) -> list[dict]:
    """The hospital's own InEK cost per unit of activity (without individual costs and
    depreciation) beside the national reference unit costs from which the synthetic DRG
    weights were derived (config/syndrg.yaml). A difference shows which unit is worth a
    closer look."""
    ref = cfg.syndrg["catalogue"]["unit_costs"]
    dim = con.execute("select cost_centre, units from marts.dim_cost_centre where is_current").df()
    fin = dict(zip(dim["units"], dim["cost_centre"], strict=True))
    cost = con.execute("""
        select cost_centre, cast(sum(cast(amount as decimal(38, 9))) as double) as cost from costing.cost_case
        where cost_type_group not in ('dep', '4b', '5', '6b') group by 1""").df().set_index("cost_centre")["cost"]
    types = ", ".join(f"'{t}'" for t in cfg.costing["anaesthesia_types"])
    act = con.execute(f"""
        select cost_centre,
               cast(sum(cast(quantity as decimal(38, 9))) filter (where measure = 'stay_hours') as double) / 24 as days,
               count(distinct encounter_key) filter (where measure = 'stay_hours') as stays,
               cast(sum(cast(quantity as decimal(38, 9))) filter (where measure = 'procedure_minutes') as double) as proc_min,
               cast(sum(cast(quantity as decimal(38, 9))) filter (where measure = 'anaesthesia_room_minutes'
                                                                 and item in ({types})) as double) as ana_min
        from costing.cost_activity group by 1""").df().set_index("cost_centre")
    rows = []

    def add(unit: str, reference: float, codes: list[str], qty: str) -> None:
        ccs = [fin[c] for c in codes if c in fin]
        q = float(act.reindex(ccs)[qty].sum())
        if q > 0:
            own = float(cost.reindex(ccs).fillna(0.0).sum()) / q
            rows.append({"unit": unit, "reference": float(reference), "hospital": round(own, 2),
                         "ratio": round(own / float(reference), 6)})

    wards = {}
    for c in cfg.hospital["cost_centres"]:
        if c["kind"] == "ward":
            wards.setdefault(c["bed_class"], []).append(c["code"])
    for cls, codes in sorted(wards.items()):
        add(f"Ward day, {cls}", ref["ward_day"][cls], codes, "days")
    icu = [c["code"] for c in cfg.hospital["cost_centres"] if c["kind"] == "icu"]
    add("ICU day", ref["icu_day"], icu, "days")
    add("Emergency visit", ref["ed_visit"], ["ED"], "stays")
    add("Day-care place (per stay)", ref["daycase_place"], ["DCU"], "stays")
    for code, label in (("OR", "Theatre"), ("CATH", "Catheter laboratory"), ("ENDO", "Endoscopy")):
        add(f"{label}, minute of procedure", ref["procedure_minute"][code], [code], "proc_min")
    add("Anaesthesia, minute in the room", ref["anaesthesia_minute"], ["ANA"], "ana_min")
    return rows


def evaluate_costing(cfg: Config, paths: RunPaths, warehouse) -> dict:
    a0, a1 = _period(cfg, paths.scale)
    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        rec = con.execute("select method, method_label, line_no, line, cast(amount as double) as amount "
                          "from marts.mart_cost_reconciliation order by method, line_no").df()
        diff = rec[rec["line_no"] == 8]
        s5 = {"pass": bool((diff["amount"].abs() < 0.005).all()), "methods": len(diff),
              "max_abs_difference": float(diff["amount"].abs().max())}
        cc = con.execute("select * from marts.mart_cost_centre order by cost_centre").df()
        finals = cc[~cc["cost_centre_kind"].isin(cm.INDIRECT_KINDS)]
        spread = (finals[["full_cost_direct", "full_cost_step_down", "full_cost_reciprocal"]].max(axis=1)
                  - finals[["full_cost_direct", "full_cost_step_down", "full_cost_reciprocal"]].min(axis=1))
        rel = spread / finals["full_cost_reciprocal"]
        rel_sd = ((finals["full_cost_step_down"] - finals["full_cost_reciprocal"]).abs() / finals["full_cost_reciprocal"])
        methods = {"max_relative_spread": round(float(rel.max()), 6),
                   "max_spread_cost_centre": str(finals.loc[rel.idxmax(), "cost_centre_code"]),
                   "max_step_down_vs_reciprocal": round(float(rel_sd.max()), 6),
                   "by_cost_centre": finals[["cost_centre_code", "full_cost_direct", "full_cost_step_down",
                                             "full_cost_reciprocal"]].to_dict(orient="records")}
        cases = con.execute("""
            select case_type, count(*) as cases, count(*) filter (where in_drg_scope) as drg_cases,
                   sum(cost_full) as cost_full, sum(cost_tdabc) as cost_tdabc
            from marts.fct_case_cost group by 1 order by 1""").df()
        drg = con.execute("""
            select count(*) as cases, sum(cost_inek) as cost_inek, sum(cost_full) as cost_full,
                   avg(abs(cost_per_diem - cost_inek) / cost_inek) as per_diem_mape,
                   avg(abs(cost_tdabc - cost_full) / cost_full) as tdabc_mape,
                   avg(abs(cost_step_down - cost_reciprocal) / cost_reciprocal) as step_down_mape,
                   avg(abs(cost_direct - cost_reciprocal) / cost_reciprocal) as direct_mape
            from marts.fct_case_cost where in_drg_scope""").df().iloc[0].to_dict()
        by_partition = con.execute("""
            select d.partition, count(*) as cases, round(sum(c.cost_per_diem) / sum(c.cost_inek), 6) as per_diem_to_inek,
                   round(sum(c.cost_tdabc) / sum(c.cost_full), 6) as tdabc_to_full
            from marts.fct_case_cost c join marts.dim_drg d using (drg)
            where c.in_drg_scope group by 1 order by 1""").df()
        # Disease groups (D-061): how few of them hold half of the cost, the largest ones, and
        # cost by level of complications.
        disease = con.execute("""
            select base_drg, disease, cost_rank, cases, mean_los_days, cost_full, cost_share, cumulative_share,
                   mean_cost_full, cost_q1, cost_median, cost_q3
            from marts.mart_disease_cost order by cost_rank""").df()
        n_groups = con.execute("""select count(distinct d.base_drg) from marts.fct_case_cost c
                                   join marts.dim_drg d using (drg) where c.in_drg_scope""").fetchone()[0]
        levels = con.execute("""
            select base_drg, disease, cost_rank, level_order, complications, cases, mean_los_days, mean_cost_full
            from marts.mart_disease_cost_level order by cost_rank, level_order""").df()
        per_diem_off = con.execute("""
            select count(*) filter (where abs(mean_cost_per_diem / mean_cost_inek - 1) > 0.2) as off, count(*) as n
            from marts.mart_drg_cost where cases >= 30""").fetchone()
        capacity = cc[cc["capacity_minutes"].notna()][["cost_centre_code", "cost_centre_name", "capacity_kind",
                                                        "utilisation", "capacity_cost", "unused_capacity_cost"]]
        matrix = con.execute("select * from marts.mart_cost_matrix order by cost_centre_group, cost_type_group").df()
        personnel = _personnel(cfg, paths, con, a0, a1)
        energy = _energy(cfg, paths, con, a0, a1)
        reference = _reference_unit_costs(cfg, con)
    finally:
        con.close()
    return {
        "scale": paths.scale, "period": [str(a0.date()), str(a1.date())],
        "s5": s5, "reconciliation": rec.to_dict(orient="records"),
        "personnel": personnel, "energy": energy, "allocation": methods,
        "cases": cases.to_dict(orient="records"),
        "drg": {k: (None if pd.isna(v) else float(v)) for k, v in drg.items()},
        "drg_partitions": by_partition.replace({np.nan: None}).to_dict(orient="records"),
        "drg_per_diem_off_20pct": {"drgs": int(per_diem_off[0]), "of": int(per_diem_off[1])},
        "disease": {"groups": int(n_groups), "groups_shown": len(disease),
                    "half_of_cost": int((disease["cumulative_share"] < 0.5).sum()) + 1,
                    "largest": disease.head(15).to_dict(orient="records"),
                    "levels": levels.to_dict(orient="records")},
        "capacity": capacity.replace({np.nan: None}).to_dict(orient="records"),
        "matrix": matrix.to_dict(orient="records"),
        "reference_unit_costs": reference,
    }
