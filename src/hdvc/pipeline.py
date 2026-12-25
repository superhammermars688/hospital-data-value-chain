"""Run the model and write its outputs.

Layout under data/<scale>/:

    world/                    master data and the national SynDRG catalogue
    truth/                    what really happened (simulation output), defects log
    sources/<system>/         what each of the 13 source systems holds at the extract date
    integration/              messages, deliveries, engine monitoring, batch transfers (L3)
    integration/fhir/         FHIR R4 Bulk Data export (NDJSON, gzip) and its manifest
    integration/landing/      batch files (CSV) delivered to the data platform, one folder per interface
    platform/                 data platform (L4) and full-cost system (L5): DuckDB warehouse, dbt artifacts, lineage
    bi/                       BI export of the marts (CSV, Parquet, data and metric dictionaries)
    decision/                 decision platform (L6): forecasts, schedule, Pareto front, causal
                              estimates, process-mining tables (Parquet and CSV)
    reports/                  validation, integration, platform, costing and decision reports
    manifest.json             every data file with its row count (or size) and SHA-256 hash; dbt's
                              working files are left out, because they hold local paths
    scenarios/                written by `hdvc scenarios` (D8) only; outside the manifest, which
                              describes one run
"""

from __future__ import annotations

import gc
import hashlib
import json
import shutil
import time
from pathlib import Path

from . import SYNTHETIC_NOTICE, __version__
from .config import Config, load_config
from .decision import run_decision
from .integration import run_integration
from .integration import validate as l3
from .io import RunPaths, write_json, write_table, write_tables
from .platform import run_platform
from .simulation.plan import budget as plan_budget
from .simulation.run import simulate
from .sources import SYSTEMS, run_all
from .validation.calibration import evaluate, to_markdown


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def messages_sha256(integration: Path) -> str:
    """One hash over the HL7 v2 message files of a run.

    `hdvc validate-hl7` stores it with its result, and the website export uses that result only
    for the messages it was computed on.
    """
    files = sorted(p for p in (integration / "messages").glob("IF-*.parquet") if not p.name.startswith("._"))
    return hashlib.sha256("".join(f"{p.name}:{sha256(p)}" for p in files).encode()).hexdigest()


def manifest(base: Path) -> dict:
    """Hash every data file of a run, and all of them together into the run number.

    dbt's working folder is left out: dbt writes the path of the project folder into its files,
    and the same run must have the same number wherever the project stands.
    """
    import pyarrow.parquet as pq

    files = {}
    data = [p for p in base.rglob("*") if p.is_file() and not p.name.startswith("._")
            and p.relative_to(base).parts[0] != "scenarios" and p.relative_to(base).parts[:2] != ("platform", "dbt")
            and (p.suffix in (".parquet", ".csv") or p.name.endswith(".ndjson.gz") or p.parent.name == "fhir")]
    for p in sorted(data, key=lambda q: str(q.relative_to(base))):
        entry = {"rows": pq.ParquetFile(p).metadata.num_rows} if p.suffix == ".parquet" else {"bytes": p.stat().st_size}
        files[str(p.relative_to(base))] = {**entry, "sha256": sha256(p)}
    combined = hashlib.sha256("".join(f"{k}:{v['sha256']}" for k, v in files.items()).encode()).hexdigest()
    return {"notice": SYNTHETIC_NOTICE, "version": __version__, "combined_sha256": combined, "files": files}


def run(scale: str, root: Path | None = None, out_root: Path | None = None, log=print,
        cfg: Config | None = None) -> dict:
    t0 = time.time()
    cfg = cfg or load_config(root)
    paths = RunPaths(Path(out_root) if out_root else cfg.root, scale)
    log(f"[{scale}] simulating the hospital (layer L1)")
    truth = simulate(cfg, scale, log)
    log(f"[{scale}] planning the budget of the year (planning runs of the same hospital)")
    truth.tables.update(plan_budget(cfg, scale, simulate, log))
    log(f"[{scale}] emulating the source systems (layer L2)")
    sources, defects = run_all(cfg, truth, log)
    for sub in ("world", "truth", "sources", "integration", "platform", "bi", "decision", "scenarios", "reports"):
        shutil.rmtree(paths.base / sub, ignore_errors=True)
    log(f"[{scale}] integrating the systems (layer L3)")
    integ = run_integration(cfg, sources, truth.clock, log, fhir_out=paths.integration / "fhir",
                            landing_out=paths.integration / "landing")

    write_tables(truth.world, paths.base / "world")
    write_tables(truth.tables, paths.truth)
    write_table(defects, paths.truth / "defects.parquet")
    write_json({"run": truth.meta}, paths.truth / "run.json")
    for system, tables in sources.items():
        write_tables(tables, paths.source(system))
    labels = {name: label for name, _, label in SYSTEMS}
    write_json({"systems": {s: {"label": labels[s], "tables": {k: len(v) for k, v in t.items()}}
                            for s, t in sources.items()}}, paths.sources / "systems.json")

    write_integration(integ, paths)

    log(f"[{scale}] validating")
    res = evaluate(cfg, truth, sources, defects)
    write_json(res, paths.reports / "validation.json")
    (paths.reports / "validation.md").write_text(to_markdown(res), encoding="utf-8")
    res3 = l3.evaluate(integ, sources, scale)
    write_json(res3, paths.reports / "integration.json")
    (paths.reports / "integration.md").write_text(l3.to_markdown(res3), encoding="utf-8")
    failed = [c["check"] for c in res3["checks"] if not c["pass"]]
    log(f"[{scale}] L3 checks: {len(res3['checks']) - len(failed)}/{len(res3['checks'])} pass"
        + (f"; failing: {', '.join(failed)}" if failed else ""))
    # The platform reads everything back from disk, as a real platform would; free the
    # simulation's tables first (the full run is large).
    del truth, sources, integ
    gc.collect()
    res4 = run_platform(cfg, paths, log)
    res6 = run_decision(cfg, paths, log)
    man = manifest(paths.base)
    (paths.base / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    passed = sum(1 for r in res["targets"] if r["pass"])
    total = sum(1 for r in res["targets"] if r["pass"] is not None)
    log(f"[{scale}] done in {time.time() - t0:.0f}s: {len(man['files'])} files, "
        f"calibration {passed}/{total} targets in band, hash {man['combined_sha256'][:12]}")
    return {"validation": res, "integration": res3, "platform": res4, "decision": res6, "manifest": man,
            "paths": paths}


def write_integration(integ, paths: RunPaths) -> None:
    """Message store (one file per channel), engine tables and batch log (the FHIR export
    is streamed to integration/fhir/ while it is built)."""
    out = paths.integration
    eng = integ.engine
    store = eng.messages.drop(columns=["claim_id"], errors="ignore")
    for channel, g in store.groupby("channel", sort=True):
        write_table(g.reset_index(drop=True), out / "messages" / f"{channel}.parquet")
    # Send and receive times live in the message store; deliveries keep the per-destination steps.
    dl = eng.deliveries.drop(columns=["sent_utc", "received_utc"])
    for col in ("incident", "mapped_location", "claim_id", "first_ack_code", "ack_code"):
        dl[col] = dl[col].astype("string")
    write_table(dl, out / "deliveries.parquet")
    write_table(eng.error_queue, out / "error_queue.parquet")
    write_table(eng.daily, out / "engine_daily.parquet")
    write_table(eng.filtered, out / "engine_filtered_daily.parquet")
    write_table(integ.batch_files, out / "batch_files.parquet")
    write_table(integ.catalogue, out / "interfaces.parquet")
    write_table(eng.incidents, paths.truth / "integration_incidents.parquet")
