"""Layer L6: the decision platform.

    D1, D2    key figures and budget against actual: dbt marts (dbt/models/decision/),
              summarised for the report by review.py
    D3        forecasting of the emergency demand (forecast.py)
    D4        master surgical schedule that levels the beds (theatre.py)
    D5        Pareto front of theatre cost, waiting time and overtime (tradeoff.py)
    D6        causal evaluation of the appointment reminders (causal.py)
    D7        process mining on an event log from the platform (process.py)
    D8        scenarios: re-runs of the simulation (scenarios.py, `hdvc scenarios`)
    stats     fixed-effects least squares and the wild cluster bootstrap

The modules read the warehouse of layer L4 (marts and the pseudonymised core schema),
never the simulation's truth; the S6 check alone compares the causal estimate with the
effect planted in the simulation. Results go to data/<scale>/decision/ (Parquet and
CSV, fixed row order) and reports/decision.{md,json}.
"""

from __future__ import annotations

import math
import shutil
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from ..config import Config
from ..io import RunPaths, write_json, write_table


def clean(obj):
    """JSON-safe values: Python numbers, None for NaN and infinity, ISO dates."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [clean(v) for v in obj]
    if isinstance(obj, np.integer | bool | np.bool_):
        return bool(obj) if isinstance(obj, bool | np.bool_) else int(obj)
    if isinstance(obj, float | np.floating):
        return None if not math.isfinite(float(obj)) else float(obj)
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    return obj


def write_outputs(tables: dict[str, pd.DataFrame], folder: Path) -> dict[str, int]:
    """Parquet and CSV of every table, in a fixed row order."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = {}
    for name, df in sorted(tables.items()):
        write_table(df.reset_index(drop=True), folder / f"{name}.parquet")
        df.to_csv(folder / f"{name}.csv", index=False, float_format="%.10g", date_format="%Y-%m-%dT%H:%M:%S")
        rows[name] = len(df)
    return rows


def run_decision(cfg: Config, paths: RunPaths, log=print) -> dict:
    """Run D1 to D7 on a built warehouse; write data/<scale>/decision/ and the report."""
    from . import causal, forecast, process, review, theatre, tradeoff
    from .report import to_markdown

    t0 = time.time()
    out = paths.base / "decision"
    shutil.rmtree(out, ignore_errors=True)
    con = duckdb.connect(str(paths.platform / "warehouse.duckdb"), read_only=True)
    scale = paths.scale
    log(f"[{scale}] decision platform (layer L6)")
    results, timings, tables = {}, {}, {}
    try:
        steps = [("d1_d2", lambda: review.run(cfg, con, scale, log)),
                 ("d3", lambda: forecast.run(cfg, con, scale, log))]
        data = theatre.prepare(cfg, con, scale)
        steps += [("d4", lambda: theatre.run(cfg, con, scale, data, log)),
                  ("d5", lambda: tradeoff.run(cfg, con, scale, data, log)),
                  ("d6", lambda: causal.run(cfg, con, scale, log)),
                  ("d7", lambda: process.run(cfg, con, scale, log))]
        for key, step in steps:
            t = time.time()
            res, tabs = step()
            results[key] = res
            tables.update(tabs)
            timings[f"{key}_s"] = round(time.time() - t, 1)
            if "skipped" in res:
                log(f"    {key.upper()} skipped: {res['skipped']}")
    finally:
        con.close()
    rows = write_outputs(tables, out)
    s6 = results["d6"].get("s6")
    results = clean({"scale": scale, **results, "tables": rows, "timings": {**timings, "total_s": round(time.time() - t0, 1)},
                     "s6": s6})
    write_json(results, paths.reports / "decision.json")
    (paths.reports / "decision.md").write_text(to_markdown(results), encoding="utf-8")
    msg = (f"S6 {'met' if s6['pass'] else 'NOT met'} (true effect {100 * s6['true_effect']:+.2f} pp in "
           f"[{100 * s6['ci_low']:+.2f}, {100 * s6['ci_high']:+.2f}] pp)" if s6 else "S6 needs the full scale")
    log(f"[{scale}] L6 done in {time.time() - t0:.0f}s: {len(rows)} tables; {msg}")
    return results


def run_scenario_study(cfg: Config, paths: RunPaths, log=print) -> dict:
    """D8: re-run the simulation for the scenarios; write data/<scale>/scenarios/ and the report."""
    import json

    from .report import scenarios_markdown
    from .scenarios import run_scenarios

    t0 = time.time()
    d5 = None
    dj = paths.reports / "decision.json"
    if dj.exists():
        d5 = json.loads(dj.read_text(encoding="utf-8")).get("d5")
    res, tabs = run_scenarios(cfg, paths.scale, d5, log)
    out = paths.base / "scenarios"
    shutil.rmtree(out, ignore_errors=True)
    rows = write_outputs(tabs, out)
    res = clean({"scale": paths.scale, **res, "tables": rows, "wall_seconds": round(time.time() - t0, 1)})
    write_json(res, paths.reports / "scenarios.json")
    (paths.reports / "scenarios.md").write_text(scenarios_markdown(res), encoding="utf-8")
    log(f"[{paths.scale}] D8 done in {time.time() - t0:.0f}s: {len(res['scenarios'])} scenarios, "
        f"{res['replications']} replications each")
    return res
