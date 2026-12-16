"""Electronic patient record (EPR).

Diagnoses as documented by clinicians, ED triage, discharge letters (template text,
no names) and procedures done outside the theatre suites (births, day-care
procedures, thrombolysis).

Clock: local time without offset.
Planted defect: inpatient stays whose principal diagnosis is not marked.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Context

SYSTEM = "epr"
TRIAGE = {1: "red", 2: "orange", 3: "yellow", 4: "green", 5: "blue"}
DISPOSITION_TEXT = {"home": "discharged home", "died": "died in hospital"}


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    t = ctx.t
    vn = ctx.ids["visit_no"]
    st = t["stays"].set_index("encounter_id")
    labels = ctx.cfg.catalogues["diagnosis_labels"]

    # Diagnoses ----------------------------------------------------------------------------
    dx = t["diagnoses"][t["diagnoses"]["encounter_id"].isin(vn)].copy()
    adm = dx["encounter_id"].map(st["admit_at"])
    dis = dx["encounter_id"].map(st["discharge_at"])
    span = (dis - adm).dt.total_seconds().clip(lower=600)
    frac = np.where(dx["dx_type"] == "principal", rng.uniform(0.0, 0.05, len(dx)), rng.uniform(0.02, 0.9, len(dx)))
    dx["recorded_dt"] = (adm + pd.to_timedelta(span * frac, unit="s")).dt.round("s")
    dx = dx[ctx.visible(dx["recorded_dt"])]
    principal_rows = dx.index[(dx["dx_type"] == "principal") & dx["encounter_id"].map(
        st["encounter_type"]).eq("inpatient")]
    for i in principal_rows:
        if rng.random() < ctx.rates["epr_missing_principal_dx"]:
            dx.at[i, "dx_type"] = "secondary"
            ctx.defects.add(SYSTEM, "diagnoses", "missing_principal_dx", vn[dx.at[i, "encounter_id"]],
                            dx.at[i, "encounter_id"], "principal diagnosis recorded as secondary")
    ed = t["ed_visits"]
    edx = ed[ed["icd10"].notna() & ed["encounter_id"].isin(vn) & ed["admitted_encounter_id"].isna()]
    ed_rows = pd.DataFrame({"encounter_id": edx["encounter_id"], "icd10": edx["icd10"], "seq": 0,
                            "dx_type": "principal", "recorded_dt": edx["departure_at"]})
    op = t["outpatient_visits"]
    opx = op[(op["status"] == "attended") & op["encounter_id"].isin(vn)]
    op_rows = pd.DataFrame({"encounter_id": opx["encounter_id"], "icd10": opx["reason_icd10"], "seq": 0,
                            "dx_type": "principal", "recorded_dt": opx["end_at"].dt.round("s")})
    allx = pd.concat([dx[["encounter_id", "icd10", "seq", "dx_type", "recorded_dt"]], ed_rows, op_rows],
                     ignore_index=True)
    allx = allx[ctx.visible(allx["recorded_dt"])]
    diagnoses = pd.DataFrame({"visit_no": allx["encounter_id"].map(vn), "seq": allx["seq"].astype(int) + 1,
                              "icd10": allx["icd10"], "dx_type": allx["dx_type"],
                              "recorded_dt": allx["recorded_dt"]})
    diagnoses = diagnoses.sort_values(["visit_no", "seq"]).reset_index(drop=True)

    # Triage ---------------------------------------------------------------------------------
    tri = ed[ed["encounter_id"].isin(vn)]
    triage = pd.DataFrame({"visit_no": tri["encounter_id"].map(vn), "triage_dt": tri["triage_at"],
                           "triage_level": tri["triage_level"], "triage_colour": tri["triage_level"].map(TRIAGE)})

    # Discharge letters ----------------------------------------------------------------------------
    pr = t["procedures"]
    proc_text = pr.groupby("encounter_id")["procedure_key"].apply(
        lambda k: "; ".join(ctx.cfg.procedures[x].label for x in k))
    real = st[(st["disposition"] != "cancelled") & st.index.isin(list(vn))]
    real = real[ctx.visible(real["discharge_at"])]
    letters = []
    for enc_id, r in real.iterrows():
        created = r["discharge_at"] - pd.Timedelta(minutes=float(rng.uniform(0, 240)))
        signed = created + pd.Timedelta(days=float(rng.lognormal(np.log(2.0), 0.7)))
        text = (f"SYNTHETIC DISCHARGE SUMMARY. Admitted {r['admit_at']:%Y-%m-%d} "
                f"({r['admission_type']}) to {ctx.cfg.departments[r['department']]}. "
                f"Main diagnosis: {labels[r['icd10']]} ({r['icd10']}). "
                f"Procedures: {proc_text.get(enc_id, 'none')}. "
                f"Outcome: {DISPOSITION_TEXT.get(r['disposition'], r['disposition'])} on {r['discharge_at']:%Y-%m-%d}.")
        letters.append({"letter_id": f"DL{len(letters) + 1:08d}", "visit_no": vn[enc_id],
                        "created_dt": created.round("s"), "signed_dt": signed.round("s"), "text": text})
    letters = pd.DataFrame(letters)
    h0, h1 = ctx.cfg.simulation["times"]["letter_signing_hours"]
    signed = ctx.calendar.into_hours(letters["signed_dt"], rng, h0, h1, working_days_only=True,
                                     spread_minutes=(h1 - h0) * 60 - 1)
    letters["signed_dt"] = ctx.mask_future(signed.dt.floor("s"))

    # Procedures documented in the EPR (not in the theatre system) ------------------------------------
    other = pr[pr["resource"].isin(["DEL", "DCU", "WARD"]) & pr["encounter_id"].isin(vn)]
    other = other[ctx.visible(other["end_at"])]
    eproc = pd.DataFrame({"visit_no": other["encounter_id"].map(vn), "procedure_code": other["procedure_code"],
                          "location": other["resource"], "start_dt": other["start_at"].dt.round("s"),
                          "end_dt": other["end_at"].dt.round("s")})

    ctx.put(SYSTEM, "diagnoses", diagnoses)
    ctx.put(SYSTEM, "triage", triage)
    ctx.put(SYSTEM, "discharge_letters", letters)
    ctx.put(SYSTEM, "procedures", eproc)
