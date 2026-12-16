"""Facilities and energy management.

The room book (floor area per cost centre and building zone) and monthly meter
readings. Energy is metered per building zone, not per cost centre, so costing has to
allocate it, typically by floor area.

Clock: months.
"""

from __future__ import annotations

import pandas as pd

from .base import Context

SYSTEM = "facilities"


def zone(code: str, kind: str) -> str:
    if code.startswith("W") and code[1] in "123":
        return "Z1"
    if code.startswith("W") or kind == "icu":
        return "Z2"
    if kind in ("service",):
        return "Z3"
    return "Z4"


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    ccs = ctx.cfg.cost_centres
    areas = pd.DataFrame([{"cost_centre": c.finance_code, "zone": zone(code, c.kind), "area_m2": c.area_m2}
                          for code, c in ccs.items()]).sort_values("cost_centre")
    en = ctx.t["energy"].copy()
    en["zone"] = [zone(c, ccs[c].kind) for c in en["cost_centre"]]
    m = en.groupby(["month", "zone"], as_index=False)[["electricity_kwh", "heat_kwh"]].sum()
    m = m[m["month"] + pd.offsets.MonthEnd(0) <= ctx.extract_at]
    readings = pd.DataFrame({"period": m["month"].dt.strftime("%Y-%m"), "zone": m["zone"],
                             "electricity_kwh": m["electricity_kwh"].round(0),
                             "heat_kwh": m["heat_kwh"].round(0),
                             "read_date": (m["month"] + pd.offsets.MonthEnd(0) +
                                           pd.to_timedelta(rng.integers(0, 3, len(m)), unit="D"))})
    ctx.put(SYSTEM, "areas", areas)
    ctx.put(SYSTEM, "meter_readings", readings.reset_index(drop=True))
