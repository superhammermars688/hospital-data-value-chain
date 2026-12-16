"""The integration engine: receive, parse, filter, transform, route and deliver.

The engine works like a commercial interface engine (channels with a source, filters,
transformers and destinations; acknowledgements; retries; an error queue; a message
store; monitoring), but it is simulated: it computes, for every message and every
destination, when each step happened.

Timing (all times UTC):

    received   = sent + network
    processed  = received + processing            (parse, filter, transform, route)
    attempt    = processed + network               (first delivery attempt)
    ack        = max(attempt', ack of the previous message on the link) + service

Each link (channel, destination) delivers in order, one message at a time, as MLLP
connections do: a message waits for the acknowledgement of the one before it. The
acknowledgement times therefore follow the Lindley recursion of a single-server FIFO
queue, c_i = max(a_i, c_{i-1}) + s_i, computed in closed form as
c = S + cummax(a - S_prev) with S the cumulative service time (Lindley, 1952).

`attempt'` is the attempt after retries: a destination that is down refuses the
connection and the engine retries every `retry_minutes`. Acknowledgements follow
HL7's original mode (HL7 v2.5.1, chapter 2, section 2.9.2): a receiver that is
briefly unable to process a message answers AR (application reject) and the engine
resends it once after `retry_minutes`; a message whose content the receiver cannot
accept, such as a result for a patient it does not know, is answered AE
(application error) and goes to the error queue, where staff resolve most messages
during office hours.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams, lognormal_from_median
from ..timeutil import to_utc
from ..world.calendar import WorkCalendar
from .er7 import COMPONENT, REPETITION, ParseError, parse

NS = 1_000_000_000


@dataclass
class EngineResult:
    messages: pd.DataFrame        # message store: one row per received message, with the payload
    deliveries: pd.DataFrame      # one row per routed message and destination
    error_queue: pd.DataFrame
    daily: pd.DataFrame           # monitoring: per day, channel and destination
    filtered: pd.DataFrame        # messages a destination filter did not pass, per day
    incidents: pd.DataFrame       # truth: planted incidents and their measured effect


# ------------------------------------------------------------------ parsing

def _attributes(payload: str, message_type: str) -> tuple:
    """Parse one message and return the fields the engine routes on."""
    if message_type.startswith("FHIR"):
        try:
            r = json.loads(payload)
        except ValueError:
            return (False, None, None, None, None, None)
        return (r.get("resourceType") == "Claim", None, None, None, True, None)
    try:
        p = parse(payload)
    except ParseError:
        return (False, None, None, None, None, None)
    pv1 = p.first("PV1") or []
    pid3 = p.field("PID", 3)
    has_mr = any(rep.split(COMPONENT)[4:5] == ["MR"] for rep in pid3.split(REPETITION))

    def f(n: int):
        return pv1[n] if len(pv1) > n else ""

    station = f(3).split(COMPONENT)[0]
    return (True, f(2), f(18), f(36), has_mr, station)


def parse_all(messages: pd.DataFrame) -> pd.DataFrame:
    rows = [_attributes(p, t) for p, t in zip(messages["payload"].tolist(), messages["message_type"].tolist(),
                                                strict=True)]
    return pd.DataFrame(rows, columns=["parsed", "patient_class", "patient_type", "discharge_code", "has_mrn",
                                       "location"], index=messages.index)


def _passes(attrs: pd.DataFrame, flt: dict | None) -> pd.Series:
    """A message passes a filter if any listed attribute has one of the listed values."""
    if not flt:
        return pd.Series(True, index=attrs.index)
    ok = pd.Series(False, index=attrs.index)
    for key, values in flt.items():
        if key == "discharged_home":
            ok |= (attrs["discharge_code"] == "01") == bool(values)
        else:
            ok |= attrs[key].isin(values)
    return ok


# ------------------------------------------------------------------ time helpers

def _ms(rng: np.random.Generator, spec: dict, n: int) -> np.ndarray:
    return np.round(lognormal_from_median(rng, spec["median"], spec["sigma"], n) * 1e6).astype("int64")


def _ns(ts: pd.Series) -> np.ndarray:
    return ts.astype("datetime64[ns]").to_numpy().astype("int64")


def _windows(cfg: Config, tz: str) -> list[dict]:
    out = []
    for inc in cfg.interfaces.get("incidents", []):
        start = pd.Timestamp(inc["start"])
        end = start + pd.Timedelta(hours=float(inc["hours"]))
        s_utc, e_utc = to_utc(pd.Series([start, end]), tz)
        out.append({**inc, "start_local": start, "end_local": end, "start_ns": s_utc.value, "end_ns": e_utc.value,
                    "start_utc": s_utc, "end_utc": e_utc})
    return out


def lindley(arrival: np.ndarray, service: np.ndarray) -> np.ndarray:
    """Completion times of a FIFO single server: c_i = max(a_i, c_{i-1}) + s_i."""
    s = np.cumsum(service)
    return s + np.maximum.accumulate(arrival - (s - service))


def add_office_hours(start_local: pd.Timestamp, hours: float, cal: WorkCalendar, h0: float, h1: float) -> pd.Timestamp:
    """Add working time that only runs during office hours on working days."""
    t, left = start_local, pd.Timedelta(hours=hours)
    while left > pd.Timedelta(0):
        day = t.normalize()
        open_, close = day + pd.Timedelta(hours=h0), day + pd.Timedelta(hours=h1)
        if not cal.is_working_day(day) or t >= close:
            t = cal.next_working_day(day) + pd.Timedelta(hours=h0)
            continue
        t = max(t, open_)
        step = min(left, close - t)
        t, left = t + step, left - step
    return t


# ------------------------------------------------------------------ engine

def run_engine(msgs: pd.DataFrame, cfg: Config, tz: str, streams: Streams, extract_utc: pd.Timestamp,
               stations: pd.DataFrame, insurer_rejects: set[str], log=print) -> EngineResult:
    itf = cfg.interfaces
    eng = itf["engine"]
    retry = int(eng["retry_minutes"]) * 60 * NS
    windows = _windows(cfg, tz)
    cal = WorkCalendar.from_config(cfg.simulation)

    msgs = msgs.reset_index(drop=True)
    attrs = parse_all(msgs)
    log(f"    parsed {int(attrs['parsed'].sum()):,} of {len(msgs):,} messages")

    # Reception: the engine stamps each message when it arrives.
    rng = streams.get("integration.engine.receive")
    received = _ns(msgs["sent_utc"]) + _ms(rng, eng["network_ms"], len(msgs))
    for w in windows:
        if w["kind"] == "engine_maintenance":
            # Sources queue their messages and send them when the engine is back.
            down = (received >= w["start_ns"]) & (received < w["end_ns"])
            received[down] = w["end_ns"] + np.sort(rng.integers(0, 30 * NS, int(down.sum())))
    processed = received + _ms(rng, eng["processing_ms"], len(msgs))
    store = msgs.assign(received_utc=pd.to_datetime(received), processed_utc=pd.to_datetime(processed),
                        parsed=attrs["parsed"])

    # Station codes of the pharmacy -> ward codes of the EPR (retired codes via their successor).
    st = stations.set_index("station")
    ward_of = st["unit"].where(st["unit"].notna(), st["replaced_by"].map(st["unit"])).to_dict()

    links = []
    filtered = []
    for ch in itf["channels"]:
        in_channel = (msgs["channel"] == ch["id"]) & attrs["parsed"]
        for dest in ch["destinations"]:
            ok = in_channel & _passes(attrs, dest.get("filter"))
            n_filtered = in_channel & ~ok
            if n_filtered.any():
                f = store.loc[n_filtered, ["channel", "received_utc"]].assign(destination=dest["system"])
                filtered.append(f)
            idx = np.flatnonzero(ok.to_numpy())
            if len(idx):
                links.append((ch, dest, idx))

    deliveries = []
    for ch, dest, idx in links:
        rng = streams.get(f"integration.engine.{ch['id']}.{dest['system']}")
        n = len(idx)
        attempt0 = processed[idx] + _ms(rng, eng["network_ms"], n)
        attempt = attempt0.copy()
        attempts = np.ones(n, dtype="int64")
        incident = np.full(n, None, dtype=object)
        first_code = np.full(n, "AA", dtype=object)
        code = np.full(n, "AA", dtype=object)
        if ch["id"] == "IF-10":
            first_code[:] = "201"
            code[:] = "201"

        order = np.argsort(attempt0, kind="stable")
        idx, attempt0, attempt = idx[order], attempt0[order], attempt[order]

        # Destination down: the head of the queue retries until the destination is back.
        for w in windows:
            if w["kind"] != "destination_down" or w["channel"] != ch["id"] or w["destination"] != dest["system"]:
                continue
            hit = np.flatnonzero((attempt0 >= w["start_ns"]) & (attempt0 < w["end_ns"]))
            if len(hit):
                head = hit[0]
                k = int(np.ceil((w["end_ns"] - attempt0[head]) / retry))
                attempt[head] = attempt0[head] + k * retry
                attempts[head] += k
                incident[hit] = w["id"]
        for w in windows:
            if w["kind"] == "engine_maintenance":
                hit = (received[idx] >= w["start_ns"]) & (received[idx] < w["end_ns"] + 30 * NS) & \
                      (_ns(msgs.loc[idx, "sent_utc"]) < w["end_ns"])
                incident[hit & (incident == None)] = w["id"]  # noqa: E711

        # Receiver briefly unable to process (AR): the engine resends once.
        transient = rng.random(n) < float(eng["transient_error_rate"])
        if ch["id"] != "IF-10":
            attempt[transient] += retry
            attempts[transient] += 1
            first_code[transient] = "AR"

        # Content the receiver cannot accept (AE): results for a patient the EPR does not know.
        if dest.get("requires_patient"):
            unknown = ~attrs["has_mrn"].to_numpy()[idx].astype(bool)
            first_code[unknown & (first_code == "AA")] = "AE"
            code[unknown] = "AE"
        if ch["id"] == "IF-10":
            claim_ids = msgs.loc[idx, "claim_id"].to_numpy()
            rej = np.isin(claim_ids, list(insurer_rejects))
            first_code[rej] = "422"
            code[rej] = "422"

        service = _ms(rng, eng["ack_ms"], n)
        ack = lindley(attempt, service)
        # Messages waiting on the link when each one arrives (acknowledgements are in order).
        backlog = np.arange(1, n + 1) - np.searchsorted(ack, attempt0, side="right")
        d = pd.DataFrame({
            "message_id": msgs.loc[idx, "message_id"].to_numpy(), "channel": ch["id"],
            "destination": dest["system"], "message_type": msgs.loc[idx, "message_type"].to_numpy(),
            "sent_utc": msgs.loc[idx, "sent_utc"].to_numpy(), "received_utc": pd.to_datetime(received[idx]),
            "first_attempt_utc": pd.to_datetime(attempt0), "ack_utc": pd.to_datetime(ack),
            "attempts": attempts, "first_ack_code": first_code, "ack_code": code, "incident": incident,
            "backlog": backlog})
        d["claim_id"] = msgs.loc[idx, "claim_id"].to_numpy() if "claim_id" in msgs else None
        if dest.get("map_station_to_ward"):
            station = attrs["location"].to_numpy()[idx]
            d["mapped_location"] = pd.Series(station).map(ward_of).to_numpy()
        deliveries.append(d)

    dl = pd.concat(deliveries, ignore_index=True)
    if "mapped_location" not in dl:
        dl["mapped_location"] = None
    dl["latency_s"] = (dl["ack_utc"] - dl["sent_utc"]) / pd.Timedelta(seconds=1)
    acked = dl["ack_utc"] <= extract_utc
    ok = dl["ack_code"].isin(["AA", "201"])
    dl["status"] = np.select([~acked, ok], ["in_flight", "delivered"], "rejected")

    errq = _error_queue(dl, cfg, tz, cal, streams, extract_utc)
    dl = dl.merge(errq[["message_id", "destination", "redelivered_utc"]], how="left", on=["message_id", "destination"])
    dl.loc[dl["redelivered_utc"].notna(), "status"] = "delivered_after_resolution"
    dl = dl.sort_values(["ack_utc", "message_id", "destination"], kind="stable").reset_index(drop=True)

    filt = pd.concat(filtered, ignore_index=True) if filtered else pd.DataFrame(
        columns=["channel", "received_utc", "destination"])
    daily = _daily(dl, filt, tz)
    filt_daily = _filtered_daily(filt, tz)
    inc = _incident_effects(windows, dl)
    log(f"    routed {len(dl):,} deliveries, filtered {len(filt):,}, error queue {len(errq):,}")
    return EngineResult(store, dl, errq, daily, filt_daily, inc)


def _error_queue(dl: pd.DataFrame, cfg: Config, tz: str, cal: WorkCalendar, streams: Streams,
                 extract_utc: pd.Timestamp) -> pd.DataFrame:
    spec = cfg.interfaces["engine"]["error_queue"]
    h0, h1 = spec["office_hours"]
    rej = dl[dl["ack_code"].isin(["AE", "422"]) & (dl["ack_utc"] <= extract_utc)].copy()
    rng = streams.get("integration.engine.error_queue")
    n = len(rej)
    resolvable = (rej["ack_code"] == "AE").to_numpy()
    resolved = resolvable & (rng.random(n) < float(spec["resolved_share"]))
    hours = lognormal_from_median(rng, spec["resolution_hours"]["median"], spec["resolution_hours"]["sigma"], n)
    local = rej["ack_utc"].dt.tz_localize("UTC").dt.tz_convert(tz).dt.tz_localize(None)
    res_local = [add_office_hours(t, h, cal, h0, h1) if r else pd.NaT
                 for t, h, r in zip(local, hours, resolved, strict=True)]
    res_utc = to_utc(pd.Series(res_local, index=rej.index, dtype="datetime64[ns]"), tz)
    res_utc = res_utc.where(res_utc <= extract_utc)
    redeliver = res_utc + pd.to_timedelta(lognormal_from_median(rng, 2.0, 0.5, n), unit="s")
    reason = np.where(rej["ack_code"] == "AE",
                      "AE, HL7 error 204 (unknown key identifier): patient not known to the EPR (no MRN in PID-3); "
                      "filed manually after an identity check",
                      "HTTP 422: claim not payable (error DRG); returned to clinical coding")
    out = pd.DataFrame({
        "error_id": [f"EQ{i:07d}" for i in range(1, n + 1)], "message_id": rej["message_id"].to_numpy(),
        "channel": rej["channel"].to_numpy(), "destination": rej["destination"].to_numpy(),
        "error_code": rej["ack_code"].to_numpy(), "queued_utc": rej["ack_utc"].to_numpy(), "reason": reason,
        "status": np.where(res_utc.notna(), "resolved", "open"), "resolved_utc": res_utc.to_numpy(),
        "redelivered_utc": redeliver.where(res_utc.notna()).to_numpy()})
    return out


def _daily(dl: pd.DataFrame, filt: pd.DataFrame, tz: str) -> pd.DataFrame:
    day = dl["received_utc"].dt.tz_localize("UTC").dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()
    g = dl.assign(date=day, retried=dl["attempts"] > 1, transient=dl["first_ack_code"] == "AR",
                  rejected=dl["ack_code"].isin(["AE", "422"]), delivered=dl["status"].str.startswith("delivered"))
    out = g.groupby(["date", "channel", "destination"], sort=True).agg(
        messages=("message_id", "size"), delivered=("delivered", "sum"), retried=("retried", "sum"),
        transient_errors=("transient", "sum"), rejected=("rejected", "sum"),
        latency_p50_s=("latency_s", "median"), latency_p95_s=("latency_s", lambda s: s.quantile(0.95)),
        latency_max_s=("latency_s", "max"), max_backlog=("backlog", "max")).reset_index()
    for c in ("latency_p50_s", "latency_p95_s", "latency_max_s"):
        out[c] = out[c].round(3)
    return out


def _filtered_daily(filt: pd.DataFrame, tz: str) -> pd.DataFrame:
    if filt.empty:
        return pd.DataFrame(columns=["date", "channel", "destination", "filtered"])
    day = filt["received_utc"].dt.tz_localize("UTC").dt.tz_convert(tz).dt.tz_localize(None).dt.normalize()
    return (filt.assign(date=day).groupby(["date", "channel", "destination"], sort=True).size()
            .rename("filtered").reset_index())


def _incident_effects(windows: list[dict], dl: pd.DataFrame) -> pd.DataFrame:
    """Measured effect of each planted incident: deliveries held back and the longest wait."""
    rows = []
    for w in windows:
        hit = dl[dl["incident"] == w["id"]]
        delay = hit["latency_s"] / 60
        rows.append({"incident_id": w["id"], "kind": w["kind"], "channel": w.get("channel"),
                     "destination": w.get("destination"), "start_local": w["start_local"], "end_local": w["end_local"],
                     "start_utc": w["start_utc"], "end_utc": w["end_utc"], "note": w.get("note", ""),
                     "deliveries_affected": len(hit), "max_delay_minutes": round(float(delay.max()), 1) if len(hit) else 0.0,
                     "retries": int((hit["attempts"] - 1).sum()) if len(hit) else 0})
    return pd.DataFrame(rows)
