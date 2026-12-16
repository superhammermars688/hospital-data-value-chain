"""Layer L5: the full-cost system.

    primary      cost types to cost centres: personnel by hours worked, energy by meters
    allocation   indirect cost centres to final ones: direct, step-down, reciprocal
    cases        reference quantities, individual costs, InEK absorption, time-driven
                 activity-based costing and practical capacity
    model        the table functions behind the dbt models of the costing layer

The dbt models live in dbt/models/costing/ (schema costing; results for BI in marts).
"""

from __future__ import annotations

import time
from pathlib import Path

from ..config import Config
from ..io import RunPaths, write_json


def report_costing(cfg: Config, paths: RunPaths, warehouse: Path, log=print) -> dict:
    """Evaluate the costing layer of a built warehouse; write reports/costing.{md,json}."""
    from .evaluate import evaluate_costing
    from .report import to_markdown

    t0 = time.time()
    res = evaluate_costing(cfg, paths, warehouse)
    res["timings"] = {"evaluate_s": round(time.time() - t0, 1)}
    write_json(res, paths.reports / "costing.json")
    (paths.reports / "costing.md").write_text(to_markdown(res), encoding="utf-8")
    d = res["drg"]
    log(f"[{paths.scale}] L5 costing: S5 {'met' if res['s5']['pass'] else 'NOT met'} "
        f"({res['s5']['methods']} methods, max difference {res['s5']['max_abs_difference']:.2f} EUR); "
        f"{int(d['cases']):,} DRG cases; {res['disease']['half_of_cost']} of {res['disease']['groups']} disease groups "
        "make up half of the cost")
    return res
