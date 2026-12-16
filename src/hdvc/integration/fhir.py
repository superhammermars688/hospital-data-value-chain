"""FHIR R4 resources at the edge of the hospital, and their validation.

Two uses, as in practice:

* external exchange: the billing system posts each claim to the insurer gateway as a
  FHIR `Claim` over HTTPS (channel IF-10); the insurer answers `201 Created` or
  `422 Unprocessable Entity` with an `OperationOutcome`, and later a `ClaimResponse`;
* the platform edge: the hospital's FHIR API answers a system-level Bulk Data export
  (`$export`) at the extract date. Each resource type is one NDJSON file (gzip).

Every resource is tagged as synthetic (`meta.tag`) and as test data (`meta.security`,
HL7 ActReason HTEST). Identifier and code systems use the reserved `.example` domain
(RFC 2606). Names are never exported: `Patient.name` is left out.

Every resource is validated against the official FHIR R4 JSON Schema (structure,
data types, value sets bound as required, no unknown elements) and against the
required elements of the R4 StructureDefinitions (`resources/fhir-r4`).
"""

from __future__ import annotations

import gzip
import json
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

import numpy as np
import pandas as pd

from .. import SYNTHETIC_NOTICE
from ..config import Config
from ..timeutil import to_offset_string

BASE = "https://fhir.sgh.example"
SID = {k: f"{BASE}/sid/{v}" for k, v in {
    "mrn": "mrn", "visit": "visit-number", "lis": "lis-patient", "placer": "placer-order", "result": "lab-result",
    "specimen": "specimen", "ward": "ward", "station": "pharmacy-station", "dispense": "dispense", "claim": "claim",
    "member": "insurance-member-number", "org": "organization", "cost_centre": "cost-centre", "room": "room",
    "accession": "accession", "or_case": "or-case"}.items()}
CS = {k: f"{BASE}/CodeSystem/{v}" for k, v in {
    "origin": "data-origin", "dept": "department", "admit": "admission-type", "discharge": "discharge-code",
    "procedure": "procedure", "exam": "imaging-exam", "drug": "drug", "service": "service", "drg": "syndrg"}.items()}
LOINC, UCUM, ICD10 = "http://loinc.org", "http://unitsofmeasure.org", "http://hl7.org/fhir/sid/icd-10"
THO = "http://terminology.hl7.org/CodeSystem"

META = {"tag": [{"system": CS["origin"], "code": "SYNTHETIC", "display": "Synthetic data"}],
        "security": [{"system": f"{THO}/v3-ActReason", "code": "HTEST", "display": "test health data"}]}

EXPORT_TYPES = ["Organization", "Patient", "Coverage", "Encounter", "Condition", "Procedure", "ServiceRequest",
                "Observation", "MedicationDispense", "ChargeItem", "Claim", "ClaimResponse"]
VALIDATED_TYPES = [*EXPORT_TYPES, "OperationOutcome"]

ENCOUNTER_CLASS = {"I": ("IMP", "inpatient encounter"), "D": ("SS", "short stay"), "E": ("EMER", "emergency"),
                   "O": ("AMB", "ambulatory")}
ENCOUNTER_STATUS = {"D": "finished", "A": "in-progress", "C": "cancelled", "N": "cancelled"}
ADMISSION = {"OP": "Outpatient", "ED": "Emergency department", "EM": "Emergency admission", "EL": "Elective admission",
             "BI": "Birth", "DC": "Day case"}
DISCHARGE = {"01": "Discharged home", "05": "Admitted as inpatient", "07": "Died", "09": "Left without being seen",
             "10": "Cancelled"}
INSURERS = {"INS-A": "Synthetic Insurer A", "INS-B": "Synthetic Insurer B", "INS-C": "Synthetic Insurer C",
            "INS-D": "Synthetic Insurer D"}


# ------------------------------------------------------------------ helpers

def _vals(s: pd.Series) -> list:
    """Column as a Python list with None for missing values."""
    return [None if (v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT or v is pd.NA) else v
            for v in s.astype("object").tolist()]


def _local(s: pd.Series, tz: str) -> list:
    return _vals(to_offset_string(s, tz).where(pd.to_datetime(s).notna()))


def _utc(s: pd.Series) -> list:
    t = pd.to_datetime(s)
    return _vals(t.dt.strftime("%Y-%m-%dT%H:%M:%SZ").where(t.notna()))


def _date(s: pd.Series) -> list:
    t = pd.to_datetime(s)
    return _vals(t.dt.strftime("%Y-%m-%d").where(t.notna()))


def _ref(kind: str, rid) -> dict | None:
    return None if rid is None else {"reference": f"{kind}/{rid}"}


def _cc(system: str, code, text=None) -> dict:
    out = {"coding": [{"system": system, "code": code}]}
    if text:
        out["text"] = text
    return out


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None}


def _org_id(insurer: str) -> str:
    return insurer.lower()


def _patient_ref(mrn, lis_id=None) -> dict | None:
    if mrn is not None:
        return {"reference": f"Patient/{mrn}"}
    if lis_id is not None:
        # Unlinked laboratory patient: a logical reference by the laboratory's own number.
        return {"identifier": {"system": SID["lis"], "value": lis_id}}
    return None


# ------------------------------------------------------------------ master data

def organizations(cfg: Config) -> list[dict]:
    h = cfg.hospital["hospital"]
    out = [{"resourceType": "Organization", "id": "sgh", "meta": META,
            "identifier": [{"system": SID["org"], "value": h["short_name"]}], "active": True,
            "type": [_cc(f"{THO}/organization-type", "prov")], "name": h["name"]}]
    for dept in cfg.hospital["departments"]:
        out.append({"resourceType": "Organization", "id": f"dept-{dept['code'].lower()}", "meta": META,
                    "identifier": [{"system": SID["org"], "value": dept["code"]}], "active": True,
                    "type": [_cc(f"{THO}/organization-type", "dept")], "name": dept["name"],
                    "partOf": {"reference": "Organization/sgh"}})
    for code, name in INSURERS.items():
        out.append({"resourceType": "Organization", "id": _org_id(code), "meta": META,
                    "identifier": [{"system": SID["org"], "value": code}], "active": True,
                    "type": [_cc(f"{THO}/organization-type", "ins")], "name": name})
    return out


def patients(src: dict) -> Iterator[dict]:
    p = src["pas"]["patients"]
    gender = p["sex"].map({"F": "female", "M": "male"}).fillna("unknown")
    mr = {"coding": [{"system": f"{THO}/v2-0203", "code": "MR"}]}
    return ({"resourceType": "Patient", "id": mrn, "meta": META,
             "identifier": [{"use": "usual", "type": mr, "system": SID["mrn"], "value": mrn}],
             "active": True, "gender": g, "birthDate": dob, "address": [{"use": "home", "district": region}]}
            for mrn, g, dob, region in zip(_vals(p["mrn"]), _vals(gender), _date(p["birth_date"]),
                                           _vals(p["region_code"]), strict=True))


def coverages(src: dict) -> Iterator[dict]:
    p = src["pas"]["patients"]
    return (_clean({"resourceType": "Coverage", "id": f"cov-{mrn}", "meta": META, "status": "active",
                    "subscriberId": member, "beneficiary": {"reference": f"Patient/{mrn}"},
                    "payor": [{"reference": f"Organization/{_org_id(ins)}"}]})
            for mrn, ins, member in zip(_vals(p["mrn"]), _vals(p["insurer_code"]), _vals(p["insurance_no"]),
                                        strict=True))


# ------------------------------------------------------------------ encounters and diagnoses

def encounters(src: dict, tz: str) -> Iterator[dict]:
    v = src["pas"]["visits"]
    dx = src["epr"]["diagnoses"]
    diag = defaultdict(list)
    for visit, seq, kind in zip(_vals(dx["visit_no"]), _vals(dx["seq"]), _vals(dx["dx_type"]), strict=True):
        use = "DD" if kind == "principal" else "CM"
        diag[visit].append({"condition": {"reference": f"Condition/{visit}-dx{seq}"},
                            "use": _cc(f"{THO}/diagnosis-role", use), "rank": int(seq)})
    end = pd.to_datetime(v["discharge_dt"])
    # A discharge stored without a time of day is exported as a date only.
    midnight = end.notna() & (end == end.dt.normalize())
    end_txt = pd.Series(_local(end, tz), index=v.index, dtype="object")
    end_txt[midnight] = end[midnight].dt.strftime("%Y-%m-%d")
    for visit, mrn, cls, adm, dept, ward, start, stop, dcode, status, ed in zip(
            _vals(v["visit_no"]), _vals(v["mrn"]), _vals(v["visit_class"]), _vals(v["admission_type"]),
            _vals(v["department"]), _vals(v["ward"]), _local(v["admit_dt"], tz), _vals(end_txt),
            _vals(v["discharge_code"]), _vals(v["status"]), _vals(v["ed_visit_no"]), strict=True):
        code, display = ENCOUNTER_CLASS[cls]
        hosp = {"admitSource": _cc(CS["admit"], adm, ADMISSION.get(adm))}
        if dcode is not None:
            hosp["dischargeDisposition"] = _cc(CS["discharge"], dcode, DISCHARGE.get(dcode))
        yield _clean({
            "resourceType": "Encounter", "id": visit, "meta": META,
            "identifier": [{"system": SID["visit"], "value": visit}],
            "status": ENCOUNTER_STATUS[status], "class": {"system": f"{THO}/v3-ActCode", "code": code, "display": display},
            "serviceType": _cc(CS["dept"], dept) if dept else None,
            "subject": _ref("Patient", mrn), "period": _clean({"start": start, "end": stop}),
            "diagnosis": diag.get(visit), "hospitalization": hosp,
            "location": [{"location": {"identifier": {"system": SID["ward"], "value": ward}, "display": ward}}] if ward else None,
            "serviceProvider": _ref("Organization", f"dept-{dept.lower()}") if dept else None,
            "partOf": _ref("Encounter", ed)})


def conditions(src: dict, cfg: Config, tz: str) -> Iterator[dict]:
    dx = src["epr"]["diagnoses"]
    mrn = dx["visit_no"].map(src["pas"]["visits"].set_index("visit_no")["mrn"])
    labels = cfg.catalogues["diagnosis_labels"]
    cat = [_cc(f"{THO}/condition-category", "encounter-diagnosis")]
    ver = _cc(f"{THO}/condition-ver-status", "confirmed")
    return (_clean({"resourceType": "Condition", "id": f"{visit}-dx{seq}", "meta": META, "verificationStatus": ver,
                    "category": cat, "code": _cc(ICD10, code, labels.get(code)), "subject": _ref("Patient", m),
                    "encounter": _ref("Encounter", visit), "recordedDate": rec})
            for visit, seq, code, m, rec in zip(_vals(dx["visit_no"]), _vals(dx["seq"]), _vals(dx["icd10"]),
                                                _vals(mrn), _local(dx["recorded_dt"], tz), strict=True))


def procedures(src: dict, cfg: Config, tz: str) -> list[dict]:
    labels = {p["code"]: p["label"] for p in cfg.catalogues["procedures"].values()}
    ep = src["epr"]["procedures"]
    ep = ep.assign(n=ep.groupby("visit_no").cumcount() + 1)
    mrn = ep["visit_no"].map(src["pas"]["visits"].set_index("visit_no")["mrn"])
    out = [_clean({"resourceType": "Procedure", "id": f"{visit}-pr{n}", "meta": META, "status": "completed",
                   "code": _cc(CS["procedure"], code, labels.get(code)), "subject": _ref("Patient", m),
                   "encounter": _ref("Encounter", visit), "performedPeriod": _clean({"start": s, "end": e}),
                   "location": {"identifier": {"system": SID["ward"], "value": loc}, "display": loc}})
           for visit, n, code, m, s, e, loc in zip(_vals(ep["visit_no"]), _vals(ep["n"]), _vals(ep["procedure_code"]),
                                                   _vals(mrn), _local(ep["start_dt"], tz), _local(ep["end_dt"], tz),
                                                   _vals(ep["location"]), strict=True)]
    oc = src["theatre"]["or_cases"]
    out += [_clean({"resourceType": "Procedure", "id": case, "meta": META, "status": "completed",
                    "identifier": [{"system": SID["or_case"], "value": case}],
                    "code": _cc(CS["procedure"], code, text), "subject": _ref("Patient", m),
                    "encounter": _ref("Encounter", visit), "performedPeriod": _clean({"start": s, "end": e}),
                    "location": {"identifier": {"system": SID["room"], "value": room}, "display": room}})
            for case, visit, m, code, text, s, e, room in zip(
                _vals(oc["or_case_id"]), _vals(oc["visit_no"]), _vals(oc["mrn"]), _vals(oc["procedure_code"]),
                _vals(oc["procedure_text"]), _local(oc["patient_in_dt"], tz), _local(oc["patient_out_dt"], tz),
                _vals(oc["room"]), strict=True)]
    return out


# ------------------------------------------------------------------ orders and results

def service_requests(src: dict, cfg: Config, tz: str, lab: pd.DataFrame) -> Iterator[dict]:
    from .messages import order_lines

    orders = src["cpoe"]["orders"]
    mrn_of = src["pas"]["visits"].set_index("visit_no")["mrn"]
    plac = {"coding": [{"system": f"{THO}/v2-0203", "code": "PLAC"}]}
    lab_labels = {k: v["label"] for k, v in cfg.catalogues["lab_tests"].items()}
    exam_labels = {k: v["label"] for k, v in cfg.catalogues["imaging_exams"].items()}
    lines = order_lines(orders[orders["order_type"] == "LAB"])
    lines["id"] = lines["placer_order_no"] + "-" + lines["line"].map("{:02d}".format)
    done_lab = set(lab["placer"].dropna())
    rad = orders[orders["order_type"] == "RAD"].copy()
    rad["id"] = rad["placer_order_no"]
    rad["code"] = rad["order_code"]
    ex = src["ris"]["exams"]
    done_rad = set(ex.loc[ex["report_signed"].notna(), "placer_order_no"])
    for frame, system, labels, done in ((lines, LOINC, lab_labels, done_lab), (rad, CS["exam"], exam_labels, done_rad)):
        for rid, order, visit, code, prio, authored in zip(
                _vals(frame["id"]), _vals(frame["placer_order_no"]), _vals(frame["visit_no"]), _vals(frame["code"]),
                _vals(frame["priority"]), _local(frame["ordered_dt"], tz), strict=True):
            yield _clean({
                "resourceType": "ServiceRequest", "id": rid, "meta": META,
                "identifier": [{"type": plac, "system": SID["placer"], "value": rid}],
                "requisition": {"system": SID["placer"], "value": order},
                "status": "completed" if rid in done else "active", "intent": "order",
                "priority": "stat" if prio == "STAT" else "routine", "code": _cc(system, code, labels.get(code)),
                "subject": _ref("Patient", mrn_of.get(visit)), "encounter": _ref("Encounter", visit),
                "authoredOn": authored})


def observations(src: dict, cfg: Config, lab: pd.DataFrame) -> Iterator[dict]:
    lis = src["lis"]
    spec = lis["specimens"].set_index("specimen_id")
    lp = lis["lab_patients"].set_index("lis_patient_id")
    labels = {k: v["label"] for k, v in cfg.catalogues["lab_tests"].items()}
    lis_id = lab["specimen_id"].map(spec["lis_patient_id"])
    category = [_cc(f"{THO}/observation-category", "laboratory")]
    for rid, sid, loinc, num, text, unit, low, high, flag, collected, issued, placer, visit, pid, mrn in zip(
            _vals(lab["result_id"]), _vals(lab["specimen_id"]), _vals(lab["loinc"]), _vals(lab["value_numeric"]),
            _vals(lab["value_text"]), _vals(lab["unit"]), _vals(lab["ref_low"]), _vals(lab["ref_high"]),
            _vals(lab["flag"]), _utc(lab["specimen_id"].map(spec["collected_utc"])), _utc(lab["resulted_utc"]),
            _vals(lab["placer"]), _vals(lab["specimen_id"].map(spec["visit_no"])), _vals(lis_id),
            _vals(lis_id.map(lp["mrn"])), strict=True):
        r = {"resourceType": "Observation", "id": rid, "meta": META,
             "identifier": [{"system": SID["result"], "value": rid}]}
        if placer:
            r["basedOn"] = [{"reference": f"ServiceRequest/{placer}"}]
        r.update({"status": "final", "category": category, "code": _cc(LOINC, loinc, labels.get(loinc)),
                  "subject": _patient_ref(mrn, pid)})
        if visit:
            r["encounter"] = {"reference": f"Encounter/{visit}"}
        r["effectiveDateTime"] = collected
        r["issued"] = issued
        if num is not None:
            q = {"value": float(num)}
            if unit:
                q.update({"unit": unit, "system": UCUM, "code": unit})
            r["valueQuantity"] = q
        else:
            r["valueString"] = text
        if flag:
            r["interpretation"] = [_cc(f"{THO}/v3-ObservationInterpretation", flag)]
        r["specimen"] = {"identifier": {"system": SID["specimen"], "value": sid}}
        if num is not None and low is not None and high is not None:
            unit_q = {"unit": unit, "system": UCUM, "code": unit} if unit else {}
            r["referenceRange"] = [{"low": {"value": float(low), **unit_q}, "high": {"value": float(high), **unit_q}}]
        yield r


def medication_dispenses(src: dict) -> Iterator[dict]:
    ph = src["pharmacy"]
    d = ph["dispensing"]
    cat = ph["drug_catalogue"].set_index("drug_code")
    text = d["drug_code"].map(cat["inn"]) + " " + d["drug_code"].map(cat["dose_unit"])
    return ({"resourceType": "MedicationDispense", "id": rid, "meta": META,
             "identifier": [{"system": SID["dispense"], "value": rid}], "status": "completed",
             "medicationCodeableConcept": _cc(CS["drug"], code, txt), "subject": {"reference": f"Patient/{mrn}"},
             "context": {"reference": f"Encounter/{visit}"},
             "location": {"identifier": {"system": SID["station"], "value": station}},
             "quantity": {"value": float(q), "unit": "dose", "system": UCUM, "code": "{dose}"},
             "whenHandedOver": day,
             "dosageInstruction": [{"route": _cc(f"{THO}/v2-0162", route)}]}
            for rid, code, txt, mrn, visit, station, q, day, route in zip(
                _vals(d["dispense_id"]), _vals(d["drug_code"]), _vals(text), _vals(d["mrn"]), _vals(d["visit_no"]),
                _vals(d["station"]), _vals(d["quantity"]), _date(d["dispense_date"]),
                _vals(d["drug_code"].map(cat["route"])), strict=True))


# ------------------------------------------------------------------ charges and claims

def charge_items(src: dict, cfg: Config, tz: str, lab: pd.DataFrame) -> Iterator[dict]:
    """Service capture as billing holds it (the same content as the DFT^P03 messages)."""
    rows = []
    oc = src["theatre"]["or_cases"]
    oc = oc[oc["patient_out_dt"].notna()]
    minutes = ((oc["patient_out_dt"] - oc["patient_in_dt"]) / pd.Timedelta(minutes=1)).round()
    when = _local(oc["patient_out_dt"], tz)
    ana = oc["anaesthesia_type"].isin(["general", "spinal"]).tolist()
    for case, visit, mrn, suite, code, text, mins, w, a in zip(
            _vals(oc["or_case_id"]), _vals(oc["visit_no"]), _vals(oc["mrn"]), _vals(oc["suite"]),
            _vals(oc["procedure_code"]), _vals(oc["procedure_text"]), minutes.tolist(), when, ana, strict=True):
        rows.append((f"{case}-1", visit, mrn, CS["procedure"], code, text, 1, None, suite, w))
        rows.append((f"{case}-2", visit, mrn, CS["service"], "TH-MIN", "Theatre room minutes", mins, "min", suite, w))
        if a:
            rows.append((f"{case}-3", visit, mrn, CS["service"], "AN-MIN", "Anaesthesia minutes", mins, "min", "ANA", w))
    ex = src["ris"]["exams"]
    ex = ex[ex["exam_end"].notna()]
    exam_labels = {k: v["label"] for k, v in cfg.catalogues["imaging_exams"].items()}
    for acc, visit, mrn, code, contrast, w in zip(_vals(ex["accession_no"]), _vals(ex["visit_no"]), _vals(ex["mrn"]),
                                                  _vals(ex["exam_code"]), _vals(ex["contrast"]),
                                                  _vals(ex["exam_end"]), strict=True):
        rows.append((f"{acc}-1", visit, mrn, CS["exam"], code, exam_labels.get(code), 1, None, "RAD", w))
        if contrast == "Y":
            rows.append((f"{acc}-2", visit, mrn, CS["service"], "CONTRAST", "Contrast medium", 1, None, "RAD", w))
    lis = src["lis"]
    spec = lis["specimens"].set_index("specimen_id")
    lp = lis["lab_patients"].set_index("lis_patient_id")
    tests = lab[lab["charged"]].sort_values(["specimen_id", "result_id"], kind="stable")
    tests = tests.assign(n=tests.groupby("specimen_id").cumcount() + 1)
    last = lab.groupby("specimen_id")["resulted_utc"].max()
    lab_labels = {k: v["label"] for k, v in cfg.catalogues["lab_tests"].items()}
    lis_id = tests["specimen_id"].map(spec["lis_patient_id"])
    for sid, n, visit, mrn, pid, code, w in zip(
            _vals(tests["specimen_id"]), _vals(tests["n"]), _vals(tests["specimen_id"].map(spec["visit_no"])),
            _vals(lis_id.map(lp["mrn"])), _vals(lis_id), _vals(tests["loinc"]),
            _utc(tests["specimen_id"].map(last)), strict=True):
        rows.append((f"{sid}-{n}", visit, (mrn, pid), LOINC, code, lab_labels.get(code), 1, None, "LAB", w))
    for rid, visit, mrn, system, code, text, qty, unit, cc, w in rows:
        subject = _patient_ref(*mrn) if isinstance(mrn, tuple) else _patient_ref(mrn)
        q = {"value": float(qty)}
        if unit:
            q.update({"unit": unit, "system": UCUM, "code": unit})
        yield _clean({"resourceType": "ChargeItem", "id": rid, "meta": META, "status": "billable",
                           "code": _cc(system, code, text), "subject": subject,
                           "context": _ref("Encounter", visit), "occurrenceDateTime": w, "quantity": q,
                           "performingOrganization": {"identifier": {"system": SID["cost_centre"], "value": cc}},
                           "enteredDate": w})


def claims(src: dict, tz: str) -> list[dict]:
    c = src["coding"]["claims"]
    cases = src["coding"]["coded_cases"].drop_duplicates("visit_no").set_index("visit_no")
    v = src["pas"]["visits"].set_index("visit_no")
    mrn = c["visit_no"].map(v["mrn"])
    start = _date(c["visit_no"].map(v["admit_dt"]))
    end = _date(c["visit_no"].map(v["discharge_dt"]))
    principal = _vals(c["visit_no"].map(cases["principal_dx"]))
    secondary = _vals(c["visit_no"].map(cases["secondary_dx"]))
    procs = _vals(c["visit_no"].map(cases["procedures"]))
    claim_type = _cc(f"{THO}/claim-type", "institutional")
    priority = _cc(f"{THO}/processpriority", "normal")
    out = []
    for cid, visit, m, ins, drg, rw, base, amount, created, s, e, p, sec, pr in zip(
            _vals(c["claim_id"]), _vals(c["visit_no"]), _vals(mrn), _vals(c["insurer_code"]), _vals(c["drg"]),
            _vals(c["relative_weight"]), _vals(c["base_rate"]), _vals(c["amount"]), _date(c["claim_dt"]), start, end,
            principal, secondary, procs, strict=True):
        dx = [(p, "principal")] if p else []
        dx += [(x, "secondary") for x in (sec or "").split(";") if x]
        r = {"resourceType": "Claim", "id": cid, "meta": META, "identifier": [{"system": SID["claim"], "value": cid}],
             "status": "active", "type": claim_type, "use": "claim", "patient": {"reference": f"Patient/{m}"},
             "billablePeriod": _clean({"start": s, "end": e}), "created": created,
             "insurer": {"reference": f"Organization/{_org_id(ins)}"}, "provider": {"reference": "Organization/sgh"},
             "priority": priority}
        if dx:
            r["diagnosis"] = [{"sequence": i, "diagnosisCodeableConcept": _cc(ICD10, code),
                               "type": [_cc(f"{THO}/ex-diagnosistype", kind)]}
                              for i, (code, kind) in enumerate(dx, start=1)]
        codes = [x for x in (pr or "").split(";") if x]
        if codes:
            r["procedure"] = [{"sequence": i, "procedureCodeableConcept": _cc(CS["procedure"], code)}
                              for i, code in enumerate(codes, start=1)]
        r["insurance"] = [{"sequence": 1, "focal": True, "coverage": {"reference": f"Coverage/cov-{m}"}}]
        r["item"] = [{"sequence": 1, "productOrService": _cc(CS["drg"], drg),
                      "unitPrice": {"value": float(base), "currency": "EUR"}, "factor": float(rw),
                      "net": {"value": float(amount), "currency": "EUR"},
                      "encounter": [{"reference": f"Encounter/{visit}"}]}]
        r["total"] = {"value": float(amount), "currency": "EUR"}
        out.append(r)
    return out


def claim_response(claim: dict, created: str) -> dict:
    """The insurer's adjudication of an accepted claim (paid as claimed)."""
    benefit = _cc(f"{THO}/adjudication", "benefit")
    amount = claim["total"]
    return {"resourceType": "ClaimResponse", "id": f"resp-{claim['id']}", "meta": META, "status": "active",
            "type": claim["type"], "use": "claim", "patient": claim["patient"], "created": created,
            "insurer": claim["insurer"], "request": {"reference": f"Claim/{claim['id']}"}, "outcome": "complete",
            "item": [{"itemSequence": 1, "adjudication": [{"category": benefit, "amount": amount}]}],
            "total": [{"category": benefit, "amount": amount}]}


def operation_outcome(claim_id: str, text: str) -> dict:
    """The insurer gateway's answer to a claim it cannot process (HTTP 422)."""
    return {"resourceType": "OperationOutcome", "id": f"oo-{claim_id}", "meta": META,
            "issue": [{"severity": "error", "code": "business-rule", "diagnostics": text}]}


# ------------------------------------------------------------------ validation

class FhirValidator:
    """Official FHIR R4 JSON Schema plus required elements of the StructureDefinitions.

    The schema (draft 6, extended with a switch on `resourceType` for the exported
    types) is checked with `jsonschema-rs`; the required elements come from
    `resources/fhir-r4/required_elements.json`.
    """

    def __init__(self, root: Path) -> None:
        import jsonschema_rs

        res = root / "resources" / "fhir-r4"
        with zipfile.ZipFile(res / "fhir.schema.json.zip") as z:
            full = json.loads(z.read("fhir.schema.json"))
        schema = {"$schema": "http://json-schema.org/draft-07/schema#", "definitions": full["definitions"],
                  "type": "object", "required": ["resourceType"],
                  "properties": {"resourceType": {"enum": VALIDATED_TYPES}},
                  "allOf": [{"if": {"properties": {"resourceType": {"const": t}}},
                             "then": {"$ref": f"#/definitions/{t}"}} for t in VALIDATED_TYPES]}
        self._validator = jsonschema_rs.Draft7Validator(schema)
        req = json.loads((res / "required_elements.json").read_text(encoding="utf-8"))
        self.required = {t: [e["path"].split(".")[1:] for e in v] for t, v in req["elements"].items()}

    @staticmethod
    def _has(node, parts: list[str]) -> bool:
        head, rest = parts[0], parts[1:]
        if head.endswith("[x]"):
            prefix = head[:-3]
            keys = [k for k in node if k.startswith(prefix) and k[len(prefix):len(prefix) + 1].isupper()]
            if not keys:
                return bool(rest)
            value = node[keys[0]]
        elif head not in node:
            # A missing parent leaves its children unconstrained; a missing target fails.
            return bool(rest)
        else:
            value = node[head]
        if not rest:
            return True
        items = value if isinstance(value, list) else [value]
        return all(FhirValidator._has(v, rest) for v in items if isinstance(v, dict))

    def errors(self, resource: dict) -> list[str]:
        if not self._validator.is_valid(resource):
            return [f"schema: {e.message[:300]}" for e in self._validator.iter_errors(resource)][:5]
        rtype = resource["resourceType"]
        return [f"required: {rtype}.{'.'.join(p)}" for p in self.required.get(rtype, [])
                if not self._has(resource, p)]

    def check(self, resources: list[dict]) -> dict:
        """Validate every resource; returns counts and the first errors."""
        bad, first = 0, []
        for r in resources:
            e = self.errors(r)
            if e:
                bad += 1
                if len(first) < 10:
                    first.append({"id": r.get("id"), "errors": e})
        return {"resources": len(resources), "invalid": bad, "first_errors": first}


# ------------------------------------------------------------------ bulk export

def export_type(rtype: str, resources: Iterable[dict], validator: FhirValidator, out: Path | None) -> tuple[dict, list]:
    """Validate the resources of one type and, if `out` is given, stream them to
    `<out>/<type>.ndjson.gz` (gzip without a time stamp, so files are byte-identical
    across runs). Without `out` the resources are kept and returned (tests, demos)."""
    kept: list[dict] = []
    n = bad = 0
    first: list[dict] = []
    fh = gz = None
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        fh = (out / f"{rtype}.ndjson.gz").open("wb")
        gz = gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0, compresslevel=6)
    try:
        for r in resources:
            n += 1
            e = validator.errors(r)
            if e:
                bad += 1
                if len(first) < 10:
                    first.append({"id": r.get("id"), "errors": e})
            if gz is not None:
                gz.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                gz.write(b"\n")
            else:
                kept.append(r)
    finally:
        if gz is not None:
            gz.close()
            fh.close()
    return {"resources": n, "invalid": bad, "first_errors": first}, kept


def write_export_manifest(counts: dict[str, int], out: Path, transaction_time: str) -> dict:
    """The completion manifest of a system-level `$export` (FHIR Bulk Data Access)."""
    output = [{"type": t, "url": f"{BASE}/bulk/{t}.ndjson.gz", "count": counts.get(t, 0)} for t in EXPORT_TYPES]
    manifest = {"transactionTime": transaction_time, "request": f"{BASE}/fhir/$export",
                "requiresAccessToken": True, "output": output, "error": [],
                "extension": {f"{BASE}/StructureDefinition/data-origin": SYNTHETIC_NOTICE,
                              f"{BASE}/StructureDefinition/file-compression": "gzip"}}
    out.mkdir(parents=True, exist_ok=True)
    (out / "export.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest
