"""Layer L4: the data platform.

    ingest      raw layer: messages, files, FHIR export and extracts as delivered (DuckDB)
    dbt build   staging, patient index (vault), quality checks and rule monitor, core
                (pseudonymised), marts (star schema) and the finance role views, with tests
    lineage     model and column lineage from the dbt manifest and sqlglot
    export-bi   the marts as CSV and Parquet with data and metric dictionaries
    evaluate    findings against the planted truth (success criterion S4)

The same dbt build runs the full-cost system (layer L5, dbt/models/costing/), whose
evaluation and report are written by hdvc.costing (success criterion S5).

Outputs under data/<scale>/: platform/warehouse.duckdb, platform/dbt/ (dbt artifacts),
platform/lineage.json, bi/, reports/platform.{md,json} and reports/costing.{md,json}.
"""

from __future__ import annotations

import time

import duckdb

from ..config import Config
from ..costing import report_costing
from ..io import RunPaths, write_json
from .dbt_runner import dbt_vars, run_dbt
from .evaluate import evaluate_platform
from .export_bi import export_bi
from .ingest import ingest
from .lineage import write_lineage
from .report import to_markdown


def run_platform(cfg: Config, paths: RunPaths, log=print) -> dict:
    t0 = time.time()
    scale = paths.scale
    warehouse = paths.platform / "warehouse.duckdb"
    artifacts = paths.platform / "dbt"
    timings = {}

    log(f"[{scale}] loading the data platform (layer L4): raw layer")
    load = ingest(cfg, paths, warehouse, log)
    timings["ingest_s"] = round(time.time() - t0, 1)

    log(f"[{scale}] dbt build: staging, patient index, quality, rules, core, marts, costing (L5), tests")
    t = time.time()
    nodes = run_dbt(cfg, warehouse, artifacts, dbt_vars(cfg, scale), ["build"], log)
    timings["dbt_s"] = round(time.time() - t, 1)
    kinds = {}
    for n in nodes:
        kind = n["node"].split(".")[0]
        kinds[kind] = kinds.get(kind, 0) + 1

    t = time.time()
    lineage = write_lineage(artifacts, warehouse, paths.platform / "lineage.json")
    timings["lineage_s"] = round(time.time() - t, 1)

    t = time.time()
    bi = export_bi(cfg, warehouse, artifacts / "target" / "manifest.json", paths.base / "bi", log)
    timings["export_bi_s"] = round(time.time() - t, 1)

    t = time.time()
    ev = evaluate_platform(paths, warehouse, cfg.platform["quality"]["roster_min_months"])
    timings["evaluate_s"] = round(time.time() - t, 1)
    costing = report_costing(cfg, paths, warehouse, log)
    timings["costing_dbt_s"] = round(sum(n["seconds"] for n in nodes if "costing" in n["tags"]), 1)

    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        scorecard = con.execute("""
            select source_system, sum(records) as records, sum(findings) as findings, sum(handled) as handled,
                   sum(needs_action) as needs_action,
                   round(1 - sum(findings) / nullif(sum(records), 0), 6) as pass_rate
            from marts.mart_dq_scorecard group by 1 order by 1""").df().to_dict(orient="records")
        rules = con.execute("""select rule_id, entity_type, rule, instances, violated, inconclusive, violation_rate,
                                      robustness_median_min from quality.rule_summary order by rule_id""").df()
        empi = con.execute("select * from vault.empi_parameter").df()
    finally:
        con.close()
    timings["total_s"] = round(time.time() - t0, 1)
    res = {
        "scale": scale,
        "raw_tables": len(load), "raw_rows": int(load["rows"].sum()) if "rows" in load else None,
        "dbt": {"nodes": len(nodes), "by_type": kinds},
        "evaluation": ev,
        "scorecard": scorecard,
        "rules": rules.to_dict(orient="records"),
        "empi_parameters": empi.to_dict(orient="records"),
        "lineage": {"nodes": len(lineage["graph"]["nodes"]), "edges": len(lineage["graph"]["edges"]),
                    "layers": lineage["layers"], "columns": lineage["columns"]},
        "bi_export": bi,
        "costing_s5": costing["s5"],
        "timings": timings,
    }
    write_json(res, paths.reports / "platform.json")
    (paths.reports / "platform.md").write_text(to_markdown(res), encoding="utf-8")
    s4 = ev["s4"]
    log(f"[{scale}] L4 done in {timings['total_s']:.0f}s: {len(nodes)} dbt nodes; S4 recall {s4['recall']}, "
        f"precision {s4['precision']} ({'met' if s4['pass'] else 'NOT met'})")
    return res
