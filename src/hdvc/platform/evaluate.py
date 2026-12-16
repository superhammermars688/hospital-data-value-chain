"""Evaluation of the data platform against what really happened (success criterion S4).

The platform never reads the truth; this module does, after the platform has run. It
compares the findings of the data-quality checks with the defects planted by the source
systems (truth/defects.parquet), the patient index with the planted duplicate records,
the laboratory linkage with the visit each paper request belonged to, and the interface
incidents with the planted outages (truth/integration_incidents.parquet).

A planted defect counts only if it is observable: its record reached the platform before
the extract (a defect in a message that was never sent cannot be found). Recall is taken
over observable defects; precision over the findings of the checks that target planted
defect types. Other checks (codes, references, time order, ledger and payroll, coding
backlog, batch files) report what they find; with no planted counterpart they have no
precision to measure and are listed separately.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import duckdb
import pandas as pd

from ..io import RunPaths

# Planted defect type -> data-quality check(s) that should find it.
CHECKS = {
    "duplicate_patient": ["Q01"], "late_discharge_entry": ["Q02"], "missing_discharge_time": ["Q03"],
    "unlinked_patient": ["Q04"], "unit_error": ["Q05"], "duplicate_result": ["Q06"],
    "missing_principal_dx": ["Q07"], "missing_incision_time": ["Q08"], "retired_station_code": ["Q09"],
    "wrong_cost_centre": ["Q10", "Q11"],
}
TARGET_RECALL, TARGET_PRECISION = 0.95, 0.90


def _q(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def evaluate_platform(paths: RunPaths, warehouse: Path, min_roster_months: int) -> dict:
    con = duckdb.connect(str(warehouse), read_only=True)
    try:
        con.execute(f"create temp table defects as select * from read_parquet({_q(paths.truth / 'defects.parquet')})")
        con.execute(f"create temp table lis_results as select * from read_parquet({_q(paths.source('lis') / 'results.parquet')})")
        planted = _planted(con, min_roster_months)
        findings = con.execute("select check_id, source_key, related_key, status from quality.dq_finding").df()
        per_type, matched = [], set()
        for dtype, checks in CHECKS.items():
            p = planted[planted["defect_type"] == dtype]
            f = findings[findings["check_id"].isin(checks)]
            hit_p, hit_f = _match(dtype, p, f, con)
            matched |= {(dtype, i) for i in hit_f}
            obs = p[p["observable"]]
            n_obs, n_det = len(obs), int(obs.index.isin(hit_p).sum())
            n_f, n_tp = len(f), len(set(hit_f))
            per_type.append({
                "defect_type": dtype, "checks": "+".join(checks), "planted": len(p), "observable": n_obs,
                "detected": n_det, "recall": round(n_det / n_obs, 6) if n_obs else None,
                "findings": n_f, "true_findings": n_tp, "precision": round(n_tp / n_f, 6) if n_f else None,
            })
        obs = sum(r["observable"] for r in per_type)
        det = sum(r["detected"] for r in per_type)
        nf = sum(r["findings"] for r in per_type)
        tp = sum(r["true_findings"] for r in per_type)
        overall = {"observable": obs, "detected": det, "recall": round(det / obs, 6) if obs else None,
                   "findings": nf, "true_findings": tp, "precision": round(tp / nf, 6) if nf else None}
        overall["pass"] = bool(obs and nf and overall["recall"] >= TARGET_RECALL and overall["precision"] >= TARGET_PRECISION)
        other = con.execute("""select f.check_id, c.rule, f.status, count(*) as findings
                               from quality.dq_finding f join quality.dq_check c using (check_id)
                               where f.check_id not in ('Q01','Q02','Q03','Q04','Q05','Q06','Q07','Q08','Q09','Q10','Q11')
                               group by all order by 1, 3""").df()
        return {
            "s4": {"target_recall": TARGET_RECALL, "target_precision": TARGET_PRECISION, **overall},
            "defect_types": per_type,
            "other_checks": other.to_dict(orient="records"),
            "patient_index": _empi(con),
            "lab_linkage": _lab_linkage(con),
            "rules": _rules(con),
            "incidents": _incidents(con, paths),
        }
    finally:
        con.close()


def _planted(con, min_roster_months: int) -> pd.DataFrame:
    """Planted defects with the key the platform uses and whether the record was observable.

    A booking to the wrong cost centre is observable only for an employee with at least
    `min_roster_months` months of roster history: without history, an unusual cost centre
    cannot be told from a real rotation (the same condition check Q10 uses)."""
    return con.execute(rf"""
        with d as (select * from defects),
        lab as (
            select r.result_id,
                   r.specimen_id || '/' || r.loinc || '/' || strftime(r.resulted_utc, '%Y-%m-%dT%H:%M:%SZ') as lab_key
            from lis_results r
        ),
        seen_lab as (select distinct specimen_id || '/' || loinc || '/' || strftime(resulted_utc, '%Y-%m-%dT%H:%M:%SZ') as k
                     from staging.stg_hl7__lab_result),
        recs as (select mrn from staging.int_patient_record),
        enc as (select visit_no, discharge_event_utc, encounter_class from staging.int_encounter),
        fhir_ip as (select visit_no from staging.stg_fhir__encounter where class_code = 'IMP' and status = 'finished')
        select d.defect_id, d.defect_type, d.record_key, d.truth_ref, d.detail,
               case when d.defect_type in ('unit_error', 'duplicate_result') then lab.lab_key
                    when d.defect_type = 'duplicate_patient' then regexp_extract(d.detail, 'duplicate of (\S+?);', 1)
                    when d.defect_type = 'wrong_cost_centre' then split_part(d.detail, ' ', 1)
                    when d.defect_type = 'unlinked_patient' then regexp_extract(d.detail, 'belongs to visit (\S+)', 1)
               end as key2,
               case d.defect_type
                 when 'duplicate_patient' then d.record_key in (select mrn from recs)
                      and regexp_extract(d.detail, 'duplicate of (\S+?);', 1) in (select mrn from recs)
                 when 'late_discharge_entry' then d.record_key in (select visit_no from enc where discharge_event_utc is not null)
                 when 'missing_discharge_time' then d.record_key in (select visit_no from enc where discharge_event_utc is not null)
                 when 'missing_principal_dx' then d.record_key in (select visit_no from fhir_ip)
                 when 'unlinked_patient' then d.record_key in (select lis_patient_id from staging.stg_hl7__lab_result)
                 when 'unit_error' then lab.lab_key in (select k from seen_lab)
                 when 'duplicate_result' then lab.lab_key in (select k from seen_lab)
                 when 'missing_incision_time' then d.record_key in (select or_case_id from staging.stg_file__or_case)
                 when 'retired_station_code' then d.record_key in (select dispense_id from staging.stg_hl7__dispense)
                 when 'wrong_cost_centre' then exists (
                      select 1 from staging.stg_db__roster_hours h
                      where h.period || '/' || h.employee_id = d.record_key and h.cost_centre = split_part(d.detail, ' ', 1))
                      and (select count(distinct period) from staging.stg_db__roster_hours h
                           where h.employee_id = split_part(d.record_key, '/', 2)) >= {int(min_roster_months)}
               end as observable
        from d left join lab on lab.result_id = d.record_key
        order by d.defect_id
    """).df().assign(observable=lambda x: x["observable"].fillna(False).astype(bool))


def _match(dtype: str, p: pd.DataFrame, f: pd.DataFrame, con) -> tuple[set, list]:
    """Indices of planted defects that were found, and indices of findings that are true."""
    if dtype == "duplicate_patient":
        # A finding is true when both records belong to one planted duplicate group.
        group = {}
        for i, r in p.iterrows():
            g = group.get(r["key2"]) or group.get(r["record_key"]) or i
            group[r["record_key"]] = group[r["key2"]] = g
        hit_f = [j for j, r in f.iterrows()
                 if group.get(r["source_key"]) is not None and group.get(r["source_key"]) == group.get(r["related_key"])]
        found = {group[f.loc[j, "source_key"]] for j in hit_f}
        hit_p = {i for i, r in p.iterrows() if group[r["record_key"]] in found}
        return hit_p, hit_f
    if dtype in ("unit_error", "duplicate_result"):
        keys = dict(zip(p["key2"], p.index, strict=False))
    elif dtype == "wrong_cost_centre":
        keys = {(k, c): i for i, k, c in zip(p.index, p["record_key"], p["key2"], strict=True)}
        hit_f = [j for j, r in f.iterrows() if (r["source_key"], r["related_key"]) in keys]
        return {keys[(f.loc[j, "source_key"], f.loc[j, "related_key"])] for j in hit_f}, hit_f
    else:
        keys = dict(zip(p["record_key"], p.index, strict=False))
    hit_f = [j for j, k in f["source_key"].items() if k in keys]
    return {keys[f.loc[j, "source_key"]] for j in hit_f}, hit_f


def _empi(con) -> dict:
    """Pairs of medical record numbers the index links, against the persons behind them.

    A person may have more than one duplicate record; every pair of that person's records is
    a true pair, including two duplicates of the same original.
    """
    dup = con.execute(r"""
        select truth_ref, record_key as mrn from defects where defect_type = 'duplicate_patient'
        union
        select truth_ref, regexp_extract(detail, 'duplicate of (\S+?);', 1) from defects
        where defect_type = 'duplicate_patient'
    """).df()
    truth = {frozenset((a, b)) for _, g in dup.groupby("truth_ref") for a, b in combinations(sorted(g["mrn"]), 2)}
    reg = {m for (m,) in con.execute("select mrn from staging.int_patient_record where registered").fetchall()}
    truth_reg = {t for t in truth if t <= reg}
    pairs = con.execute("select mrn_a, mrn_b, decision from vault.empi_pair").df()
    cand = {frozenset((a, b)) for a, b in zip(pairs["mrn_a"], pairs["mrn_b"], strict=True)}
    out = {"duplicate_records": int((dup.groupby("truth_ref").size() - 1).sum()), "true_pairs": len(truth),
           "pairs_both_registered": len(truth_reg),
           "pair_completeness": round(len(truth_reg & cand) / len(truth_reg), 4) if truth_reg else None,
           "candidate_pairs": len(cand)}
    for level, decisions in (("match", ["match"]), ("match_or_review", ["match", "review"])):
        sel = pairs[pairs["decision"].isin(decisions)]
        got = {frozenset((a, b)) for a, b in zip(sel["mrn_a"], sel["mrn_b"], strict=True)}
        tp = len(got & truth)
        out[level] = {"pairs": len(got), "true": tp,
                      "precision": round(tp / len(got), 4) if got else None,
                      "recall_registered": round(len(got & truth_reg) / len(truth_reg), 4) if truth_reg else None}
    return out


def _lab_linkage(con) -> dict:
    df = con.execute(r"""
        select l.lis_patient_id, l.link_status, l.visit_no as linked_visit,
               regexp_extract(d.detail, 'belongs to visit (\S+)', 1) as true_visit
        from vault.lab_patient_link l
        left join defects d on d.defect_type = 'unlinked_patient' and d.record_key = l.lis_patient_id
    """).df()
    linked = df[df["link_status"] == "linked"]
    ok = (linked["linked_visit"] == linked["true_visit"]).sum()
    return {"lis_patients_without_mrn": len(df),
            "status": df["link_status"].value_counts().sort_index().to_dict(),
            "linked_correct": int(ok), "linked": len(linked),
            "accuracy": round(ok / len(linked), 4) if len(linked) else None}


def _rules(con) -> dict:
    summary = con.execute("""select rule_id, instances, violated, inconclusive, violation_rate
                             from quality.rule_summary order by rule_id""").df()
    # Bed conflicts (R05): the patients still holding the bed when the new one is given it
    # (occupied before, not yet released), and the planted late discharge entries among them.
    r05 = con.execute("""
        with v as (select entity_id, time_utc from quality.rule_instance where rule_id = 'R05' and verdict = 'violated'),
        ev as (select entity_id, ref_key, event, time_utc from quality.rule_event where entity_type = 'bed'),
        stay as (
            select o.entity_id, o.ref_key, o.time_utc as occupied,
                   (select min(r.time_utc) from ev r where r.entity_id = o.entity_id and r.ref_key = o.ref_key
                      and r.event = 'release' and r.time_utc >= o.time_utc) as released
            from ev o where o.event = 'occupy'),
        held as (
            select distinct v.entity_id, v.time_utc
            from v join stay s on s.entity_id = v.entity_id and s.occupied < v.time_utc
                 and (s.released is null or s.released > v.time_utc)
            where s.ref_key in (select record_key from defects where defect_type = 'late_discharge_entry'))
        select (select count(*) from v) as conflicts, (select count(*) from held) as explained_by_late_discharge
        """).df().iloc[0].to_dict()
    r04 = con.execute("""
        select count(*) as violations,
               count(*) filter (where entity_id in (select record_key from defects where defect_type = 'missing_incision_time'))
                   as explained_by_missing_incision
        from quality.rule_instance where rule_id = 'R04' and verdict = 'violated'""").df().iloc[0].to_dict()
    return {"summary": summary.to_dict(orient="records"),
            "r05_bed_conflicts": {k: int(v) for k, v in r05.items()},
            "r04_theatre_order": {k: int(v) for k, v in r04.items()}}


def _incidents(con, paths: RunPaths) -> dict:
    """Planted interface outages against the incidents the platform found.

    An outage is detected by an incident that overlaps it in time and touches the link it
    affected (destination down) or more than one link (engine maintenance). The scope is
    right when a destination outage is found as a single link and an engine outage as an
    incident across several channels.
    """
    truth = pd.read_parquet(paths.truth / "integration_incidents.parquet")
    found = con.execute("select * from quality.interface_incident").df()
    planted = truth[truth["deliveries_affected"] > 0]
    rows, used = [], set()
    for _, t in planted.iterrows():
        hit = found[(found["first_sent_utc"] <= t["end_utc"]) & (found["last_sent_utc"] >= t["start_utc"])]
        if t["kind"] == "destination_down":
            link = f"{t['channel']}/{t['destination']}"
            hit = hit[hit["link_list"].str.split(", ").map(lambda links, link=link: link in links)]
            right = (hit["scope"] == "link").all()
        else:
            hit = hit[hit["links"] > 1]
            right = (hit["scope"] == "several channels").all()
        used |= set(hit.index)
        rows.append({"incident_id": t["incident_id"], "kind": t["kind"], "detected": bool(len(hit)),
                     "platform_incidents": len(hit), "scope": ", ".join(sorted(set(hit["scope"]))),
                     "scope_right": bool(len(hit)) and bool(right),
                     "messages_flagged": int(hit["messages"].sum())})
    return {"planted_in_window": len(planted), "detected": sum(r["detected"] for r in rows),
            "scope_right": sum(r["scope_right"] for r in rows),
            "platform_incidents": len(found), "explained": len(used),
            "precision": round(len(used) / len(found), 4) if len(found) else None, "incidents": rows}
