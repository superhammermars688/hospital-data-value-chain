"""Website export (L7): the JSON files behind every page of web/.

The website has no server and computes nothing: it renders these files at build time.
Each file is built here from the run's reports, tables and warehouse, rounded for
display, and written compactly in a fixed order so that two runs give the same bytes.
"""

from __future__ import annotations

import json
import math
import warnings
from collections.abc import Callable
from datetime import date, datetime
from itertools import combinations
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from .. import SYNTHETIC_NOTICE, __version__
from ..config import Config
from ..io import RunPaths
from ..pipeline import messages_sha256
from .anatomy import export_anatomy
from .cohorts import counts, export_cohorts
from .docs import export_docs
from .tableau_operations import SHORT, TIGHT
from .tableau_operations import facts as bed_facts
from .tableau_operations import tables as bed_tables

FILES = ("site", "cohorts", "journeys", "integration", "platform", "cost", "decisions", "methods")
SIZE_BUDGET_MB = 15.0

CC_GROUPS = {"01": "Normal wards", "02": "Intensive care", "04": "Theatre", "05": "Anaesthesia",
             "06": "Delivery suite", "07": "Cardiac diagnostics", "08": "Endoscopy", "09": "Radiology",
             "10": "Laboratory", "11": "Other diagnostics", "12": "Therapy", "13": "Emergency department"}
COST_TYPES = {"1": "Physicians", "2": "Nursing", "3": "Medical-technical staff", "4a": "Drugs", "4b": "Drugs",
              "5": "Implants and materials", "6a": "Implants and materials", "6b": "Implants and materials",
              "6c": "Purchased services", "7": "Medical infrastructure", "8": "Non-medical infrastructure",
              "dep": "Depreciation"}
COST_TYPE_ORDER = ["Physicians", "Nursing", "Medical-technical staff", "Drugs", "Implants and materials",
                   "Purchased services", "Medical infrastructure", "Non-medical infrastructure", "Depreciation"]
CASE_TYPES = {"inpatient": "Inpatient stays", "day case": "Day cases", "emergency": "Emergency visits",
              "outpatient": "Clinic visits"}


# ----------------------------------------------------------------------------- helpers

def clean(x):
    """JSON-ready values: plain Python types, floats to six significant digits, NaN as null."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [clean(v) for v in x]
    if isinstance(x, np.ndarray):
        return [clean(v) for v in x.tolist()]
    if isinstance(x, bool | np.bool_):
        return bool(x)
    if isinstance(x, int | np.integer):
        return int(x)
    if isinstance(x, float | np.floating):
        x = float(x)
        if math.isnan(x) or math.isinf(x):
            return None
        if abs(x) >= 1e5:
            return round(x, 2)
        return float(f"{x:.6g}")
    if x is pd.NaT or x is None:
        return None
    if isinstance(x, pd.Timestamp | datetime):
        return x.isoformat(timespec="seconds") if (x.hour or x.minute or x.second) else x.date().isoformat()
    if isinstance(x, date):
        return x.isoformat()
    if x is pd.NA:
        return None
    return x


def pct(x: float, d: int = 1) -> str:
    """A share as a percentage for display, with a true minus sign (U+2212)."""
    return f"{100 * x:.{d}f}%".replace("-", "\u2212")


def points(x: float, d: int = 1) -> str:
    """A difference of shares in percentage points for display, with its sign."""
    return f"{100 * x:+.{d}f}".replace("-", "\u2212")


def small_cell(cfg: Config) -> int:
    """The smallest count of cases the website shows (D-059; config/decision.yaml)."""
    return int(cfg.decision["indicators"]["small_cell"])


def hide_small(v, k: int):
    """A count of cases under k is not shown (None); zero and larger counts stay."""
    return None if isinstance(v, (int, float)) and 0 < v < k else v


def s4_shares(s4: dict) -> dict:
    """The S4 check with recall and precision taken from their counts: a share that was cut to four
    decimals before can round the wrong way when one decimal of a per cent is shown."""
    return {**s4, "recall": s4["detected"] / s4["observable"], "precision": s4["true_findings"] / s4["findings"]}


def records(df: pd.DataFrame, cols: list[str] | None = None) -> list[dict]:
    df = df if cols is None else df[cols]
    return [clean(r) for r in df.to_dict(orient="records")]


def write(obj: dict, path: Path) -> int:
    payload = {"notice": SYNTHETIC_NOTICE, "version": __version__, **obj}
    text = json.dumps(clean(payload), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def _report(paths: RunPaths, name: str) -> dict:
    return json.loads((paths.reports / f"{name}.json").read_text(encoding="utf-8"))


def _pq(path: Path, cols: list[str] | None = None) -> pd.DataFrame:
    return pd.read_parquet(path, columns=cols)


# ----------------------------------------------------------------------------- site

def site(cfg: Config, paths: RunPaths, rep: dict[str, dict], con) -> dict:
    h = cfg.hospital
    ward_beds = sum(c.get("beds") or 0 for c in h["cost_centres"] if c["kind"] == "ward")
    icu_beds = sum(c.get("beds") or 0 for c in h["cost_centres"] if c["kind"] == "icu")
    res = h["resources"]
    t = paths.truth
    run = json.loads((t / "run.json").read_text(encoding="utf-8"))["run"]
    a0, a1 = pd.Timestamp(run["analysis_start"]), pd.Timestamp(run["analysis_end"])
    ev = _pq(t / "event_log.parquet", ["time"])["time"]
    events = int(((ev >= a0) & (ev < a1)).sum())
    persons = len(_pq(t / "persons.parquet", ["person_id"]))
    manifest = json.loads((paths.base / "manifest.json").read_text(encoding="utf-8"))
    ind = {x["indicator"]: x["value"] for x in rep["decision"]["d1_d2"]["indicators"]}
    act = {x["driver"]: x["actual"] for x in rep["decision"]["d1_d2"]["activity_plan"]}

    val, itg, plat, cost, dec = (rep[k] for k in ("validation", "integration", "platform", "costing", "decision"))
    targets = val["targets"]
    in_band = sum(1 for x in targets if x.get("pass", x.get("in_band")))
    systems = json.loads((paths.sources / "systems.json").read_text(encoding="utf-8"))["systems"]
    sys_tables = sum(len(x["tables"]) for x in systems.values())
    sys_records = sum(sum(x["tables"].values()) for x in systems.values())
    defects = val["indicators"]["defects"]
    fhir = itg["fhir"]
    # Strict validation of every message (`hdvc validate-hl7`) if it was run on these messages,
    # else the sample of `run`.
    strict_file = paths.reports / "hl7_strict.json"
    strict = json.loads(strict_file.read_text(encoding="utf-8")) if strict_file.exists() else {}
    if strict and strict.get("messages_sha256") != messages_sha256(paths.integration):
        warnings.warn("hl7_strict.json was computed on other messages than this run's; showing the sample",
                      stacklevel=1)
        strict = {}
    if strict:
        hl7_checked, hl7_invalid, hl7_scope = strict["messages"], strict["invalid"], "all"
    else:
        hl7_checked = sum(v["checked"] for v in itg["strict_sample"].values())
        hl7_invalid = sum(v["invalid"] for v in itg["strict_sample"].values())
        hl7_scope = "sample"
    messages = int(sum(x["messages"] for x in itg["volumes"]))
    s4 = s4_shares(plat["evaluation"]["s4"])
    s5 = cost["s5"]
    s6 = dec["s6"]
    ledger = next(x["amount"] for x in cost["reconciliation"] if x["line_no"] == 1)
    diff = max(abs(x["amount"]) for x in cost["reconciliation"] if x["line_no"] == 8)
    metrics = len(cfg_metrics(cfg))
    checks = itg["checks"]

    layers = {
        "L1": {"persons": persons, "events": events, "inpatient_stays": int(ind["inpatient_discharges"]),
               "day_cases": int(act["day_cases"]), "ed_visits": int(ind["emergency_visits"]),
               "outpatient_visits": int(act["clinic_visits"]), "births": int(act["deliveries"]),
               "employees": int(val["indicators"]["employees"]), "fte": val["indicators"]["fte"],
               "calibration_in_band": in_band, "calibration_targets": len(targets)},
        "L2": {"systems": len(systems), "tables": sys_tables, "records": sys_records,
               "defect_kinds": len(defects), "defects": int(sum(v["count"] for v in defects.values()))},
        "L3": {"interfaces": int(con.execute("select count(distinct interface_id) from itf").fetchone()[0]),
               "messages": messages,
               # every delivery attempt chain: delivered, delivered after the error queue, still rejected
               "deliveries": int(sum(itg["deliveries"].values())),
               "fhir_resources": int(sum(v["resources"] for v in fhir.values())),
               "fhir_invalid": int(sum(v["invalid"] for v in fhir.values())),
               "hl7_checked": int(hl7_checked), "hl7_invalid": int(hl7_invalid), "hl7_scope": hl7_scope,
               "checks_passed": sum(1 for c in checks if c.get("pass")), "checks": len(checks),
               "latency_p50_s": itg["latency"]["p50_s"], "latency_p95_s": itg["latency"]["p95_s"]},
        "L4": {"raw_tables": plat["raw_tables"], "raw_rows": plat["raw_rows"],
               "models": plat["dbt"]["by_type"]["model"], "tests": plat["dbt"]["by_type"]["test"],
               "recall": s4["recall"], "precision": s4["precision"],
               "bi_tables": len(plat["bi_export"]["tables"]), "bi_rows": plat["bi_export"]["rows"]},
        "L5": {"ledger": ledger, "difference": diff, "methods": s5["methods"], "drg_cases": cost["drg"]["cases"],
               "cost_full": cost["drg"]["cost_full"], "disease_groups": cost["disease"]["groups"],
               "disease_groups_half": cost["disease"]["half_of_cost"]},
        "L6": {"metrics": metrics, "questions": 8, "estimate": s6["estimate"], "ci_low": s6["ci_low"],
               "ci_high": s6["ci_high"], "true_effect": s6["true_effect"]},
        "L7": {"files": len(FILES), "megabytes": 0.0},
    }
    criteria = [
        {"id": "S2", "title": "A plausible hospital",
         "test": "Key indicators inside the target bands of the calibration register",
         "result": f"{in_band} of {len(targets)} targets in band", "pass": in_band == len(targets)},
        {"id": "S3", "title": "Valid messages",
         "test": "Every HL7 v2 message parses and passes strict validation; every FHIR resource validates against R4",
         "result": f"All {messages:,} messages parse; "
                   + (f"{hl7_invalid} of {hl7_checked:,} HL7 messages invalid under strict validation"
                      if hl7_scope == "all" else
                      f"strict validation of a sample: {hl7_invalid} of {hl7_checked:,} HL7 messages invalid")
                   + f"; {layers['L3']['fhir_invalid']} of {layers['L3']['fhir_resources']:,} FHIR resources invalid",
         "pass": layers["L3"]["hl7_invalid"] == 0 and layers["L3"]["fhir_invalid"] == 0},
        {"id": "S4", "title": "Planted defects found",
         "test": f"Recall ≥ {s4['target_recall']:.2f} and precision ≥ {s4['target_precision']:.2f} on the data errors planted in the source systems",
         "result": f"Recall {s4['recall']:.3f}, precision {s4['precision']:.3f}", "pass": bool(s4["pass"])},
        {"id": "S5", "title": "No euro lost",
         "test": "The ledger equals the cost of the cases plus unused capacity plus cost that belongs to no case, for every costing method",
         "result": f"Largest difference €{diff:,.2f} over {s5['methods']} methods", "pass": bool(s5["pass"])},
        {"id": "S6", "title": "Hidden effect recovered",
         "test": "The planted effect of the appointment reminders lies in the 95% interval of the estimate",
         "result": f"Missed appointments: true {points(s6['true_effect'])}, estimate {points(s6['estimate'])} "
                   f"percentage points (95% interval {points(s6['ci_low'])} to {points(s6['ci_high'])})",
         "pass": bool(s6["pass"])},
    ]
    return {
        "scale": paths.scale,
        "manifest": manifest["combined_sha256"][:12],
        "period": {"simulation_start": run["start"], "analysis_start": run["analysis_start"],
                   "analysis_end": run["analysis_end"], "extract_at": run["extract_at"],
                   "year": run["analysis_start"][:4]},
        "hospital": {"name": h["hospital"]["name"], "short_name": h["hospital"]["short_name"],
                     "country": h["hospital"]["country"], "timezone": h["hospital"]["timezone"],
                     "beds": ward_beds + icu_beds, "ward_beds": ward_beds, "icu_beds": icu_beds,
                     "wards": sum(1 for c in h["cost_centres"] if c["kind"] == "ward"),
                     "departments": len(h["departments"]), "or_rooms": res["or_rooms"],
                     "ed_cubicles": res["ed_cubicles"], "delivery_rooms": res["delivery_rooms"]},
        "layers": layers,
        "criteria": criteria,
    }


def cfg_metrics(cfg: Config) -> list[dict]:
    import yaml
    return yaml.safe_load((cfg.root / "bi" / "metrics.yaml").read_text(encoding="utf-8"))["metrics"]


def journeys(paths: RunPaths, rep: dict[str, dict]) -> dict:
    """The patients page (L1, L2): the calibration of the simulation (S2), the source systems and
    the defects planted in their data. The disease groups it shows are in cohorts.json (D-059:
    groups, not people)."""
    systems = json.loads((paths.sources / "systems.json").read_text(encoding="utf-8"))["systems"]
    return {"calibration": rep["validation"]["targets"],
            "systems": [{"id": k, "label": v["label"], "tables": v["tables"]} for k, v in systems.items()],
            "defects": [{"kind": k, **v} for k, v in rep["validation"]["indicators"]["defects"].items()]}


# ----------------------------------------------------------------------------- integration (L3)

SYSTEM_NAMES = {
    "pas": "Patient administration", "epr": "Patient record (EPR)", "cpoe": "Order entry", "lis": "Laboratory",
    "ris": "Radiology and PACS", "pharmacy": "Pharmacy", "theatre": "Operating theatre", "nursing": "Nursing",
    "materials": "Materials", "coding": "Coding and billing", "hr": "HR and payroll", "erp": "Finance ledger (ERP)",
    "facilities": "Facilities and energy", "engine": "Integration engine", "platform": "Data platform",
    "referrer": "Referrer portal", "insurer": "Insurer gateway",
}


# The prefix of a message id names the system that sent it (integration/messages.py).
MESSAGE_PREFIX = {"PAS": "pas", "CPOE": "cpoe", "LIS": "lis", "RIS": "ris", "PHA": "pharmacy", "EPR": "epr",
                  "OR": "theatre", "BIL": "coding"}


def links(paths: RunPaths, con) -> list[dict]:
    """Deliveries per sending system, channel and destination, over the whole simulated period."""
    d = con.execute("""select channel, regexp_extract(message_id, '^[A-Z]+') as prefix, destination,
                              count(*) as deliveries
                       from read_parquet(?) group by all order by all""",
                    [str(paths.integration / "deliveries.parquet")]).df()
    unknown = set(d["prefix"]) - set(MESSAGE_PREFIX)
    if unknown:
        raise ValueError(f"message id prefixes without a system: {sorted(unknown)}")
    d["source"] = d["prefix"].map(MESSAGE_PREFIX)
    return records(d, ["channel", "source", "destination", "deliveries"])


def integration(cfg: Config, paths: RunPaths, rep: dict[str, dict], con) -> dict:
    itg = rep["integration"]
    tz = cfg.hospital["hospital"]["timezone"]
    itf = con.execute("select * from itf order by interface_id, destination").df()
    flows = records(itf, ["interface_id", "name", "kind", "source", "destination", "protocol", "content",
                          "ihe_profile", "messages", "filtered", "delivered", "rejected", "retried",
                          "latency_p50_s", "latency_p95_s", "files", "records"])
    start, end = rep["costing"]["period"]
    daily = con.execute(f"""
        with d as (
            select cast(timezone(?, timezone('UTC', first_attempt_utc)) as date) as day, message_id, attempts,
                   status, latency_s
            from read_parquet(?))
        select day, count(distinct message_id) as messages, count(*) as deliveries,
               sum(case when attempts > 1 then 1 else 0 end) as retried,
               sum(case when status = 'rejected' then 1 else 0 end) as rejected,
               quantile_cont(latency_s, 0.5) as latency_p50_s, quantile_cont(latency_s, 0.95) as latency_p95_s,
               max(latency_s) as latency_max_s
        from d where day >= date '{start}' and day < date '{end}'
        group by day order by day""", [tz, str(paths.integration / "deliveries.parquet")]).df()
    eq = pd.DataFrame(itg["error_queue"])
    return {
        "systems": [{"id": k, "name": v} for k, v in SYSTEM_NAMES.items()],
        "flows": flows,
        "links": links(paths, con),
        "volumes": itg["volumes"],
        "daily": records(daily),
        "incidents": itg["incidents"],
        "platform_incidents": rep["platform"]["evaluation"]["incidents"],
        "error_queue": records(eq),
        "deliveries": itg["deliveries"],
        "latency": itg["latency"],
        "checks": itg["checks"],
        "strict_sample": [{"key": k, **v} for k, v in itg["strict_sample"].items()],
        "fhir": [{"resource": k, "resources": v["resources"], "invalid": v["invalid"]} for k, v in itg["fhir"].items()],
        "batch": itg["batch"],
        "anatomy": export_anatomy(paths, con),
    }


# ----------------------------------------------------------------------------- platform (L4)

LAYER_ORDER = [("raw", "Raw", "Everything as received: messages, files, extracts"),
               ("staging", "Staging", "Parsed, typed, time zones and codes harmonised"),
               ("vault", "Patient index", "Cross-references and the master patient index"),
               ("quality", "Quality", "Data-quality findings and the rule monitor"),
               ("core", "Core", "One clean, pseudonymised model of the hospital"),
               ("costing", "Costing", "The full-cost model (L5)"),
               ("marts", "Marts", "Star schema and marts for BI and the decision layer")]


# Field of the patient index -> its key in the export (named for the field, not its value).
EMPI_FIELDS = {"insurance_no": "insurance", "birth_date": "birth", "sex": "sex", "region": "region",
               "insurer": "insurer"}


def empi_patterns(paths: RunPaths, con, k: int) -> list[dict]:
    """The candidate pairs of the patient index by agreement pattern: how the five fields
    compare, the weight and decision that pattern gets, the pairs that show it and how many of
    them are records of the same person in the simulation. No pair is shown, only patterns
    (D-059): a pattern of fewer than k pairs joins the other small patterns of its decision,
    and a count of true duplicates under k is not shown."""
    defects = str(paths.truth / "defects.parquet")
    dup = con.execute(r"""
        select truth_ref, record_key as mrn from read_parquet(?) where defect_type = 'duplicate_patient'
        union
        select truth_ref, regexp_extract(detail, 'duplicate of (\S+?);', 1) from read_parquet(?)
        where defect_type = 'duplicate_patient'""", [defects, defects]).df()
    truth = {frozenset(p) for _, g in dup.groupby("truth_ref") for p in combinations(sorted(g["mrn"]), 2)}
    levels = [f"{f}_level" for f in EMPI_FIELDS]
    pairs = con.execute(f"""select mrn_a, mrn_b, {", ".join(levels)}, weight, match_probability, decision
                            from vault.empi_pair""").df()
    pairs["same_person"] = [frozenset((a, b)) in truth for a, b in zip(pairs["mrn_a"], pairs["mrn_b"], strict=True)]
    g = (pairs.groupby([*levels, "decision"], dropna=False)
         .agg(pairs=("mrn_a", "size"), same_person=("same_person", "sum"), weight=("weight", "mean"),
              probability=("match_probability", "mean"))
         .reset_index().sort_values(["weight", "pairs"], ascending=[False, False]))
    out = []
    for decision, sub in g.groupby("decision", sort=False):
        big, small = sub[sub["pairs"] >= k], sub[sub["pairs"] < k]
        while len(small) and small["pairs"].sum() < k and len(big):  # the smallest pattern joins them
            last = big["pairs"].idxmin()
            small, big = pd.concat([small, big.loc[[last]]]), big.drop(last)
        for r in big.itertuples():
            out.append({"fields": {key: getattr(r, f"{f}_level") for f, key in EMPI_FIELDS.items()},
                        "decision": decision,
                        "pairs": int(r.pairs), "same_person": int(r.same_person), "weight": float(r.weight),
                        "probability": float(r.probability)})
        if len(small):
            n = int(small["pairs"].sum())
            if n < k:
                raise ValueError(f"{decision}: {n} pairs in all, fewer than {k}")
            out.append({"fields": None, "patterns": len(small), "decision": decision, "pairs": n,
                        "same_person": int(small["same_person"].sum()), "weight": None, "probability": None})
    for row in out:
        if 0 < row["same_person"] < k:
            row["same_person"] = None
    return sorted(out, key=lambda r: (r["fields"] is None, -(r["weight"] or 0), r["decision"]))


def platform(cfg: Config, paths: RunPaths, rep: dict[str, dict], con) -> dict:
    plat = rep["platform"]
    formulas = {r["id"]: r["formula"] for r in cfg.platform["rules"]}
    ev = plat["evaluation"]
    # The raw layer counts the data it received, as the platform report does; its two
    # bookkeeping tables (the landing-file register and the load log) are left out.
    tables = con.execute("""select table_schema, table_name from information_schema.tables
                            where table_type = 'BASE TABLE'
                              and not (table_schema = 'raw' and table_name in ('landing_file', 'load_log'))
                            order by 1, 2""").fetchall()
    rows: dict[str, int] = {}
    for schema, name in tables:
        rows[schema] = rows.get(schema, 0) + con.execute(f'select count(*) from "{schema}"."{name}"').fetchone()[0]
    count = pd.Series([s for s, _ in tables]).value_counts().to_dict()
    lineage = json.loads((paths.platform / "lineage.json").read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in lineage["graph"]["nodes"]}
    layers = [{"key": k, "label": label, "what": what, "tables": int(count.get(k, 0)), "rows": int(rows.get(k, 0)),
               "models": sum(1 for n in nodes.values() if n.get("layer") == k and n.get("type") == "model")}
              for k, label, what in LAYER_ORDER]

    # Model-level lineage of the case cost: every model fct_case_cost depends on.
    parents: dict[str, list[str]] = {}
    for a, b in lineage["graph"]["edges"]:
        parents.setdefault(b, []).append(a)
    target = next(i for i, n in nodes.items() if n["name"] == "fct_case_cost")
    seen, todo = {target}, [target]
    while todo:
        for p in parents.get(todo.pop(), []):
            if p not in seen:
                seen.add(p)
                todo.append(p)
    lin_nodes = sorted(({"id": nodes[i]["name"], "layer": nodes[i].get("layer"), "type": nodes[i].get("type")}
                        for i in seen if i in nodes), key=lambda n: (n["layer"] or "", n["id"]))
    lin_edges = sorted({(nodes[a]["name"], nodes[b]["name"]) for a, b in lineage["graph"]["edges"]
                        if a in seen and b in seen and a in nodes and b in nodes})

    # Data-quality checks over the year, one row per check.
    dq = con.execute("""
        select check_id, any_value(kahn_category) as category, any_value(entity) as entity,
               any_value(rule) as rule, string_agg(distinct source_system, ', ' order by source_system) as systems,
               sum(records) as records, sum(findings) as findings, sum(handled) as handled,
               sum(needs_action) as needs_action
        from marts.mart_dq_scorecard group by check_id order by check_id""").df()

    patterns = empi_patterns(paths, con, small_cell(cfg))
    params = pd.DataFrame(plat["empi_parameters"])
    # The index compares the registered records: n(n - 1)/2 pairs are possible.
    n_reg = con.execute("select count(*) from staging.int_patient_record where registered").fetchone()[0]
    prior = con.execute("select any_value(prior_lambda) from vault.empi_parameter").fetchone()[0]
    return {
        "raw": {"tables": plat["raw_tables"], "rows": plat["raw_rows"]},
        "dbt": plat["dbt"],
        "layers": layers,
        "layer_edges": lineage["layers"],
        "lineage": {"target": "fct_case_cost", "nodes": lin_nodes, "edges": [list(e) for e in lin_edges],
                    "columns": lineage["columns"]},
        "s4": s4_shares(ev["s4"]),
        "defect_types": ev["defect_types"],
        "other_checks": ev.get("other_checks", []),
        "patient_index": {**ev["patient_index"], "records": n_reg, "possible_pairs": n_reg * (n_reg - 1) // 2,
                          "prior": float(prior)},
        "lab_linkage": {**ev["lab_linkage"],
                        "status": {s_: hide_small(n, small_cell(cfg)) for s_, n in ev["lab_linkage"]["status"].items()}},
        "empi_parameters": records(params, ["field", "level", "m", "u", "weight"]),
        "empi_patterns": patterns,
        "dq": records(dq),
        "scorecard": plat["scorecard"],
        "rules": [{**r, "formula": formulas.get(r["rule_id"])} for r in plat["rules"]],
        "rule_details": {k: v for k, v in ev["rules"].items() if k != "summary"},
        "incidents": ev["incidents"],
        "bi_export": {"tables": len(plat["bi_export"]["tables"]), "rows": plat["bi_export"]["rows"]},
        "costing_s5": plat["costing_s5"],
    }


# ----------------------------------------------------------------------------- full cost (L5)

def cost_page(cfg: Config, paths: RunPaths, rep: dict[str, dict], con) -> dict:
    cost = rep["costing"]
    flows = con.execute("""
        select c.cost_type_group, coalesce(d.cost_centre_group, 'clinic') as cc_group, f.case_type,
               sum(c.amount) as amount
        from costing.cost_case c
        join marts.dim_cost_centre d on d.cost_centre = c.cost_centre and d.is_current
        -- an emergency visit that led to a stay belongs to the stay's case (fct_case_cost)
        left join marts.fct_encounter l on l.ed_encounter_key = c.encounter_key
        join marts.fct_case_cost f on f.encounter_key = coalesce(l.encounter_key, c.encounter_key)
        group by all order by all""").df()
    attributable = con.execute("select sum(cost_full) from marts.fct_case_cost").fetchone()[0]
    if abs(flows["amount"].sum() - attributable) > 1:
        raise ValueError(f"cost flows {flows['amount'].sum():,.2f} do not add up to the case costs {attributable:,.2f}")
    flows["cost_type"] = flows["cost_type_group"].map(COST_TYPES)
    flows["centre"] = flows["cc_group"].map(CC_GROUPS).fillna("Outpatient clinics")
    flows["object"] = flows["case_type"].map(CASE_TYPES)
    a = flows.groupby(["cost_type", "centre"], as_index=False)["amount"].sum()
    b = flows.groupby(["centre", "object"], as_index=False)["amount"].sum()
    centre_order = [CC_GROUPS[k] for k in sorted(CC_GROUPS)] + ["Outpatient clinics"]
    centres = [c for c in centre_order if c in set(b["centre"])]
    sankey = {
        "nodes": ([{"name": n, "stage": 0} for n in COST_TYPE_ORDER if n in set(a["cost_type"])]
                  + [{"name": n, "stage": 1} for n in centres]
                  + [{"name": n, "stage": 2} for n in CASE_TYPES.values() if n in set(b["object"])]),
        "links": ([{"source": r.cost_type, "target": r.centre, "value": r.amount} for r in a.itertuples()]
                  + [{"source": r.centre, "target": r.object, "value": r.amount} for r in b.itertuples()]),
        "total": float(flows["amount"].sum()),
    }
    by_type = flows.groupby("cost_type", as_index=False)["amount"].sum()
    names = pd.Series({c["code"]: c["name"] for c in cfg.hospital["cost_centres"]})
    alloc = pd.DataFrame(cost["allocation"]["by_cost_centre"])
    alloc["name"] = alloc["cost_centre_code"].map(names)
    cap = pd.DataFrame(cost["capacity"])
    drg_cost = con.execute("""select c.drg, c.drg_label, d.disease, d.complications, c.partition, c.relative_weight,
                                     c.cases, c.mean_los_days, c.cost_inek, c.cost_full
                              from marts.mart_drg_cost c join marts.dim_drg d using (drg) order by c.drg""").df()
    disease = con.execute("""select base_drg, disease, mdc_label, cost_rank, cases, mean_los_days, cost_full, cost_share,
                                    cumulative_share, mean_cost_full, cost_q1, cost_median, cost_q3
                             from marts.mart_disease_cost order by cost_rank""").df()
    area = con.execute("""select base_drg, disease, area_order, area, mean_cost_full, share_of_case
                          from marts.mart_disease_cost_area order by cost_rank, area_order""").df()
    level = con.execute("""select base_drg, disease, level_order, complications, cases, mean_los_days, mean_cost_full
                           from marts.mart_disease_cost_level order by cost_rank, level_order""").df()
    matrix = pd.DataFrame(cost["matrix"])
    matrix["cost_centre_label"] = matrix["cost_centre_group"].map(CC_GROUPS)
    k = small_cell(cfg)  # DRGs of fewer cases are counted, not shown (D-059)
    return {
        "period": cost["period"],
        "s5": cost["s5"],
        "reconciliation": cost["reconciliation"],
        "sankey": sankey,
        "by_cost_type": records(by_type),
        "allocation": {**{k: v for k, v in cost["allocation"].items() if k != "by_cost_centre"},
                       "by_cost_centre": records(alloc)},
        "matrix": records(matrix),
        "cost_type_groups": cfg.costing["cost_type_groups"],
        "cc_groups": CC_GROUPS,
        "cases": cost["cases"],
        "drg": cost["drg"],
        "drg_partitions": cost["drg_partitions"],
        "disease": {"groups": cost["disease"]["groups"], "half_of_cost": cost["disease"]["half_of_cost"],
                    "rows": records(disease), "areas": records(area), "levels": records(level)},
        "drg_per_diem_off_20pct": cost["drg_per_diem_off_20pct"],
        "drgs": records(drg_cost[drg_cost["cases"] >= k]),
        "drgs_small": {"drgs": int((drg_cost["cases"] < k).sum()), "cases": int(drg_cost.loc[drg_cost["cases"] < k, "cases"].sum()),
                       "min_cases": k},
        "capacity": records(cap),
        "personnel": {k: v for k, v in cost["personnel"].items() if k != "physicians"},
        "physicians": cost["personnel"]["physicians"],
        "energy": cost["energy"],
        "reference_unit_costs": cost["reference_unit_costs"],
    }


# ----------------------------------------------------------------------------- decisions (L6)

def decisions(cfg: Config, paths: RunPaths, rep: dict[str, dict], con) -> dict:
    dec, scen = rep["decision"], rep["scenarios"]
    d = paths.base / "decision"
    backtest = _pq(d / "forecast_backtest.parquet")
    evaluation = _pq(d / "forecast_evaluation.parquet")
    front = _pq(d / "tradeoff_front.parquet").sort_values(["cost", "wait"])
    panel = _pq(d / "causal_panel.parquet")
    monthly = panel.assign(group=np.where(panel["treated"] == 1, "reminders", "comparison")).groupby(
        ["group", "period"], as_index=False).agg(appointments=("appointments", "sum"), missed=("missed", "sum"))
    monthly["missed_rate"] = monthly["missed"] / monthly["appointments"]
    # Process mining (D7): steps, variants and deviations of fewer than k cases are left out (D-059).
    k = small_cell(cfg)
    dfg = _pq(d / "process_dfg.parquet")
    dfg = dfg[dfg["cases"] >= k]
    variants = _pq(d / "process_variants.parquet")
    variants = variants[(variants["rank"] <= 8) & (variants["cases"] >= k)]
    deviations = _pq(d / "process_deviations.parquet")
    deviations = deviations[deviations["cases"] >= k]
    conformance = [{c: hide_small(v, k) if c in ("wrong_start", "wrong_end", "deviating_steps") else v
                    for c, v in row.items()} for row in dec["d7"]["conformance"]]
    schedule = _pq(d / "theatre_schedule.parquet")
    beds = _pq(d / "theatre_bed_profile.parquet")
    kpi = con.execute("""select period, indicator, indicator_name, unit, value from marts.mart_kpi_month
                         where period_type = 'month' and department = 'ALL' order by indicator, period""").df()
    # When and where the beds run short, counted as the Tableau dashboard counts it (D-065).
    bed_data = bed_tables(con, paths)
    beds_short, nights = bed_facts(con, bed_data), pd.DataFrame(bed_data["beds_by_month.csv"][1], columns=["department", "month", "used", "beds"])
    by_month = nights.set_index(["department", "month"]).eval("used / beds").unstack("month")
    year = nights.groupby("department")[["used", "beds"]].sum().eval("used / beds").sort_values(ascending=False)
    short = [{"month": f"{r.period:%B}", "share": r.value} for r in kpi[kpi["indicator"] == "bed_occupancy"].itertuples()
             if round(r.value, 2) >= SHORT]
    if [m["month"] for m in short] != beds_short["short_months"]:
        raise ValueError(f"the key figures and the dashboard disagree on the months short of beds: {short}")
    return {
        "d1": {"indicators": dec["d1_d2"]["indicators"], "by_department": dec["d1_d2"]["by_department"],
               "suppressed_cells": dec["d1_d2"]["suppressed_cells"], "cells": dec["d1_d2"]["cells"],
               "monthly": records(kpi), "metrics": len(cfg_metrics(cfg)),
               "beds": {"tight": TIGHT, "short": SHORT, "short_months": short,
                        "fullest": beds_short["fullest"], "tight_months": beds_short["tight_months"],
                        "by_department": [{"department": n, "year": year[n], "months": by_month.loc[n].tolist()} for n in year.index]}},
        "d2": {k: dec["d1_d2"][k] for k in ("budget", "budget_by_type", "budget_by_month",
                                            "largest_spending_variances", "activity_plan")},
        "d3": {**{k: dec["d3"][k] for k in ("series", "horizon_days", "origins", "training_from", "sarimax",
                                            "summary", "best_by_mase")},
               "backtest": records(backtest), "evaluation": records(evaluation)},
        "d4": {**{k: v for k, v in dec["d4"].items()}, "schedule": records(schedule), "beds": records(beds)},
        "d5": {**{k: v for k, v in dec["d5"].items() if k != "calibration"},
               "front": records(front)},
        "d6": {**dec["d6"], "monthly": records(monthly),
               "synthetic": records(_pq(d / "causal_synthetic_control.parquet")),
               "estimates": records(_pq(d / "causal_estimates.parquet")),
               "event_study": records(_pq(d / "causal_event_study.parquet"))},
        "d7": {**{key: v for key, v in dec["d7"].items() if key not in ("top_variants", "deviations", "conformance")},
               "conformance": conformance, "min_cases": k,
               "dfg": records(dfg), "variants": records(variants), "deviations": records(deviations)},
        "d8": {k: scen[k] for k in ("replications", "seeds", "scenarios", "summary", "d5_check")},
        "s6": dec["s6"],
    }


# ----------------------------------------------------------------------------- driver

def export_web(cfg: Config, paths: RunPaths, out: Path | None = None, log: Callable = print) -> dict:
    """Write web/data/*.json from a finished run (`hdvc run`, `hdvc scenarios`)."""
    out = out or cfg.root / "web" / "data"
    rep = {k: _report(paths, k) for k in ("validation", "integration", "platform", "costing", "decision",
                                           "scenarios")}
    con = duckdb.connect(str(paths.platform / "warehouse.duckdb"), read_only=True)
    con.register("itf", pd.read_parquet(paths.integration / "interfaces.parquet"))
    try:
        built = {"cohorts": export_cohorts(cfg, paths, con), "journeys": journeys(paths, rep)}
        built["integration"] = integration(cfg, paths, rep, con)
        built["platform"] = platform(cfg, paths, rep, con)
        built["cost"] = cost_page(cfg, paths, rep, con)
        built["decisions"] = decisions(cfg, paths, rep, con)
        built["methods"] = export_docs(cfg.root)
        built["site"] = site(cfg, paths, rep, con)
    finally:
        con.close()
    # D-059: no published count of cases may fall under the small-cell threshold, on any page.
    k = small_cell(cfg)
    small = [(f"{name}{path}", c) for name, obj in built.items() for path, c in counts(obj) if 0 < c < k]
    if small:
        raise ValueError(f"website export would show counts of cases under {k}: {small[:10]}")
    sizes = {}
    for name in FILES:
        if name == "site":
            continue
        sizes[name] = write(built[name], out / f"{name}.json")
    # The site file reports the size of the whole export, itself included (two passes).
    for _ in range(2):
        built["site"]["layers"]["L7"]["megabytes"] = round((sum(sizes.values()) + sizes.get("site", 0)) / 1e6, 2)
        sizes["site"] = write(built["site"], out / "site.json")
    total = sum(sizes.values()) / 1e6
    for name in FILES:
        log(f"    {name}.json: {sizes[name] / 1e3:,.0f} kB")
    log(f"    total {total:.2f} MB (budget {SIZE_BUDGET_MB:.0f} MB) -> {out}")
    if total > SIZE_BUDGET_MB:
        raise ValueError(f"website export is {total:.1f} MB, over the budget of {SIZE_BUDGET_MB} MB")
    return {"files": sizes, "megabytes": total}
