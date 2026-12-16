"""D7 Process mining: how do patients really move, and where do they wait?

An event log is built from the data platform with one case per inpatient stay or day
case discharged in the analysis period (for an emergency admission the case starts with
the emergency department visit before it). Activities and their timestamps:

    ED arrival, Triage           emergency visit (arrival, triage)
    Admission                    start of the stay
    Ward, ICU, Day care,         each move into a unit (ward stays); repeats of the same
    Delivery suite               activity in a row are merged
    Theatre, Endoscopy,          patient into the room
    Cath lab, Imaging            examination started
    Discharge                    end of the stay
    Letter signed                discharge letter signed
    Coded                        clinical coding finished (DRG grouped)
    Claim submitted              claim created (a date only: taken as the end of that day)
    Claim paid, Claim refused    insurer decision

The methods follow van der Aalst (2016): the directly-follows graph with frequencies and
waiting times (discovery; Leemans, Poppe and Wynn, 2019, on directly-follows models),
the variants of the cases, conformance against the designed pathway (each step of a
case must be an allowed directly-follows step of the design, and the case must start
and end where the design does), and the slowest common steps of each stage (emergency
department, care, administration) as bottlenecks. Two clinical standards are checked
on the log as well. Surgery for a hip fracture within 36 hours of arrival: the
best-practice tariff of the English NHS stops the clock at the start of anaesthesia; the
log has the patient's entry into the theatre, where anaesthesia starts in the model
(NICE CG124 asks for surgery on the day of, or the day after, admission). And admission
within four hours of arrival in the emergency department (the NHS four-hour standard).
The log is also written in the case-activity-timestamp form that process-mining tools read (the
XES standard, IEEE 1849-2016). Implemented here rather than with a library, to keep the
project under its MIT licence.
"""

from __future__ import annotations

import duckdb
import pandas as pd

from ..config import Config

CLINICAL = ["Ward", "ICU", "Day care", "Delivery suite", "Theatre", "Endoscopy", "Cath lab", "Imaging"]


def event_log(con: duckdb.DuckDBPyConnection, a0, a1) -> pd.DataFrame:
    """case_id, activity, timestamp (UTC), with the case attributes pathway and department."""
    log = con.execute("""
        with cases as (
            select e.encounter_key as case_id, e.ed_encounter_key, e.encounter_class, e.admission_type,
                   e.department, e.admit_utc, e.discharge_utc, e.coded_utc, e.coded_principal_dx
            from core.encounter e
            where e.encounter_class in ('inpatient', 'day case') and e.discharge_utc is not null
              and e.discharge_date >= ? and e.discharge_date < ?
        ),
        ev as (
            select c.case_id, 'ED arrival' as activity, ed.admit_utc as ts from cases c
            join core.encounter ed on ed.encounter_key = c.ed_encounter_key
            union all
            select c.case_id, 'Triage', ed.triage_utc from cases c
            join core.encounter ed on ed.encounter_key = c.ed_encounter_key where ed.triage_utc is not null
            union all
            select case_id, 'Admission', admit_utc from cases
            union all
            select c.case_id, case w.unit_kind when 'ward' then 'Ward' when 'icu' then 'ICU'
                   else case w.unit when 'DCU' then 'Day care' when 'DEL' then 'Delivery suite' end end,
                   w.start_utc
            from cases c join core.ward_stay w on w.encounter_key = c.case_id
            where w.unit_kind in ('ward', 'icu') or w.unit in ('DCU', 'DEL')
            union all
            select c.case_id, case o.suite when 'OR' then 'Theatre' when 'ENDO' then 'Endoscopy' else 'Cath lab' end,
                   o.patient_in_utc
            from cases c join core.or_case o on o.encounter_key = c.case_id where o.patient_in_utc is not null
            union all
            select c.case_id, 'Imaging', i.exam_start_utc from cases c
            join core.imaging_exam i on i.encounter_key = c.case_id where i.exam_start_utc is not null
            union all
            select case_id, 'Discharge', discharge_utc from cases
            union all
            select c.case_id, 'Letter signed', min(d.signed_utc) from cases c
            join core.document d on d.encounter_key = c.case_id where d.document_type = 'DS' and d.signed_utc is not null
            group by c.case_id
            union all
            select case_id, 'Coded', coded_utc from cases where coded_utc is not null
            union all
            select c.case_id, 'Claim submitted', cast(cl.created_date as timestamp) + interval 86399 second
            from cases c join core.claim cl on cl.encounter_key = c.case_id
            union all
            select c.case_id, case cl.status when 'paid' then 'Claim paid' else 'Claim refused' end,
                   coalesce(cl.adjudicated_utc, cl.refused_utc)
            from cases c join core.claim cl on cl.encounter_key = c.case_id
            where cl.status in ('paid', 'refused') and coalesce(cl.adjudicated_utc, cl.refused_utc) is not null
        )
        select ev.case_id, ev.activity, ev.ts as timestamp_utc,
               case when c.ed_encounter_key is not null then 'emergency admission'
                    when c.encounter_class = 'day case' then 'day case'
                    when c.admission_type = 'L' then 'birth'
                    else 'elective admission' end as pathway,
               c.department, c.coded_principal_dx
        from ev join cases c on c.case_id = ev.case_id
        where ev.ts is not null
        order by ev.case_id, ev.ts, ev.activity""", [a0, a1]).df()
    order = {a: i for i, a in enumerate(["ED arrival", "Triage", "Admission", *CLINICAL, "Discharge",
                                         "Letter signed", "Coded", "Claim submitted", "Claim paid",
                                         "Claim refused"])}
    log["rank"] = log["activity"].map(order)
    log = log.sort_values(["case_id", "timestamp_utc", "rank"], kind="stable").drop(columns="rank")
    # merge repeats of the same activity in a row (moves between wards, series of exams)
    same = (log["case_id"] == log["case_id"].shift()) & (log["activity"] == log["activity"].shift())
    return log[~same].reset_index(drop=True)


def dfg(log: pd.DataFrame) -> pd.DataFrame:
    """Directly-follows graph: frequency and waiting time of every step a -> b."""
    nxt = log.groupby("case_id").shift(-1)
    steps = pd.DataFrame({"source": log["activity"], "target": nxt["activity"],
                          "hours": (nxt["timestamp_utc"] - log["timestamp_utc"]).dt.total_seconds() / 3600,
                          "case_id": log["case_id"]}).dropna(subset=["target"])
    g = steps.groupby(["source", "target"])["hours"]
    out = pd.DataFrame({"cases": g.size(), "median_hours": g.median(), "p90_hours": g.quantile(0.9),
                        "mean_hours": g.mean()}).reset_index()
    out["stage"] = [stage(a, b) for a, b in zip(out["source"], out["target"], strict=True)]
    return out.sort_values(["cases", "source", "target"], ascending=[False, True, True]).reset_index(drop=True)


ADMIN = {"Letter signed", "Coded", "Claim submitted", "Claim paid", "Claim refused"}


def stage(source: str, target: str) -> str:
    """emergency department, care (time in a unit or between examinations) or
    administration (from discharge to payment)."""
    if source in ("ED arrival", "Triage"):
        return "emergency department"
    if source in ADMIN or target in ADMIN:
        return "administration"
    return "care"


def variants(log: pd.DataFrame) -> pd.DataFrame:
    seq = log.groupby("case_id", sort=True).agg(variant=("activity", " > ".join), pathway=("pathway", "first"))
    v = seq.groupby(["pathway", "variant"]).size().rename("cases").reset_index()
    v["share_of_pathway"] = v["cases"] / v.groupby("pathway")["cases"].transform("sum")
    v = v.sort_values(["pathway", "cases", "variant"], ascending=[True, False, True])
    v["rank"] = v.groupby("pathway").cumcount() + 1
    return v.reset_index(drop=True)


def design_model(pathway: str) -> tuple[set, set, set]:
    """Designed pathway as allowed start activities, end activities and steps."""
    tail = [("Discharge", "Letter signed"), ("Letter signed", "Coded"), ("Coded", "Claim submitted"),
            ("Claim submitted", "Claim paid"), ("Claim submitted", "Claim refused")]
    care = {"day case": ["Day care", "Theatre", "Endoscopy", "Cath lab", "Imaging"],
            "birth": ["Delivery suite", "Ward", "Theatre", "ICU", "Imaging"]}.get(
        pathway, ["Ward", "ICU", "Theatre", "Endoscopy", "Cath lab", "Imaging"])
    steps = {("Admission", a) for a in care} | {(a, b) for a in care for b in care if a != b}
    steps |= {(a, "Discharge") for a in care} | set(tail)
    if pathway == "emergency admission":
        start = {"ED arrival"}
        steps |= {("ED arrival", "Triage"), ("Triage", "Imaging"), ("Triage", "Admission"),
                  ("Imaging", "Admission")}
    else:
        start = {"Admission"}
    return start, {"Claim paid", "Claim refused", "Claim submitted"}, steps


def conformance(log: pd.DataFrame, complete_before) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per pathway: cases whose every step, start and end fit the design; deviating steps."""
    nxt = log.groupby("case_id").shift(-1)
    log = log.assign(target=nxt["activity"])
    first = log.groupby("case_id").first()
    last = log.groupby("case_id").last()
    done = last.index[last["timestamp_utc"] < complete_before]
    rows, dev = [], []
    for pw, cases in first.loc[first.index.isin(done)].groupby("pathway"):
        start, end, steps = design_model(pw)
        ids = cases.index
        sub = log[log["case_id"].isin(ids) & log["target"].notna()]
        bad = ~pd.Series([(a, b) in steps for a, b in zip(sub["activity"], sub["target"], strict=True)],
                         index=sub.index)
        bad_cases = set(sub.loc[bad, "case_id"])
        bad_start = set(ids[~first.loc[ids, "activity"].isin(start)])
        bad_end = set(ids[~last.loc[ids, "activity"].isin(end)])
        fit = len(ids) - len(bad_cases | bad_start | bad_end)
        rows.append({"pathway": pw, "cases": len(ids), "fitting_cases": fit, "fitness": fit / len(ids),
                     "steps": len(sub), "deviating_steps": int(bad.sum()),
                     "step_fitness": float(1 - bad.mean()) if len(sub) else 1.0,
                     "wrong_start": len(bad_start), "wrong_end": len(bad_end)})
        d = sub.loc[bad].groupby(["activity", "target"]).size().rename("cases").reset_index()
        d.insert(0, "pathway", pw)
        dev.append(d)
        for kind, s_ in (("start", bad_start), ("end", bad_end)):
            if s_:
                col = first if kind == "start" else last
                e = col.loc[sorted(s_), "activity"].value_counts().rename("cases").reset_index()
                e = e.rename(columns={"index": "activity"})
                e["target"] = f"(case {kind})"
                e.insert(0, "pathway", pw)
                dev.append(e[["pathway", "activity", "target", "cases"]])
    deviations = (pd.concat(dev, ignore_index=True).rename(columns={"activity": "source"})
                  .sort_values(["pathway", "cases", "source", "target"], ascending=[True, False, True, True])
                  .reset_index(drop=True))
    return pd.DataFrame(rows), deviations


def hip_fracture(log: pd.DataFrame, hours: float) -> dict:
    """Arrival to theatre for emergency admissions with a hip (femur) fracture, S72."""
    hf = log[(log["coded_principal_dx"].fillna("").str.startswith("S72")) & (log["pathway"] == "emergency admission")]
    arr = hf[hf["activity"] == "ED arrival"].groupby("case_id")["timestamp_utc"].min()
    th = hf[hf["activity"] == "Theatre"].groupby("case_id")["timestamp_utc"].min()
    both = pd.concat([arr.rename("arrival"), th.rename("theatre")], axis=1)
    operated = both.dropna()
    h = (operated["theatre"] - operated["arrival"]).dt.total_seconds() / 3600
    return {"cases": int(len(both)), "operated": int(len(operated)), "median_hours": float(h.median()),
            "p90_hours": float(h.quantile(0.9)), "within_target": float((h <= hours).mean()),
            "target_hours": hours}


def ed_four_hours(log: pd.DataFrame, hours: float) -> dict:
    """Emergency admissions: time from arrival in the ED to admission (the four-hour
    standard of the English NHS counts arrival to admission, transfer or discharge)."""
    em = log[log["pathway"] == "emergency admission"]
    arr = em[em["activity"] == "ED arrival"].groupby("case_id")["timestamp_utc"].min()
    adm = em[em["activity"] == "Admission"].groupby("case_id")["timestamp_utc"].min()
    h = ((adm - arr).dropna().dt.total_seconds() / 3600)
    return {"cases": int(len(h)), "median_hours": float(h.median()), "p90_hours": float(h.quantile(0.9)),
            "within_target": float((h <= hours).mean()), "target_hours": hours}


def run(cfg: Config, con: duckdb.DuckDBPyConnection, scale: str, log=print) -> tuple[dict, dict[str, pd.DataFrame]]:
    pc = cfg.decision["process"]
    period = cfg.simulation["scales"][scale]
    from ..platform.ingest import extract_time

    extract = extract_time(cfg, scale)[0]
    log("    D7: event log, directly-follows graph, variants, conformance, bottlenecks")
    ev = event_log(con, period["analysis_start"], period["analysis_end"])
    g = dfg(ev)
    var = variants(ev)
    complete_before = pd.Timestamp(extract) - pd.Timedelta(days=int(pc["complete_after_days"]))
    conf, dev = conformance(ev, complete_before)
    common = g[g["cases"] >= max(1, int(pc["min_step_share"] * ev["case_id"].nunique()))]
    bottlenecks = (common.sort_values(["median_hours", "source", "target"], ascending=[False, True, True])
                   .groupby("stage", sort=False).head(int(pc["bottlenecks"])))
    cases = ev.groupby("case_id")["pathway"].first().value_counts()
    top = var.groupby("pathway").head(int(pc["top_variants"]))
    coverage = (top.groupby("pathway")["share_of_pathway"].sum()).to_dict()
    res = {"cases": int(ev["case_id"].nunique()), "events": int(len(ev)), "activities": int(ev["activity"].nunique()),
           "cases_by_pathway": {k: int(v) for k, v in cases.items()},
           "variants_by_pathway": {k: int(v) for k, v in var.groupby("pathway").size().items()},
           "top_variants_coverage": {k: float(v) for k, v in coverage.items()},
           "top_variants": top.to_dict(orient="records"),
           "conformance": conf.to_dict(orient="records"),
           "deviations": dev.groupby("pathway").head(5).to_dict(orient="records"),
           "bottlenecks": bottlenecks.to_dict(orient="records"),
           "hip_fracture": hip_fracture(ev, float(pc["hip_fracture_target_hours"])),
           "ed_to_admission": ed_four_hours(ev, float(pc["ed_target_hours"])),
           "complete_before": str(complete_before)}
    out_log = ev.rename(columns={"timestamp_utc": "timestamp"})[
        ["case_id", "activity", "timestamp", "pathway", "department"]]
    return res, {"process_event_log": out_log, "process_dfg": g, "process_variants": var,
                 "process_conformance": conf, "process_deviations": dev}
