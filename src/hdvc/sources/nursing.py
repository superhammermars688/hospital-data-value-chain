"""Nursing documentation.

Daily care-dependency level per patient and ward (levels 1 to 4, in the spirit of
patient classification systems used for nurse staffing) and, in intensive care, a
daily workload score. Documented at the end of the late shift.

Clock: local time without offset.
"""

from __future__ import annotations

import pandas as pd

from .base import Context

SYSTEM = "nursing"


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    vn = ctx.ids["visit_no"]
    nd = ctx.t["nursing_days"]
    nd = nd[nd["encounter_id"].isin(vn)].copy()
    nd["documented_dt"] = (nd["date"] + pd.Timedelta(hours=21) +
                           pd.to_timedelta(rng.uniform(0, 150, len(nd)), unit="m")).dt.round("s")
    nd = nd[ctx.visible(nd["documented_dt"])]
    out = pd.DataFrame({"visit_no": nd["encounter_id"].map(vn), "ward": nd["unit"], "care_date": nd["date"],
                        "care_level": nd["care_level"], "icu_score": nd["icu_score"],
                        "care_minutes": nd["care_minutes"], "documented_dt": nd["documented_dt"]})
    ctx.put(SYSTEM, "acuity", out.sort_values(["care_date", "ward", "visit_no"]).reset_index(drop=True))
