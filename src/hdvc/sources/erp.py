"""Finance (ERP): general ledger, cost-centre and account masters, fixed assets,
supplier invoices and the approved budget (cost and activity plan).

The ledger is posted monthly by account and numeric cost centre. Payroll, material
issues and pharmacy issues are posted from the feeder systems; insurance premiums are
posted quarterly in advance, as they are invoiced. The ERP knows cost centres only by
their numeric finance codes.

Clock: posting dates.
"""

from __future__ import annotations

import pandas as pd

from .base import Context

SYSTEM = "erp"
DOC_TYPE = {"payroll": "PAY", "materials": "MAT", "drugs": "PHA", "ward_drugs": "PHA", "lab": "LAB",
            "per_patient_day": "SVC", "fixed": "INV", "energy": "ENE", "depreciation": "DEP"}
QUARTERLY_ACCOUNTS = {"7300"}


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    cfg = ctx.cfg
    led = ctx.t["ledger"].copy()
    q = led["account"].isin(QUARTERLY_ACCOUNTS)
    first_month = led["month"].min()
    led.loc[q, "month"] = led.loc[q, "month"].dt.to_period("Q").dt.start_time.clip(lower=first_month)
    led = led.groupby(["month", "cost_centre", "account", "source"], as_index=False)["amount"].sum()
    led["posting_date"] = (led["month"] + pd.offsets.MonthEnd(0)).dt.normalize()
    led = led[led["posting_date"] <= ctx.extract_at].sort_values(["posting_date", "account", "cost_centre"],
                                                                 kind="stable").reset_index(drop=True)
    labels = {k: v["label"] for k, v in cfg.finance["accounts"].items()}
    gl = pd.DataFrame({
        "doc_no": [f"GL{i + 1:08d}" for i in range(len(led))], "posting_date": led["posting_date"],
        "period": led["month"].dt.strftime("%Y-%m"), "account": led["account"],
        "cost_centre": ctx.finance_code(led["cost_centre"]), "amount": led["amount"].round(2),
        "doc_type": led["source"].map(DOC_TYPE), "text": led["account"].map(labels),
    })

    ccs = pd.DataFrame([{"cost_centre": c.finance_code, "name": c.name, "kind": c.kind,
                         "valid_from": "2010-01-01"} for c in cfg.cost_centres.values()]).sort_values("cost_centre")
    accounts = pd.DataFrame([{"account": k, "label": v["label"], "type": v["type"]}
                             for k, v in cfg.finance["accounts"].items()])
    assets = ctx.t["assets"].copy()
    assets["cost_centre"] = ctx.finance_code(assets["cost_centre"])
    assets["acquisition_date"] = "2020-01-01"

    # Supplier invoices: monthly purchases per supplier, priced with small price variance.
    use = ctx.t["material_use"]
    mats = cfg.catalogues["materials"]
    supplier = {"ward_stock": "SUP-01", "procedure_set": "SUP-02", "implant": "SUP-03", "consumable": "SUP-04"}
    u = use.assign(month=use["date"].dt.to_period("M").dt.start_time,
                   supplier=use["item_code"].map(lambda c: supplier[mats[c]["category"]]),
                   amount=use["quantity"] * use["unit_price"])
    inv = u.groupby(["month", "supplier"], as_index=False)["amount"].sum()
    drugs = ctx.t["ledger"]
    drugs = drugs[drugs["source"].isin(["drugs", "ward_drugs"])].groupby("month", as_index=False)["amount"].sum()
    drugs["supplier"] = "SUP-05"
    inv = pd.concat([inv, drugs], ignore_index=True)
    inv["amount"] = (inv["amount"] * rng.normal(1.0, cfg.finance["invoice_price_sd"], len(inv))).round(2)
    inv["invoice_date"] = inv["month"] + pd.offsets.MonthEnd(0) + pd.to_timedelta(rng.integers(1, 15, len(inv)), unit="D")
    inv = inv[inv["invoice_date"] <= ctx.extract_at].sort_values(["invoice_date", "supplier"]).reset_index(drop=True)
    invoices = pd.DataFrame({"invoice_id": [f"AP{i + 1:07d}" for i in range(len(inv))], "supplier": inv["supplier"],
                             "invoice_date": inv["invoice_date"], "service_period": inv["month"].dt.strftime("%Y-%m"),
                             "amount": inv["amount"]})

    ctx.put(SYSTEM, "gl_entries", gl)
    ctx.put(SYSTEM, "cost_centres", ccs)
    ctx.put(SYSTEM, "accounts", accounts)
    ctx.put(SYSTEM, "fixed_assets", assets)
    ctx.put(SYSTEM, "ap_invoices", invoices)

    # Approved budget of the analysis year (cost plan and activity plan), as the planning
    # module of the ERP holds it; produced before the year (src/hdvc/simulation/plan.py).
    if "budget" in ctx.t:
        bcfg = cfg.finance["budget"]
        head = {"version": bcfg["version"], "approved_on": bcfg["approved_on"]}
        bud = ctx.t["budget"]
        ctx.put(SYSTEM, "budget", pd.DataFrame({
            **{k: [v] * len(bud) for k, v in head.items()}, "period": bud["month"].dt.strftime("%Y-%m"),
            "cost_centre": ctx.finance_code(bud["cost_centre"]), "account": bud["account"], "amount": bud["amount"]}))
        act = ctx.t["budget_activity"]
        ctx.put(SYSTEM, "budget_activity", pd.DataFrame({
            **{k: [v] * len(act) for k, v in head.items()}, "period": act["month"].dt.strftime("%Y-%m"),
            "cost_centre": ctx.finance_code(act["cost_centre"]),
            "driver": act["driver"].str.replace("item:", "item:SYN-", regex=False), "quantity": act["quantity"]}))
