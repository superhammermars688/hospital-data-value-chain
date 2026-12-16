"""D1 Indicators and D2 budget against actual: the summary for the report.

Both are dbt marts of the platform (dbt/models/decision/), so Tableau and the BI export
receive them with the other marts. This module reads them back for the decision report:
the hospital's key figures of the year, the budget review split into volume, spending,
usage and price-and-timing variances, the largest lines, and how well the activity plan
behind the budget matched the year.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from ..config import Config


def run(cfg: Config, con: duckdb.DuckDBPyConnection, scale: str, log=print) -> tuple[dict, dict[str, pd.DataFrame]]:
    log("    D1 and D2: key figures and budget against actual (dbt marts)")
    k = con.execute("""select department, department_name, indicator, indicator_name, unit, sort_order, value,
                              cases, is_suppressed
                       from marts.mart_kpi_month where period_type = 'year'
                       order by department, sort_order""").df()
    supp = con.execute("""select count(*) filter (where is_suppressed) as suppressed, count(*) as cells
                          from marts.mart_kpi_month""").df().iloc[0]
    hospital = k[k["department"] == "ALL"]
    depts = k[k["department"] != "ALL"].pivot(index="department", columns="indicator", values="value")
    totals = con.execute("""
        select sum(budget) as budget, sum(flexible_budget) as flexible_budget, sum(actual) as actual,
               sum(total_variance) as total, sum(volume_variance) as volume, sum(spending_variance) as spending,
               sum(usage_variance) as usage, sum(price_timing_variance) as price_timing
        from marts.mart_budget_variance""").df().astype(float).iloc[0].to_dict()
    by_type = con.execute("""
        select account_type, cost_behaviour, sum(budget) as budget, sum(actual) as actual,
               sum(volume_variance) as volume, sum(spending_variance) as spending
        from marts.mart_budget_variance group by 1, 2 order by 1, 2""").df()
    months = con.execute("""
        select month, sum(budget) as budget, sum(flexible_budget) as flexible_budget, sum(actual) as actual,
               sum(volume_variance) as volume, sum(spending_variance) as spending
        from marts.mart_budget_variance group by 1 order by 1""").df()
    lines = con.execute("""
        select cost_centre_name, account, account_label, cost_behaviour, sum(budget) as budget,
               sum(actual) as actual, sum(volume_variance) as volume, sum(spending_variance) as spending
        from marts.mart_budget_variance group by 1, 2, 3, 4
        order by abs(sum(spending_variance)) desc, 1, 2 limit 10""").df()
    usage = con.execute("""
        select c.units as unit, case when month(v.month) <= 6 then 'H1' else 'H2' end as half,
               sum(v.usage_variance) as usage, sum(v.flexible_budget) as flexible_budget,
               sum(v.actual_activity) as patient_days
        from marts.mart_budget_variance v join marts.dim_cost_centre c on c.cost_centre = v.cost_centre and c.is_current
        where v.usage_variance is not null and c.cost_centre_kind = 'ward'
        group by 1, 2 order by 1, 2""").df()
    usage["usage_share"] = usage["usage"] / usage["flexible_budget"]
    plan = con.execute("""
        with p as (select driver, sum(quantity) as planned from marts.fct_budget_activity
                   where driver not like 'item:%' group by 1),
             a as (select driver, sum(quantity) as actual from marts.mart_activity_month
                   where driver not like 'item:%' group by 1)
        select p.driver, p.planned, a.actual, a.actual / p.planned - 1 as deviation
        from p join a on a.driver = p.driver order by p.driver""").df()
    res = {"indicators": hospital[["indicator", "indicator_name", "unit", "value", "cases"]].to_dict(orient="records"),
           "suppressed_cells": int(supp["suppressed"]), "cells": int(supp["cells"]),
           "by_department": depts.reset_index().to_dict(orient="records"),
           "budget": {"version": con.execute("select max(version) from marts.fct_budget").fetchone()[0], **totals},
           "budget_by_type": by_type.to_dict(orient="records"),
           "budget_by_month": months.to_dict(orient="records"),
           "largest_spending_variances": lines.to_dict(orient="records"),
           "ward_stock_usage": usage.to_dict(orient="records"),
           "activity_plan": plan.to_dict(orient="records")}
    return res, {}
