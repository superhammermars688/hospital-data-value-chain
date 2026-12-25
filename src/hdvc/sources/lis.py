"""Laboratory information system (LIS).

A stand-alone system with its own patient numbers. Normally the LIS receives the PAS
medical record number with the electronic order; requests that arrive on paper are
registered by hand under a new laboratory patient without that link. Each request
(`request_no`) has one specimen per container and draw: a serial test drawn hours later
and a second blood-culture set are specimens of their own. Results carry LOINC codes
and UCUM units.

Clock: UTC (as many laboratory analysers and middleware do).
Planted defects: unlinked laboratory patients, glucose reported in mg/dL but labelled
mmol/L, and results transmitted twice.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..timeutil import to_utc
from .base import Context, sequential_ids

SYSTEM = "lis"
MGDL_PER_MMOLL_GLUCOSE = 18.016


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    rates = ctx.rates
    t = ctx.t
    vn, mrn_of = ctx.ids["visit_no"], ctx.ids["mrn"]
    placer = ctx.ids["placer"]
    persons = ctx.person_info()
    lab = t["lab_results"]
    lab = lab[lab["order_id"].isin(placer)].copy()
    # One request per order; one specimen per container and draw. Serial tests (the k-th
    # occurrence of a code in an order) and blood-culture sets are specimens of their own.
    lab["container"] = np.where(lab["loinc"] == "600-7", "BLDC", "SER")
    lab["draw"] = lab.groupby(["order_id", "loinc"]).cumcount()
    orders = lab.groupby("order_id", sort=True).agg(encounter_id=("encounter_id", "first"),
                                                     person_id=("person_id", "first"),
                                                     received=("received_at", "min"))
    orders = orders[ctx.visible(orders["received"])].reset_index()

    lis_ids = iter(sequential_ids("LP", len(orders) + 10, 8, 400_001))
    by_mrn: dict[str, str] = {}
    patients = []
    lis_pat, placer_col, visit_col = [], [], []
    for r in orders.itertuples(index=False):
        mrn = mrn_of[r.encounter_id]
        if rng.random() < rates["lis_unlinked_patient"]:
            pid = next(lis_ids)
            birth, sex = persons[r.person_id][:2]
            patients.append({"lis_patient_id": pid, "mrn": None, "birth_date": birth, "sex": sex,
                             "created_utc": None})
            ctx.defects.add(SYSTEM, "lab_patients", "unlinked_patient", pid, r.person_id,
                            f"paper request; belongs to visit {vn[r.encounter_id]}")
            lis_pat.append(pid)
            placer_col.append(None)
            visit_col.append(None)
            continue
        if mrn not in by_mrn:
            pid = next(lis_ids)
            by_mrn[mrn] = pid
            birth, sex = persons[r.person_id][:2]
            patients.append({"lis_patient_id": pid, "mrn": mrn, "birth_date": birth, "sex": sex,
                             "created_utc": None})
        lis_pat.append(by_mrn[mrn])
        placer_col.append(placer[r.order_id])
        visit_col.append(vn[r.encounter_id])
    orders["lis_patient_id"] = lis_pat
    orders["placer_order_no"] = placer_col
    orders["visit_no"] = visit_col
    orders["request_no"] = sequential_ids("LR", len(orders), 9, 1)
    spec = (lab[lab["order_id"].isin(orders["order_id"])]
            .groupby(["order_id", "draw", "container"], sort=True)
            .agg(collected=("collected_at", "first"), received=("received_at", "first")).reset_index())
    spec = spec[ctx.visible(spec["received"])].reset_index(drop=True)
    spec = spec.merge(orders[["order_id", "request_no", "lis_patient_id", "placer_order_no", "visit_no"]],
                      on="order_id", how="left")
    spec["specimen_id"] = sequential_ids("S", len(spec), 10, 2_500_000_001)
    tz = ctx.tz
    specimens = pd.DataFrame({
        "specimen_id": spec["specimen_id"], "request_no": spec["request_no"],
        "lis_patient_id": spec["lis_patient_id"], "placer_order_no": spec["placer_order_no"],
        "visit_no": spec["visit_no"], "specimen_type": spec["container"],
        "collected_utc": to_utc(spec["collected"].dt.round("s"), tz),
        "received_utc": to_utc(spec["received"].dt.round("s"), tz),
    })
    first_seen = specimens.groupby("lis_patient_id")["received_utc"].min()
    pats = pd.DataFrame(patients)
    pats["created_utc"] = pats["lis_patient_id"].map(first_seen)

    spec_of = dict(zip(zip(spec["order_id"], spec["draw"], spec["container"], strict=True), spec["specimen_id"], strict=True))
    res = lab[ctx.visible(lab["resulted_at"])].copy()
    res["specimen_id"] = [spec_of.get(k) for k in zip(res["order_id"], res["draw"], res["container"], strict=True)]
    res = res[res["specimen_id"].notna()]
    tests = ctx.cfg.catalogues["lab_tests"]
    res["ref_low"] = res["loinc"].map(lambda c: tests[c].get("ref", [None, None])[0])
    res["ref_high"] = res["loinc"].map(lambda c: tests[c].get("ref", [None, None])[1])
    res = res.reset_index(drop=True)
    res["result_id"] = sequential_ids("R", len(res), 10, 1)
    glucose = res.index[res["loinc"] == "14749-6"]
    bad = glucose[rng.random(len(glucose)) < rates["lis_unit_error"]]
    for i in bad:
        res.at[i, "value_numeric"] = round(res.at[i, "value_numeric"] * MGDL_PER_MMOLL_GLUCOSE, 0)
        ctx.defects.add(SYSTEM, "results", "unit_error", res.at[i, "result_id"], res.at[i, "order_id"],
                        "glucose value in mg/dL labelled mmol/L")
    dup_idx = res.index[rng.random(len(res)) < rates["lis_duplicate_result"]]
    dups = res.loc[dup_idx].copy()
    dups["resulted_at"] = dups["resulted_at"] + pd.to_timedelta(rng.uniform(1, 10, len(dups)), unit="m")
    dups["result_id"] = sequential_ids("R", len(dups), 10, len(res) + 1)
    for orig, new in zip(res.loc[dup_idx, "result_id"], dups["result_id"], strict=True):
        ctx.defects.add(SYSTEM, "results", "duplicate_result", new, orig, "result transmitted twice")
    res = pd.concat([res, dups], ignore_index=True)
    results = pd.DataFrame({
        "result_id": res["result_id"], "specimen_id": res["specimen_id"], "loinc": res["loinc"],
        "value_numeric": res["value_numeric"], "value_text": res["value_text"], "unit": res["unit"],
        "ref_low": res["ref_low"], "ref_high": res["ref_high"], "flag": res["flag"],
        "resulted_utc": to_utc(res["resulted_at"].dt.round("s"), tz), "status": "F",
    }).sort_values(["resulted_utc", "result_id"], kind="stable").reset_index(drop=True)

    ctx.put(SYSTEM, "lab_patients", pats)
    ctx.put(SYSTEM, "specimens", specimens)
    ctx.put(SYSTEM, "results", results)
