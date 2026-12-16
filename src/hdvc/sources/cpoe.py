"""Computerised order entry (CPOE).

Laboratory and imaging orders placed by clinicians. The CPOE issues the placer order
number that the laboratory and radiology systems echo back (HL7 ORC-2), which is how
results are tied to orders.

Clock: local time without offset.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Context, sequential_ids

SYSTEM = "cpoe"


def build(ctx: Context) -> None:
    t = ctx.t
    vn = ctx.ids["visit_no"]
    lab = t["lab_results"]
    lo = lab.groupby("order_id", sort=True).agg(
        encounter_id=("encounter_id", "first"), ordered_at=("ordered_at", "min"), urgent=("urgent", "first"),
        unit=("ordering_unit", "first"), tests=("loinc", lambda s: ",".join(s)))
    lo = lo[lo["encounter_id"].isin(vn) & ctx.visible(lo["ordered_at"])].reset_index()
    im = t["imaging_exams"]
    im = im[im["encounter_id"].isin(vn) & ctx.visible(im["ordered_at"])]
    orders = pd.concat([
        pd.DataFrame({"truth_id": lo["order_id"], "encounter_id": lo["encounter_id"], "order_type": "LAB",
                      "order_code": lo["tests"], "ordered_dt": lo["ordered_at"],
                      "priority": np.where(lo["urgent"], "STAT", "ROUTINE"), "ordering_unit": lo["unit"]}),
        pd.DataFrame({"truth_id": im["exam_id"], "encounter_id": im["encounter_id"], "order_type": "RAD",
                      "order_code": im["exam_code"], "ordered_dt": im["ordered_at"],
                      "priority": np.where(im["priority"] == 0, "STAT", "ROUTINE"),
                      "ordering_unit": im["ordering_unit"]}),
    ], ignore_index=True).sort_values(["ordered_dt", "truth_id"], kind="stable").reset_index(drop=True)
    orders["placer_order_no"] = sequential_ids("ORD", len(orders), 9, 10_000_001)
    ctx.ids["placer"] = dict(zip(orders["truth_id"], orders["placer_order_no"], strict=True))
    out = pd.DataFrame({"placer_order_no": orders["placer_order_no"], "visit_no": orders["encounter_id"].map(vn),
                        "order_type": orders["order_type"], "order_code": orders["order_code"],
                        "ordered_dt": orders["ordered_dt"].dt.round("s"), "priority": orders["priority"],
                        "ordering_unit": orders["ordering_unit"]})
    ctx.put(SYSTEM, "orders", out)
