"""BI export: the marts of the data platform as files a BI tool can read.

Tableau (Desktop or Public) and Power BI connect to the CSV files directly; Parquet is
there for Python, R, DuckDB or Power BI's Parquet connector. Every table is written in
a fixed row order, so a rerun with the same seed gives the same bytes. Next to the data:

    data_dictionary.csv / .md   every table and column with type and description (from
                                the dbt documentation of the marts)
    metrics.yaml                the metric dictionary (bi/metrics.yaml): definition,
                                formula, filters, reference and the Tableau calculation
    control_totals.csv          row counts and column sums per table, for reconciling a
                                dashboard with the platform
    README.md                   what the folder holds and the synthetic-data notice

Only the marts schema is exported (it includes the costing results of layer L5):
pseudonymised keys, no source identifiers, no free text from clinical documents.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from .. import SYNTHETIC_NOTICE, __version__
from ..config import Config

NUMERIC = ("TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "FLOAT", "DOUBLE", "DECIMAL")


def _q(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _dbt_docs(manifest_path: Path) -> dict[str, dict]:
    """Model and column descriptions from the dbt manifest, keyed by model name."""
    if not manifest_path.exists():
        return {}
    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    out = {}
    for node in man.get("nodes", {}).values():
        if node.get("resource_type") == "model" and node.get("schema") == "marts":
            out[node["name"]] = {"description": node.get("description", ""),
                                 "columns": {c: v.get("description", "") for c, v in node.get("columns", {}).items()}}
    return out


def export_bi(cfg: Config, warehouse: Path, manifest_path: Path, out: Path, log=print) -> dict:
    """Write every table of the marts schema to `out` (CSV and Parquet) with the dictionary,
    the metric definitions and control totals; return a summary."""
    shutil.rmtree(out, ignore_errors=True)
    (out / "csv").mkdir(parents=True)
    (out / "parquet").mkdir(parents=True)
    docs = _dbt_docs(manifest_path)
    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        tables = [t for (t,) in con.execute(
            "select table_name from information_schema.tables where table_schema = 'marts' order by table_name").fetchall()]
        dictionary, totals, summary = [], [], []
        for t in tables:
            cols = con.execute("select column_name, data_type from information_schema.columns "
                               "where table_schema = 'marts' and table_name = ? order by ordinal_position", [t]).fetchall()
            names = [c for c, _ in cols]
            order = ", ".join(f'"{c}"' for c in names)
            query = f'select * from marts."{t}" order by {order}'
            # Parquet through Arrow, so the synthetic-data notice goes into the file metadata.
            table = con.sql(query).to_arrow_table()
            meta = dict(table.schema.metadata or {})
            meta.update({b"hdvc.notice": SYNTHETIC_NOTICE.encode(), b"hdvc.version": __version__.encode()})
            pq.write_table(table.replace_schema_metadata(meta), out / "parquet" / f"{t}.parquet",
                           compression="zstd", write_statistics=True)
            con.execute(f"copy ({query}) to {_q(out / 'csv' / f'{t}.csv')} "
                        "(format csv, header true, timestampformat '%Y-%m-%d %H:%M:%S', dateformat '%Y-%m-%d')")
            n = table.num_rows
            doc = docs.get(t, {"description": "", "columns": {}})
            summary.append({"table": t, "rows": n, "columns": len(cols), "description": doc["description"]})
            for c, ty in cols:
                dictionary.append({"table": t, "column": c, "type": ty, "description": doc["columns"].get(c, "")})
            sums = [c for c, ty in cols if ty.startswith(NUMERIC) and not c.endswith(("_key", "_id", "_no"))
                    and c not in ("year", "iso_year", "iso_week", "day_of_week", "mdc", "birth_year",
                                  "contract_start_year", "incident_no", "step_order", "line_no")]
            # Decimal sums are exact, so the totals do not depend on the order of addition.
            row = con.execute("select " + ", ".join([f'round(sum(cast("{c}" as decimal(38, 6))), 2)::double'
                                                     for c in sums] or ["null"]) +
                              f' from marts."{t}"').fetchone() if sums else ()
            totals.append({"table": t, "measure": "rows", "value": n})
            totals += [{"table": t, "measure": f"sum({c})", "value": v} for c, v in zip(sums, row, strict=True)]
    finally:
        con.close()

    import pandas as pd

    pd.DataFrame(dictionary).to_csv(out / "data_dictionary.csv", index=False)
    pd.DataFrame(totals).to_csv(out / "control_totals.csv", index=False)
    (out / "data_dictionary.md").write_text(_dictionary_md(summary, dictionary), encoding="utf-8")
    metrics = cfg.root / "bi" / "metrics.yaml"
    if metrics.exists():
        shutil.copyfile(metrics, out / "metrics.yaml")
    (out / "README.md").write_text(_readme(summary), encoding="utf-8")
    log(f"    BI export: {len(tables)} tables, {sum(s['rows'] for s in summary):,} rows -> {out}")
    return {"tables": summary, "rows": sum(s["rows"] for s in summary)}


def _dictionary_md(summary: list[dict], dictionary: list[dict]) -> str:
    lines = ["# Data dictionary of the BI export", "", SYNTHETIC_NOTICE, ""]
    for s in summary:
        lines += [f"## {s['table']}", "", s["description"], "", f"{s['rows']:,} rows.", "",
                  "| Column | Type | Description |", "|---|---|---|"]
        lines += [f"| {d['column']} | {d['type']} | {d['description']} |" for d in dictionary if d["table"] == s["table"]]
        lines.append("")
    return "\n".join(lines)


def _readme(summary: list[dict]) -> str:
    kinds = {"dim": "Dimensions", "fct": "Facts", "mart": "Aggregates (monitoring and costing)"}
    lines = ["# BI export of the data platform", "", SYNTHETIC_NOTICE, "",
             "Star schema of the hospital's data platform (layer L4) with the results of the full-cost",
             "system (layer L5), written by `hdvc platform`.",
             "Connect Tableau or Power BI to `csv/` (or `parquet/`); join facts to dimensions on the",
             "key columns (`patient_key`, `encounter_key`, `cost_centre`, `unit`, `drg`, `date`, ...).",
             "Metric definitions are in `metrics.yaml`, column descriptions in `data_dictionary.md`,",
             "and `control_totals.csv` holds the row counts and sums a dashboard should reproduce.", ""]
    for prefix, label in kinds.items():
        rows = [s for s in summary if s["table"].startswith(prefix + "_")]
        if rows:
            lines += [f"## {label}", "", "| Table | Rows | Description |", "|---|---:|---|"]
            lines += [f"| {s['table']} | {s['rows']:,} | {s['description']} |" for s in rows]
            lines.append("")
    return "\n".join(lines)
