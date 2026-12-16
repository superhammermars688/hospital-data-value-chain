"""Human resources, payroll and rostering.

Employees (no names), monthly payroll, and hours worked per cost centre from the
rostering system. HR uses the numeric finance cost-centre codes. Department physicians
are paid from their department's main ward cost centre but roster their hours where
they actually work, which is what costing needs to move physician cost.

Clock: months and dates.
Planted defect: roster hours booked to the wrong cost centre.
"""

from __future__ import annotations

import pandas as pd

from .base import Context

SYSTEM = "hr"


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    t = ctx.t
    st = t["staff"]
    start = ctx.truth.clock.start
    years = rng.uniform(0.2, 25, len(st))
    employees = pd.DataFrame({
        "employee_id": st["employee_id"], "role_code": st["role_code"], "staff_group": st["staff_group"],
        "home_cost_centre": ctx.finance_code(st["home_cost_centre"]), "department": st["department"],
        "fte": st["fte"], "contract_start": (start - pd.to_timedelta(years * 365.25, unit="D")).normalize(),
        "status": "active",
    })
    pay = t["payroll"]
    pay = pay[pay["month"] + pd.offsets.MonthEnd(0) <= ctx.extract_at]
    payroll = pd.DataFrame({"period": pay["month"].dt.strftime("%Y-%m"), "employee_id": pay["employee_id"],
                            "cost_centre": ctx.finance_code(pay["cost_centre"]), "gross_pay": pay["gross_pay"],
                            "employer_social": pay["employer_social"]})
    ro = t["roster_hours"]
    ro = ro[ro["month"] + pd.offsets.MonthEnd(0) <= ctx.extract_at].reset_index(drop=True)
    roster = pd.DataFrame({"period": ro["month"].dt.strftime("%Y-%m"), "employee_id": ro["employee_id"],
                           "cost_centre": ctx.finance_code(ro["cost_centre"]), "hours": ro["hours"]})
    codes = sorted({v.finance_code for v in ctx.cfg.cost_centres.values()})
    bad = roster.index[rng.random(len(roster)) < ctx.rates["hr_wrong_cost_centre"]]
    for i in bad:
        right = roster.at[i, "cost_centre"]
        # A slip to a neighbouring code in the list, as typing or picking errors do.
        j = codes.index(right)
        wrong = codes[j + 1] if j + 1 < len(codes) else codes[j - 1]
        roster.at[i, "cost_centre"] = wrong
        ctx.defects.add(SYSTEM, "roster_hours", "wrong_cost_centre", f"{roster.at[i, 'period']}/{roster.at[i, 'employee_id']}",
                        right, f"{wrong} instead of {right}")
    ctx.put(SYSTEM, "employees", employees)
    ctx.put(SYSTEM, "payroll", payroll)
    ctx.put(SYSTEM, "roster_hours", roster)
