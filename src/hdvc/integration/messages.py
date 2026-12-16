"""Outbound HL7 v2.5.1 messages of the source systems.

Each builder reads one source system's records (layer L2) and writes the messages
that system sends to the integration engine: one row per message with the channel,
the message type, the time the triggering record was stored and the message body
(every segment after MSH). `assemble` then adds the sending delay, the message
control id of the sending application and the MSH segment.

Conventions (docs/methods/L3_integration.md):

* names are never sent: PID-5 carries the HL7 name type S ("coded pseudo-name to
  ensure anonymity") with the value SYNTHETIC;
* identifiers carry an assigning authority (SGH for the PAS, SGH-LIS for the
  laboratory) and an identifier type (MR medical record number, PI patient internal
  identifier, VN visit number);
* each application stamps times with its own clock: most send local time without an
  offset, the laboratory sends UTC (+0000), radiology sends the local offset.

The builders work on whole columns (pandas string operations), so a year of
messages for the full-scale hospital is built in seconds.
"""

from __future__ import annotations

import textwrap
from collections.abc import Callable

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams, lognormal_from_median
from ..timeutil import to_utc
from .er7 import ENCODING_CHARACTERS, FIELD, SEGMENT_END, date8, dtm, esc

# Clock of each sending application (L2 conventions).
CLOCK = {"pas": "local", "epr": "local", "cpoe": "local", "lis": "utc", "ris": "offset",
         "pharmacy": "local", "theatre": "local", "coding": "local"}
ID_PREFIX = {"pas": "PAS", "epr": "EPR", "cpoe": "CPOE", "lis": "LIS", "ris": "RIS", "pharmacy": "PHA",
             "theatre": "OR", "coding": "BIL"}
# MSH-9.3 message structure (HL7 v2.5.1, chapter 2 table 0354).
STRUCTURE = {"ADT^A01": "ADT_A01", "ADT^A02": "ADT_A02", "ADT^A03": "ADT_A03", "ADT^A04": "ADT_A01",
             "ADT^A08": "ADT_A01", "SIU^S12": "SIU_S12", "SIU^S26": "SIU_S12", "OML^O21": "OML_O21",
             "ORU^R01": "ORU_R01", "OMG^O19": "OMG_O19", "RDS^O13": "RDS_O13", "MDM^T02": "MDM_T02",
             "DFT^P03": "DFT_P03"}

# SCH-16 / SCH-20: appointments are booked by the outpatient booking office (no person).
BOOKING_OFFICE = "OPC-BOOKING^^^^^^^^SGH"
# PV1-2 patient class (HL7 table 0004): a day case is an outpatient with PV1-18 "DC".
PATIENT_CLASS = {"I": "I", "D": "O", "E": "E", "O": "O"}
# PV1-4 admission type (HL7 table 0007).
ADMISSION_TYPE = {"EM": "E", "EL": "C", "BI": "L", "DC": "C", "ED": "E", "OP": "R"}


# ------------------------------------------------------------------ column helpers

def _s(x, index=None) -> pd.Series:
    """A string Series with "" for missing values; scalars are broadcast to `index`."""
    if not isinstance(x, pd.Series):
        return pd.Series("" if x is None else str(x), index=index, dtype="str")
    return x.astype("object").where(x.notna(), "").astype("str")


def _id(values: pd.Series, suffix: str) -> pd.Series:
    """An identifier with its components (e.g. "^^^SGH^MR"), or "" if missing."""
    return (_s(values) + suffix).where(values.notna(), "")


def _num(values: pd.Series) -> pd.Series:
    """Numbers without trailing zeros ("" for missing)."""
    return values.map(lambda v: "" if pd.isna(v) else f"{v:g}").astype("str")


def _segment(name: str, fields: dict[int, object], index) -> pd.Series:
    """A segment from {field number: value}; empty trailing components and fields are dropped."""
    cols = []
    for i in range(1, max(fields) + 1):
        v = fields.get(i, "")
        if isinstance(v, pd.Series):
            cols.append(_s(v).str.replace(r"\^+$", "", regex=True))
        else:
            cols.append(_s(v, index))
    seg = pd.Series(name, index=index, dtype="str").str.cat(cols, sep=FIELD)
    return seg.str.replace(r"\|+$", "", regex=True)


def _cat(*segs: pd.Series) -> pd.Series:
    """Join segments; empty optional segments are left out."""
    out = segs[0]
    for s in segs[1:]:
        out = out.where(s == "", out + SEGMENT_END + s)
    return out


def _joined(keys: pd.Series, seg: pd.Series) -> pd.Series:
    """Join the segments of consecutive rows with the same key (rows grouped together)."""
    k = keys.to_numpy()
    starts = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    if len(starts) != pd.unique(k).size:
        raise ValueError("rows of a message are not contiguous")
    ends = np.r_[starts[1:], len(k)]
    vals = seg.tolist()
    return pd.Series([SEGMENT_END.join(vals[a:b]) for a, b in zip(starts, ends, strict=True)], index=k[starts])


def _frame(source: str, channel: str, message_type, stored_utc, visit_no, body) -> pd.DataFrame:
    out = pd.DataFrame({"source": source, "channel": channel, "message_type": message_type,
                        "stored_utc": stored_utc, "visit_no": visit_no, "body": body})
    return out.reset_index(drop=True)


def _ris_dtm(iso: pd.Series) -> pd.Series:
    """RIS ISO strings with offset (2025-03-01T10:15:00+01:00) -> 20250301101500+0100."""
    return _s(iso).str.replace(r"[-:T]", "", regex=True)


def _ris_utc(iso: pd.Series) -> pd.Series:
    return pd.to_datetime(iso, utc=True).dt.tz_localize(None)


def _reindexed(values, index) -> pd.Series:
    return pd.Series(np.asarray(values), index=index)


# ------------------------------------------------------------------ shared segments

class Directory:
    """Patient and visit facts the sending systems hold (fed by the PAS)."""

    def __init__(self, src: dict) -> None:
        pas = src["pas"]
        p = pas["patients"].set_index("mrn")
        self.dob = date8(p["birth_date"])
        self.sex = p["sex"]
        self.region = p["region_code"]
        self.insurer = p["insurer_code"]
        self.insurance_no = p["insurance_no"]
        v = pas["visits"].set_index("visit_no")
        self.visit_mrn = v["mrn"]
        self.visit_class = v["visit_class"]
        self.visit_type = v["admission_type"]
        self.visit_dept = v["department"]
        self.visit_ward = v["ward"]
        self.visit_admit = v["admit_dt"]
        self.visit_discharge = v["discharge_dt"]
        self.visit_dcode = v["discharge_code"]

    def pid(self, mrn: pd.Series, lab_id: pd.Series | None = None, dob=None, sex=None) -> pd.Series:
        """PID with the MRN (type MR) and, from the laboratory, its own patient number (PI)."""
        ids = _id(mrn, "^^^SGH^MR")
        if lab_id is not None:
            lab = _id(lab_id, "^^^SGH-LIS^PI")
            ids = (ids + "~" + lab).where(mrn.notna(), lab)
        dob = mrn.map(self.dob) if dob is None else dob
        sex = mrn.map(self.sex) if sex is None else sex
        region = _id(mrn.map(self.region), "")
        return _segment("PID", {1: "1", 3: ids, 5: "SYNTHETIC^^^^^^S", 7: dob, 8: sex,
                                11: ("^^^^^^^" + region).where(region != "", "")}, mrn.index)

    def pv1(self, visit_no: pd.Series, clock: str, tz: str, location=None, prior=None,
            discharge: bool = False, discharge_dt=None, visit_id: bool = True) -> pd.Series:
        cls = visit_no.map(self.visit_class)
        vtype = visit_no.map(self.visit_type)
        loc = _id(visit_no.map(self.visit_ward), "^^^SGH") if location is None else location
        fields = {1: "1", 2: cls.map(PATIENT_CLASS).fillna("U"), 3: loc, 4: vtype.map(ADMISSION_TYPE),
                  10: visit_no.map(self.visit_dept), 18: vtype,
                  44: dtm(visit_no.map(self.visit_admit), clock, tz)}
        if visit_id:
            fields[19] = _id(visit_no, "^^^SGH^VN")
        if prior is not None:
            fields[6] = prior
        if discharge:
            fields[36] = visit_no.map(self.visit_dcode)
            d = pd.to_datetime(visit_no.map(self.visit_discharge) if discharge_dt is None else discharge_dt)
            # A discharge stored without a time of day is sent as a date only.
            midnight = d.notna() & (d == d.dt.normalize())
            fields[45] = dtm(d, clock, tz).where(~midnight, date8(d))
        return _segment("PV1", fields, visit_no.index)

    def in1(self, mrn: pd.Series) -> pd.Series:
        ins = mrn.map(self.insurer)
        seg = _segment("IN1", {1: "1", 2: "BASIC^Basic cover^SGH-PLAN", 3: _id(ins, "^^^SGH"),
                               36: mrn.map(self.insurance_no)}, mrn.index)
        return seg.where(ins.notna(), "")


# ------------------------------------------------------------------ IF-01 ADT

def adt(src: dict, d: Directory, cfg: Config, tz: str, rng: np.random.Generator) -> pd.DataFrame:
    ev = src["pas"]["adt_events"]
    # Emergency registrations are often completed later: patient update (A08).
    share = float(cfg.interfaces["adt_update_share_ed"])
    ed_reg = ev[(ev["event_type"] == "A04") & (ev["ward"] == "ED")]
    upd = ed_reg[rng.random(len(ed_reg)) < share].copy()
    upd["event_type"] = "A08"
    upd["recorded_dt"] = (upd["recorded_dt"] + pd.to_timedelta(rng.uniform(1, 48, len(upd)), unit="h")).dt.floor("s")
    upd["event_dt"] = upd["recorded_dt"]
    ev = pd.concat([ev, upd], ignore_index=True)
    ev = ev.sort_values(["recorded_dt", "event_id"], kind="stable").reset_index(drop=True)

    clock, t = CLOCK["pas"], ev["event_type"]
    evn = _segment("EVN", {1: t, 2: dtm(ev["recorded_dt"], clock, tz), 6: dtm(ev["event_dt"], clock, tz)}, ev.index)
    loc = _s(ev["ward"]) + "^^" + _s(ev["bed"]) + "^SGH"
    prior = _id(ev["prior_ward"], "^^^SGH")
    dis = t == "A03"
    pv1 = d.pv1(ev["visit_no"], clock, tz, location=loc, prior=prior, discharge=True,
                discharge_dt=ev["event_dt"].where(dis))
    pv1 = pv1.where(dis, d.pv1(ev["visit_no"], clock, tz, location=loc, prior=prior))
    in1 = d.in1(ev["mrn"]).where(t.isin(["A01", "A04", "A08"]), "")
    body = _cat(evn, d.pid(ev["mrn"]), pv1, in1)
    return _frame("pas", "IF-01", "ADT^" + t, to_utc(ev["recorded_dt"], tz), ev["visit_no"], body)


# ------------------------------------------------------------------ IF-02 scheduling

def siu(src: dict, d: Directory, cfg: Config, tz: str, rng: np.random.Generator) -> pd.DataFrame:
    ap = src["pas"]["appointments"]
    minutes = {f"OPC-{c['dept']}": int(c["minutes"]) for c in cfg.casemix["outpatient"]}
    ap = ap.assign(minutes=ap["clinic"].map(minutes).fillna(20).astype(int))
    booked = ap.assign(trigger="S12", stored=ap["booked_dt"], filler_status="Booked",
                       reason="NEW^New appointment^SGH-SCH")
    dna = ap[ap["status"] == "DNA"]
    dna = dna.assign(trigger="S26",
                     stored=(dna["appointment_dt"] + pd.to_timedelta(rng.uniform(30, 240, len(dna)), unit="m")).dt.floor("s"),
                     filler_status="Noshow", reason="NOSHOW^Patient did not arrive^SGH-SCH")
    m = pd.concat([booked, dna], ignore_index=True).sort_values(["stored", "appt_id"], kind="stable")
    m = m.reset_index(drop=True)
    clock, i = CLOCK["pas"], m.index
    start = dtm(m["appointment_dt"], clock, tz)
    end = dtm(m["appointment_dt"] + pd.to_timedelta(m["minutes"], unit="m"), clock, tz)
    appt = _s(m["appt_id"]) + "^SGH-PAS"
    kind = m["appointment_type"].map({"new": "NEW^New patient^SGH-SCH", "follow-up": "FU^Follow-up^SGH-SCH",
                                      "pre-assessment": "PRE^Pre-operative assessment^SGH-SCH"})
    sch = _segment("SCH", {1: appt, 2: appt, 6: m["reason"], 7: kind,
                           11: "^^" + _s(m["minutes"]) + "^" + start + "^" + end, 16: BOOKING_OFFICE,
                           20: BOOKING_OFFICE, 25: m["filler_status"]}, i)
    loc = _s(m["clinic"]) + "^" + _s(m["room"]) + "^^SGH"
    pv1 = _segment("PV1", {1: "1", 2: "O", 3: loc, 4: "R", 10: m["clinic"].str.replace("OPC-", "", regex=False)}, i)
    rgs = pd.Series("RGS|1|A", index=i, dtype="str")
    ail = _segment("AIL", {1: "1", 2: "A", 3: loc, 6: start, 9: m["minutes"], 10: "min^minute^UCUM"}, i)
    body = _cat(sch, d.pid(m["mrn"]), pv1, rgs, ail)
    # The visit number exists only once the patient has arrived.
    return _frame("pas", "IF-02", "SIU^" + m["trigger"], to_utc(m["stored"], tz), pd.Series(pd.NA, index=i), body)


# ------------------------------------------------------------------ IF-03 / IF-05 orders

def order_lines(orders: pd.DataFrame) -> pd.DataFrame:
    """One row per ordered test, numbered within its order (placer number ORD...-NN)."""
    o = orders.assign(code=orders["order_code"].str.split(",")).explode("code")
    o["line"] = o.groupby("placer_order_no", sort=False).cumcount() + 1
    return o.reset_index(drop=True)


def _lab_label(cfg: Config) -> dict:
    return {k: v["label"] for k, v in cfg.catalogues["lab_tests"].items()}


def oml(src: dict, d: Directory, cfg: Config, tz: str, rng) -> pd.DataFrame:
    orders = src["cpoe"]["orders"]
    lab = orders[orders["order_type"] == "LAB"]
    lines = order_lines(lab)
    clock, li = CLOCK["cpoe"], lines.index
    placer = _s(lines["placer_order_no"]) + "-" + lines["line"].map("{:02d}".format) + "^SGH-CPOE"
    service = _s(lines["code"]) + "^" + lines["code"].map(_lab_label(cfg)).map(esc) + "^LN"
    prio = lines["priority"].map({"STAT": "S^Stat^HL70485", "ROUTINE": "R^Routine^HL70485"})
    orc = _segment("ORC", {1: "NW", 2: placer, 4: _s(lines["placer_order_no"]) + "^SGH-CPOE", 5: "IP",
                           9: dtm(lines["ordered_dt"], clock, tz), 13: _id(lines["ordering_unit"], "^^^SGH")}, li)
    tq1 = _segment("TQ1", {1: "1", 9: prio}, li)
    obr = _segment("OBR", {1: lines["line"], 2: placer, 4: service}, li)
    lines["seg"] = orc + SEGMENT_END + tq1 + SEGMENT_END + obr
    per = _joined(lines["placer_order_no"], lines["seg"])
    head = lab.set_index("placer_order_no")
    mrn = head["visit_no"].map(d.visit_mrn)
    body = d.pid(mrn) + SEGMENT_END + d.pv1(head["visit_no"], clock, tz) + SEGMENT_END + per.reindex(head.index)
    return _frame("cpoe", "IF-03", "OML^O21", to_utc(head["ordered_dt"], tz), head["visit_no"], body)


def omg(src: dict, d: Directory, cfg: Config, tz: str, rng) -> pd.DataFrame:
    """Imaging orders: OMG^O19, the order message of the IHE RAD HL7 v2.5.1 option (RAD-2)."""
    orders = src["cpoe"]["orders"]
    rad = orders[orders["order_type"] == "RAD"].reset_index(drop=True)
    labels = {k: v["label"] for k, v in cfg.catalogues["imaging_exams"].items()}
    clock, i = CLOCK["cpoe"], rad.index
    placer = _s(rad["placer_order_no"]) + "^SGH-CPOE"
    service = _s(rad["order_code"]) + "^" + rad["order_code"].map(labels).map(esc) + "^SGH-RAD"
    orc = _segment("ORC", {1: "NW", 2: placer, 5: "IP", 9: dtm(rad["ordered_dt"], clock, tz),
                           13: _id(rad["ordering_unit"], "^^^SGH")}, i)
    tq1 = _segment("TQ1", {1: "1", 9: rad["priority"].map({"STAT": "S^Stat^HL70485", "ROUTINE": "R^Routine^HL70485"})}, i)
    obr = _segment("OBR", {1: "1", 2: placer, 4: service, 24: "RAD"}, i)
    mrn = rad["visit_no"].map(d.visit_mrn)
    body = _cat(d.pid(mrn), d.pv1(rad["visit_no"], clock, tz), orc, tq1, obr)
    return _frame("cpoe", "IF-05", "OMG^O19", to_utc(rad["ordered_dt"], tz), rad["visit_no"], body)


# ------------------------------------------------------------------ IF-04 laboratory results

def result_batches(res: pd.DataFrame, gap_minutes: float = 30) -> pd.Series:
    """Results of a specimen leave in transmissions: a new one after a gap of 30 minutes."""
    r = res.sort_values(["specimen_id", "resulted_utc", "result_id"], kind="stable")
    t = r["resulted_utc"]
    new = (r["specimen_id"] != r["specimen_id"].shift()) | ((t - t.shift()) > pd.Timedelta(minutes=gap_minutes))
    return new.cumsum().reindex(res.index)


def _lab_patient(d: Directory, lis: dict, specimen_ids: pd.Series):
    """PID and PV1 of laboratory messages: the LIS knows the MRN only if the patient was linked."""
    spec = lis["specimens"].set_index("specimen_id")
    lp = lis["lab_patients"].set_index("lis_patient_id")
    idx = specimen_ids.index
    lis_id = _reindexed(specimen_ids.map(spec["lis_patient_id"]), idx)
    mrn = lis_id.map(lp["mrn"])
    pid = d.pid(mrn, lis_id, dob=date8(lis_id.map(lp["birth_date"])), sex=lis_id.map(lp["sex"]))
    visit = _reindexed(specimen_ids.map(spec["visit_no"]), idx)
    pv1 = _segment("PV1", {1: "1", 2: visit.map(d.visit_class).map(PATIENT_CLASS).fillna("U"),
                           19: _id(visit, "^^^SGH^VN")}, idx)
    return pid, pv1, visit


def lab_results(src: dict) -> pd.DataFrame:
    """LIS results matched to the order lines they answer.

    A test ordered twice is a serial test (troponin at 0 h and 3 h) and each draw is a
    specimen of its own: the result on the k-th specimen of a container in a request
    answers the k-th line of that test in the order. A second result of the same test
    on the same specimen is a duplicate: it is sent again, refers to the same line and
    is not charged. Specimens of unlinked patients have no order.
    """
    lis = src["lis"]
    spec = lis["specimens"].sort_values(["request_no", "specimen_type", "collected_utc", "specimen_id"], kind="stable")
    draw = spec.groupby(["request_no", "specimen_type"]).cumcount() + 1
    spec = spec.assign(draw=draw.to_numpy()).set_index("specimen_id")
    res = lis["results"].sort_values(["specimen_id", "loinc", "resulted_utc", "result_id"], kind="stable")
    res = res.assign(placer_root=res["specimen_id"].map(spec["placer_order_no"]),
                     occ=res["specimen_id"].map(spec["draw"]),
                     repeat=res.groupby(["specimen_id", "loinc"]).cumcount())
    orders = src["cpoe"]["orders"]
    lines = order_lines(orders[orders["order_type"] == "LAB"])
    lines = lines.assign(occ=lines.groupby(["placer_order_no", "code"]).cumcount() + 1)
    key = lines.rename(columns={"placer_order_no": "placer_root", "code": "loinc"})[["placer_root", "loinc", "occ", "line"]]
    res = res.merge(key, how="left", on=["placer_root", "loinc", "occ"])
    first = key[key["occ"] == 1].drop(columns="occ").rename(columns={"line": "first_line"})
    res = res.merge(first, how="left", on=["placer_root", "loinc"])
    res["charged"] = res["repeat"] == 0
    res["line"] = res["line"].fillna(res["first_line"])
    res = res.drop(columns="repeat")
    no = res["line"].map(lambda n: "" if pd.isna(n) else f"-{int(n):02d}")
    res["placer"] = (_s(res["placer_root"]) + no).where(res["placer_root"].notna())
    return res.drop(columns=["first_line"])


def oru_lab(src: dict, d: Directory, cfg: Config, tz: str, rng) -> pd.DataFrame:
    lis = src["lis"]
    spec = lis["specimens"].set_index("specimen_id")
    res = lab_results(src)
    res["batch"] = result_batches(res)
    res = res.sort_values(["batch", "result_id"], kind="stable").reset_index(drop=True)
    placer = res["placer"]
    root = res["placer_root"]
    res["k"] = res.groupby("batch").cumcount() + 1

    clock, ri = CLOCK["lis"], res.index
    collected = dtm(res["specimen_id"].map(spec["collected_utc"]), clock, tz)
    resulted = dtm(res["resulted_utc"], clock, tz)
    service = _s(res["loinc"]) + "^" + res["loinc"].map(_lab_label(cfg)).map(esc) + "^LN"
    obr = _segment("OBR", {1: res["k"], 2: _id(placer.where(root.notna()), "^SGH-CPOE"),
                           3: _s(res["specimen_id"]) + "-" + res["k"].map("{:02d}".format) + "^SGH-LIS", 4: service,
                           7: collected, 14: dtm(res["specimen_id"].map(spec["received_utc"]), clock, tz),
                           22: resulted, 24: "LAB", 25: "F"}, ri)
    numeric = res["value_numeric"].notna()
    value = _num(res["value_numeric"]).where(numeric, _s(res["value_text"]).map(esc))
    units = _id(res["unit"].where(numeric), "^^UCUM")
    ref = (_num(res["ref_low"]) + "-" + _num(res["ref_high"])).where(res["ref_low"].notna() & res["ref_high"].notna(), "")
    obx = _segment("OBX", {1: "1", 2: pd.Series(np.where(numeric, "NM", "ST"), index=ri), 3: service, 5: value,
                           6: units, 7: ref, 8: res["flag"], 11: res["status"], 14: collected, 19: resulted}, ri)
    res["seg"] = obr + SEGMENT_END + obx
    per = res.groupby("batch", sort=False).agg(specimen=("specimen_id", "first"), stored=("resulted_utc", "max"))
    per["seg"] = _joined(res["batch"], res["seg"])
    pid, pv1, visit = _lab_patient(d, lis, per["specimen"])
    body = pid + SEGMENT_END + pv1 + SEGMENT_END + per["seg"]
    return _frame("lis", "IF-04", "ORU^R01", per["stored"], visit, body)


# ------------------------------------------------------------------ IF-06 imaging reports

def oru_rad(src: dict, d: Directory, cfg: Config, tz: str, rng) -> pd.DataFrame:
    ex = src["ris"]["exams"]
    ex = ex[ex["report_signed"].notna()].reset_index(drop=True)
    labels = {k: v["label"] for k, v in cfg.catalogues["imaging_exams"].items()}
    i = ex.index
    label = ex["exam_code"].map(labels)
    service = _s(ex["exam_code"]) + "^" + label.map(esc) + "^SGH-RAD"
    signed = _ris_dtm(ex["report_signed"])
    obr = _segment("OBR", {1: "1", 2: _id(ex["placer_order_no"], "^SGH-CPOE"), 3: _s(ex["accession_no"]) + "^SGH-RIS",
                           4: service, 7: _ris_dtm(ex["exam_start"]), 8: _ris_dtm(ex["exam_end"]), 22: signed,
                           24: "RAD", 25: "F"}, i)
    text = ("SYNTHETIC REPORT. " + label + " performed. No findings text is generated by this model.").map(esc)
    imp = _segment("OBX", {1: "1", 2: "TX", 3: "18782-3^Radiology Study observation (narrative)^LN", 5: text,
                           11: "F", 14: signed}, i)
    uid = _segment("OBX", {1: "2", 2: "ST", 3: "110180^Study Instance UID^DCM", 5: ex["study_instance_uid"],
                           11: "F"}, i)
    body = _cat(d.pid(ex["mrn"]), d.pv1(ex["visit_no"], CLOCK["ris"], tz), obr, imp, uid)
    return _frame("ris", "IF-06", "ORU^R01", _ris_utc(ex["report_signed"]), ex["visit_no"], body)


# ------------------------------------------------------------------ IF-07 dispensing

def rds(src: dict, d: Directory, cfg: Config, tz: str, rng: np.random.Generator) -> pd.DataFrame:
    ph = src["pharmacy"]
    cat = ph["drug_catalogue"].set_index("drug_code")
    disp = ph["dispensing"].copy()
    # The unit-dose run of a day leaves the pharmacy between 06:00 and 08:00.
    day = disp.groupby(["visit_no", "dispense_date"], sort=False).ngroup().to_numpy()
    run_at = rng.uniform(360, 480, int(day.max()) + 1)[day]
    disp["stored"] = (disp["dispense_date"] + pd.to_timedelta(run_at, unit="m")).dt.floor("s")
    # A patient who arrives after the morning run is not in it: the items of that day are
    # dispensed on request, 30 to 120 minutes after admission, and never after discharge
    # (D-055).
    visits = src["pas"]["visits"].set_index("visit_no")
    admit = disp["visit_no"].map(visits["admit_dt"])
    leave = disp["visit_no"].map(visits["discharge_dt"])
    on_request = admit + pd.to_timedelta(rng.uniform(30, 120, int(day.max()) + 1)[day], unit="m")
    on_request = on_request.where(leave.isna() | (on_request < leave), admit + (leave - admit) / 2)
    late = admit.notna() & (disp["stored"] < admit)
    disp.loc[late, "stored"] = on_request[late].dt.floor("s")
    disp = disp.sort_values(["stored", "visit_no", "dispense_date", "dispense_id"], kind="stable").reset_index(drop=True)
    disp["msg"] = disp.groupby(["visit_no", "dispense_date"], sort=False).ngroup()
    clock, i = CLOCK["pharmacy"], disp.index
    when = dtm(disp["stored"], clock, tz)
    code = disp["drug_code"]
    give = _s(code) + "^" + (code.map(cat["inn"]) + " " + code.map(cat["dose_unit"])).map(esc) + "^SGH-DRUG"
    rx = _s(disp["dispense_id"]) + "^SGH-PHARM"
    orc = _segment("ORC", {1: "RE", 2: rx, 3: rx, 5: "CM", 9: when}, i)
    # RXD-13 (dispense-to location) carries each item's station: one message holds all
    # items of a visit and day, and the items need not share a station.
    rxd = _segment("RXD", {1: "1", 2: give, 3: when, 4: _num(disp["quantity"]), 5: "{dose}^dose^UCUM",
                           7: disp["dispense_id"], 13: _s(disp["station"]) + "^^^SGH"}, i)
    rxr = _segment("RXR", {1: _s(code.map(cat["route"])) + "^^HL70162"}, i)
    disp["seg"] = orc + SEGMENT_END + rxd + SEGMENT_END + rxr
    per = disp.groupby("msg", sort=False).agg(visit=("visit_no", "first"), mrn=("mrn", "first"),
                                              station=("station", "first"), stored=("stored", "first"))
    per["seg"] = _joined(disp["msg"], disp["seg"])
    hdr = d.pid(per["mrn"]) + SEGMENT_END + d.pv1(per["visit"], clock, tz, location=_s(per["station"]) + "^^^SGH")
    return _frame("pharmacy", "IF-07", "RDS^O13", to_utc(per["stored"], tz), per["visit"],
                  hdr + SEGMENT_END + per["seg"])


# ------------------------------------------------------------------ IF-08 documents

def text_lines(text: str, width: int = 120) -> list[str]:
    """Split a text into sentences, wrapped at `width` characters (TX lines)."""
    out = []
    for sentence in str(text).replace(". ", ".\n").split("\n"):
        out.extend(textwrap.wrap(sentence, width) or [""])
    return out


def mdm(src: dict, d: Directory, cfg: Config, tz: str, rng) -> pd.DataFrame:
    lt = src["epr"]["discharge_letters"]
    lt = lt[lt["signed_dt"].notna()].sort_values(["signed_dt", "letter_id"], kind="stable").reset_index(drop=True)
    clock, i = CLOCK["epr"], lt.index
    signed, created = dtm(lt["signed_dt"], clock, tz), dtm(lt["created_dt"], clock, tz)
    evn = _segment("EVN", {1: "T02", 2: signed}, i)
    # TXA-22 (PPN): component 15 is the time the document was authenticated.
    txa = _segment("TXA", {1: "1", 2: "DS", 3: "TX", 4: created, 6: created, 12: _s(lt["letter_id"]) + "^SGH-EPR",
                           17: "AU", 22: "^" * 14 + signed}, i)
    # The text travels as one OBX (type TX) per line, as many document feeds send it.
    lines = lt["text"].map(text_lines).explode()
    k = lines.groupby(level=0).cumcount() + 1
    obx = _segment("OBX", {1: k, 2: "TX", 3: "18842-5^Discharge summary^LN", 5: lines.map(esc), 11: "F"}, lines.index)
    obx = _joined(pd.Series(obx.index, index=obx.index), obx)
    mrn = lt["visit_no"].map(d.visit_mrn)
    body = _cat(evn, d.pid(mrn), d.pv1(lt["visit_no"], clock, tz, discharge=True), txa, obx)
    return _frame("epr", "IF-08", "MDM^T02", to_utc(lt["signed_dt"], tz), lt["visit_no"], body)


# ------------------------------------------------------------------ IF-09 service capture

def _ft1(i, n, when, code, qty, dept, performer=None) -> pd.Series:
    # FT1-4 transaction date is a date range (DR): the start is enough.
    fields = {1: n, 4: when, 5: when, 6: "CG", 7: code, 10: qty, 13: dept}
    if performer is not None:
        fields[20] = performer
    return _segment("FT1", fields, i)


def dft(src: dict, d: Directory, cfg: Config, tz: str, rng) -> pd.DataFrame:
    frames = []
    # Theatre: the procedure, room minutes and anaesthesia minutes, at the end of the case.
    oc = src["theatre"]["or_cases"]
    oc = oc[oc["patient_out_dt"].notna()].reset_index(drop=True)
    clock, i = CLOCK["theatre"], oc.index
    when = dtm(oc["patient_out_dt"], clock, tz)
    minutes = ((oc["patient_out_dt"] - oc["patient_in_dt"]) / pd.Timedelta(minutes=1)).round().astype(int)
    dept = _s(oc["suite"]) + "^" + _s(oc["suite"]) + "^SGH-CC"
    proc = _s(oc["procedure_code"]) + "^" + oc["procedure_text"].map(esc) + "^SGH-PRC"
    ana = oc["anaesthesia_type"].isin(["general", "spinal"])
    body = _cat(_segment("EVN", {1: "P03", 2: when}, i), d.pid(oc["mrn"]), d.pv1(oc["visit_no"], clock, tz),
                _ft1(i, "1", when, proc, "1", dept, _id(oc["surgeon_id"], "^^^^^^^^SGH")),
                _ft1(i, "2", when, "TH-MIN^Theatre room minutes^SGH-SVC", minutes, dept),
                _ft1(i, "3", when, "AN-MIN^Anaesthesia minutes^SGH-SVC", minutes, "ANA^ANA^SGH-CC").where(ana, ""))
    frames.append(_frame("theatre", "IF-09", "DFT^P03", to_utc(oc["patient_out_dt"], tz), oc["visit_no"], body))

    # Radiology: the examination and, where used, contrast medium.
    ex = src["ris"]["exams"]
    ex = ex[ex["exam_end"].notna()].reset_index(drop=True)
    labels = {k: v["label"] for k, v in cfg.catalogues["imaging_exams"].items()}
    i = ex.index
    when = _ris_dtm(ex["exam_end"])
    code = _s(ex["exam_code"]) + "^" + ex["exam_code"].map(labels).map(esc) + "^SGH-RAD"
    contrast = _ft1(i, "2", when, "CONTRAST^Contrast medium^SGH-SVC", "1", "RAD^RAD^SGH-CC").where(ex["contrast"] == "Y", "")
    body = _cat(_segment("EVN", {1: "P03", 2: when}, i), d.pid(ex["mrn"]), d.pv1(ex["visit_no"], CLOCK["ris"], tz),
                _ft1(i, "1", when, code, "1", "RAD^RAD^SGH-CC"), contrast)
    frames.append(_frame("ris", "IF-09", "DFT^P03", _ris_utc(ex["exam_end"]), ex["visit_no"], body))

    # Laboratory: one charge per requested test, sent with the last result of the specimen.
    lis = src["lis"]
    res = lab_results(src)
    last = res.groupby("specimen_id")["resulted_utc"].max()
    tests = res[res["charged"]].sort_values(["specimen_id", "result_id"], kind="stable").reset_index(drop=True)
    clock = CLOCK["lis"]
    n = (tests.groupby("specimen_id").cumcount() + 1).astype(str)
    tests["seg"] = _ft1(tests.index, n, dtm(tests["specimen_id"].map(last), clock, tz),
                        _s(tests["loinc"]) + "^" + tests["loinc"].map(_lab_label(cfg)).map(esc) + "^LN", "1",
                        "LAB^LAB^SGH-CC")
    per = _joined(tests["specimen_id"], tests["seg"])
    specimens = pd.Series(per.index, index=per.index)
    stored = specimens.map(last)
    pid, pv1, visit = _lab_patient(d, lis, specimens)
    evn = _segment("EVN", {1: "P03", 2: dtm(stored, clock, tz)}, per.index)
    frames.append(_frame("lis", "IF-09", "DFT^P03", stored, visit, _cat(evn, pid, pv1, per)))
    return pd.concat(frames, ignore_index=True)


BUILDERS: list[tuple[str, Callable]] = [
    ("IF-01", adt), ("IF-02", siu), ("IF-03", oml), ("IF-04", oru_lab), ("IF-05", omg),
    ("IF-06", oru_rad), ("IF-07", rds), ("IF-08", mdm), ("IF-09", dft),
]


def build_all(src: dict, cfg: Config, tz: str, streams: Streams, log=print) -> pd.DataFrame:
    d = Directory(src)
    parts = []
    for channel, builder in BUILDERS:
        part = builder(src, d, cfg, tz, streams.get(f"integration.build.{channel}"))
        parts.append(part)
        log(f"    {channel} {builder.__name__}: {len(part):,} messages")
    return pd.concat(parts, ignore_index=True)


# ------------------------------------------------------------------ assembly

def assemble(parts: pd.DataFrame, cfg: Config, tz: str, streams: Streams,
             start_utc: pd.Timestamp, extract_utc: pd.Timestamp) -> pd.DataFrame:
    """Add the sending delay, the message control id and the MSH segment.

    Only messages that left their source between the start of the simulation and the
    extract are kept; each sending application numbers its messages in sending order.
    """
    itf = cfg.interfaces
    delays = {c["id"]: c["send_delay_s"] for c in itf["channels"]}
    apps = itf["applications"]
    stored = pd.to_datetime(parts["stored_utc"]).astype("datetime64[ns]")
    delay = np.zeros(len(parts))
    for channel, idx in parts.groupby("channel", sort=True).indices.items():
        dl = delays[channel]
        delay[idx] = lognormal_from_median(streams.get(f"integration.send.{channel}"), dl["median"], dl["sigma"],
                                           len(idx))
    m = parts.assign(stored_utc=stored, sent_utc=(stored + pd.to_timedelta(delay, unit="s")).dt.round("ms"))
    m = m[(m["stored_utc"] >= start_utc) & (m["sent_utc"] <= extract_utc)]
    m = m.sort_values(["source", "sent_utc"], kind="stable").reset_index(drop=True)
    seq = m.groupby("source", sort=False).cumcount() + 1
    m["message_id"] = m["source"].map(ID_PREFIX) + seq.map("{:010d}".format)
    # MSH-7 in the sender's clock.
    local = m["sent_utc"].dt.floor("s").dt.tz_localize("UTC").dt.tz_convert(tz).dt.tz_localize(None)
    msh7 = pd.Series("", index=m.index, dtype="str")
    for src, clock in CLOCK.items():
        sel = m["source"] == src
        if sel.any():
            base = m.loc[sel, "sent_utc"].dt.floor("s") if clock == "utc" else local[sel]
            msh7[sel] = dtm(base, clock, tz)
    idx = m.index
    msh = pd.Series("MSH", index=idx, dtype="str").str.cat(
        [_s(ENCODING_CHARACTERS, idx), m["source"].map(apps), _s("SGH", idx), _s(apps["engine"], idx),
         _s("SGH", idx), msh7, _s("", idx), m["message_type"] + "^" + m["message_type"].map(STRUCTURE),
         m["message_id"], _s("P", idx), _s("2.5.1", idx), _s("", idx), _s("", idx), _s("", idx), _s("", idx),
         _s("", idx), _s("UNICODE UTF-8", idx)], sep=FIELD)
    m["payload"] = msh + SEGMENT_END + m["body"] + SEGMENT_END
    m["size_bytes"] = m["payload"].str.len()
    m = m.sort_values(["sent_utc", "message_id"], kind="stable").reset_index(drop=True)
    return m[["message_id", "channel", "source", "message_type", "visit_no", "stored_utc", "sent_utc", "size_bytes",
              "payload"]]


# ------------------------------------------------------------------ IF-10 claims (FHIR over HTTPS)

def claim_messages(claims: list[dict], cfg: Config, tz: str, streams: Streams,
                   start_utc: pd.Timestamp, extract_utc: pd.Timestamp) -> pd.DataFrame:
    """Claims posted by the daily billing run: one FHIR `Claim` per HTTPS request."""
    import json

    ch = next(c for c in cfg.interfaces["channels"] if c["id"] == "IF-10")
    run_h, run_m = (int(x) for x in ch["run_at"].split(":"))
    created = pd.to_datetime(pd.Series([c["created"] for c in claims], dtype="object"))
    stored = to_utc(created + pd.Timedelta(hours=run_h, minutes=run_m), tz).astype("datetime64[ns]")
    rng = streams.get("integration.send.IF-10")
    dl = ch["send_delay_s"]
    sent = (stored + pd.to_timedelta(lognormal_from_median(rng, dl["median"], dl["sigma"], len(claims)), unit="s"))
    payload = [json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in claims]
    m = pd.DataFrame({"channel": "IF-10", "source": "coding", "message_type": "FHIR Claim",
                      "visit_no": [c["item"][0]["encounter"][0]["reference"].split("/")[1] for c in claims],
                      "claim_id": [c["id"] for c in claims], "stored_utc": stored, "sent_utc": sent.dt.round("ms"),
                      "payload": payload})
    m = m[(m["stored_utc"] >= start_utc) & (m["sent_utc"] <= extract_utc)]
    m = m.sort_values(["sent_utc", "claim_id"], kind="stable").reset_index(drop=True)
    m["message_id"] = ID_PREFIX["coding"] + (m.index + 1).map("{:010d}".format)
    m["size_bytes"] = m["payload"].str.len()
    return m[["message_id", "channel", "source", "message_type", "visit_no", "stored_utc", "sent_utc", "size_bytes",
              "payload", "claim_id"]]
