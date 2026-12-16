"""Materials management and supply (SPD).

Item master, stock issues to cost centres and implant tracking. Ward and service stock
is replenished on Mondays, Wednesdays and Fridays (a top-up system), so issues follow
consumption with a delay and in whole units; procedure sets and implants are issued per
patient.

Clock: dates (issue day), local.
"""

from __future__ import annotations

import math

import pandas as pd

from .base import Context

SYSTEM = "materials"
SUPPLIER = {"ward_stock": "SUP-01", "procedure_set": "SUP-02", "implant": "SUP-03", "consumable": "SUP-04"}
TOP_UP_DAYS = (0, 2, 4)  # Monday, Wednesday, Friday


def build(ctx: Context) -> None:
    vn, mrn = ctx.ids["visit_no"], ctx.ids["mrn"]
    mats = ctx.cfg.catalogues["materials"]
    master = pd.DataFrame([{"item_code": f"SYN-{k}", "label": v["label"], "category": v["category"],
                            "unit_price": v["price"], "supplier": SUPPLIER[v["category"]]} for k, v in mats.items()])

    use = ctx.t["material_use"]
    use = use[ctx.visible(use["date"])]
    stock = use[use["use_type"].isin(["ward_stock", "service_stock", "imaging"])]
    daily = stock.groupby(["cost_centre", "item_code", "date"], as_index=False)["quantity"].sum()
    rows = []
    for (cc, item), g in daily.groupby(["cost_centre", "item_code"], sort=True):
        g = g.set_index("date")["quantity"]
        days = pd.date_range(g.index.min(), g.index.max(), freq="D")
        g = g.reindex(days, fill_value=0.0)
        carry = 0.0
        for day, q in g.items():
            carry += q
            if day.weekday() in TOP_UP_DAYS and carry >= 1:
                n = math.floor(carry)
                rows.append((day, cc, item, n, "replenishment", None, None))
                carry -= n
    patient = use[use["use_type"].isin(["procedure_set", "implant"])]
    for r in patient.itertuples(index=False):
        rows.append((r.date, r.cost_centre, r.item_code, int(r.quantity), "patient", r.encounter_id,
                     r.procedure_id))
    iss = pd.DataFrame(rows, columns=["issue_date", "cost_centre", "item_code", "quantity", "issue_type",
                                      "encounter_id", "procedure_id"])
    iss = iss.sort_values(["issue_date", "cost_centre", "item_code"], kind="stable").reset_index(drop=True)
    or_case = ctx.ids.get("or_case", {})
    issues = pd.DataFrame({"issue_id": [f"MI{i + 1:08d}" for i in range(len(iss))], "issue_date": iss["issue_date"],
                           "cost_centre": iss["cost_centre"], "item_code": "SYN-" + iss["item_code"],
                           "quantity": iss["quantity"], "issue_type": iss["issue_type"],
                           "visit_no": iss["encounter_id"].map(vn), "or_case_id": iss["procedure_id"].map(or_case)})

    imp = ctx.t["implants"]
    imp = imp[imp["encounter_id"].isin(vn) & ctx.visible(imp["implanted_at"])].reset_index(drop=True)
    rng = ctx.rng(SYSTEM)
    implants = pd.DataFrame({"implant_id": imp["implant_id"], "item_code": "SYN-" + imp["item_code"],
                             "lot": imp["lot"], "serial_no": [f"SN{int(x):09d}" for x in rng.integers(0, 10**9, len(imp))],
                             "visit_no": imp["encounter_id"].map(vn), "mrn": imp["encounter_id"].map(mrn),
                             "or_case_id": imp["procedure_id"].map(or_case), "implanted_dt": imp["implanted_at"].dt.round("s")})
    ctx.put(SYSTEM, "item_master", master)
    ctx.put(SYSTEM, "issues", issues)
    ctx.put(SYSTEM, "implants", implants)
