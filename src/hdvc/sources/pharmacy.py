"""Pharmacy system.

Patient-specific unit-dose dispensing and ward-stock issues to pharmacy stations. The
pharmacy has its own station codes (STN-1A for ward 1A and so on) and its own drug
codes. A few dispensing records still carry station codes that were retired when the
wards were renumbered; the station table maps them, marked inactive.

Clock: dates (dispensing day), local.
Planted defect: retired station codes on dispensing records.
"""

from __future__ import annotations

import pandas as pd

from .base import Context, station_code

SYSTEM = "pharmacy"


def legacy_code(station: str) -> str:
    """The station code used before the renumbering (e.g. STN-1A -> ST-101)."""
    if station.startswith("STN-") and len(station) == 6 and station[4].isdigit():
        floor, wing = station[4], station[5]
        return f"ST-{floor}0{'1' if wing == 'A' else '2'}"
    return "ST-" + station[4:]


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    vn, mrn = ctx.ids["visit_no"], ctx.ids["mrn"]
    drugs = ctx.cfg.catalogues["drugs"]
    catalogue = pd.DataFrame([{"drug_code": f"SYN-{k}", "inn": v["inn"], "dose_unit": v["dose"],
                               "route": v["route"], "unit_price": v["cost"]} for k, v in drugs.items()])

    med = ctx.t["medication"]
    med = med[med["encounter_id"].isin(vn) & ctx.visible(med["date"])].reset_index(drop=True)
    station = med["unit"].map(station_code)
    disp = pd.DataFrame({"dispense_id": [f"DSP{i + 1:09d}" for i in range(len(med))],
                         "visit_no": med["encounter_id"].map(vn), "mrn": med["encounter_id"].map(mrn),
                         "station": station, "drug_code": "SYN-" + med["drug_code"], "quantity": med["doses"],
                         "dispense_date": med["date"]})
    # Only ward stations were renumbered, so only they have a retired code.
    on_ward = med["unit"].isin(list(ctx.cfg.wards)).to_numpy()
    bad = disp.index[(rng.random(len(disp)) < ctx.rates["pharmacy_retired_ward_code"]) & on_ward]
    for i in bad:
        old = legacy_code(disp.at[i, "station"])
        ctx.defects.add(SYSTEM, "dispensing", "retired_station_code", disp.at[i, "dispense_id"],
                        disp.at[i, "station"], f"{old} used instead of {disp.at[i, 'station']}")
        disp.at[i, "station"] = old

    wd = ctx.t["ward_drug_use"]
    wd = wd[ctx.visible(wd["date"])].copy()
    wd["week"] = wd["date"].dt.to_period("W-SUN").dt.start_time
    issues = wd.groupby(["week", "cost_centre", "drug_code"], as_index=False)["quantity"].sum()
    ws = pd.DataFrame({"issue_id": [f"WSI{i + 1:07d}" for i in range(len(issues))],
                       "issue_date": issues["week"], "station": issues["cost_centre"].map(station_code),
                       "drug_code": "SYN-" + issues["drug_code"], "value_eur": issues["quantity"].round(2)})

    units = sorted(set(med["unit"]) | set(wd["cost_centre"]))
    stations = [{"station": station_code(u), "unit": u, "active": True, "replaced_by": None} for u in units]
    stations += [{"station": legacy_code(station_code(u)), "unit": u, "active": False,
                  "replaced_by": station_code(u)} for u in units if u in ctx.cfg.wards]

    ctx.put(SYSTEM, "drug_catalogue", catalogue)
    ctx.put(SYSTEM, "dispensing", disp)
    ctx.put(SYSTEM, "ward_stock_issues", ws)
    ctx.put(SYSTEM, "stations", pd.DataFrame(stations))
