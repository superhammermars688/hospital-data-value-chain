"""Clinical coding and billing.

Coders work from the records the other systems hold, not from the truth: diagnoses
from the EPR, procedures from the theatre system and the EPR, ICU hours and length of
stay from the PAS, age from the PAS birth date. They group each discharged case with
the SynDRG grouper and bill the insurer at relative weight x base rate. Upstream
defects therefore reach the bill: when a principal diagnosis is missing, the coder
usually repairs it, but not always, and an ungroupable case is rejected.

Clock: dates of coding and claim, local.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..world.syndrg import Grouper
from .base import Context

SYSTEM = "coding"
CODER_REPAIRS_MISSING_PRINCIPAL = 0.7


def build(ctx: Context) -> None:
    rng = ctx.rng(SYSTEM)
    pas = ctx.out["pas"]
    lo, hi = ctx.cfg.simulation["times"]["coding_lag_days"]
    v = pas["visits"]
    v = v[v["visit_class"].isin(["I", "D"]) & (v["status"] == "D") & v["discharge_dt"].notna()].copy()
    v["coded_dt"] = ctx.calendar.roll_forward(
        v["discharge_dt"].dt.normalize() + pd.to_timedelta(rng.integers(lo, hi + 1, len(v)), unit="D"))
    v = v[v["coded_dt"] <= ctx.extract_at].reset_index(drop=True)

    dx = ctx.out["epr"]["diagnoses"]
    dx = dx[dx["visit_no"].isin(set(v["visit_no"]))].sort_values(["visit_no", "seq"])
    principal = dx[dx["dx_type"] == "principal"].groupby("visit_no")["icd10"].first()
    listed = dx.groupby("visit_no")["icd10"].apply(list)
    procs = pd.concat([ctx.out["theatre"]["or_cases"][["visit_no", "procedure_code"]],
                       ctx.out["epr"]["procedures"][["visit_no", "procedure_code"]]])
    procs = procs.groupby("visit_no")["procedure_code"].apply(list)
    enc_of = {vno: e for e, vno in ctx.ids["visit_no"].items()}
    mv = ctx.t["movements"]
    icu = mv[mv["kind"] == "icu"]
    icu_h = ((icu["end_at"] - icu["start_at"]).dt.total_seconds() / 3600).groupby(icu["encounter_id"]).sum()
    birth = pas["patients"].set_index("mrn")["birth_date"]
    insurer = pas["patients"].set_index("mrn")["insurer_code"]
    grouper = Grouper(ctx.cfg)
    cat = ctx.w["drg_catalogue"].set_index("drg")
    base_rate = float(ctx.cfg.syndrg["catalogue"]["base_rate"])

    rows = []
    for r in v.itertuples(index=False):
        codes = listed.get(r.visit_no, [])
        pdx = principal.get(r.visit_no)
        secondary = [c for c in codes if c != pdx]
        if pdx is None and codes and rng.random() < CODER_REPAIRS_MISSING_PRINCIPAL:
            pdx, secondary = codes[0], codes[1:]
        age = (r.admit_dt - birth[r.mrn]).days / 365.2425
        hours = float(icu_h.get(enc_of[r.visit_no], 0.0))
        pc = procs.get(r.visit_no, [])
        res = grouper.group(pdx, age, secondary, hours, pc)
        rw = float(cat.at[res.drg, "relative_weight"]) if res.drg in cat.index else 0.0
        los = (r.discharge_dt.normalize() - r.admit_dt.normalize()).days
        rows.append({"visit_no": r.visit_no, "mrn": r.mrn, "coded_dt": r.coded_dt, "principal_dx": pdx,
                     "secondary_dx": ";".join(secondary), "procedures": ";".join(pc), "icu_hours": round(hours, 1),
                     "los_days": los, "age_years": int(age), "drg": res.drg, "mdc": res.mdc,
                     "severity_level": res.severity_level, "relative_weight": rw})
    coded = pd.DataFrame(rows)
    claims = pd.DataFrame({
        "claim_id": [f"CL{i + 1:08d}" for i in range(len(coded))], "visit_no": coded["visit_no"],
        "insurer_code": coded["mrn"].map(insurer), "drg": coded["drg"], "relative_weight": coded["relative_weight"],
        "base_rate": base_rate, "amount": (coded["relative_weight"] * base_rate).round(2),
        "claim_dt": ctx.calendar.roll_forward(coded["coded_dt"] + pd.to_timedelta(rng.integers(1, 6, len(coded)), unit="D")),
        "status": np.where(coded["drg"] == grouper.error_code, "rejected", "submitted"),
    })
    claims = claims[claims["claim_dt"] <= ctx.extract_at]
    ctx.put(SYSTEM, "coded_cases", coded)
    ctx.put(SYSTEM, "claims", claims)
