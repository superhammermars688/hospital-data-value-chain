"""Raw layer: load what the data platform receives into the warehouse, unchanged.

The platform sees the hospital only through its interfaces (layer L3) and a few
database extracts, never through the simulation truth:

- the HL7 v2 messages the engine delivered to the platform link, with the time the
  platform acknowledged them;
- the batch files in the landing zone, checked against the SHA-256 digest in the
  engine's file log before they are loaded;
- the FHIR Bulk Data export (only the resource types no HL7 channel carries);
- full extracts of the source tables that have no interface (master data, the roster);
- reference data: catalogues and the cost-centre mapping;
- the engine's delivery log and error queue, for interface monitoring.

Raw tables keep the source format (HL7 text, CSV strings, FHIR JSON); every row knows
where it came from. Loads are idempotent: the warehouse is rebuilt from scratch.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import duckdb
import pandas as pd

from ..config import Config
from ..io import RunPaths
from ..timeutil import Clock, to_utc


def extract_time(cfg: Config, scale: str) -> tuple[pd.Timestamp, str]:
    """The extract instant in UTC (local midnight of the extract date) and the hospital time zone."""
    tz = cfg.hospital["hospital"]["timezone"]
    clock = Clock.from_config(cfg.simulation, scale, tz)
    return to_utc(pd.Series([clock.extract_at]), tz).iloc[0], tz


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _q(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def connect(path: Path, threads: int = 4, memory_limit: str = "6GB") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(path))
    for s in (f"SET threads = {threads}", f"SET memory_limit = '{memory_limit}'", "SET TimeZone = 'UTC'"):
        con.execute(s).fetchall()
    return con


def ingest(cfg: Config, paths: RunPaths, warehouse: Path, log=print) -> pd.DataFrame:
    """Build the raw layer. Returns the load log (one row per raw table)."""
    pcfg = cfg.platform
    extract_utc, _ = extract_time(cfg, paths.scale)
    ex = f"TIMESTAMP '{extract_utc:%Y-%m-%d %H:%M:%S}'"
    integ = paths.integration
    warehouse.parent.mkdir(parents=True, exist_ok=True)
    for p in (warehouse, warehouse.with_suffix(".duckdb.wal")):
        p.unlink(missing_ok=True)
    con = connect(warehouse)

    def sql(q: str) -> list:
        return con.execute(q).fetchall()

    sql("CREATE SCHEMA raw")
    loads: list[dict] = []

    def done(table: str, kind: str, source: str, files: int = 1, verified: int | None = None) -> None:
        n = sql(f"SELECT count(*) FROM raw.{table}")[0][0]
        loads.append({"table": f"raw.{table}", "kind": kind, "source": source, "files": files,
                      "rows": int(n), "verified_files": verified})

    # HL7 v2 messages delivered to the platform -----------------------------------------
    sql(f"""
        CREATE TABLE raw.hl7_message AS
        SELECT m.message_id, m.channel, m.source AS sending_system, m.message_type,
               d.ack_utc AS loaded_utc, m.payload
        FROM read_parquet({_q(integ / 'messages' / '*.parquet')}) m
        JOIN read_parquet({_q(integ / 'deliveries.parquet')}) d USING (message_id, channel)
        WHERE d.destination = 'platform' AND d.status LIKE 'delivered%' AND d.ack_utc <= {ex}
        ORDER BY m.channel, m.message_id""")
    done("hl7_message", "hl7", "integration engine, platform link (MLLP)")

    # Engine monitoring: delivery log and error queue (no payloads). The delivery log is
    # the engine's own record; the planted-incident label is truth and is not loaded.
    sql(f"""
        CREATE TABLE raw.engine_delivery AS
        SELECT d.message_id, d.channel, d.destination, d.message_type, m.sent_utc, m.received_utc AS engine_received_utc,
               d.first_attempt_utc, d.ack_utc, d.attempts, d.first_ack_code, d.ack_code, d.backlog,
               d.status, d.redelivered_utc, d.claim_id
        FROM read_parquet({_q(integ / 'deliveries.parquet')}) d
        LEFT JOIN read_parquet({_q(integ / 'messages' / '*.parquet')}) m USING (message_id, channel)
        ORDER BY d.channel, d.destination, d.message_id""")
    done("engine_delivery", "engine", "integration engine message log")
    sql(f"""CREATE TABLE raw.engine_error_queue AS
                    SELECT * FROM read_parquet({_q(integ / 'error_queue.parquet')}) ORDER BY error_id""")
    done("engine_error_queue", "engine", "integration engine error queue")

    # Batch files: verify each file against the engine's file log, then load it ----------
    files = pd.read_parquet(integ / "batch_files.parquet")
    files = files[(files["status"] == "delivered") & (files["picked_up_utc"] <= extract_utc)]
    landing = integ / "landing"
    files["path"] = [landing / i / f for i, f in zip(files["interface_id"], files["file_name"], strict=True)]
    files["present"] = [p.exists() for p in files["path"]]
    files["sha256_ok"] = [p.exists() and _sha256(p) == h for p, h in zip(files["path"], files["sha256"], strict=True)]
    con.register("files_v", files.drop(columns=["path"]))
    sql("CREATE TABLE raw.landing_file AS SELECT * FROM files_v ORDER BY interface_id, file_name")
    con.unregister("files_v")
    done("landing_file", "file", "engine file log, checked against the landing zone", len(files))
    for (iface, source, table), g in files[files["sha256_ok"]].groupby(["interface_id", "source", "table"]):
        name = f"file_{source}_{table}"
        lst = "[" + ", ".join(_q(p) for p in sorted(g["path"])) + "]"
        sql(f"""
            CREATE TABLE raw.{name} AS
            SELECT * EXCLUDE (filename), regexp_extract(filename, '[^/]+$') AS file_name
            FROM read_csv({lst}, header = true, all_varchar = true, union_by_name = true, filename = true)
            ORDER BY file_name""")
        done(name, "file", f"{iface} CSV over SFTP", len(g), int(g["sha256_ok"].sum()))
    bad = files[~files["sha256_ok"]]
    if len(bad):
        log(f"    {len(bad)} batch files missing or failing the SHA-256 check (not loaded)")

    # FHIR Bulk Data export --------------------------------------------------------------
    fhir = integ / "fhir"
    parts = []
    for rtype in pcfg["fhir_types"]:
        f = fhir / f"{rtype}.ndjson.gz"
        parts.append(f"""SELECT '{rtype}' AS resource_type, json ->> '$.id' AS id, json AS resource
                         FROM read_ndjson_objects({_q(f)}, compression = 'gzip')""")
    sql("CREATE TABLE raw.fhir_resource AS " + " UNION ALL ".join(parts) + " ORDER BY resource_type, id")
    done("fhir_resource", "fhir", "FHIR Bulk Data export (system level)", len(parts))
    sql(f"""CREATE TABLE raw.fhir_export AS
                    SELECT * FROM read_json({_q(fhir / 'export.json')}, maximum_object_size = 1048576)""")

    # Database extracts and reference data ----------------------------------------------
    for e in pcfg["database_extracts"]:
        name = f"db_{e['system']}_{e['table']}"
        sql(f"CREATE TABLE raw.{name} AS SELECT * FROM read_parquet({_q(paths.source(e['system']) / (e['table'] + '.parquet'))})")
        done(name, "database", f"{e['system']} database, full extract at the extract date")
    for t in pcfg["reference_data"]:
        sql(f"CREATE TABLE raw.ref_{t} AS SELECT * FROM read_parquet({_q(paths.base / 'world' / (t + '.parquet'))})")
        done(f"ref_{t}", "reference", "master data")

    log_df = pd.DataFrame(loads)
    log_df["loaded_at_extract_utc"] = extract_utc
    con.register("log_v", log_df)
    sql("CREATE TABLE raw.load_log AS SELECT * FROM log_v")
    con.unregister("log_v")
    con.close()
    return log_df
