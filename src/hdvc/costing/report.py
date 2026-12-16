"""Markdown report of the full-cost system (reports/costing.md)."""

from __future__ import annotations

from .. import SYNTHETIC_NOTICE

GROUP_ORDER = ["1", "2", "3", "4a", "4b", "5", "6a", "6b", "6c", "7", "8", "dep"]
CC_GROUPS = {"01": "Normal ward", "02": "Intensive care", "04": "Theatre", "05": "Anaesthesia",
             "06": "Delivery suite", "07": "Cardiac diagnostics", "08": "Endoscopy", "09": "Radiology",
             "10": "Laboratory", "11": "Other diagnostics", "12": "Therapy", "13": "Patient admission"}


def _e(x, digits: int = 0) -> str:
    """Euro amount with thousands separators."""
    return "–" if x is None or x != x else f"{x:,.{digits}f}"


def _p(x, digits: int = 1) -> str:
    return "–" if x is None or x != x else f"{100 * x:.{digits}f}%"


def to_markdown(r: dict) -> str:
    s5 = r["s5"]
    L = [f"# Full-cost system (L5): run report, scale `{r['scale']}`", "", f"> {SYNTHETIC_NOTICE}", "",
         f"Costing year: {r['period'][0]} to {r['period'][1]} (end exclusive). Method: docs/methods/L5_costing.md.", ""]
    ledger = next(x["amount"] for x in r["reconciliation"] if x["line_no"] == 1)
    d = r["drg"]
    L += ["## Summary", "",
          f"- Ledger of the costing year: {_e(ledger, 2)} EUR.",
          f"- Success criterion S5 (ledger = cases + unused capacity + not attributable, to the cent, for every "
          f"method): {'**met**' if s5['pass'] else '**not met**'} ({s5['methods']} methods, largest difference "
          f"{s5['max_abs_difference']:.2f} EUR).",
          f"- Personnel cost on the wrong cost centre: {_p(r['personnel']['misplaced_as_paid'])} as paid, "
          f"{_p(r['personnel']['misplaced_hours_corrected'])} after the move by hours worked.",
          f"- Energy cost on the wrong cost centre: {_p(r['energy']['misplaced_floor_area'])} by floor area alone, "
          f"{_p(r['energy']['misplaced_zone_meters'])} by zone meters and floor area.",
          f"- DRG cases: {int(d['cases']):,}; full cost {_e(d['cost_full'])} EUR, of it in the InEK scope "
          f"{_e(d['cost_inek'])} EUR.",
          f"- Disease groups: {r['disease']['half_of_cost']} of {r['disease']['groups']} make up half of the full cost.",
          f"- Per-diem cost against bottom-up cost: mean absolute deviation per case {_p(d['per_diem_mape'])}.", ""]

    order = {"inek_direct": 0, "inek_step_down": 1, "inek_reciprocal": 2, "tdabc": 3}
    methods = sorted(dict.fromkeys(x["method"] for x in r["reconciliation"]), key=lambda m: order.get(m, 9))
    label = {x["method"]: x["method_label"] for x in r["reconciliation"]}
    L += ["## Reconciliation (S5)", "", "| Line | " + " | ".join(label[m] for m in methods) + " |",
          "|---|" + "---:|" * len(methods)]
    lines = sorted({(x["line_no"], x["line"]) for x in r["reconciliation"]})
    for no, line in lines:
        vals = {x["method"]: x["amount"] for x in r["reconciliation"] if x["line_no"] == no}
        L.append(f"| {line} | " + " | ".join(_e(vals.get(m), 2) for m in methods) + " |")
    L.append("")

    p = r["personnel"]
    L += ["## Step 1: cost types to cost centres", "",
          "Share of cost placed on the wrong cost centre, against the true hours and the true energy use that the "
          "simulation knows and the costing never reads.", "",
          "| Cost | Method | Misplaced |", "|---|---|---:|",
          f"| Clinical personnel | as paid (home cost centre) | {_p(p['misplaced_as_paid'])} |",
          f"| Clinical personnel | hours worked as booked | {_p(p['misplaced_hours_as_booked'])} |",
          f"| Clinical personnel | hours worked, flagged bookings corrected (Q10) | {_p(p['misplaced_hours_corrected'])} |",
          f"| Energy | floor area | {_p(r['energy']['misplaced_floor_area'])} |",
          f"| Energy | zone meters, then floor area | {_p(r['energy']['misplaced_zone_meters'])} |", "",
          "Physician cost by cost centre (EUR):", "", "| Cost centre | As paid | Costing | Truth |", "|---|---:|---:|---:|"]
    L += [f"| {x['cost_centre']} | {_e(x['booked'])} | {_e(x['costing'])} | {_e(x['truth'])} |" for x in p["physicians"]]
    L.append("")

    a = r["allocation"]
    L += ["## Step 2: indirect cost allocation", "",
          f"Largest difference between the three methods in the full cost of a final cost centre: "
          f"{_p(a['max_relative_spread'])} ({a['max_spread_cost_centre']}); step-down against reciprocal at most "
          f"{_p(a['max_step_down_vs_reciprocal'])}.", "",
          "| Cost centre | Direct | Step-down | Reciprocal |", "|---|---:|---:|---:|"]
    L += [f"| {x['cost_centre_code']} | {_e(x['full_cost_direct'])} | {_e(x['full_cost_step_down'])} | "
          f"{_e(x['full_cost_reciprocal'])} |" for x in a["by_cost_centre"]]
    L.append("")

    L += ["## Step 3: cases", "", "| Case type | Cases | DRG cases | Full cost (InEK) | Time-driven ABC |",
          "|---|---:|---:|---:|---:|"]
    L += [f"| {c['case_type']} | {c['cases']:,} | {c['drg_cases']:,} | {_e(c['cost_full'])} | {_e(c['cost_tdabc'])} |"
          for c in r["cases"]]
    L += ["", f"Mean absolute difference per DRG case against InEK after reciprocal allocation: step-down "
          f"{_p(d['step_down_mape'], 2)}, direct {_p(d['direct_mape'], 2)}, time-driven ABC {_p(d['tdabc_mape'])}, "
          f"per diem {_p(d['per_diem_mape'])}. Per-diem cost off by more than 20% in "
          f"{r['drg_per_diem_off_20pct']['drgs']} of {r['drg_per_diem_off_20pct']['of']} DRGs with at least 30 cases.", "",
          "| Partition | Cases | Per diem / InEK | TDABC / full |", "|---|---:|---:|---:|"]
    L += [f"| {x['partition']} | {x['cases']:,} | {x['per_diem_to_inek']:.3f} | {x['tdabc_to_full']:.3f} |"
          for x in r["drg_partitions"]]
    L += ["", "The disease groups (DRGs without their complication split) with the largest full cost:", "",
          "| Rank | Disease group | Cases | Mean stay (days) | Full cost | Share | Running share | Mean per case | "
          "Middle half of the cases |", "|---:|---|---:|---:|---:|---:|---:|---:|---|"]
    L += [f"| {x['cost_rank']} | {x['disease']} ({x['base_drg']}) | {x['cases']:,} | {x['mean_los_days']:.1f} | "
          f"{_e(x['cost_full'])} | {_p(x['cost_share'])} | {_p(x['cumulative_share'])} | {_e(x['mean_cost_full'])} | "
          f"{_e(x['cost_q1'])} to {_e(x['cost_q3'])} |" for x in r["disease"]["largest"]]
    L += ["", "The same disease by level of complications or comorbidities (mean full cost per case, cases; levels "
          "under the small-cell limit are left out):", "",
          "| Disease group | None | Some | Major |", "|---|---:|---:|---:|"]
    cells: dict[str, dict[str, str]] = {}
    for x in r["disease"]["levels"]:
        cells.setdefault(x["disease"], {})[x["complications"]] = f"{_e(x['mean_cost_full'])} ({x['cases']:,})"
    L += [f"| {k} | {v.get('None', '–')} | {v.get('Some', '–')} | {v.get('Major', '–')} |" for k, v in cells.items()]
    L += ["", "Unit costs of the hospital (InEK cost without individual costs and depreciation, per unit of "
          "activity) against the national reference unit costs from which the synthetic DRG weights were "
          "derived (config/syndrg.yaml).", "",
          "| Unit | Reference (EUR) | Hospital (EUR) | Hospital / reference |", "|---|---:|---:|---:|"]
    L += [f"| {x['unit']} | {_e(x['reference'], 2)} | {_e(x['hospital'], 2)} | {x['ratio']:.2f} |"
          for x in r.get("reference_unit_costs", [])]
    L.append("")

    L += ["## Capacity (time-driven ABC)", "", "| Cost centre | Resource | Utilisation | Capacity cost | Unused |",
          "|---|---|---:|---:|---:|"]
    L += [f"| {x['cost_centre_code']} | {x['capacity_kind']} | {_p(x['utilisation'])} | {_e(x['capacity_cost'])} | "
          f"{_e(x['unused_capacity_cost'])} |" for x in r["capacity"]]
    L.append("")

    groups = sorted({x["cost_centre_group"] for x in r["matrix"] if x["cost_centre_group"]})
    L += ["## InEK cost matrix of the DRG cases (EUR per case)", "",
          "| Cost-centre group | " + " | ".join(GROUP_ORDER) + " | Total |", "|---|" + "---:|" * (len(GROUP_ORDER) + 1)]
    for g in groups:
        cells = {x["cost_type_group"]: x["per_case"] for x in r["matrix"] if x["cost_centre_group"] == g}
        L.append(f"| {g} {CC_GROUPS.get(g, '')} | " + " | ".join(_e(cells.get(t)) if t in cells else "" for t in GROUP_ORDER)
                 + f" | {_e(sum(cells.values()))} |")
    tot = {t: sum(x["per_case"] for x in r["matrix"] if x["cost_type_group"] == t) for t in GROUP_ORDER}
    L.append("| **Total** | " + " | ".join(_e(tot[t]) for t in GROUP_ORDER) + f" | **{_e(sum(tot.values()))}** |")
    L.append("")
    return "\n".join(L)
