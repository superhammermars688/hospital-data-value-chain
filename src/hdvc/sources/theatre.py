"""Operating theatre and interventional suites management.

Case records for the operating rooms, the cardiac catheter laboratory and endoscopy:
room, urgency, anaesthesia type, the standard time stamps (patient in room, incision
or start, closure or end, patient out of room) and the team (employee numbers from HR).

Clock: local time without offset.
Planted defect: incision time missing.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Context

SYSTEM = "theatre"
URGENCY = {"emergency": "E", "elective": "EL", "daycase": "DC"}


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    vn, mrn = ctx.ids["visit_no"], ctx.ids["mrn"]
    pr = ctx.t["procedures"]
    pr = pr[pr["resource"].isin(["OR", "CATH", "ENDO"]) & pr["encounter_id"].isin(vn)]
    pr = pr[ctx.visible(pr["out_room_at"])].sort_values("in_room_at", kind="stable").reset_index(drop=True)
    staff = ctx.t["staff"]
    dept = pr["encounter_id"].map(ctx.t["stays"].set_index("encounter_id")["department"])

    def pick(mask: pd.Series, n: int) -> np.ndarray:
        pool = staff.loc[mask, "employee_id"].to_numpy()
        return pool[rng.integers(0, len(pool), n)] if len(pool) else np.array([None] * n)

    surgeon = np.empty(len(pr), dtype=object)
    for d in dept.unique():
        idx = np.flatnonzero(dept.to_numpy() == d)
        surgeon[idx] = pick((staff["staff_group"] == "physician") & (staff["department"] == d), len(idx))
    anaest = pick((staff["staff_group"] == "physician") & (staff["home_cost_centre"] == "ANA"), len(pr))
    anaest = np.where(pr["anaesthesia"].notna(), anaest, None)
    scrub = np.empty(len(pr), dtype=object)
    for res in ("OR", "CATH", "ENDO"):
        idx = np.flatnonzero(pr["resource"].to_numpy() == res)
        scrub[idx] = pick((staff["staff_group"] == "functional") & (staff["home_cost_centre"] == res), len(idx))

    year = pr["in_room_at"].dt.year
    seq = pr.groupby(year).cumcount() + 1
    labels = {p.code: p.label for p in ctx.cfg.procedures.values()}
    cases = pd.DataFrame({
        "or_case_id": "OR-" + year.astype(str) + "-" + seq.map(lambda n: f"{n:05d}"),
        "visit_no": pr["encounter_id"].map(vn), "mrn": pr["encounter_id"].map(mrn),
        "suite": pr["resource"], "room": pr["room"], "procedure_code": pr["procedure_code"],
        "procedure_text": pr["procedure_code"].map(labels), "urgency": pr["urgency"].map(URGENCY),
        "anaesthesia_type": pr["anaesthesia"], "patient_in_dt": pr["in_room_at"].dt.round("s"),
        "incision_dt": pr["start_at"].dt.round("s"), "closure_dt": pr["end_at"].dt.round("s"),
        "patient_out_dt": pr["out_room_at"].dt.round("s"), "surgeon_id": surgeon, "anaesthetist_id": anaest,
        "scrub_nurse_id": scrub,
    })
    miss = cases.index[rng.random(len(cases)) < ctx.rates["theatre_missing_incision"]]
    cases.loc[miss, "incision_dt"] = pd.NaT
    for i in miss:
        ctx.defects.add(SYSTEM, "or_cases", "missing_incision_time", cases.at[i, "or_case_id"], None,
                        "incision time not documented")
    ctx.ids["or_case"] = dict(zip(pr["procedure_id"], cases["or_case_id"], strict=True))
    ctx.put(SYSTEM, "or_cases", cases)
