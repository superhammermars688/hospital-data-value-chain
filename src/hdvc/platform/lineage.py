"""Lineage of the data platform.

Model level: the dbt manifest gives every model with the models and sources it reads
(the DAG dbt itself runs). Column level: for a few key indicator columns, the compiled
SQL of each model is parsed with sqlglot and the column is traced back through every SQL
model to the raw tables it comes from (Python models, such as the patient index, end a
trace: their logic is in src/hdvc/platform/). This is what lineage tools in commercial
platforms show (Unity Catalog, Purview, dbt Explorer); here it is computed from the code.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

# Indicator columns traced to their raw sources (the full-cost model adds cost per case in L5).
KEY_COLUMNS = [
    ("fct_encounter", "los_days"),
    ("fct_encounter", "drg_relative_weight"),
    ("fct_encounter", "is_readmission_30d"),
    ("fct_bed_census", "midnight_census"),
    ("fct_lab_result", "receipt_to_result_min"),
    ("fct_dispense", "cost_eur"),
]


def _fqn(n: dict) -> str:
    return f'{n["database"]}.{n["schema"]}.{n.get("alias") or n["name"]}'


def model_graph(manifest: dict) -> dict:
    """Nodes (models, seeds, sources) with their layer, and the edges between them."""
    nodes, edges = [], []
    for uid, n in sorted(manifest["nodes"].items()):
        if n["resource_type"] not in ("model", "seed"):
            continue
        nodes.append({"id": uid, "name": n["name"], "layer": n["schema"], "type": n["resource_type"],
                      "language": n.get("language"), "description": n.get("description", "")})
        edges += [[dep, uid] for dep in sorted(n["depends_on"].get("nodes", []))
                  if dep.startswith(("model.", "seed.", "source."))]
    for uid, s in sorted(manifest["sources"].items()):
        nodes.append({"id": uid, "name": s["name"], "layer": s["schema"], "type": "source", "language": None,
                      "description": s.get("description", "")})
    return {"nodes": nodes, "edges": edges}


def layer_summary(graph: dict) -> list[dict]:
    """Edges between layers (raw -> staging -> vault/quality/core -> marts/finance) with counts."""
    layer = {n["id"]: n["layer"] for n in graph["nodes"]}
    counts: dict[tuple[str, str], int] = {}
    for a, b in graph["edges"]:
        key = (layer.get(a, "?"), layer.get(b, "?"))
        if key[0] != key[1]:
            counts[key] = counts.get(key, 0) + 1
    return [{"from": a, "to": b, "edges": n} for (a, b), n in sorted(counts.items())]


def column_lineage(manifest: dict, warehouse: Path, targets=KEY_COLUMNS) -> list[dict]:
    """For each target column, the model and raw columns it is computed from."""
    from sqlglot import exp
    from sqlglot.lineage import lineage

    nodes = {n["name"]: n for n in manifest["nodes"].values() if n["resource_type"] == "model"}
    sql = {_fqn(n): n["compiled_code"] for n in nodes.values() if n.get("language") == "sql" and n.get("compiled_code")}
    tables = {(n["schema"], n.get("alias") or n["name"]) for n in nodes.values()}
    tables |= {(s["schema"], s["name"]) for s in manifest["sources"].values()}
    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        schema: dict = {}
        for s, t, c, ty in con.execute("select table_schema, table_name, column_name, data_type "
                                       "from information_schema.columns").fetchall():
            schema.setdefault("warehouse", {}).setdefault(s, {}).setdefault(t, {})[c] = ty
    finally:
        con.close()
    by_table = {t: s for s, t in tables}
    out = []
    for model, column in targets:
        n = nodes.get(model)
        if n is None or not n.get("compiled_code"):
            continue
        root = lineage(column, n["compiled_code"], schema=schema,
                       sources={k: v for k, v in sql.items() if k != _fqn(n)}, dialect="duckdb")
        hops, raw, models = set(), set(), set()
        for node in root.walk():
            if node.name.startswith("warehouse."):          # a column of another model
                hops.add(node.name.removeprefix("warehouse."))
            if (node.source_name or "").startswith("warehouse."):
                models.add(node.source_name.removeprefix("warehouse."))
            if node.downstream:
                continue
            table, _, col = node.name.rpartition(".")      # a raw table, by name or by alias
            if table not in by_table:
                found = {x.name for x in node.source.find_all(exp.Table)
                         if col in schema["warehouse"].get(by_table.get(x.name, ""), {}).get(x.name, {})}
                table = found.pop() if len(found) == 1 else table
            if table in by_table:
                raw.add(f"{by_table[table]}.{table}.{col}")
        models |= {h.rsplit(".", 1)[0] for h in hops}
        out.append({"model": model, "column": column, "models": sorted(models), "through": sorted(hops - raw),
                    "from": sorted(raw)})
    return out


def write_lineage(artifacts: Path, warehouse: Path, out: Path) -> dict:
    manifest = json.loads((artifacts / "target" / "manifest.json").read_text(encoding="utf-8"))
    graph = model_graph(manifest)
    res = {"graph": graph, "layers": layer_summary(graph), "columns": column_lineage(manifest, warehouse)}
    if len(res["columns"]) < len(KEY_COLUMNS) and out.exists():
        # A partial build (`hdvc costing`) compiles only its own models; the traced columns of
        # the others did not change, so their lineage is kept from the last full build.
        new = {(c["model"], c["column"]) for c in res["columns"]}
        old = json.loads(out.read_text(encoding="utf-8"))["columns"]
        res["columns"] += [c for c in old if (c["model"], c["column"]) not in new]
    out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    return res


def mermaid_layers(res: dict) -> str:
    """Flowchart of the layers with the number of model dependencies between them."""
    lines = ["flowchart LR"]
    for e in res["layers"]:
        lines.append(f"    {e['from']} -->|{e['edges']}| {e['to']}")
    return "\n".join(lines)
