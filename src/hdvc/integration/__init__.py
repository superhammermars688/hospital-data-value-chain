"""Layer L3: system interaction and integration.

The source systems (L2) talk to each other through an integration engine, as in a
real hospital: HL7 v2.5.1 messages over MLLP inside the hospital, FHIR R4 claims to
the insurers, scheduled batch files to the data platform, and a FHIR R4 Bulk Data
export at the edge. L3 reads only what the source systems hold at the extract date,
the configuration and the clock; it never reads the simulation truth.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams, lognormal_from_median
from ..timeutil import Clock, to_utc
from . import fhir
from .batch import batch_transfers
from .engine import EngineResult, _windows, run_engine
from .messages import assemble, build_all, claim_messages, lab_results


@dataclass
class Integration:
    engine: EngineResult
    batch_files: pd.DataFrame
    catalogue: pd.DataFrame
    resources: dict[str, list[dict]]     # empty when the export was streamed to disk
    fhir_validation: dict
    transaction_time: str
    timings: dict = field(default_factory=dict)


def run_integration(cfg: Config, sources: dict, clock: Clock, log=print, fhir_out: Path | None = None,
                    landing_out: Path | None = None) -> Integration:
    """Run layer L3. With `fhir_out` the FHIR export is streamed to that folder (full
    runs); without it the resources stay in memory (`Integration.resources`)."""
    t0 = time.time()
    tz = clock.timezone
    streams = Streams(cfg.simulation["seed"])
    start_utc, extract_utc = to_utc(pd.Series([clock.start, clock.extract_at]), tz)
    timings = {}

    log("  building HL7 v2.5.1 messages")
    parts = build_all(sources, cfg, tz, streams, log=log)
    msgs = assemble(parts, cfg, tz, streams, start_utc, extract_utc)
    claims = fhir.claims(sources, tz)
    cmsgs = claim_messages(claims, cfg, tz, streams, start_utc, extract_utc)
    msgs = pd.concat([msgs.assign(claim_id=None), cmsgs], ignore_index=True)
    msgs = msgs.sort_values(["sent_utc", "message_id"], kind="stable").reset_index(drop=True)
    timings["messages_s"] = round(time.time() - t0, 1)

    log(f"  integration engine: {len(msgs):,} messages")
    t1 = time.time()
    c = sources["coding"]["claims"]
    rejects = set(c.loc[c["status"] == "rejected", "claim_id"])
    eng = run_engine(msgs, cfg, tz, streams, extract_utc, sources["pharmacy"]["stations"], rejects, log=log)
    batch = batch_transfers(cfg, sources, tz, streams, extract_utc, _windows(cfg, tz), landing=landing_out)
    log(f"    batch transfers: {len(batch):,} files, {int(batch['records'].sum()):,} records")
    timings["engine_s"] = round(time.time() - t1, 1)

    log("  FHIR R4 resources and bulk export")
    t2 = time.time()
    lab = lab_results(sources)
    builders = {
        "Organization": lambda: fhir.organizations(cfg), "Patient": lambda: fhir.patients(sources),
        "Coverage": lambda: fhir.coverages(sources), "Encounter": lambda: fhir.encounters(sources, tz),
        "Condition": lambda: fhir.conditions(sources, cfg, tz), "Procedure": lambda: fhir.procedures(sources, cfg, tz),
        "ServiceRequest": lambda: fhir.service_requests(sources, cfg, tz, lab),
        "Observation": lambda: fhir.observations(sources, cfg, lab),
        "MedicationDispense": lambda: fhir.medication_dispenses(sources),
        "ChargeItem": lambda: fhir.charge_items(sources, cfg, tz, lab), "Claim": lambda: claims,
        "ClaimResponse": lambda: _claim_responses(claims, eng.deliveries, cfg, tz, streams, extract_utc)}
    validator = fhir.FhirValidator(cfg.root)
    resources: dict[str, list[dict]] = {}
    checks = {}
    for rtype in fhir.EXPORT_TYPES:
        # One type at a time: built, validated and (with `fhir_out`) streamed to disk.
        checks[rtype], kept = fhir.export_type(rtype, builders[rtype](), validator, fhir_out)
        if fhir_out is None:
            resources[rtype] = kept
    outcomes = [fhir.operation_outcome(cid, "Claim cannot be paid: the case is grouped to the error DRG S9999Z")
                for cid in sorted(rejects)]
    checks["OperationOutcome"], _ = fhir.export_type("OperationOutcome", outcomes, validator, None)
    transaction_time = clock.extract_at.tz_localize(tz).isoformat()
    if fhir_out is not None:
        fhir.write_export_manifest({t: checks[t]["resources"] for t in fhir.EXPORT_TYPES}, fhir_out, transaction_time)
    bad = sum(v["invalid"] for v in checks.values())
    total = sum(v["resources"] for v in checks.values())
    log(f"    {total:,} FHIR resources validated against FHIR R4: {bad} invalid")
    timings["fhir_s"] = round(time.time() - t2, 1)

    catalogue = interface_catalogue(cfg, eng, batch)
    return Integration(eng, batch, catalogue, resources, checks, transaction_time, timings)


def _claim_responses(claims: list[dict], deliveries: pd.DataFrame, cfg: Config, tz: str, streams: Streams,
                     extract_utc: pd.Timestamp) -> list[dict]:
    """The insurer adjudicates each accepted claim some days later (ClaimResponse)."""
    ch = next(c for c in cfg.interfaces["channels"] if c["id"] == "IF-10")
    spec = ch["adjudication_days"]
    acc = deliveries[(deliveries["channel"] == "IF-10") & (deliveries["ack_code"] == "201")
                     & (deliveries["status"] == "delivered")].sort_values("claim_id")
    rng = streams.get("integration.insurer.adjudication")
    days = lognormal_from_median(rng, spec["median"], spec["sigma"], len(acc))
    created = (acc["ack_utc"] + pd.to_timedelta(days, unit="D")).dt.floor("s")
    claim_by_id = {c["id"]: c for c in claims}
    return [fhir.claim_response(claim_by_id[cid], t.tz_localize("UTC").tz_convert(tz).isoformat())
            for cid, t in zip(acc["claim_id"], created, strict=True) if t <= extract_utc]


def interface_catalogue(cfg: Config, eng: EngineResult, batch: pd.DataFrame) -> pd.DataFrame:
    """One row per interface link: what flows, how, and how it performed."""
    dl = eng.deliveries
    filt = eng.filtered.groupby(["channel", "destination"])["filtered"].sum() if len(eng.filtered) else pd.Series(
        dtype=float)
    rows = []
    for ch in cfg.interfaces["channels"]:
        sources = ch["source"] if isinstance(ch["source"], list) else [ch["source"]]
        for dest in ch["destinations"]:
            d = dl[(dl["channel"] == ch["id"]) & (dl["destination"] == dest["system"])]
            transform = "pharmacy station -> EPR ward (PV1-3)" if dest.get("map_station_to_ward") else ""
            flt = dest.get("filter")
            rule = "; ".join(f"{k} in {v}" for k, v in flt.items()) if flt else ""
            if dest.get("requires_patient"):
                rule = "receiver answers AE (unknown patient) to messages without an MRN"
            rows.append({
                "interface_id": ch["id"], "name": ch["name"], "kind": "real-time", "source": ", ".join(sources),
                "destination": dest["system"], "protocol": ch["protocol"], "content": ", ".join(ch["messages"]),
                "ihe_profile": ch.get("ihe", ""), "filter": rule, "transform": transform,
                "messages": len(d), "filtered": int(filt.get((ch["id"], dest["system"]), 0)),
                "delivered": int(d["status"].str.startswith("delivered").sum()),
                "rejected": int(d["ack_code"].isin(["AE", "422"]).sum()),
                "retried": int((d["attempts"] > 1).sum()),
                "latency_p50_s": round(float(d["latency_s"].median()), 3) if len(d) else np.nan,
                "latency_p95_s": round(float(d["latency_s"].quantile(0.95)), 3) if len(d) else np.nan,
                "files": 0, "records": 0})
    for b in cfg.interfaces["batch"]:
        f = batch[batch["interface_id"] == b["id"]]
        rows.append({
            "interface_id": b["id"], "name": b["name"], "kind": "batch", "source": b["source"],
            "destination": "platform", "protocol": f"{b['format']} file over SFTP", "content": b["table"],
            "ihe_profile": "", "filter": "", "transform": "",
            "messages": 0, "filtered": 0, "delivered": int((f["status"] == "delivered").sum()), "rejected": 0,
            "retried": 0, "latency_p50_s": round(float(f["delay_s"].median()), 1) if len(f) else np.nan,
            "latency_p95_s": round(float(f["delay_s"].quantile(0.95)), 1) if len(f) else np.nan,
            "files": len(f), "records": int(f["records"].sum())})
    return pd.DataFrame(rows)
