"""Patient administration system (PAS / ADT).

Holds the master patient record (local medical record number, MRN), every visit with
its own visit number, the admission-transfer-discharge (ADT) events with the time
they were entered, the elective waiting list and outpatient appointments.

Clock: local time without offset (as many PAS databases store it).
Planted defects: duplicate patient records, discharges entered late (with the entry
time recorded as the discharge time), and discharges with the time of day missing.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Context, mrn_ids, sequential_ids

SYSTEM = "pas"
DISCHARGE_CODE = {"home": "01", "died": "07", "left_without_being_seen": "09", "admitted": "05",
                  "discharged": "01", "cancelled": "10"}
CLASS = {"inpatient": "I", "daycase": "D", "ed": "E", "outpatient": "O"}
ADM_TYPE = {"emergency": "EM", "elective": "EL", "birth": "BI", "daycase": "DC"}


def all_encounters(ctx: Context) -> pd.DataFrame:
    """One row per encounter of any type, with start and end, in start order."""
    t = ctx.t
    st = t["stays"]
    ed = t["ed_visits"]
    op = t["outpatient_visits"]
    a = pd.DataFrame({"encounter_id": st["encounter_id"], "person_id": st["person_id"],
                      "kind": st["encounter_type"], "department": st["department"],
                      "start": st["admit_at"], "end": st["discharge_at"], "disposition": st["disposition"],
                      "admission_type": st["admission_type"].map(ADM_TYPE), "ward": st["home_ward"],
                      "ed_encounter_id": st["ed_encounter_id"], "referral": st["referral_at"]})
    b = pd.DataFrame({"encounter_id": ed["encounter_id"], "person_id": ed["person_id"], "kind": "ed",
                      "department": "ED", "start": ed["arrival_at"], "end": ed["departure_at"],
                      "disposition": ed["disposition"], "admission_type": "ED", "ward": "ED",
                      "ed_encounter_id": None, "referral": pd.NaT})
    c = pd.DataFrame({"encounter_id": op["encounter_id"], "person_id": op["person_id"], "kind": "outpatient",
                      "department": op["department"], "start": op["arrival_at"].fillna(op["appointment_at"]),
                      "end": op["end_at"], "disposition": op["status"], "admission_type": "OP",
                      "ward": "OPC", "ed_encounter_id": None, "referral": pd.NaT})
    df = pd.concat([a, b, c], ignore_index=True)
    return df.sort_values(["start", "encounter_id"], kind="stable").reset_index(drop=True)


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    rate = ctx.rates
    enc = all_encounters(ctx)
    enc = enc[ctx.visible(enc["start"])].reset_index(drop=True)
    persons = ctx.person_info()

    # Master patient index with planted duplicates ------------------------------------------
    n_mrn = 0
    mrn_pool = mrn_ids(len(enc) + 10)
    primary: dict[str, str] = {}
    mrn_of_enc: list[str] = []
    patients = []
    for r in enc.itertuples(index=False):
        birth, sex, region, insurer, ins_no = persons[r.person_id]
        if r.person_id not in primary:
            mrn = mrn_pool[n_mrn]
            n_mrn += 1
            primary[r.person_id] = mrn
            patients.append({"mrn": mrn, "birth_date": birth, "sex": sex, "region_code": region,
                             "insurer_code": insurer, "insurance_no": ins_no, "created_dt": r.start})
            mrn_of_enc.append(mrn)
            continue
        if rng.random() < rate["pas_duplicate_patient"]:
            mrn = mrn_pool[n_mrn]
            n_mrn += 1
            ins = ins_no
            variant = rng.random()
            detail = "exact copy"
            if variant < 0.35:
                ins, detail = None, "insurance number missing"
            elif variant < 0.6:
                if birth.day <= 12 and birth.day != birth.month:
                    birth, detail = birth.replace(month=birth.day, day=birth.month), "day and month swapped"
                else:
                    birth, detail = birth + pd.Timedelta(days=1), "birth date off by one day"
            patients.append({"mrn": mrn, "birth_date": birth, "sex": sex, "region_code": region,
                             "insurer_code": insurer, "insurance_no": ins, "created_dt": r.start})
            ctx.defects.add(SYSTEM, "patients", "duplicate_patient", mrn, r.person_id,
                            f"duplicate of {primary[r.person_id]}; {detail}")
            mrn_of_enc.append(mrn)
        else:
            mrn_of_enc.append(primary[r.person_id])
    enc["mrn"] = mrn_of_enc
    enc["visit_no"] = sequential_ids("E", len(enc), 9, 250_000_001)
    ctx.ids["mrn"] = dict(zip(enc["encounter_id"], enc["mrn"], strict=True))
    ctx.ids["visit_no"] = dict(zip(enc["encounter_id"], enc["visit_no"], strict=True))
    ctx.ids["primary_mrn"] = primary
    pats = pd.DataFrame(patients)

    # Visits ------------------------------------------------------------------------------
    end_known = ctx.mask_future(enc["end"])
    visits = pd.DataFrame({
        "visit_no": enc["visit_no"], "mrn": enc["mrn"], "visit_class": enc["kind"].map(CLASS),
        "admission_type": enc["admission_type"], "department": enc["department"], "ward": enc["ward"],
        "admit_dt": enc["start"], "discharge_dt": end_known,
        "discharge_code": np.where(end_known.notna(), enc["disposition"].map(DISCHARGE_CODE), None),
        "status": np.where(enc["disposition"] == "cancelled", "C", np.where(end_known.notna(), "D", "A")),
        "ed_visit_no": enc["ed_encounter_id"].map(ctx.ids["visit_no"]),
        "referral_dt": enc["referral"],
    })
    visits.loc[enc["kind"] == "outpatient", "status"] = np.where(
        enc.loc[enc["kind"] == "outpatient", "disposition"] == "no_show", "N", "D")
    visits.loc[(enc["kind"] == "outpatient") & (enc["disposition"] == "no_show"), "discharge_code"] = None

    # ADT events ----------------------------------------------------------------------------
    mv = ctx.t["movements"].copy()
    mv = mv[mv["encounter_id"].isin(ctx.ids["visit_no"])]
    mv["visit_no"] = mv["encounter_id"].map(ctx.ids["visit_no"])
    mv = mv.sort_values(["encounter_id", "start_at"], kind="stable")
    mv["seq"] = mv.groupby("encounter_id").cumcount()
    mv["prior_ward"] = mv.groupby("encounter_id")["unit"].shift(1)
    ev = []
    adm = mv[mv["seq"] == 0]
    ev.append(pd.DataFrame({"visit_no": adm["visit_no"], "event_type": "A01", "event_dt": adm["start_at"],
                            "ward": adm["unit"], "bed": adm["slot"], "prior_ward": None}))
    tr = mv[mv["seq"] > 0]
    ev.append(pd.DataFrame({"visit_no": tr["visit_no"], "event_type": "A02", "event_dt": tr["start_at"],
                            "ward": tr["unit"], "bed": tr["slot"], "prior_ward": tr["prior_ward"]}))
    last = mv.groupby("encounter_id").tail(1)
    ev.append(pd.DataFrame({"visit_no": last["visit_no"], "event_type": "A03", "event_dt": last["end_at"],
                            "ward": last["unit"], "bed": last["slot"], "prior_ward": None}))
    e = enc[enc["kind"].isin(["ed", "outpatient"]) & (enc["disposition"] != "no_show")]
    ev.append(pd.DataFrame({"visit_no": e["visit_no"], "event_type": "A04", "event_dt": e["start"],
                            "ward": e["ward"], "bed": None, "prior_ward": None}))
    e2 = enc[enc["kind"] == "ed"]
    ev.append(pd.DataFrame({"visit_no": e2["visit_no"], "event_type": "A03", "event_dt": e2["end"],
                            "ward": "ED", "bed": None, "prior_ward": None}))
    adt = pd.concat(ev, ignore_index=True)
    lag = np.where(adt["event_type"] == "A03", rng.uniform(0, 60, len(adt)), rng.uniform(0, 15, len(adt)))
    adt["recorded_dt"] = (adt["event_dt"] + pd.to_timedelta(lag, unit="m")).dt.round("s")

    # Planted: late discharge entries (entry time recorded as the discharge time).
    v_index = dict(zip(visits["visit_no"], visits.index, strict=True))
    stay_dis = adt[(adt["event_type"] == "A03") & adt["visit_no"].isin(
        visits.loc[visits["visit_class"].isin(["I", "D"]), "visit_no"])].index
    late = [i for i in stay_dis if rng.random() < rate["pas_late_discharge_entry"]]
    for i in late:
        hours = float(rng.uniform(1, 72))
        entered = (adt.at[i, "event_dt"] + pd.Timedelta(hours=hours)).round("s")
        adt.at[i, "recorded_dt"] = entered
        adt.at[i, "event_dt"] = entered
        vn = adt.at[i, "visit_no"]
        visits.at[v_index[vn], "discharge_dt"] = entered
        ctx.defects.add(SYSTEM, "visits", "late_discharge_entry", vn, None, f"entered {hours:.1f} h late")
    # Planted: discharge time of day missing.
    for i in stay_dis:
        if i in late or rng.random() >= rate["pas_missing_discharge_time"]:
            continue
        vn = adt.at[i, "visit_no"]
        vi = v_index[vn]
        if pd.notna(visits.at[vi, "discharge_dt"]):
            visits.at[vi, "discharge_dt"] = visits.at[vi, "discharge_dt"].normalize()
            ctx.defects.add(SYSTEM, "visits", "missing_discharge_time", vn, None, "time set to 00:00")

    adt = adt[ctx.visible(adt["recorded_dt"])]
    adt["mrn"] = adt["visit_no"].map(dict(zip(visits["visit_no"], visits["mrn"], strict=True)))
    adt = adt.sort_values(["recorded_dt", "visit_no", "event_type"], kind="stable").reset_index(drop=True)
    adt.insert(0, "event_id", [f"ADT{i + 1:09d}" for i in range(len(adt))])

    # Waiting list -----------------------------------------------------------------------------
    st = ctx.t["stays"]
    wl = st[st["referral_at"].notna() & st["encounter_id"].isin(ctx.ids["visit_no"])]
    procs = ctx.cfg.procedures
    groups = {**ctx.cfg.inpatient_groups, **ctx.cfg.daycase_groups}
    waiting = pd.DataFrame({
        "wl_id": [f"WL{i + 1:07d}" for i in range(len(wl))],
        "mrn": wl["encounter_id"].map(ctx.ids["mrn"]).to_numpy(),
        "department": wl["department"].to_numpy(),
        "planned_procedure": [procs[groups[g].procedure.key].code for g in wl["group"]],
        "referral_dt": wl["referral_at"].dt.round("s").to_numpy(),
        "tci_dt": wl["admit_at"].dt.normalize().to_numpy(),
        "visit_no": wl["encounter_id"].map(ctx.ids["visit_no"]).to_numpy(),
        "cancellations": wl["cancellations_before"].to_numpy(),
        "status": np.where(wl["disposition"] == "cancelled", "cancelled_on_day", "admitted"),
    })

    # Outpatient appointments --------------------------------------------------------------------
    op = ctx.t["outpatient_visits"]
    op = op[op["encounter_id"].isin(ctx.ids["visit_no"])]
    appts = pd.DataFrame({
        "appt_id": [f"AP{i + 1:08d}" for i in range(len(op))],
        "mrn": op["encounter_id"].map(ctx.ids["mrn"]).to_numpy(),
        "clinic": ("OPC-" + op["department"]).to_numpy(), "room": op["clinic_room"].to_numpy(),
        "appointment_type": op["visit_type"].to_numpy(),
        "booked_dt": op["booked_at"].to_numpy(), "appointment_dt": op["appointment_at"].to_numpy(),
        "status": np.where(op["status"] == "no_show", "DNA", "ATTENDED"),
        "visit_no": op["encounter_id"].map(ctx.ids["visit_no"]).to_numpy(),
    })

    ctx.put(SYSTEM, "patients", pats)
    ctx.put(SYSTEM, "visits", visits)
    ctx.put(SYSTEM, "adt_events", adt)
    ctx.put(SYSTEM, "waiting_list", waiting)
    ctx.put(SYSTEM, "appointments", appts)
