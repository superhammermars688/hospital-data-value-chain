"""Layer L3: messages, engine and FHIR export (success criterion S3).

The configured incidents fall outside the demo window, so this module runs the
integration once with three test incidents moved into January 2025.
"""

from __future__ import annotations

import copy
import dataclasses
import json

import numpy as np
import pandas as pd
import pytest

from hdvc.integration import run_integration
from hdvc.integration.engine import add_office_hours, lindley
from hdvc.integration.er7 import ParseError, esc, parse, unesc
from hdvc.integration.fhir import FhirValidator
from hdvc.integration.validate import strict_sample
from hdvc.world.calendar import WorkCalendar

TEST_INCIDENTS = [
    {"id": "T-01", "kind": "destination_down", "channel": "IF-04", "destination": "epr",
     "start": "2025-01-14 22:40", "hours": 5.5},
    {"id": "T-02", "kind": "destination_down", "channel": "IF-01", "destination": "pharmacy",
     "start": "2025-01-21 10:05", "hours": 2.0},
    {"id": "T-03", "kind": "engine_maintenance", "start": "2025-01-19 02:00", "hours": 0.75},
]


@pytest.fixture(scope="module")
def integ(cfg, demo):
    truth, sources, _ = demo
    itf = copy.deepcopy(cfg.interfaces)
    itf["incidents"] = TEST_INCIDENTS
    tcfg = dataclasses.replace(cfg, interfaces=itf)
    return tcfg, sources, run_integration(tcfg, sources, truth.clock, log=lambda *a: None)


# ------------------------------------------------------------------ encoding

@pytest.mark.parametrize("text", ["plain", "a|b^c~d\\e&f", "\\F\\ literal", "", "Ünïcødé – text"])
def test_escaping_round_trip(text):
    e = esc(text)
    assert not any(ch in e.replace("\\F\\", "").replace("\\S\\", "").replace("\\R\\", "").replace("\\T\\", "")
                   .replace("\\E\\", "") for ch in "|^~&")
    assert unesc(e) == text


def test_parser_rejects_malformed_messages():
    good = "MSH|^~\\&|A|F|B|F|20250101000000||ADT^A01^ADT_A01|X1|P|2.5.1\rEVN|A01|20250101000000\r"
    assert parse(good).message_type == "ADT^A01"
    for bad in ["EVN|A01\r", good.replace("2.5.1", "2.3"), good.replace("|X1|", "||"), good.replace("EVN", "evn")]:
        with pytest.raises(ParseError):
            parse(bad)


# ------------------------------------------------------------------ messages

def test_every_message_parses_and_ids_are_unique(integ):
    _, _, r = integ
    m = r.engine.messages
    assert m["parsed"].all()
    assert m["message_id"].is_unique
    hl7 = m[~m["message_type"].str.startswith("FHIR")]
    ctrl = hl7["payload"].map(lambda p: parse(p).control_id)
    assert (ctrl == hl7["message_id"]).all()


def test_sample_of_every_type_passes_hl7apy_strict(integ):
    _, _, r = integ
    res = strict_sample(r.engine.messages, per_type=8, seed=7)
    assert len(res) == 16
    assert all(v["invalid"] == 0 for v in res.values()), {k: v["first_error"] for k, v in res.items() if v["invalid"]}


def test_no_names_leave_the_systems(integ):
    _, _, r = integ
    hl7 = r.engine.messages
    hl7 = hl7[~hl7["message_type"].str.startswith("FHIR")]
    pid5 = hl7["payload"].str.extract(r"\rPID\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|([^|]*)\|", expand=False)
    assert (pid5 == "SYNTHETIC^^^^^^S").all()
    assert all("name" not in p for p in r.resources["Patient"])


def test_messages_leave_after_the_record_is_stored(integ):
    _, _, r = integ
    m = r.engine.messages
    assert (m["sent_utc"] >= m["stored_utc"]).all()
    assert (m["received_utc"] >= m["sent_utc"]).all()


# ------------------------------------------------------------------ FHIR

def test_every_fhir_resource_is_valid_and_tagged(integ):
    _, _, r = integ
    assert all(v["invalid"] == 0 for v in r.fhir_validation.values()), r.fhir_validation
    for rtype, resources in r.resources.items():
        for res in resources[:200]:
            assert {"system": "https://fhir.sgh.example/CodeSystem/data-origin", "code": "SYNTHETIC",
                    "display": "Synthetic data"} in res["meta"]["tag"], rtype


def test_validator_rejects_invalid_resources(cfg):
    v = FhirValidator(cfg.root)
    good = {"resourceType": "Observation", "status": "final", "code": {"text": "x"}}
    assert v.errors(good) == []
    assert v.errors({**good, "status": "done"})                       # value outside the required value set
    assert v.errors({**good, "effectiveDateTime": "2025-13-01"})     # not a FHIR dateTime
    assert v.errors({**good, "colour": "blue"})                       # unknown element
    assert v.errors({"resourceType": "Observation", "code": {"text": "x"}})  # required status missing
    assert v.errors({"resourceType": "ChargeItem", "status": "billable", "code": {"text": "x"},
                     "subject": {"reference": "Patient/1"}, "performer": [{"function": {"text": "x"}}]})


# ------------------------------------------------------------------ engine

def test_lindley_recursion():
    a = np.array([0, 1, 2, 10, 10])
    s = np.array([3, 3, 1, 1, 1])
    # c_i = max(a_i, c_{i-1}) + s_i
    assert lindley(a, s).tolist() == [3, 6, 7, 11, 12]


def test_office_hours(cfg):
    cal = WorkCalendar.from_config(cfg.simulation)
    fri = pd.Timestamp("2025-01-17 17:00")   # a Friday
    assert add_office_hours(fri, 2.0, cal, 8, 18) == pd.Timestamp("2025-01-20 09:00")
    assert add_office_hours(pd.Timestamp("2025-01-18 03:00"), 1.0, cal, 8, 18) == pd.Timestamp("2025-01-20 09:00")


def test_nothing_is_lost(integ):
    _, _, r = integ
    e = r.engine
    received = e.messages.groupby("channel").size()
    routed = e.deliveries.groupby(["channel", "destination"]).size()
    filt = e.filtered.groupby(["channel", "destination"])["filtered"].sum()
    for (ch, dest), n in routed.items():
        assert n + filt.get((ch, dest), 0) == received[ch], (ch, dest)
    assert set(e.deliveries["status"]) <= {"delivered", "delivered_after_resolution", "rejected", "in_flight"}


def test_links_are_fifo(integ):
    _, _, r = integ
    for _, g in r.engine.deliveries.sort_values("first_attempt_utc", kind="stable").groupby(["channel", "destination"]):
        assert (g["ack_utc"].diff().dropna() >= pd.Timedelta(0)).all()
        assert (g["ack_utc"] > g["first_attempt_utc"]).all()


def test_error_queue_holds_results_without_mrn(integ, cfg):
    tcfg, sources, r = integ
    e = r.engine
    to_epr = e.deliveries[(e.deliveries["channel"] == "IF-04") & (e.deliveries["destination"] == "epr")]
    pay = e.messages.set_index("message_id").loc[to_epr["message_id"], "payload"]
    no_mrn = pay.map(lambda p: "^SGH^MR" not in p.split("\rPID|", 1)[1].split("\r", 1)[0]).to_numpy()
    assert ((to_epr["ack_code"] == "AE").to_numpy() == no_mrn).all()
    eq = e.error_queue
    assert set(eq["error_code"]) <= {"AE", "422"}
    resolved = eq[eq["status"] == "resolved"]
    assert len(resolved) > 0.5 * (eq["error_code"] == "AE").sum()
    # Staff resolve errors during office hours on working days.
    local = resolved["resolved_utc"].dt.tz_localize("UTC").dt.tz_convert(tcfg.hospital["hospital"]["timezone"])
    local = local.dt.tz_localize(None)
    cal = WorkCalendar.from_config(tcfg.simulation)
    assert local.map(cal.is_working_day).all()
    hours = local.dt.hour + local.dt.minute / 60
    assert ((hours >= 8) & (hours <= 18)).all()
    # The insurer refuses exactly the claims billing marks as rejected.
    claims = sources["coding"]["claims"]
    refused = set(e.deliveries.loc[e.deliveries["ack_code"] == "422", "claim_id"])
    assert refused == set(claims.loc[claims["status"] == "rejected", "claim_id"]) & set(e.deliveries["claim_id"].dropna())


def test_incidents_hold_messages_until_recovery(integ):
    _, _, r = integ
    e = r.engine
    inc = e.incidents.set_index("incident_id")
    for iid in ("T-01", "T-02"):
        held = e.deliveries[e.deliveries["incident"] == iid]
        assert len(held) > 0
        assert (held["ack_utc"] >= inc.loc[iid, "end_utc"]).all()
        assert held["attempts"].max() > 1
    # During maintenance the engine receives nothing.
    w = inc.loc["T-03"]
    rec = e.messages["received_utc"]
    assert not ((rec >= w["start_utc"]) & (rec < w["end_utc"])).any()
    assert inc.loc["T-03", "deliveries_affected"] > 0


def test_station_codes_are_mapped_to_wards(integ):
    _, sources, r = integ
    d = r.engine.deliveries
    rds = d[(d["channel"] == "IF-07") & (d["destination"] == "epr")]
    wards = set(sources["pas"]["visits"]["ward"].dropna())
    assert rds["mapped_location"].notna().all()
    assert set(rds["mapped_location"]) <= wards | set(sources["pharmacy"]["stations"]["unit"].dropna())


def test_batch_files_carry_every_record(integ):
    tcfg, sources, r = integ
    bf = r.batch_files
    for b in tcfg.interfaces["batch"]:
        col = sources[b["source"]][b["table"]][b["date_column"]]
        if b["period"] == "day":
            key = pd.to_datetime(col).dt.normalize()
        else:
            key = pd.to_datetime(col.astype(str).str.slice(0, 7) + "-01")
        files = bf[bf["interface_id"] == b["id"]]
        # Records of periods whose file is written after the extract have not been sent yet.
        expected = int((key <= files["period_start"].max()).sum())
        assert files["records"].sum() == expected, b["id"]
        assert files["period_start"].is_unique
    assert bf["sha256"].str.fullmatch(r"[0-9a-f]{64}").all()


def test_claim_responses_follow_accepted_claims(integ):
    _, _, r = integ
    claims = {c["id"] for c in r.resources["Claim"]}
    for resp in r.resources["ClaimResponse"]:
        assert resp["request"]["reference"].split("/")[1] in claims
        assert resp["outcome"] == "complete"
    json.dumps(r.resources["ClaimResponse"][:5])
