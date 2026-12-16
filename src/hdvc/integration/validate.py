"""Validation of layer L3 (success criterion S3 and engine plausibility).

* every HL7 v2 message parses, and message control ids are unique per sender;
* a stratified sample of every message type passes hl7apy's STRICT validation
  (structure, cardinality, data types and lengths of HL7 v2.5.1); the command
  `hdvc validate-hl7` checks every message the same way;
* every FHIR resource validates against the FHIR R4 JSON Schema and the required
  elements of the R4 StructureDefinitions;
* the engine loses nothing: for each link, routed plus filtered equals received, and
  every routed message is delivered, rejected into the error queue or still in flight;
* the error queue holds exactly the expected rejections; each planted incident shows
  a measurable effect; batch files cover every period.

hl7apy's group finder is greedy: in OML^O21 it assigns a second ORDER group to the
optional PRIOR_RESULT group of the first. OML messages are therefore checked group by
group (header, patient and one ORDER group each), and the order of their groups is
checked against the abstract message syntax with a regular expression.
"""

from __future__ import annotations

import re
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from . import Integration

OML_SYNTAX = re.compile(r"MSH PID PV1( ORC TQ1 OBR)+")


def strict_check(payload: str, message_type: str) -> str | None:
    """None if the message passes hl7apy STRICT validation, else the first error."""
    from hl7apy.consts import VALIDATION_LEVEL
    from hl7apy.parser import parse_message

    segs = [s for s in payload.split("\r") if s]
    parts = [payload]
    if message_type == "OML^O21":
        ids = " ".join(s[:3] for s in segs)
        if not OML_SYNTAX.fullmatch(ids):
            return f"segment order {ids!r} does not match OML^O21"
        head, rest = segs[:3], segs[3:]
        parts = ["\r".join(head + rest[i:i + 3]) + "\r" for i in range(0, len(rest), 3)]
    try:
        for p in parts:
            parse_message(p, validation_level=VALIDATION_LEVEL.STRICT, find_groups=True).validate()
    except Exception as e:  # hl7apy raises many exception types
        return f"{type(e).__name__}: {str(e)[:200]}"
    return None


def _strict_batch(rows: list[tuple[str, str, str]]) -> list[tuple[str, str | None]]:
    return [(mid, strict_check(p, t)) for mid, p, t in rows]


def strict_sample(messages: pd.DataFrame, per_type: int = 25, seed: int = 2025) -> dict:
    hl7 = messages[~messages["message_type"].str.startswith("FHIR")]
    out = {}
    for (ch, src, mt), g in hl7.groupby(["channel", "source", "message_type"], sort=True):
        s = g.sample(min(per_type, len(g)), random_state=seed)
        errors = [e for e in (strict_check(p, mt) for p in s["payload"]) if e]
        out[f"{ch} {src} {mt}"] = {"checked": len(s), "invalid": len(errors), "first_error": errors[0] if errors else None}
    return out


def strict_all(messages: pd.DataFrame, workers: int = 8, chunk: int = 2000) -> dict:
    """STRICT validation of every HL7 message, in parallel processes."""
    hl7 = messages[~messages["message_type"].str.startswith("FHIR")]
    rows = list(zip(hl7["message_id"], hl7["payload"], hl7["message_type"], strict=True))
    batches = [rows[i:i + chunk] for i in range(0, len(rows), chunk)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = [r for part in pool.map(_strict_batch, batches) for r in part]
    res = pd.DataFrame(results, columns=["message_id", "error"])
    res = res.merge(hl7[["message_id", "channel", "source", "message_type"]], on="message_id")
    summary = {}
    for (ch, src, mt), g in res.groupby(["channel", "source", "message_type"], sort=True):
        bad = g[g["error"].notna()]
        summary[f"{ch} {src} {mt}"] = {"checked": len(g), "invalid": len(bad),
                                       "first_error": None if bad.empty else bad["error"].iloc[0]}
    return {"messages": len(res), "invalid": int(res["error"].notna().sum()), "by_type": summary}


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"check": name, "pass": bool(ok), "detail": detail}


def evaluate(integ: Integration, sources: dict, scale: str, per_type: int = 25) -> dict:
    eng = integ.engine
    msgs, dl, eq = eng.messages, eng.deliveries, eng.error_queue
    checks = []

    parsed = int(msgs["parsed"].sum())
    checks.append(_check("every message parses", parsed == len(msgs), f"{parsed:,} of {len(msgs):,} messages"))
    ctrl = msgs["payload"].str.extract(r"^MSH\|(?:[^|]*\|){8}([^|]*)\|", expand=False)
    hl7 = ~msgs["message_type"].str.startswith("FHIR")
    same = (ctrl[hl7] == msgs.loc[hl7, "message_id"]).all()
    unique = msgs["message_id"].is_unique
    checks.append(_check("MSH-10 equals the message id and ids are unique", same and unique,
                         f"{int(hl7.sum()):,} HL7 messages"))

    sample = strict_sample(msgs, per_type)
    bad = sum(v["invalid"] for v in sample.values())
    n = sum(v["checked"] for v in sample.values())
    checks.append(_check("hl7apy STRICT validation of a sample of every message type", bad == 0,
                         f"{n:,} messages in {len(sample)} types, {bad} invalid"))

    fv = integ.fhir_validation
    total = sum(v["resources"] for v in fv.values())
    invalid = sum(v["invalid"] for v in fv.values())
    checks.append(_check("every FHIR resource validates against FHIR R4", invalid == 0,
                         f"{total:,} resources in {len(fv)} types, {invalid} invalid"))

    # Conservation per link.
    received = msgs[msgs["parsed"]].groupby("channel").size()
    routed = dl.groupby(["channel", "destination"]).size()
    filt = eng.filtered.groupby(["channel", "destination"])["filtered"].sum() if len(eng.filtered) else pd.Series(
        dtype="int64")
    gaps = [f"{c}->{d}" for (c, d), r in routed.items() if r + int(filt.get((c, d), 0)) != int(received.get(c, 0))]
    checks.append(_check("routed + filtered = received on every link", not gaps, ", ".join(gaps) or
                         f"{len(routed)} links, {len(dl):,} deliveries"))
    states = dl["status"].value_counts().to_dict()
    known = {"delivered", "delivered_after_resolution", "rejected", "in_flight"}
    checks.append(_check("every delivery is delivered, rejected or in flight", set(states) <= known,
                         ", ".join(f"{k} {v:,}" for k, v in sorted(states.items()))))
    order_ok = all((g["ack_utc"].diff().dropna() >= pd.Timedelta(0)).all()
                   for _, g in dl.sort_values("first_attempt_utc", kind="stable").groupby(["channel", "destination"]))
    checks.append(_check("each link acknowledges in arrival order (FIFO)", order_ok, "MLLP links deliver in order"))

    # Error queue: exactly the results without an MRN (EPR) and the claims the insurer refuses.
    to_epr = dl[(dl["channel"] == "IF-04") & (dl["destination"] == "epr")]
    no_mrn = msgs.set_index("message_id").loc[to_epr["message_id"], "payload"].map(
        lambda p: "^SGH^MR" not in p.split("\rPID|", 1)[1].split("\r", 1)[0])
    ae = int((to_epr["ack_code"] == "AE").sum())
    checks.append(_check("AE exactly for lab results without an MRN", ae == int(no_mrn.sum()),
                         f"{ae:,} answered AE, {int(no_mrn.sum()):,} without MRN"))
    claims = sources["coding"]["claims"]
    n422 = int((dl["ack_code"] == "422").sum())
    n_rej = int((claims["status"] == "rejected").sum())
    sent_rej = int(dl.loc[dl["channel"] == "IF-10", "claim_id"].isin(claims.loc[claims["status"] == "rejected",
                                                                                 "claim_id"]).sum())
    checks.append(_check("HTTP 422 exactly for claims the insurer rejects", n422 == sent_rej,
                         f"{n422} refused; {n_rej} rejected claims in billing, {sent_rej} of them sent by the extract"))
    rejected = dl[dl["ack_code"].isin(["AE", "422"]) & (dl["status"] != "in_flight")]
    checks.append(_check("error queue = rejected deliveries", len(eq) == len(rejected),
                         f"{len(eq):,} entries, {int((eq['status'] == 'resolved').sum()):,} resolved"))

    # Incidents.
    inc = eng.incidents
    for _, r in inc.iterrows():
        if r["start_utc"] < msgs["sent_utc"].min() or r["start_utc"] > msgs["sent_utc"].max():
            checks.append(_check(f"incident {r['incident_id']} visible", True, "outside this run's window (n/a)"))
            continue
        checks.append(_check(f"incident {r['incident_id']} visible", r["deliveries_affected"] > 0,
                             f"{r['deliveries_affected']} deliveries held, longest wait {r['max_delay_minutes']} min"))

    # Batch files: one per period, no gaps, every record shipped once.
    bf = integ.batch_files
    gaps = []
    for iid, g in bf.groupby("interface_id"):
        freq = "D" if g["period"].iloc[0] == "day" else "MS"
        expected = pd.date_range(g["period_start"].min(), g["period_start"].max(), freq=freq)
        missing = len(expected) - g["period_start"].nunique()
        if missing:
            gaps.append(f"{iid}: {missing} periods without a file")
    checks.append(_check("batch files cover every period", not gaps, "; ".join(gaps) or
                         f"{len(bf):,} files, {int(bf['records'].sum()):,} records"))

    # Plausibility of latency outside incidents.
    normal = dl[dl["incident"].isna() & dl["ack_code"].isin(["AA", "201"])]
    p50, p95 = normal["latency_s"].median(), normal["latency_s"].quantile(0.95)
    checks.append(_check("interface latency plausible (median < 1 s, p95 < 5 s)", p50 < 1 and p95 < 5,
                         f"median {p50:.3f} s, p95 {p95:.3f} s"))

    volumes = msgs.groupby(["channel", "message_type"]).size().rename("messages").reset_index()
    return {
        "scale": scale, "checks": checks, "strict_sample": sample, "fhir": fv,
        "volumes": volumes.to_dict(orient="records"),
        "deliveries": states, "error_queue": eq.groupby(["channel", "destination", "error_code", "status"]).size()
        .rename("n").reset_index().to_dict(orient="records"),
        "incidents": inc.to_dict(orient="records"),
        "batch": bf.groupby("interface_id").agg(files=("file_name", "size"), records=("records", "sum"),
                                               delay_p50_s=("delay_s", "median"), delay_max_s=("delay_s", "max"))
        .reset_index().to_dict(orient="records"),
        "latency": {"p50_s": round(float(p50), 3), "p95_s": round(float(p95), 3),
                    "max_s": round(float(dl["latency_s"].max()), 1)},
        "timings": integ.timings,
    }


def to_markdown(res: dict) -> str:
    passed = sum(c["pass"] for c in res["checks"])
    lines = [f"# Validation report: layer L3, integration ({res['scale']} scale)", "",
             "Synthetic data. Checks of the messages, the engine and the FHIR export at the extract date.", "",
             f"**{passed} of {len(res['checks'])} checks pass.**", "",
             "| Check | Result | Detail |", "|---|---|---|"]
    for c in res["checks"]:
        lines.append(f"| {c['check']} | {'pass' if c['pass'] else '**fail**'} | {c['detail']} |")
    lines += ["", "## Message volumes", "", "| Channel | Message type | Messages |", "|---|---|---:|"]
    lines += [f"| {v['channel']} | {v['message_type']} | {v['messages']:,} |" for v in res["volumes"]]
    lines += ["", "## hl7apy STRICT validation (sample)", "", "| Channel, source, type | Checked | Invalid |",
              "|---|---:|---:|"]
    lines += [f"| {k} | {v['checked']} | {v['invalid']} |" for k, v in res["strict_sample"].items()]
    lines += ["", "## FHIR R4 validation", "", "| Resource type | Resources | Invalid |", "|---|---:|---:|"]
    lines += [f"| {k} | {v['resources']:,} | {v['invalid']} |" for k, v in res["fhir"].items()]
    lines += ["", "## Error queue", "", "| Channel | Destination | Code | Status | Messages |", "|---|---|---|---|---:|"]
    lines += [f"| {e['channel']} | {e['destination']} | {e['error_code']} | {e['status']} | {e['n']:,} |"
              for e in res["error_queue"]]
    lines += ["", "## Planted incidents", "", "| Incident | Kind | Link | Window (local) | Deliveries held | Longest wait (min) |",
              "|---|---|---|---|---:|---:|"]
    for i in res["incidents"]:
        link = f"{i['channel']} → {i['destination']}" if isinstance(i.get("channel"), str) else "all channels"
        lines.append(f"| {i['incident_id']} | {i['kind']} | {link} | {i['start_local']} – {i['end_local']} | "
                     f"{i['deliveries_affected']:,} | {i['max_delay_minutes']} |")
    lines += ["", "## Batch transfers", "", "| Interface | Files | Records | Median delay (s) | Longest delay (s) |",
              "|---|---:|---:|---:|---:|"]
    lines += [f"| {b['interface_id']} | {b['files']:,} | {b['records']:,} | {b['delay_p50_s']:.0f} | {b['delay_max_s']:.0f} |"
              for b in res["batch"]]
    lat = res["latency"]
    lines += ["", f"Interface latency outside incidents (send to acknowledgement): median {lat['p50_s']} s, "
              f"95th percentile {lat['p95_s']} s. Longest delivery including incidents: {lat['max_s']:,.0f} s.", ""]
    return "\n".join(lines) + "\n"


def strict_markdown(res: dict, scale: str) -> str:
    lines = [f"# hl7apy STRICT validation of every HL7 v2 message ({scale} scale)", "",
             f"{res['messages']:,} messages checked, {res['invalid']} invalid.", "",
             "| Channel, source, type | Checked | Invalid | First error |", "|---|---:|---:|---|"]
    lines += [f"| {k} | {v['checked']:,} | {v['invalid']} | {v['first_error'] or ''} |" for k, v in res["by_type"].items()]
    return "\n".join(lines) + "\n"

