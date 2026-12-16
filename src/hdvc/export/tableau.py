"""The two Tableau workbooks (bi/dashboards/), written by `hdvc export-tableau`.

Each dashboard has a module with its data and its layout (tableau_cost.py, tableau_operations.py);
twb.py knows the file format. A workbook goes to a folder of its name, with the rows behind it as
CSV files, so a new run of the model gives new dashboards without any work by hand.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from ..config import Config
from ..io import RunPaths
from . import tableau_cost, tableau_operations
from .twb import check, write

DASHBOARDS = (tableau_cost, tableau_operations)


def export_tableau(cfg: Config, paths: RunPaths, dest: Path | None = None, log=print) -> dict[str, dict]:
    """Write the data files and the packaged workbook of each dashboard; return what was written."""
    out = dest or cfg.root / "bi" / "dashboards"
    least, start = int(cfg.decision["indicators"]["small_cell"]), str(cfg.simulation["scales"][paths.scale]["analysis_start"])
    common = {"period": start[:4], "min_cell": least}
    result = {}
    con = duckdb.connect(str(paths.platform / "warehouse.duckdb"), read_only=True)
    try:
        for d in DASHBOARDS:
            data = d.tables(con, paths)
            for file, table in data.items():
                check(file, table, least)
            facts = {**common, **d.facts(con, data)}
            new = write(out / d.NAME, d.NAME, data, d.workbook(data, facts))
            rows = {file: len(r) for file, (_, r) in data.items()}
            result[d.NAME] = {"facts": facts, "rows": rows, "path": out / d.NAME / f"{d.NAME}.twbx"}
            log(f"[{paths.scale}] Tableau workbook {d.NAME}: {sum(rows.values())} rows "
                + (f"-> {result[d.NAME]['path']}" if new else "(unchanged)"))
    finally:
        con.close()
    return result
