"""Run layer L1 end to end and assemble the truth tables.

The truth is what really happened in the fictional hospital. It is kept apart from the
source-system data (layer L2) and is used only to generate those sources and to
validate later layers against known answers.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..config import Config
from ..rng import Streams
from ..timeutil import Clock
from ..world.calendar import WorkCalendar
from ..world.casemodel import CaseModel
from ..world.population import PersonRegistry
from ..world.risk import ComorbiditySampler, RiskModel
from ..world.staff import build_staff
from ..world.syndrg import Grouper, build_catalogue
from .arrivals import ArrivalModel
from .clinical import Clinical
from .engine import HospitalSim
from .finance import asset_register, energy_truth, payroll, roster_hours, truth_ledger
from .outpatient import build_outpatients


@dataclass
class Truth:
    scale: str
    clock: Clock
    tables: dict[str, pd.DataFrame]
    world: dict[str, pd.DataFrame]
    meta: dict = field(default_factory=dict)


def _ts(clock: Clock, s: pd.Series) -> pd.Series:
    vals = pd.to_numeric(s, errors="coerce").to_numpy(dtype="float64")
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[s]")
    ok = np.isfinite(vals)
    if ok.any():
        out[ok] = (clock.start + pd.to_timedelta(vals[ok], unit="m")).round("s")
    return out.astype("datetime64[s]")


def _convert_times(clock: Clock, df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for c in df.columns:
        if c.endswith("_at") and df[c].dtype.kind in "fiu":
            df[c] = _ts(clock, df[c])
    return df


def world_tables(cfg: Config, catalogue: pd.DataFrame) -> dict[str, pd.DataFrame]:
    cat = cfg.catalogues
    cc = pd.DataFrame([c.model_dump() for c in cfg.cost_centres.values()])
    depts = pd.DataFrame([{"department": k, "name": v} for k, v in cfg.departments.items()])
    procs = pd.DataFrame([{"procedure_key": k, **p.model_dump(exclude={"implant"}),
                           "implant_item": p.implant["item"] if p.implant else None}
                          for k, p in cfg.procedures.items()])
    drugs = pd.DataFrame([{"drug_code": k, **v} for k, v in cat["drugs"].items()])
    items = pd.DataFrame([{"item_code": k, **v} for k, v in cat["materials"].items()])
    tests = pd.DataFrame([{"loinc": k, "label": v["label"], "unit": v.get("unit"), "cost": v["cost"],
                           "ref_low": v.get("ref", [None, None])[0], "ref_high": v.get("ref", [None, None])[1]}
                          for k, v in cat["lab_tests"].items()])
    exams = pd.DataFrame([{"exam_code": k, **v} for k, v in cat["imaging_exams"].items()])
    dx = pd.DataFrame([{"icd10": k, "label": v} for k, v in cat["diagnosis_labels"].items()])
    accounts = pd.DataFrame([{"account": k, **v} for k, v in cfg.finance["accounts"].items()])
    return {"cost_centres": cc, "departments": depts, "procedures": procs, "drugs": drugs, "materials": items,
            "lab_tests": tests, "imaging_exams": exams, "diagnoses": dx, "accounts": accounts,
            "drg_catalogue": catalogue}


def event_log(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Canonical event log: one row per (case, activity, time), in minutes."""
    ev = []
    ed = t["ed_visits"]
    for col, act in (("arrival_at", "ED arrival"), ("triage_at", "Triage"), ("treatment_start_at", "ED treatment start"),
                     ("decision_at", "ED decision"), ("departure_at", "ED departure")):
        x = ed[["encounter_id", "person_id", col]].dropna().rename(columns={col: "time"})
        x["activity"], x["resource"] = act, "ED"
        ev.append(x)
    st = t["stays"]
    for col, act in (("admit_at", "Admission"), ("discharge_at", "Discharge")):
        x = st[["encounter_id", "person_id", col]].rename(columns={col: "time"})
        x["activity"], x["resource"] = act, st["home_ward"].to_numpy()
        ev.append(x)
    died = st["disposition"] == "died"
    ev[-1].loc[died.to_numpy(), "activity"] = "Death"
    mv = t["movements"].merge(st[["encounter_id", "person_id"]], on="encounter_id")
    first = mv.groupby("encounter_id")["start_at"].transform("min")
    x = mv[mv["start_at"] > first][["encounter_id", "person_id", "start_at", "unit"]].rename(
        columns={"start_at": "time", "unit": "resource"})
    x["activity"] = "Transfer"
    ev.append(x)
    pr = t["procedures"]
    for col, act in (("start_at", "Procedure start"), ("end_at", "Procedure end")):
        x = pr[["encounter_id", "person_id", col, "room"]].rename(columns={col: "time", "room": "resource"})
        x["activity"] = act + ": " + pr["procedure_key"]
        ev.append(x)
    lab = t["lab_results"].groupby(["order_id", "encounter_id", "person_id"], as_index=False).agg(
        ordered=("ordered_at", "min"), resulted=("resulted_at", "max"))
    for col, act in (("ordered", "Lab order"), ("resulted", "Lab result")):
        x = lab[["encounter_id", "person_id", col]].rename(columns={col: "time"})
        x["activity"], x["resource"] = act, "LAB"
        ev.append(x)
    im = t["imaging_exams"]
    for col, act in (("ordered_at", "Imaging order"), ("performed_at", "Imaging performed"), ("reported_at", "Imaging report")):
        x = im[["encounter_id", "person_id", col, "modality"]].rename(columns={col: "time", "modality": "resource"})
        x["activity"] = act
        ev.append(x)
    op = t["outpatient_visits"]
    for col, act in (("booked_at", "Appointment booked"), ("arrival_at", "Clinic arrival"),
                     ("start_at", "Consultation start"), ("end_at", "Consultation end")):
        x = op[["encounter_id", "person_id", col, "clinic_room"]].dropna(subset=[col]).rename(
            columns={col: "time", "clinic_room": "resource"})
        x["activity"] = act
        ev.append(x)
    log = pd.concat(ev, ignore_index=True)
    log = log.sort_values(["time", "encounter_id", "activity"], kind="stable").reset_index(drop=True)
    log.insert(0, "event_id", [f"EV{i + 1:09d}" for i in range(len(log))])
    return log[["event_id", "encounter_id", "person_id", "activity", "time", "resource"]]


def simulate(cfg: Config, scale: str, log=print) -> Truth:
    t0 = time.time()
    sim_cfg = cfg.simulation
    streams = Streams(sim_cfg["seed"])
    clock = Clock.from_config(sim_cfg, scale, cfg.hospital["hospital"]["timezone"])
    cal = WorkCalendar.from_config(sim_cfg)
    sampler = ComorbiditySampler(cfg)
    risk = RiskModel(cfg, sampler, streams.get("world.risk_norm"))
    cm = CaseModel(cfg, risk, sampler)
    grouper = Grouper(cfg)
    catalogue = build_catalogue(cfg, cm, grouper, streams)
    log(f"  world ready: {len(catalogue)} SynDRG groups ({time.time() - t0:.1f}s)")

    registry = PersonRegistry(sim_cfg, streams.get("world.population"))
    am = ArrivalModel(cfg, clock, cal)
    arrivals = am.all(streams.get("arr.emergency"), streams.get("arr.elective"), streams.get("arr.daycase"),
                      streams.get("arr.ed_only"))
    sim = HospitalSim(cfg, clock, cal, streams, cm, registry)
    rec = sim.run(arrivals)
    log(f"  patient flow simulated: {len(arrivals)} arrivals ({time.time() - t0:.1f}s)")

    stays = pd.DataFrame(rec.encounters).sort_values("encounter_id").reset_index(drop=True)
    ed = pd.DataFrame(rec.ed).sort_values("encounter_id").reset_index(drop=True)
    mv = pd.DataFrame(rec.movements, columns=["encounter_id", "unit", "slot", "kind", "start_at", "end_at", "outlier"])
    mv = mv.sort_values(["encounter_id", "start_at"], kind="stable").reset_index(drop=True)
    pr = pd.DataFrame(rec.procedures).merge(stays[["encounter_id", "person_id"]], on="encounter_id", how="left")
    pr = pr.sort_values("procedure_id").reset_index(drop=True)
    canc = pd.DataFrame(rec.cancellations, columns=["encounter_id", "person_id", "item", "reason", "at"]).rename(columns={"at": "cancelled_at"})
    sec = pd.DataFrame(rec.diagnoses, columns=["encounter_id", "seq", "icd10", "cc"])

    opd = build_outpatients(cfg, clock, cal, streams.get("sim.outpatient"), registry, stays, rec.enc_id)
    log(f"  outpatient clinics: {len(opd)} appointments ({time.time() - t0:.1f}s)")

    clin = Clinical(cfg, clock, cal, streams)
    segs = clin._segments(mv)
    labs = clin.labs(stays, ed, opd, segs)
    img = clin.imaging(stays, ed, opd, segs)
    med = clin.medication(stays, pr, segs)
    nur = clin.nursing(stays, mv, pr)
    census = clin.census(mv)
    mats, implants = clin.materials(census, pr, img, ed, stays, opd)
    wdrugs = clin.ward_drugs(census, ed, stays)
    log(f"  clinical detail: {len(labs)} lab results, {len(img)} imaging exams, {len(med)} medication rows "
        f"({time.time() - t0:.1f}s)")

    # Diagnoses: principal (rank 0) and secondary.
    real = stays[stays["disposition"] != "cancelled"]
    prin = real[["encounter_id", "icd10"]].assign(seq=0, cc=np.nan)
    diagnoses = pd.concat([prin, sec[sec["encounter_id"].isin(real["encounter_id"])]], ignore_index=True)
    diagnoses["dx_type"] = np.where(diagnoses["seq"] == 0, "principal", "secondary")
    diagnoses = diagnoses.sort_values(["encounter_id", "seq"]).reset_index(drop=True)

    # True DRG of each stay.
    icu_h = mv[mv["kind"] == "icu"].assign(h=lambda d: (d["end_at"] - d["start_at"]) / 60).groupby("encounter_id")["h"].sum()
    codes = pr.groupby("encounter_id")["procedure_code"].apply(list)
    secs = sec.groupby("encounter_id")["icd10"].apply(list)
    drg_rows = []
    for r in real.itertuples(index=False):
        res = grouper.group(r.icd10, r.age_at_admission, secs.get(r.encounter_id, []),
                            float(icu_h.get(r.encounter_id, 0.0)), codes.get(r.encounter_id, []))
        drg_rows.append((r.encounter_id, res.drg, res.mdc, res.partition, res.severity_score, res.severity_level,
                         round(float(icu_h.get(r.encounter_id, 0.0)), 2)))
    drg = pd.DataFrame(drg_rows, columns=["encounter_id", "drg", "mdc", "partition", "severity_score",
                                          "severity_level", "icu_hours"])

    staff = build_staff(cfg, streams.get("world.staff"))
    roster = roster_hours(cfg, staff, clock, streams)
    labs_ts = labs.assign(ordered_at_ts=_ts(clock, labs["ordered_at"]))
    med["date"] = pd.to_datetime(med["date"])
    pay = payroll(cfg, staff, clock, streams)
    ledger = truth_ledger(cfg, clock, streams, pay, mats, med, wdrugs, labs_ts, census)
    energy = energy_truth(cfg, clock, streams)
    assets = asset_register(cfg)
    in_window = (ledger["month"] >= clock.analysis_start) & (ledger["month"] < clock.analysis_end)
    log(f"  finance and staff: {len(staff)} employees, cost in the analysis window "
        f"{ledger.loc[in_window, 'amount'].sum() / 1e6:.1f} M EUR ({time.time() - t0:.1f}s)")

    persons = registry.to_frame()
    tables = {
        "persons": persons, "stays": stays, "ed_visits": ed, "outpatient_visits": opd, "movements": mv,
        "procedures": pr, "diagnoses": diagnoses, "drg": drg, "lab_results": labs, "imaging_exams": img,
        "medication": med, "ward_drug_use": wdrugs, "nursing_days": nur, "census": census, "material_use": mats, "implants": implants,
        "cancellations": canc, "staff": staff, "payroll": pay, "roster_hours": roster, "ledger": ledger, "energy": energy,
        "assets": assets,
    }
    tables["event_log"] = event_log(tables)
    tables = {k: _convert_times(clock, v) for k, v in tables.items()}
    tables["event_log"] = tables["event_log"].assign(time=_ts(clock, tables["event_log"]["time"]))
    for k in ("medication", "ward_drug_use", "nursing_days", "census", "material_use"):
        tables[k] = tables[k].drop(columns=["day"])
    meta = {
        "scale": scale, "seed": sim_cfg["seed"], "start": str(clock.start.date()),
        "analysis_start": str(clock.analysis_start.date()), "analysis_end": str(clock.analysis_end.date()),
        "extract_at": str(clock.extract_at.date()), "booking": am.booking_stats,
        "planted": sim_cfg["planted"],
    }
    log(f"  truth assembled ({time.time() - t0:.1f}s)")
    return Truth(scale=scale, clock=clock, tables=tables, world=world_tables(cfg, catalogue), meta=meta)
