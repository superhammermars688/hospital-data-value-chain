"""Markdown reports of the decision platform (reports/decision.md, reports/scenarios.md)."""

from __future__ import annotations

from .. import SYNTHETIC_NOTICE

UNITS = {"share": "p", "days": 1, "minutes": 0, "euro per case": 0, "cost weight per case": 3, "stays": 0,
         "visits": 0}


def _e(x, digits: int = 0) -> str:
    return "–" if x is None else f"{x:,.{digits}f}"


def _p(x, digits: int = 1) -> str:
    return "–" if x is None else f"{100 * x:.{digits}f}%"


def _pp(x, digits: int = 1) -> str:
    return "–" if x is None else f"{100 * x:+.{digits}f} pp"


def _v(x, unit: str) -> str:
    fmt = UNITS.get(unit, 2)
    return _p(x) if fmt == "p" else _e(x, fmt)


def _skipped(L: list[str], r: dict) -> bool:
    if "skipped" in r:
        L += [f"Not run at this scale: {r['skipped']}.", ""]
        return True
    return False


def to_markdown(r: dict) -> str:
    L = [f"# Decision platform (L6): run report, scale `{r['scale']}`", "", f"> {SYNTHETIC_NOTICE}", "",
         "Methods and references: docs/methods/L6_decisions.md. Tables: data/<scale>/decision/ (D3 to D7) and the "
         "marts mart_kpi_month, mart_budget_variance and mart_activity_month in the BI export (D1, D2). "
         "Scenarios (D8): `hdvc scenarios`, reports/scenarios.md.", ""]
    s6 = r.get("s6")
    L += ["## Summary", ""]
    if s6:
        L.append(f"- Success criterion S6 (the planted effect lies in the 95% interval of the estimate): "
                 f"{'**met**' if s6['pass'] else '**not met**'}; true effect {_pp(s6['true_effect'], 2)}, estimate "
                 f"{_pp(s6['estimate'], 2)} [{_pp(s6['ci_low'], 2)}, {_pp(s6['ci_high'], 2)}] "
                 "(percentage points of the missed appointments).")
    else:
        L.append("- Success criterion S6 needs the full scale (the reminders start in July).")
    b = r["d1_d2"]["budget"]
    L.append(f"- Budget {b['version']}: {_e(b['budget'])} EUR; actual {_e(b['actual'])} EUR; variance "
             f"{_e(b['total'])} EUR, of which volume {_e(b['volume'])} and spending {_e(b['spending'])} "
             "(positive = more cost than planned).")
    for key, text in (("d3", "D3 forecasting"), ("d4", "D4 master surgical schedule"), ("d5", "D5 trade-offs"),
                      ("d7", "D7 process mining")):
        if "skipped" in r[key]:
            L.append(f"- {text}: not run at this scale.")
    L.append("")

    # D1 -----------------------------------------------------------------------------
    d = r["d1_d2"]
    L += ["## D1 Key figures of the hospital", "",
          f"Definitions: bi/metrics.yaml. {d['suppressed_cells']} of {d['cells']:,} cells of mart_kpi_month are "
          "suppressed (fewer than the small-cell threshold behind them).", "",
          "| Indicator | Value | Unit | Cases behind it |", "|---|---:|---|---:|"]
    for x in d["indicators"]:
        L.append(f"| {x['indicator_name']} | {_v(x['value'], x['unit'])} | {x['unit']} | {_e(x['cases'])} |")
    L.append("")

    # D2 -----------------------------------------------------------------------------
    L += ["## D2 Budget against actual", "",
          "Flexible budget (Horngren, Datar and Rajan, 2015): variable lines follow the activity of their cost "
          "centre; volume = flexible budget - budget, spending = actual - flexible budget; for ward-stock items "
          "the spending variance splits into usage and price-and-timing. Positive = unfavourable.", "",
          "| | EUR |", "|---|---:|",
          f"| Budget | {_e(b['budget'])} |", f"| Flexible budget | {_e(b['flexible_budget'])} |",
          f"| Actual | {_e(b['actual'])} |", f"| Total variance | {_e(b['total'])} |",
          f"| Volume variance | {_e(b['volume'])} |", f"| Spending variance | {_e(b['spending'])} |",
          f"| of which ward stock: usage | {_e(b['usage'])} |",
          f"| of which ward stock: price and timing | {_e(b['price_timing'])} |", "",
          "| Cost type | Behaviour | Budget | Actual | Volume | Spending |", "|---|---|---:|---:|---:|---:|"]
    for x in d["budget_by_type"]:
        L.append(f"| {x['account_type']} | {x['cost_behaviour']} | {_e(x['budget'])} | {_e(x['actual'])} | "
                 f"{_e(x['volume'])} | {_e(x['spending'])} |")
    L += ["", "Largest spending variances of the period (cost centre and account):", "",
          "| Cost centre | Account | Behaviour | Budget | Actual | Volume | Spending |",
          "|---|---|---|---:|---:|---:|---:|"]
    for x in d["largest_spending_variances"]:
        L.append(f"| {x['cost_centre_name']} | {x['account']} {x['account_label']} | {x['cost_behaviour']} | "
                 f"{_e(x['budget'])} | {_e(x['actual'])} | {_e(x['volume'])} | {_e(x['spending'])} |")
    us = [x for x in d["ward_stock_usage"]]
    if us:
        L += ["", "Ward-stock usage variance as a share of the flexible budget, first and second half-year:", "",
              "| Ward | H1 | H2 |", "|---|---:|---:|"]
        units = sorted({x["unit"] for x in us})
        for u in units:
            h = {x["half"]: x["usage_share"] for x in us if x["unit"] == u}
            L.append(f"| {u} | {_p(h.get('H1'))} | {_p(h.get('H2'))} |")
    L += ["", "Activity plan against the year (the plan is the mean of the planning runs):", "",
          "| Driver | Planned | Actual | Deviation |", "|---|---:|---:|---:|"]
    for x in d["activity_plan"]:
        L.append(f"| {x['driver']} | {_e(x['planned'])} | {_e(x['actual'])} | {_p(x['deviation'])} |")
    L.append("")

    # D3 -----------------------------------------------------------------------------
    f = r["d3"]
    L += ["## D3 Forecasting the emergency demand", ""]
    if not _skipped(L, f):
        L += [f"Rolling origins: {', '.join(f['origins'])}; horizon {f['horizon_days']} days; training from "
              f"{f['training_from']}. SARIMAX orders: "
              + "; ".join(f"{k} {tuple(v['order'])}x{tuple(v['seasonal_order'])}" for k, v in f["sarimax"].items())
              + ".", "",
              "| Series | Model | MAE | RMSE | MASE | Bias | Error of the 4-week total | 80% PI coverage | 95% PI coverage |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
        for x in f["summary"]:
            L.append(f"| {x['series']} | {x['model']} | {x['mae']:.2f} | {x['rmse']:.2f} | {x['mase']:.3f} | "
                     f"{x['bias']:+.2f} | {_p(x['total_error_abs'])} | {_p(x['coverage_80'], 0)} | "
                     f"{_p(x['coverage_95'], 0)} |")
        L += ["", "Best by MASE: " + "; ".join(f"{k}: {v}" for k, v in f["best_by_mase"].items()) + ".", ""]

    # D4 -----------------------------------------------------------------------------
    t = r["d4"]
    L += ["## D4 Master surgical schedule", ""]
    if not _skipped(L, t):
        need = sum(t["sessions_needed"].values())
        L += [f"Sessions needed at {_p(t['target_fill'], 0)} fill: "
              + ", ".join(f"{k} {v}" for k, v in t["sessions_needed"].items())
              + f" = {need} a week, against {t['sessions_staffed']} staffed ({t['elective_rooms']} elective rooms x 5 "
              f"days). Solver: HiGHS, {t['solver']['status']}, gap {t['solver']['mip_gap']:.2g}, "
              f"{t['solver']['nodes']} nodes. The bed model reproduces the recorded census of the current pattern "
              f"with a mean absolute error of {t['model_check_mae_beds']:.2f} beds.", "",
              "| Unit | Beds | Peak now | Peak optimised | Occupancy at peak now | optimised | Beds for 85% now | optimised |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for x in t["units_result"]:
            L.append(f"| {x['unit']} | {x['beds']} | {x['peak_current']:.1f} | {x['peak_optimised']:.1f} | "
                     f"{_p(x['occupancy_peak_current'])} | {_p(x['occupancy_peak_optimised'])} | "
                     f"{x['beds_for_target_current']} | {x['beds_for_target_optimised']} |")
        L.append("")

    # D5 -----------------------------------------------------------------------------
    o = r["d5"]
    L += ["## D5 Trade-offs: theatre cost, waiting time, overtime", ""]
    if not _skipped(L, o):
        c, k, near = o["current"], o["knee"], o["knee_near"]
        fuller = next(x for x in o["shortest_wait_by_sessions"] if x["sessions"] == c["sessions"])
        spec = ", ".join(f"{s} {int(k['sessions_' + s])}" for s in o["specialties"])
        L += [f"NSGA-II, population {o['population']}, {o['generations']} generations; {o['front_size']} settings on "
              f"the front. Waiting-time scale beta = {o['beta_days']:.2f} days, calibrated on the recorded waits; "
              f"overtime factor {o['overtime_scale']:.2f}, calibrated on the recorded overtime of "
              f"{o['overtime_recorded_h']:.1f} hours a week. "
              f"Session cost {_e(o['session_cost'])} EUR (theatre and anaesthesia capacity cost rates of L5).", "",
              "| Setting | Sessions | Booking fill | Cost per week (EUR) | Mean wait (days) | Overtime (h/week) | Utilisation |",
              "|---|---:|---:|---:|---:|---:|---:|",
              f"| Today | {c['sessions']:.0f} | {_p(c['booking_fill'], 0)} | {_e(c['cost'])} | {c['wait']:.1f} | "
              f"{c['overtime_hours']:.1f} | {_p(c['utilisation'])} |",
              f"| Today's sessions, booked fuller | {fuller['sessions']:.0f} | {_p(fuller['booking_fill'], 0)} | "
              f"{_e(fuller['cost'])} | {fuller['wait']:.1f} | {fuller['overtime_hours']:.1f} | {_p(fuller['utilisation'])} |",
              f"| Knee of the front ({spec}) | {k['sessions']:.0f} | {_p(k['booking_fill'], 0)} | {_e(k['cost'])} | "
              f"{k['wait']:.1f} | {k['overtime_hours']:.1f} | {_p(k['utilisation'])} |", "",
              f"The knee is not firm: {near['settings']} settings with {near['sessions_min']} to {near['sessions_max']} "
              "sessions lie at least 95% as far out, so it is shown for information and not as a recommendation.", "",
              "Along the front: the shortest mean wait for each number of sessions a week, found by trying every split.", "",
              "| Sessions | " + " | ".join(o["specialties"]) + " | Booking fill | Cost per week (EUR) | Mean wait (days) "
              "| Overtime (h/week) | Highest load |",
              "|---:|" + "---:|" * len(o["specialties"]) + "---:|---:|---:|---:|---:|"]
        for x in o["shortest_wait_by_sessions"]:
            L.append(f"| {x['sessions']:.0f} | " + " | ".join(f"{x['sessions_' + s]:.0f}" for s in o["specialties"])
                     + f" | {_p(x['booking_fill'], 0)} | {_e(x['cost'])} | {x['wait']:.1f} | "
                     f"{x['overtime_hours']:.1f} | {_p(x['rho_max'], 0)} |")
        L += ["", "Load is booked demand over booked capacity of a specialty's sessions; the model allows at most "
              f"{_p(o['rho_max_allowed'], 0)}. The session cost is a full capacity cost: it is saved only when the staff "
              "and rooms of the sessions given up are used elsewhere or no longer paid (Kaplan and Anderson, 2004).", ""]

    # D6 -----------------------------------------------------------------------------
    c6 = r["d6"]
    L += ["## D6 Causal evaluation of the appointment reminders", ""]
    if not _skipped(L, c6):
        dd, pt, sc, pl = c6["did"], c6["parallel_trends"], c6["synthetic_control"], c6["plain"]
        pr = c6["programme"]
        L += [f"Reminders: clinics {', '.join(pr['clinics'])}, from {pr['start']}. "
              f"Comparison: {', '.join(c6['comparison_clinics'])}. Outcome: {c6['outcome']}.", "",
              "| Method | Effect | 95% interval | p-value |", "|---|---:|---|---:|",
              f"| Difference-in-differences ({dd['observations']} clinic-months, {dd['clusters']} clusters, "
              f"{dd['appointments']:,} appointments) | {_pp(dd['effect'], 2)} | [{_pp(dd['ci_low'], 2)}, "
              f"{_pp(dd['ci_high'], 2)}] (wild cluster bootstrap) | {dd['p_value']:.4f} |",
              f"| same, cluster-robust t interval | | [{_pp(dd['cr1_ci_low'], 2)}, {_pp(dd['cr1_ci_high'], 2)}] | |",
              f"| Synthetic control (weekly, {sc['weeks_pre']} weeks before) | {_pp(sc['effect'], 2)} | "
              f"{sc['choices']} choices of clinics | {sc['p_value']:.3f} |",
              f"| Planted in the simulation | {_pp(c6['s6']['true_effect'], 2)} | | |", "",
              f"In plain numbers: of {pl['appointments']:,} appointments in the clinics with reminders, "
              f"{_p(pl['missed_share'])} were missed instead of {_p(pl['missed_share_without'])} "
              f"({_p(pl['relative_effect'], 0)}), about {_e(pl['kept'])} more appointments kept "
              f"[{_e(pl['kept_low'])}, {_e(pl['kept_high'])}].", "",
              f"Parallel trends: joint test of the {pt['pre_coefficients']} months before the start, wild bootstrap "
              f"p = {pt['p_value_bootstrap']:.3f} (the cluster-robust F test gives p = {pt['p_value_cr1']:.4f}; with "
              f"{dd['clusters']} clusters it rejects too often); linear drift before the start "
              f"{_pp(pt['trend_per_month'], 2)} a month [{_pp(pt['trend_ci_low'], 2)}, "
              f"{_pp(pt['trend_ci_high'], 2)}], p = {pt['trend_p_value']:.3f}.", "",
              f"Checks for patients (same design; older = {c6['older_from_age']} years or more):", "",
              "| Indicator | Reminder clinics before | Effect | 95% interval | p-value | Appointments |",
              "|---|---:|---:|---|---:|---:|"]
        for g in c6["checks"]:
            if g["unit"] == "days":
                L.append(f"| {g['indicator']} | {g['treated_pre_mean']:.1f} days | {g['effect']:+.2f} days | "
                         f"[{g['ci_low']:+.2f}, {g['ci_high']:+.2f}] | {g['p_value']:.3f} | {g['appointments']:,} |")
            else:
                L.append(f"| {g['indicator']} | {_p(g['treated_pre_mean'])} | {_pp(g['effect'], 2)} | "
                         f"[{_pp(g['ci_low'], 2)}, {_pp(g['ci_high'], 2)}] | {g['p_value']:.3f} | {g['appointments']:,} |")
        L.append("")

    # D7 -----------------------------------------------------------------------------
    p = r["d7"]
    L += ["## D7 Process mining", ""]
    if not _skipped(L, p):
        L += [f"Event log: {p['cases']:,} cases, {p['events']:,} events, {p['activities']} activities. Variants: "
              + ", ".join(f"{k} {v}" for k, v in p["variants_by_pathway"].items())
              + "; the ten most frequent cover "
              + ", ".join(f"{k} {_p(v, 0)}" for k, v in p["top_variants_coverage"].items()) + ".", "",
              f"Conformance against the designed pathways (complete cases, last event before {p['complete_before'][:10]}):",
              "", "| Pathway | Cases | Fitting cases | Step fitness | Most frequent deviation |",
              "|---|---:|---:|---:|---|"]
        for x in p["conformance"]:
            dev = next((f"{y['source']} -> {y['target']} ({y['cases']})" for y in p["deviations"]
                        if y["pathway"] == x["pathway"]), "–")
            L.append(f"| {x['pathway']} | {x['cases']:,} | {_p(x['fitness'])} | {_p(x['step_fitness'])} | {dev} |")
        L += ["", "Slowest common steps by stage (median and 90th percentile, hours):", "",
              "| Stage | Step | Cases | Median | P90 |", "|---|---|---:|---:|---:|"]
        for x in p["bottlenecks"]:
            L.append(f"| {x['stage']} | {x['source']} -> {x['target']} | {x['cases']:,} | {x['median_hours']:.1f} | "
                     f"{x['p90_hours']:.1f} |")
        h, e = p["hip_fracture"], p["ed_to_admission"]
        L += ["", f"Hip fracture, arrival to theatre: {h['operated']} of {h['cases']} operated; median "
              f"{h['median_hours']:.1f} h; {_p(h['within_target'])} within {h['target_hours']:.0f} h.",
              f"Emergency admissions, arrival in the ED to admission: median {e['median_hours']:.1f} h; "
              f"{_p(e['within_target'])} within {e['target_hours']:.0f} h.", ""]
    L += ["## Run", "", "| Step | Seconds |", "|---|---:|"]
    for k, v in r["timings"].items():
        L.append(f"| {k.replace('_s', '')} | {v} |")
    L.append("")
    return "\n".join(L)


LABELS = {"discharges": ("Inpatient discharges", 0), "occupancy": ("Bed occupancy (midnight)", "p"),
          "unit_days_95": ("Unit-days at 95% of beds or more", "p"),
          "ed_admitted_within_4h": ("Admitted ED patients within 4 h", "p"),
          "ed_bed_wait_over_1h": ("Admitted ED patients waiting over 1 h for a bed", "p"),
          "elective_wait_mean_d": ("Wait for planned care, mean (days)", 1),
          "elective_wait_p90_d": ("Wait for planned care, 90th percentile (days)", 1),
          "theatre_specialty_wait_mean_d": ("Wait, surgical specialties, mean (days)", 1),
          "elective_operations": ("Planned operations in the main theatres", 0),
          "cancellations": ("Cancellations by the hospital", 0),
          "theatre_overtime_h_week": ("Theatre overtime (h/week)", 1), "ledger_cost": ("Ledger cost (EUR)", 0)}


def scenarios_markdown(r: dict) -> str:
    L = [f"# Scenarios (D8): run report, scale `{r['scale']}`", "", f"> {SYNTHETIC_NOTICE}", "",
         f"Re-runs of the hospital simulation (layer L1), {r['replications']} replications per scenario with the "
         f"seeds {', '.join(map(str, r['seeds']))} (common random numbers). Difference = scenario - baseline, "
         "pair by pair, with a 95% t interval. Method: docs/methods/L6_decisions.md, D8.", ""]
    for s in r["scenarios"]:
        ch = ", ".join(f"`{k}` = {v}" for k, v in s["changes"].items()) or "none"
        L.append(f"- **{s['key']}**: {s['label']} (changes: {ch})")
    L.append("")
    keys = [s["key"] for s in r["scenarios"]]
    rows = {(x["scenario"], x["measure"]): x for x in r["summary"]}

    def fmt(v, f):
        return _p(v) if f == "p" else _e(v, f)

    def dfmt(v, f):
        return _pp(v) if f == "p" else f"{v:+,.{f}f}"

    L += ["| Measure | " + " | ".join(keys) + " |", "|---|" + "---:|" * len(keys)]
    for m, (label, f) in LABELS.items():
        cells = []
        for k in keys:
            x = rows[(k, m)]
            if k == "baseline":
                cells.append(fmt(x["mean"], f))
            else:
                cells.append(f"{fmt(x['mean'], f)} ({dfmt(x['difference'], f)} [{dfmt(x['ci_low'], f)}, "
                             f"{dfmt(x['ci_high'], f)}])")
        L.append(f"| {label} | " + " | ".join(cells) + " |")
    if r.get("d5_check"):
        L += ["", "Check of the D5 approximation against the simulation (surgical specialties; the mean wait in "
              "days and the theatre overtime in hours a week):", "",
              "| Scenario | Elective sessions a week | Booking fill | Load (D5) | Wait, D5 | Wait, simulated "
              "| Overtime, D5 | Overtime, simulated |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for x in r["d5_check"]:
            w = "no steady state" if x["d5_predicted_wait_d"] is None else f"{x['d5_predicted_wait_d']:.1f}"
            L.append(f"| {x['scenario']} | {x['sessions_per_week']} | {_p(x['booking_fill'], 0)} | "
                     f"{_p(x['load'], 0)} | {w} | "
                     f"{x['simulated_wait_d']:.1f} | {x['d5_predicted_overtime_h']:.1f} | "
                     f"{x['simulated_overtime_h']:.1f} |")
    L.append("")
    return "\n".join(L)
