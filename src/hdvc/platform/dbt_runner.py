"""Run the dbt project of the data platform in-process.

dbt writes its artifacts (manifest, run results, logs) under data/<scale>/platform/dbt/.
Anonymous usage tracking is off (dbt_project.yml flags and the environment), so nothing
leaves the machine.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

from ..config import Config
from .pseudonym import key_from_env


def project_dir(cfg: Config) -> Path:
    return cfg.root / "dbt"


def dbt_vars(cfg: Config, scale: str) -> dict:
    """Project variables: time zone, extract instant, the run's period, the thresholds
    of the quality checks and the rule monitor (config/platform.yaml) and the switch of
    the roster correction in costing (config/costing.yaml), the decision-platform
    parameters that the dbt models use (config/decision.yaml) and the elective theatre
    sessions (config/hospital.yaml), the capacity behind theatre utilisation."""
    from .ingest import extract_time

    extract_utc, tz = extract_time(cfg, scale)
    period = cfg.simulation["scales"][scale]
    q = cfg.platform["quality"]
    res = cfg.hospital["resources"]
    return {"timezone": tz, "extract_utc": f"{extract_utc:%Y-%m-%d %H:%M:%S}",
            "date_start": period["start"], "analysis_start": period["analysis_start"],
            "analysis_end": period["analysis_end"],
            "glucose_mmol_l_max": q["glucose_mmol_l_max"], "glucose_mg_per_mmol": q["glucose_mg_per_mmol"],
            "roster_usual_share": q["roster_usual_share"], "roster_min_months": q["roster_min_months"],
            "lab_link_window_hours": cfg.platform["empi"]["lab_link_window_hours"],
            "incident_gap_minutes": cfg.platform["incidents"]["gap_minutes"],
            "incident_min_messages": cfg.platform["incidents"]["min_messages"],
            "correct_suspect_hours": bool(cfg.costing.get("personnel", {}).get("correct_suspect_hours", True)),
            "small_cell": int(cfg.decision["indicators"]["small_cell"]),
            "budget_drivers": cfg.decision["budget_variance"]["drivers"],
            "variable_accounts": [str(a) for a in cfg.decision["budget_variance"]["variable_accounts"]],
            "usage_account": str(cfg.decision["budget_variance"]["usage_account"]),
            "or_elective_rooms": int(res["or_rooms"]) - int(res["or_emergency_rooms_24h"]),
            "or_session_minutes": _minutes(res["or_session"]["end"]) - _minutes(res["or_session"]["start"])}


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


@contextmanager
def _environment(values: dict[str, str]):
    old = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_dbt(cfg: Config, warehouse: Path, artifacts: Path, variables: dict, command: list[str],
            log=print) -> list[dict]:
    """Invoke dbt (e.g. ["build"]) and return one record per node result."""
    from dbt.cli.main import dbtRunner

    ps = cfg.platform["pseudonymisation"]
    key, demo = key_from_env(ps["key_env"], ps["demo_key"])
    if demo:
        log(f"    pseudonymisation key: documented demo key ({ps['key_env']} not set)")
    proj = project_dir(cfg).resolve()
    warehouse, artifacts = Path(warehouse).resolve(), Path(artifacts).resolve()
    env = {"HDVC_WAREHOUSE": str(warehouse), "HDVC_ROOT": str(cfg.root), ps["key_env"]: key.decode(),
           "DBT_SEND_ANONYMOUS_USAGE_STATS": "False", "DO_NOT_TRACK": "1",
           "DBT_TARGET_PATH": str(artifacts / "target"), "DBT_LOG_PATH": str(artifacts / "logs")}
    args = [*command, "--project-dir", str(proj), "--profiles-dir", str(proj),
            "--vars", json.dumps(variables), "--quiet"]
    with _environment(env):
        try:
            res = dbtRunner().invoke(args)
        finally:
            # dbt-duckdb keeps one connection per process open for reuse; close it so the
            # warehouse can be opened again (read-only) in this process.
            from dbt.adapters.duckdb.connections import DuckDBConnectionManager

            DuckDBConnectionManager.close_all_connections()
    if res.exception is not None:
        raise RuntimeError(f"dbt {' '.join(command)} failed: {res.exception}")
    out = []
    for r in (res.result or []):
        node = r.node
        out.append({"node": node.unique_id, "status": str(r.status), "seconds": round(r.execution_time, 2),
                    "message": r.message, "failures": getattr(r, "failures", None),
                    "tags": sorted(getattr(node, "tags", []) or [])})
    bad = [o for o in out if o["status"] not in ("success", "pass")]
    if bad or not res.success:
        lines = "\n".join(f"      {o['node']}: {o['status']} {o['message']}" for o in bad[:20])
        raise RuntimeError(f"dbt {' '.join(command)}: {len(bad)} nodes failed\n{lines}")
    return out
