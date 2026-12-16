"""Markdown report of a platform run (reports/platform.md)."""

from __future__ import annotations

from .. import SYNTHETIC_NOTICE

LABELS = {
    "duplicate_patient": "Duplicate patient record", "late_discharge_entry": "Discharge entered late",
    "missing_discharge_time": "Discharge without time", "unlinked_patient": "Laboratory patient without MRN",
    "unit_error": "Glucose in mg/dL labelled mmol/L", "duplicate_result": "Result transmitted twice",
    "missing_principal_dx": "Principal diagnosis missing", "missing_incision_time": "Incision time missing",
    "retired_station_code": "Retired pharmacy station code", "wrong_cost_centre": "Hours on the wrong cost centre",
}


def _f(x, digits: int = 3) -> str:
    if x is None:
        return "–"
    if isinstance(x, float):
        return f"{x:.{digits}f}"
    if isinstance(x, int):
        return f"{x:,}"
    return str(x)


def to_markdown(res: dict) -> str:
    ev, s4 = res["evaluation"], res["evaluation"]["s4"]
    L = [f"# Data platform (L4): run report, scale `{res['scale']}`", "", f"> {SYNTHETIC_NOTICE}", ""]
    L += ["## Summary", "",
          f"- Raw layer: {res['raw_tables']} tables, {_f(res['raw_rows'])} rows.",
          f"- dbt build: {res['dbt']['nodes']} nodes ("
          + ", ".join(f"{v} {k}s" for k, v in sorted(res["dbt"]["by_type"].items())) + "), all passing.",
          f"- Success criterion S4 (recall ≥ {s4['target_recall']}, precision ≥ {s4['target_precision']} on "
          f"planted defects): recall **{_f(s4['recall'])}**, precision **{_f(s4['precision'])}**: "
          f"{'**met**' if s4['pass'] else '**not met**'}.",
          f"- BI export: {len(res['bi_export']['tables'])} tables, {_f(res['bi_export']['rows'])} rows (data/{res['scale']}/bi/).",
          f"- Run time: {res['timings']['total_s']:.0f} s (ingest {res['timings']['ingest_s']:.0f} s, "
          f"dbt {res['timings']['dbt_s']:.0f} s).", ""]

    L += ["## Planted defects found by the quality checks (S4)", "",
          "Recall counts the observable planted defects (records that reached the platform before the extract) "
          "that a check flagged; precision counts the flagged records that are planted defects.", "",
          "| Defect | Check | Planted | Observable | Found | Recall | Findings | True | Precision |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in ev["defect_types"]:
        L.append(f"| {LABELS.get(r['defect_type'], r['defect_type'])} | {r['checks']} | {r['planted']} | {r['observable']} | "
                 f"{r['detected']} | {_f(r['recall'])} | {r['findings']} | {r['true_findings']} | {_f(r['precision'])} |")
    L.append(f"| **All** | | | {s4['observable']} | {s4['detected']} | **{_f(s4['recall'])}** | {s4['findings']} | "
             f"{s4['true_findings']} | **{_f(s4['precision'])}** |")
    L.append("")
    if ev["other_checks"]:
        L += ["Checks without a planted counterpart (findings are real properties of the simulated data):", "",
              "| Check | Rule | Status | Findings |", "|---|---|---|---:|"]
        L += [f"| {o['check_id']} | {o['rule']} | {o['status']} | {o['findings']} |" for o in ev["other_checks"]]
        L.append("")

    pi = ev["patient_index"]
    L += ["## Patient index (EMPI)", "",
          f"Planted duplicate records: {pi['duplicate_records']}. Every pair of records of one person is a true pair "
          f"(two duplicates of one original included): {pi['true_pairs']}, of which {pi['pairs_both_registered']} have both records "
          f"registered (a record known only from an appointment booking carries no insurance number and is linked "
          f"when the patient registers). Candidate pairs from MinHash/LSH: {_f(pi['candidate_pairs'])}; pair "
          f"completeness {_f(pi['pair_completeness'])}.", "",
          "| Decision | Pairs | True | Precision | Recall (registered) |", "|---|---:|---:|---:|---:|",
          f"| Automatic link (P ≥ 0.99) | {pi['match']['pairs']} | {pi['match']['true']} | {_f(pi['match']['precision'])} | "
          f"{_f(pi['match']['recall_registered'])} |",
          f"| Link or clerical review (P ≥ 0.8) | {pi['match_or_review']['pairs']} | {pi['match_or_review']['true']} | "
          f"{_f(pi['match_or_review']['precision'])} | {_f(pi['match_or_review']['recall_registered'])} |", ""]
    lab = ev["lab_linkage"]
    L += ["Laboratory patients without a medical record number (paper requests): "
          f"{lab['lis_patients_without_mrn']}; " + ", ".join(f"{k} {v}" for k, v in lab["status"].items())
          + f". Linked to the right visit: {lab['linked_correct']} of {lab['linked']} ({_f(lab['accuracy'])}).", ""]

    L += ["## Rule monitor", "",
          "| Rule | Entity | Rule text | Instances | Violated | Inconclusive | Violation rate | Median robustness (min) |",
          "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in res["rules"]:
        rob = r["robustness_median_min"]
        rob = "unbounded" if rob is None or rob != rob else f"{rob:,.1f}"
        L.append(f"| {r['rule_id']} | {r['entity_type']} | {r['rule']} | {r['instances']:,} | {r['violated']:,} | "
                 f"{r['inconclusive']:,} | {_f(r['violation_rate'], 4)} | {rob} |")
    r05, r04 = ev["rules"]["r05_bed_conflicts"], ev["rules"]["r04_theatre_order"]
    L += ["", f"- R05 bed conflicts: {r05['conflicts']}; {r05['explained_by_late_discharge']} follow a planted late "
          "discharge entry of the previous occupant (the bed looks occupied until the discharge is typed in).",
          f"- R04 theatre time order: {r04['violations']} violations; {r04['explained_by_missing_incision']} are "
          "planted missing incision times.",
          "- R03 and R06 measure process performance (laboratory turnaround, discharge letters); their violations "
          "come from the simulated process times, not from planted defects.", ""]
    inc = ev["incidents"]
    L += ["## Interface incidents", "",
          f"Planted outages with affected deliveries in this run: {inc['planted_in_window']}; found: {inc['detected']}, "
          f"with the right scope: {inc['scope_right']}. Incidents found by the platform (R07 breaches grouped in time; "
          f"the links they touch give the scope): {inc['platform_incidents']}, of which {inc['explained']} overlap a "
          "planted outage.", ""]
    if inc["incidents"]:
        L += ["| Outage | Kind | Found | Platform incidents | Scope found | Messages flagged |",
              "|---|---|---|---:|---|---:|"]
        L += [f"| {i['incident_id']} | {i['kind']} | {'yes' if i['detected'] else 'no'} | {i['platform_incidents']} | "
              f"{i['scope'] or '–'} | {i['messages_flagged']:,} |" for i in inc["incidents"]]
        L.append("")

    L += ["## Data-quality scorecard by source system", "",
          "| Source | Records checked | Findings | Handled by the platform | For a data steward | Pass rate |",
          "|---|---:|---:|---:|---:|---:|"]
    L += [f"| {s['source_system']} | {int(s['records']):,} | {int(s['findings']):,} | {int(s['handled']):,} | "
          f"{int(s['needs_action']):,} | {_f(s['pass_rate'], 4)} |" for s in res["scorecard"]]
    L.append("")

    lin = res["lineage"]
    L += ["## Lineage", "", f"{lin['nodes']} nodes and {lin['edges']} dependencies. Between layers:", "", "```mermaid",
          "flowchart LR"]
    L += [f"    {e['from']} -->|{e['edges']}| {e['to']}" for e in lin["layers"]]
    L += ["```", "", "Column lineage of key indicator columns:", "",
          "| Column | Through models | From raw columns |", "|---|---|---|"]
    for c in lin["columns"]:
        L.append(f"| {c['model']}.{c['column']} | {', '.join(c['models'])} | {', '.join(c['from'])} |")
    L.append("")

    L += ["## BI export", "", "| Table | Rows | Description |", "|---|---:|---|"]
    L += [f"| {t['table']} | {t['rows']:,} | {t['description']} |" for t in res["bi_export"]["tables"]]
    L.append("")
    return "\n".join(L)
