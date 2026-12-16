"""Disease groups for the website: what the hospital did for a group of patients, never for one.

The website shows groups, not people (D-059). A group is defined by the coded principal
diagnosis and the kind of admission, as the data platform records them. Every count the
file holds covers at least `small_cell` cases (config/decision.yaml, the threshold of the
key figures in D1): a smaller category is merged with its neighbour (ordered categories)
or into "Other" (unordered ones) until every category reaches it. Means, medians and
quantiles are taken over the whole group.

Sources: marts.fct_encounter (activity), marts.fct_case_cost and costing.cost_case
(cost; a case is the stay together with the emergency visit that led to it), the
integration engine's message store (messages and sending systems per case) and the event
log of process mining D7 (the pathway: which steps the cases go through, and when).
"""

from __future__ import annotations

import pandas as pd

from ..config import Config
from ..io import RunPaths

GROUPS = [
    {
        "key": "hip-fracture",
        "title": "Hip fracture",
        "definition": "Emergency inpatient stays with a coded principal diagnosis of fracture of the femur "
                      "(ICD-10 S72), discharged in the analysis year",
        "where": "coded_principal_dx like 'S72%' and admission_type_label = 'emergency'",
    },
    {
        "key": "heart-attack",
        "title": "Heart attack",
        "definition": "Emergency inpatient stays with a coded principal diagnosis of acute myocardial infarction "
                      "(ICD-10 I21), discharged in the analysis year",
        "where": "coded_principal_dx like 'I21%' and admission_type_label = 'emergency'",
    },
    {
        "key": "birth",
        "title": "Normal birth",
        "definition": "Stays for labour and delivery with a coded principal diagnosis of spontaneous vaginal "
                      "delivery (ICD-10 O80), discharged in the analysis year",
        "where": "coded_principal_dx like 'O80%' and admission_type_label = 'labour and delivery'",
    },
    {
        "key": "hip-replacement",
        "title": "Planned hip replacement",
        "definition": "Planned inpatient stays with a coded principal diagnosis of osteoarthritis of the hip "
                      "(ICD-10 M16), discharged in the analysis year",
        "where": "coded_principal_dx like 'M16%' and admission_type_label = 'elective'",
    },
]

# Cost-centre groups of the InEK matrix, folded for display. Codes not listed go to "Other".
CENTRES = [("Normal ward", ["01"]), ("Intensive care", ["02"]), ("Theatre and anaesthesia", ["04", "05"]),
           ("Delivery suite", ["06"]), ("Cardiac diagnostics and cath lab", ["07"]),
           ("Other diagnostics and therapy", ["08", "09", "10", "11", "12"]),
           ("Emergency department", ["13"])]

MESSAGE_LABELS = {
    "ADT": "Admission, transfer and discharge", "OML": "Laboratory orders", "OMG": "Imaging orders",
    "ORU": "Results", "RDS": "Drugs dispensed", "DFT": "Charges", "MDM": "Clinical documents",
    "SIU": "Appointments", "FHIR Claim": "Claim to the insurer (FHIR)",
}


def merge_ordered(rows: list[dict], k: int) -> list[dict]:
    """Ordered bands ("40-64", "65-79", "80+"): a band under k joins its smaller neighbour."""
    rows = [dict(r) for r in rows]
    while len(rows) > 1 and min(r["cases"] for r in rows) < k:
        i = min(range(len(rows)), key=lambda j: (rows[j]["cases"], j))
        if i == 0:
            j = 1
        elif i == len(rows) - 1:
            j = i - 1
        else:
            j = i - 1 if rows[i - 1]["cases"] <= rows[i + 1]["cases"] else i + 1
        a, b = sorted((i, j))
        lo = rows[a]["band"].split("-")[0].rstrip("+")
        hi = rows[b]["band"]
        band = f"{lo}+" if hi.endswith("+") else f"{lo}-{hi.split('-')[-1]}"
        rows[a:b + 1] = [{"band": band, "cases": rows[a]["cases"] + rows[b]["cases"]}]
    return rows


def merge_unordered(rows: list[dict], k: int, label: dict) -> list[dict]:
    """Categories under k go to "Other"; if "Other" is still under k, the smallest of the rest joins it."""
    big = sorted((r for r in rows if r["cases"] >= k), key=lambda r: -r["cases"])
    small = [r for r in rows if r["cases"] < k]
    if not small:
        return big
    while sum(r["cases"] for r in small) < k and big:
        small.append(big.pop())
    total = sum(r["cases"] for r in small)
    other = {**label, "cases": total, "categories": len(small)}
    if all("mean_full" in r for r in small):
        other["mean_full"] = sum(r["mean_full"] * r["cases"] for r in small) / total
    return big + [other]


def _quantiles(s: pd.Series, qs: dict[str, float]) -> dict:
    return {name: float(s.quantile(q)) for name, q in qs.items()}


def pathway(paths: RunPaths, con, keys: list[str], k: int) -> dict:
    """The steps of the group's cases in the D7 event log: for each step, the cases that went
    through it and the median time from the first event of the case (arrival in the emergency
    department, or admission) to the first time the step happened. Steps of fewer than k cases
    are left out and counted."""
    ev = con.execute("""select case_id, activity, timestamp from read_parquet(?)
                        where case_id in (select unnest(?))""",
                     [str(paths.base / "decision" / "process_event_log.parquet"), keys]).df()
    start = ev.groupby("case_id")["timestamp"].min()
    first = ev.groupby(["case_id", "activity"], as_index=False)["timestamp"].min()
    first["hours"] = (first["timestamp"] - first["case_id"].map(start)).dt.total_seconds() / 3600
    agg = first.groupby("activity").agg(cases=("case_id", "size"), median_hours=("hours", "median")).reset_index()
    keep = agg[agg["cases"] >= k].sort_values(["median_hours", "activity"])
    n = int(ev["case_id"].nunique())
    return {"cases": n,
            "steps": [{"activity": r.activity, "cases": int(r.cases), "share": r.cases / n,
                       "median_hours": float(r.median_hours)} for r in keep.itertuples()],
            "rare_steps": int((agg["cases"] < k).sum())}


def group(spec: dict, paths: RunPaths, con, k: int) -> dict:
    where = spec["where"]
    enc = con.execute(f"""
        select encounter_key, ed_encounter_key, age_band, los_days, or_cases, or_room_minutes, icu_hours,
               lab_tests, imaging_exams, implants
        from marts.fct_encounter
        where encounter_class = 'inpatient' and discharged_in_analysis_period and {where}""").df()
    n = len(enc)
    if n < k:
        raise ValueError(f"group {spec['key']} has {n} cases, fewer than {k}")
    keys = list(enc["encounter_key"])

    ages = (enc.groupby("age_band").size().rename("cases").reset_index().rename(columns={"age_band": "band"})
            .sort_values("band"))
    ages = merge_ordered(ages.to_dict(orient="records"), k)
    operated = enc[enc["or_cases"] > 0]

    # Messages about the case: those of the stay and of the emergency visit before it.
    xref = con.execute("""select visit_no, encounter_key from vault.encounter_xref
                          where encounter_key in (select unnest(?)) or encounter_key in (select unnest(?))""",
                       [keys, list(enc["ed_encounter_key"].dropna())]).df()
    case_of = dict(zip(enc["encounter_key"], enc["encounter_key"], strict=True))
    case_of.update({e: s for s, e in zip(enc["encounter_key"], enc["ed_encounter_key"], strict=True)
                    if isinstance(e, str)})
    visit_case = {v: case_of[e] for v, e in zip(xref["visit_no"], xref["encounter_key"], strict=True)}
    files = sorted(str(p) for p in (paths.integration / "messages").glob("IF-*.parquet")
                   if not p.name.startswith("._"))
    msg = con.execute("""select visit_no, message_type, source from read_parquet(?)
                         where visit_no in (select unnest(?))""", [files, sorted(visit_case)]).df()
    msg["case"] = msg["visit_no"].map(visit_case)
    msg["family"] = msg["message_type"].where(msg["message_type"].str.startswith("FHIR"),
                                              msg["message_type"].str.split("^").str[0])
    per_case = msg.groupby("case").size().reindex(keys, fill_value=0)
    systems = msg.groupby("case")["source"].nunique().reindex(keys, fill_value=0)
    by_family = (msg.groupby("family").agg(messages=("case", "size"), cases=("case", "nunique")).reset_index()
                 .sort_values("messages", ascending=False))
    by_type = [{"type": r.family, "label": MESSAGE_LABELS.get(r.family, r.family), "per_case": r.messages / n}
               for r in by_family.itertuples() if r.cases >= k]
    fhir = int((msg["family"] == "FHIR Claim").sum())
    by_source = (msg.groupby("source").agg(messages=("case", "size"), cases=("case", "nunique")).reset_index()
                 .sort_values(["cases", "messages", "source"], ascending=[False, False, True]))
    senders = [{"system": r.source, "cases": int(r.cases), "share": r.cases / n, "per_case": r.messages / n}
               for r in by_source.itertuples() if r.cases >= k]

    # Cost: the cases admitted and discharged inside the year, coded and claimed (DRG scope).
    cost = con.execute("""select encounter_key, drg, cost_full, cost_inek
                          from marts.fct_case_cost where in_drg_scope and encounter_key in (select unnest(?))""",
                       [keys]).df()
    m = len(cost)
    if m < k:
        raise ValueError(f"group {spec['key']} has {m} DRG cases, fewer than {k}")
    cost_keys = list(cost["encounter_key"])
    ed_keys = list(enc.loc[enc["encounter_key"].isin(cost_keys), "ed_encounter_key"].dropna())
    parts = con.execute("""
        select coalesce(d.cost_centre_group, 'clinic') as cc_group, sum(c.amount) as amount
        from costing.cost_case c join marts.dim_cost_centre d on d.cost_centre = c.cost_centre and d.is_current
        where c.encounter_key in (select unnest(?)) or c.encounter_key in (select unnest(?))
        group by 1""", [cost_keys, ed_keys]).df()
    total = float(parts["amount"].sum())
    if abs(total - float(cost["cost_full"].sum())) > 1.0:
        raise ValueError(f"cost parts of {spec['key']} sum to {total:,.2f}, its cases cost "
                         f"{cost['cost_full'].sum():,.2f}")
    by_centre = []
    seen: set[str] = set()
    for label, codes in CENTRES:
        v = float(parts.loc[parts["cc_group"].isin(codes), "amount"].sum())
        seen.update(codes)
        if v > 0:
            by_centre.append({"group": label, "mean": v / m})
    rest = float(parts.loc[~parts["cc_group"].isin(seen), "amount"].sum())
    if abs(rest) >= 0.5 * m:
        by_centre.append({"group": "Other", "mean": rest / m})

    names = con.execute("select drg, drg_label from marts.dim_drg").df().set_index("drg")["drg_label"]
    drg = cost.groupby("drg").agg(cases=("drg", "size"), mean_full=("cost_full", "mean")).reset_index()
    drg_rows = [{"drg": r.drg, "label": names.get(r.drg, r.drg), "cases": int(r.cases),
                 "mean_full": r.mean_full} for r in drg.itertuples()]
    drg_rows = merge_unordered(drg_rows, k, {"drg": "other", "label": "Other DRGs"})

    def share(has) -> float | None:
        """Share of the stays with a feature; None when 1 to k-1 stays have it, so no small count can be read from it."""
        c = int(has.sum())
        return None if 0 < c < k else c / n

    out = {
        "key": spec["key"], "title": spec["title"], "definition": spec["definition"], "min_cell": k,
        "cases": n,
        "age_bands": [{**a, "share": a["cases"] / n} for a in ages],
        "los_days": _quantiles(enc["los_days"], {"q1": 0.25, "median": 0.5, "q3": 0.75}),
        "operated": {"cases": len(operated), "share": len(operated) / n,
                     "or_minutes_median": float(operated["or_room_minutes"].median()) if len(operated) else None},
        "icu_share": share(enc["icu_hours"] > 0),
        "implant_share": share(enc["implants"] > 0),
        "lab_tests_mean": float(enc["lab_tests"].mean()),
        "imaging_mean": float(enc["imaging_exams"].mean()),
        "linked_to_ed": {"cases": int(enc["ed_encounter_key"].notna().sum()),
                         "share": float(enc["ed_encounter_key"].notna().mean())},
        "messages": {"per_case_mean": float(per_case.mean()), "per_case_median": float(per_case.median()),
                     "systems_median": float(systems.median()), "fhir_claims": fhir, "by_type": by_type,
                     "by_system": senders},
        "pathway": pathway(paths, con, keys, k),
        "cost": {
            "cases": m, "scope": "admitted and discharged inside the year, coded and claimed",
            "mean_full": float(cost["cost_full"].mean()), "mean_inek": float(cost["cost_inek"].mean()),
            "quantiles": _quantiles(cost["cost_full"], {"p10": 0.1, "q1": 0.25, "median": 0.5, "q3": 0.75,
                                                         "p90": 0.9}),
            "by_centre": by_centre, "by_drg": drg_rows,
        },
    }
    check(out)
    return out


def counts(obj, path: str = ""):
    """Every count in a nested export: the integers under a key named "cases" or ending in "_cases"."""
    if isinstance(obj, dict):
        for key, v in obj.items():
            if (key == "cases" or key.endswith("_cases")) and isinstance(v, int):
                yield f"{path}.{key}", v
            yield from counts(v, f"{path}.{key}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from counts(v, f"{path}[{i}]")


def check(g: dict) -> None:
    """No count under the small-cell threshold anywhere in the group."""
    k = g["min_cell"]
    small = [(p, c) for p, c in counts(g) if 0 < c < k]
    if small:
        raise ValueError(f"group {g['key']} would show counts under {k}: {small}")


def export_cohorts(cfg: Config, paths: RunPaths, con) -> dict:
    k = int(cfg.decision["indicators"]["small_cell"])
    return {"min_cell": k, "groups": [group(spec, paths, con, k) for spec in GROUPS]}
