"""Calibration and realism checks for layers L1 and L2.

Each target in `config/calibration.yaml` is computed from the truth for the analysis
window and compared with its band. Further indicators (ICU occupancy, waiting times,
cancellations, defect rates, the planted effect of the reminders) are reported without a
band, so a reader can judge them.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import Config
from ..simulation.run import Truth

DEFINITIONS = {
    "inpatient_cases": "Inpatient stays discharged in the analysis window (annualised).",
    "day_cases": "Day cases (not cancelled) admitted in the window (annualised).",
    "ed_visits": "Emergency department arrivals in the window (annualised).",
    "outpatient_visits": "Attended outpatient visits in the window (annualised).",
    "alos_days": "Mean length of stay of inpatient discharges, in days (admission to discharge).",
    "bed_occupancy": "Occupied ward bed-days / (ward beds x days); ICU excluded.",
    "emergency_share_inpatient": "Share of inpatient discharges admitted as emergencies (births not counted as emergencies).",
    "ed_admission_rate": "Share of ED visits that end in an inpatient admission.",
    "ed_median_los_hours": "Median time from ED arrival to departure.",
    "or_elective_utilisation": "Room time incl. turnover inside elective session hours / (rooms x session minutes x working days).",
    "readmission_30d": "Share of live inpatient discharges followed by an emergency admission of the same person within 30 days (all causes).",
    "inpatient_mortality": "Share of inpatient discharges that are deaths.",
    "winter_summer_ratio": "Mean daily inpatient admissions in Dec, Jan, Feb / Jun, Jul, Aug.",
    "personnel_cost_share": "Personnel accounts / all costs in the ledger for the window.",
    "cost_per_inpatient_case": "(Total cost - outpatient clinics - ED cost of non-admitted visits - day care unit) / inpatient discharges.",
}


def _window(clock) -> tuple[pd.Timestamp, pd.Timestamp, float]:
    a0, a1 = clock.analysis_start, clock.analysis_end
    return a0, a1, (a1 - a0) / pd.Timedelta(days=1)


def kpis(cfg: Config, truth: Truth) -> dict[str, float]:
    t = truth.tables
    clock = truth.clock
    a0, a1, days = _window(clock)
    ann = 365.25 / days
    st = t["stays"]
    ip = st[(st["encounter_type"] == "inpatient") & (st["discharge_at"] >= a0) & (st["discharge_at"] < a1)]
    dc = st[(st["encounter_type"] == "daycase") & (st["disposition"] != "cancelled") & (st["admit_at"] >= a0) &
            (st["admit_at"] < a1)]
    ed = t["ed_visits"]
    edw = ed[(ed["arrival_at"] >= a0) & (ed["arrival_at"] < a1)]
    op = t["outpatient_visits"]
    opw = op[(op["appointment_at"] >= a0) & (op["appointment_at"] < a1) & (op["status"] == "attended")]
    k: dict[str, float] = {}
    k["inpatient_cases"] = len(ip) * ann
    k["day_cases"] = len(dc) * ann
    k["ed_visits"] = len(edw) * ann
    k["outpatient_visits"] = len(opw) * ann
    k["alos_days"] = float(((ip["discharge_at"] - ip["admit_at"]) / pd.Timedelta(days=1)).mean())
    beds = sum(w.beds for w in cfg.wards.values())
    ce = t["census"]
    cw = ce[ce["unit"].isin(list(cfg.wards)) & (ce["date"] >= a0) & (ce["date"] < a1)]
    k["bed_occupancy"] = float(cw["bed_days"].sum() / (beds * days))
    k["emergency_share_inpatient"] = float((ip["admission_type"] == "emergency").mean())
    k["ed_admission_rate"] = float(edw["admitted_encounter_id"].notna().mean())
    k["ed_median_los_hours"] = float(((edw["departure_at"] - edw["arrival_at"]) / pd.Timedelta(hours=1)).median())
    k["or_elective_utilisation"] = or_utilisation(cfg, truth)
    k["readmission_30d"] = readmission_rate(st, a0, a1)
    k["inpatient_mortality"] = float((ip["disposition"] == "died").mean())
    adm = st[(st["encounter_type"] == "inpatient") & (st["admit_at"] >= a0) & (st["admit_at"] < a1)]
    per_day = adm.groupby(adm["admit_at"].dt.normalize()).size()
    month = per_day.index.month
    if set(month) >= {1, 2, 6, 7, 8, 12}:
        k["winter_summer_ratio"] = float(per_day[np.isin(month, [12, 1, 2])].mean() / per_day[np.isin(month, [6, 7, 8])].mean())
    else:
        k["winter_summer_ratio"] = float("nan")
    led = t["ledger"]
    led = led[(led["month"] >= a0) & (led["month"] < a1)]
    types = {a: v["type"] for a, v in cfg.finance["accounts"].items()}
    total = float(led["amount"].sum())
    k["personnel_cost_share"] = float(led.loc[led["account"].map(types) == "personnel", "amount"].sum() / total)
    by_cc = led.groupby("cost_centre")["amount"].sum()
    ed_only = float(edw["admitted_encounter_id"].isna().mean())
    k["cost_per_inpatient_case"] = float((total - by_cc.get("OPC", 0) - by_cc.get("ED", 0) * ed_only -
                                          by_cc.get("DCU", 0)) / max(len(ip), 1))
    return k


def or_utilisation(cfg: Config, truth: Truth) -> float:
    from ..world.calendar import WorkCalendar

    clock = truth.clock
    a0, a1, _ = _window(clock)
    res = cfg.hospital["resources"]
    h0, m0 = map(int, res["or_session"]["start"].split(":"))
    h1, m1 = map(int, res["or_session"]["end"].split(":"))
    cal = WorkCalendar.from_config(cfg.simulation)
    days = cal.working_days(a0, a1)
    pr = truth.tables["procedures"]
    pr = pr[pr["resource"] == "OR"]
    start = pr["in_room_at"].to_numpy()
    end = (pr["out_room_at"] + pd.to_timedelta(pr["turnover_minutes"], unit="m")).to_numpy()
    used = 0.0
    for d in days:
        lo = np.datetime64(d + pd.Timedelta(hours=h0, minutes=m0))
        hi = np.datetime64(d + pd.Timedelta(hours=h1, minutes=m1))
        ov = (np.minimum(end, hi) - np.maximum(start, lo)) / np.timedelta64(1, "m")
        used += float(np.clip(ov, 0, None).sum())
    cap = res["or_rooms"] * ((h1 * 60 + m1) - (h0 * 60 + m0)) * len(days)
    return used / cap if cap else float("nan")


def readmission_rate(st: pd.DataFrame, a0: pd.Timestamp, a1: pd.Timestamp) -> float:
    ip = st[st["encounter_type"] == "inpatient"].sort_values("admit_at")
    idx = ip[(ip["disposition"] == "home") & (ip["discharge_at"] >= a0) &
             (ip["discharge_at"] < a1 - pd.Timedelta(days=30))]
    em = ip[ip["admission_type"] == "emergency"][["person_id", "admit_at"]]
    m = idx[["encounter_id", "person_id", "discharge_at"]].merge(em, on="person_id", how="left")
    hit = (m["admit_at"] > m["discharge_at"]) & (m["admit_at"] <= m["discharge_at"] + pd.Timedelta(days=30))
    return float(m.loc[hit, "encounter_id"].nunique() / max(len(idx), 1))


def indicators(cfg: Config, truth: Truth, sources: dict, defects: pd.DataFrame) -> dict[str, object]:
    t = truth.tables
    a0, a1, days = _window(truth.clock)
    out: dict[str, object] = {}
    ce = t["census"]
    ce = ce[(ce["date"] >= a0) & (ce["date"] < a1)]
    icu = [c for c, v in cfg.cost_centres.items() if v.kind == "icu"][0]
    out["icu_occupancy"] = float(ce.loc[ce["unit"] == icu, "bed_days"].sum() / (cfg.cost_centres[icu].beds * days))
    occ = ce[ce["unit"].isin(list(cfg.wards))].groupby("unit")["bed_days"].sum() / days
    out["ward_occupancy"] = {w: round(float(occ.get(w, 0) / cfg.wards[w].beds), 3) for w in cfg.wards}
    mv = t["movements"]
    mvw = mv[(mv["kind"] == "ward") & (mv["start_at"] >= a0) & (mv["start_at"] < a1)]
    out["outlier_share_of_ward_placements"] = float(mvw["outlier"].mean())
    ed = t["ed_visits"]
    edw = ed[(ed["arrival_at"] >= a0) & (ed["arrival_at"] < a1)]
    out["ed_left_without_being_seen"] = float((edw["disposition"] == "left_without_being_seen").mean())
    st = t["stays"]
    bk = st[st["referral_at"].notna() & (st["admit_at"] >= a0) & (st["admit_at"] < a1)]
    wait = (bk["admit_at"] - bk["referral_at"]) / pd.Timedelta(days=1)
    out["waiting_days_median"] = float(wait.median()) if len(wait) else float("nan")
    out["waiting_days_p90"] = float(wait.quantile(0.9)) if len(wait) else float("nan")
    ca = t["cancellations"]
    caw = ca[(ca["cancelled_at"] >= a0) & (ca["cancelled_at"] < a1)]
    out["cancellations"] = {k: int(v) for k, v in caw["reason"].value_counts().sort_index().items()}
    drg = t["drg"].merge(st[["encounter_id", "encounter_type", "discharge_at"]], on="encounter_id")
    drg = drg[(drg["discharge_at"] >= a0) & (drg["discharge_at"] < a1) & (drg["encounter_type"] == "inpatient")]
    rw = truth.world["drg_catalogue"].set_index("drg")["relative_weight"]
    out["case_mix_index_inpatient"] = float(drg["drg"].map(rw).mean())
    out["drg_groups_used"] = int(drg["drg"].nunique())
    out["persons"] = int(len(t["persons"]))
    out["employees"] = int(len(t["staff"]))
    out["fte"] = float(t["staff"]["fte"].sum())
    out["planted_reminder_effect"] = planted_effect(cfg, truth)
    out["defects"] = defect_rates(cfg, sources, defects)
    return out


def planted_effect(cfg: Config, truth: Truth) -> dict[str, float]:
    """Missed appointments before and after the reminders, reminder clinics against the
    others, from the truth (the difference of differences should be near the planted effect)."""
    p = cfg.simulation["planted"]["appointment_reminders"]
    start = pd.Timestamp(p["start"])
    a0, a1, _ = _window(truth.clock)
    if not (a0 < start < a1):
        return {"note": "the reminders start outside the analysis window"}
    op = truth.tables["outpatient_visits"]

    def rate(clinics: list[str], lo: pd.Timestamp, hi: pd.Timestamp) -> float:
        x = op[op["department"].isin(clinics) & (op["appointment_at"] >= lo) & (op["appointment_at"] < hi)]
        return float((x["status"] == "no_show").mean())

    treated = list(p["clinics"])
    control = [c for c in cfg.outpatient_clinics if c not in treated]
    t_pre, t_post = rate(treated, a0, start), rate(treated, start, a1)
    c_pre, c_post = rate(control, a0, start), rate(control, start, a1)
    return {"treated_pre": round(t_pre, 4), "treated_post": round(t_post, 4), "control_pre": round(c_pre, 4),
            "control_post": round(c_post, 4),
            "difference_in_differences": round((t_post - t_pre) - (c_post - c_pre), 4),
            "true_effect": round(cfg.simulation["times"]["outpatient_no_show"] * (p["multiplier"] - 1.0), 4)}


def defect_rates(cfg: Config, sources: dict, defects: pd.DataFrame) -> dict[str, dict]:
    rates = cfg.simulation["defects"]
    n = defects.groupby(["system", "defect_type"]).size()
    base = {
        "pas_duplicate_patient": (("pas", "duplicate_patient"), len(sources["pas"]["visits"]) - len(sources["pas"]["patients"]) + n.get(("pas", "duplicate_patient"), 0)),
        "pas_missing_discharge_time": (("pas", "missing_discharge_time"), int(sources["pas"]["visits"]["visit_class"].isin(["I", "D"]).sum())),
        "pas_late_discharge_entry": (("pas", "late_discharge_entry"), int(sources["pas"]["visits"]["visit_class"].isin(["I", "D"]).sum())),
        "lis_unlinked_patient": (("lis", "unlinked_patient"), sources["lis"]["specimens"]["request_no"].nunique()),
        "lis_unit_error": (("lis", "unit_error"), int((sources["lis"]["results"]["loinc"] == "14749-6").sum())),
        "lis_duplicate_result": (("lis", "duplicate_result"), len(sources["lis"]["results"])),
        "epr_missing_principal_dx": (("epr", "missing_principal_dx"), int(sources["pas"]["visits"]["visit_class"].eq("I").sum())),
        "theatre_missing_incision": (("theatre", "missing_incision_time"), len(sources["theatre"]["or_cases"])),
        "pharmacy_retired_ward_code": (("pharmacy", "retired_station_code"), int(sources["pharmacy"]["dispensing"]["station"].map(
            sources["pharmacy"]["stations"].set_index("station")["unit"]).isin(list(cfg.wards)).sum())),
        "hr_wrong_cost_centre": (("hr", "wrong_cost_centre"), len(sources["hr"]["roster_hours"])),
    }
    out = {}
    for key, ((sysname, dtype), denom) in base.items():
        cnt = int(n.get((sysname, dtype), 0))
        out[key] = {"configured": rates[key], "count": cnt, "denominator": int(denom),
                    "achieved": round(cnt / denom, 6) if denom else None}
    return out


def evaluate(cfg: Config, truth: Truth, sources: dict, defects: pd.DataFrame) -> dict:
    k = kpis(cfg, truth)
    rows = []
    for name, spec in cfg.calibration["targets"].items():
        lo, hi = spec["band"]
        v = k.get(name, float("nan"))
        ok = bool(lo <= v <= hi) if np.isfinite(v) else None
        rows.append({"target": name, "value": round(v, 6) if np.isfinite(v) else None, "low": lo, "high": hi,
                     "unit": spec["unit"], "source": spec["source"], "pass": ok, "definition": DEFINITIONS[name]})
    return {"scale": truth.scale, "targets": rows, "indicators": indicators(cfg, truth, sources, defects)}


def to_markdown(res: dict) -> str:
    lines = [f"# Validation report: layers L1 and L2 ({res['scale']} scale)", "",
             "Synthetic data. Values computed from the simulated truth for the analysis window.", ""]
    if res["scale"] != "full":
        lines += ["*Demo scale covers one winter month: counts are annualised and the bands are indicative only.*", ""]
    lines += ["## Calibration targets", "", "| Target | Value | Band | Unit | Source | Result |", "|---|---:|---|---|---|---|"]
    for r in res["targets"]:
        mark = "n/a" if r["pass"] is None else ("pass" if r["pass"] else "**outside**")
        val = "n/a" if r["value"] is None else (f"{r['value']:,.0f}" if abs(r["value"]) >= 100 else f"{r['value']:.3f}")
        lines.append(f"| {r['target']} | {val} | {r['low']:,} – {r['high']:,} | {r['unit']} | {r['source']} | {mark} |")
    lines += ["", "Definitions:", ""]
    lines += [f"- **{r['target']}**: {r['definition']}" for r in res["targets"]]
    ind = res["indicators"]
    lines += ["", "## Further indicators", "", "| Indicator | Value |", "|---|---|"]
    for k, v in ind.items():
        if k in ("defects", "planted_reminder_effect", "ward_occupancy", "cancellations"):
            continue
        lines.append(f"| {k} | {v:.3f} |" if isinstance(v, float) else f"| {k} | {v} |")
    lines += ["", "Ward occupancy: " + ", ".join(f"{w} {v:.2f}" for w, v in ind["ward_occupancy"].items()), ""]
    lines += ["Cancellations in the window: " + (", ".join(f"{k} {v}" for k, v in ind["cancellations"].items()) or "none"), ""]
    pe = ind["planted_reminder_effect"]
    lines += ["## Planted truth: appointment reminders", ""]
    if "true_effect" in pe:
        lines += [f"Missed appointments in the clinics with reminders {pe['treated_pre']:.2%} before and "
                  f"{pe['treated_post']:.2%} after; other clinics {pe['control_pre']:.2%} and {pe['control_post']:.2%}. "
                  f"Difference of differences **{100 * pe['difference_in_differences']:+.2f} percentage points** "
                  f"against a planted effect of {100 * pe['true_effect']:+.2f}.", ""]
    else:
        lines += [pe.get("note", ""), ""]
    lines += ["## Planted data defects", "", "| Defect | Configured rate | Count | Denominator | Achieved |", "|---|---:|---:|---:|---:|"]
    for k, d in ind["defects"].items():
        got = "n/a" if d["achieved"] is None else f"{d['achieved']:.4f}"
        lines.append(f"| {k} | {d['configured']} | {d['count']:,} | {d['denominator']:,} | {got} |")
    return "\n".join(lines) + "\n"
