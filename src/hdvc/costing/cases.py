"""Step 3 of the full-cost system: from cost centres to cost objects (visits).

    drivers       reference quantities per visit and cost centre (InEK Anlage 5) and the
                  times of time-driven costing, built from the recorded activity
    individual    documented use costed to the visit directly (Einzelkosten, Kap. 6.2.1)
    absorb        InEK: each cost centre's cost per cost-type group divided by the sum of
                  its reference quantity; a visit carries its quantity times that rate
    tdabc         time-driven activity-based costing (Kaplan & Anderson, 2004): capacity
                  cost at a rate per minute of practical capacity; what no patient used
                  stays with the cost centre as unused capacity
    capacity      practical capacity of each resource in minutes

Activity the platform could not link to a visit has an empty object key; it carries cost
like any other activity and is reported as not attributable. A cost centre with cost but
no activity in a group's reference quantity also stays not attributable. So, for every
method, ledger = visit costs + unused capacity + not attributable.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

OBJ = "encounter_key"


# ---------------------------------------------------------------------------- drivers


def drivers(activity: pd.DataFrame, kinds: dict[str, str], codes: dict[str, str], cfg: dict,
            turnover: dict[str, float]) -> pd.DataFrame:
    """Reference quantities per visit, cost centre and driver.

    activity   encounter_key, cost_centre, measure, item, quantity (dbt cost_activity)
    kinds      finance cost centre -> kind (ward, icu, service, outpatient, ...)
    codes      finance cost centre -> clinical code (W1A, OR, ...)
    cfg        config/costing.yaml
    turnover   procedure code -> changeover minutes of the procedure catalogue
    """
    a = activity.copy()
    out: list[pd.DataFrame] = []

    def emit(df: pd.DataFrame, driver: str, qty) -> None:
        d = df[[OBJ, "cost_centre"]].copy()
        d["driver"] = driver
        d["quantity"] = qty if np.isscalar(qty) else np.asarray(qty, dtype=float)
        out.append(d)

    stay = a[a["measure"] == "stay_hours"]
    emit(stay, "stay_hours", stay["quantity"])
    emit(stay, "stay_minutes", stay["quantity"] * 60)
    emit(stay, "patient_days", stay["quantity"] / 24)

    nm = a[a["measure"] == "nursing_minutes"]
    emit(nm, "nursing_minutes", nm["quantity"])

    # ICU hours weighted by the visit's mean severity score relative to the unit's mean.
    sc = a[a["measure"].isin(["icu_score", "icu_days"])]
    if len(sc):
        p = sc.pivot_table(index=[OBJ, "cost_centre"], columns="measure", values="quantity",
                           aggfunc="sum").reset_index()
        unit_mean = p.groupby("cost_centre")[["icu_score", "icu_days"]].sum()
        unit_mean = (unit_mean["icu_score"] / unit_mean["icu_days"]).rename("unit_mean")
        p = p.merge(unit_mean, left_on="cost_centre", right_index=True)
        p["weight"] = (p["icu_score"] / p["icu_days"]) / p["unit_mean"]
        icu_cc = p["cost_centre"].unique()
        s = stay[stay["cost_centre"].isin(icu_cc)].merge(p[[OBJ, "cost_centre", "weight"]],
                                                         on=[OBJ, "cost_centre"], how="left")
        emit(s, "weighted_icu_hours", s["quantity"] * s["weight"].fillna(1.0))

    gzf = cfg["gzf"]
    room = a[a["measure"] == "room_minutes"].groupby([OBJ, "cost_centre", "item"], dropna=False, as_index=False)["quantity"].sum()
    proc = a[a["measure"] == "procedure_minutes"].groupby([OBJ, "cost_centre", "item"], dropna=False, as_index=False)["quantity"].sum()
    cases = a[a["measure"] == "theatre_cases"].groupby([OBJ, "cost_centre", "item"], dropna=False, as_index=False)["quantity"].sum()
    t = room.rename(columns={"quantity": "room"}).merge(proc.rename(columns={"quantity": "snz"}),
                                                        on=[OBJ, "cost_centre", "item"], how="outer")
    t = t.merge(cases.rename(columns={"quantity": "n"}), on=[OBJ, "cost_centre", "item"], how="left")
    t[["room", "snz", "n"]] = t[["room", "snz", "n"]].fillna(0.0)
    setup = (t["room"] - t["snz"]).clip(lower=0)
    emit(t, "or_room_min", t["room"])
    emit(t, "or_physician_min", t["snz"] * gzf["physician"] + setup)
    emit(t, "or_functional_min", t["snz"] * gzf["functional"] + setup)
    emit(t, "procedure_min", t["snz"])
    emit(t, "room_turnover_minutes", t["room"] + t["n"] * t["item"].map(turnover).fillna(0.0))

    an = a[(a["measure"] == "anaesthesia_room_minutes") & a["item"].isin(cfg["anaesthesia_types"])]
    emit(an, "anaesthesia_min", an["quantity"])
    emit(an, "anaesthesia_minutes", an["quantity"])

    for m in ("exam_minutes", "imaging_points", "clinic_minutes"):
        x = a[a["measure"] == m]
        emit(x, m, x["quantity"])

    lab = a[a["measure"] == "lab_tests"]
    pts = cfg["lab_points"]
    emit(lab, "lab_points", lab["quantity"] * lab["item"].map(pts["by_loinc"]).fillna(pts["default"]))

    # Physiotherapy has no recorded sessions: ward days in any ward, booked to PHY.
    phy = [cc for cc, c in codes.items() if c == "PHY"]
    if phy:
        wd = stay[stay["cost_centre"].map(kinds) == "ward"]
        wd = wd.groupby(OBJ, dropna=False, as_index=False)["quantity"].sum()
        wd["cost_centre"] = phy[0]
        emit(wd, "ward_patient_days", wd["quantity"] / 24)

    d = pd.concat(out, ignore_index=True)
    d = d.groupby([OBJ, "cost_centre", "driver"], dropna=False, as_index=False)["quantity"].sum()
    return d[d["quantity"] > 0].reset_index(drop=True)


def reference_map(cfg: dict, kinds: dict[str, str], codes: dict[str, str], groups: list[str]) -> pd.DataFrame:
    """cost_centre, cost_type_group -> driver, from config reference_variables (by clinical
    code, else by kind)."""
    rv = cfg["reference_variables"]
    rows = []
    for cc, code in codes.items():
        spec = rv.get(code) or rv.get(kinds[cc])
        if spec is None:
            continue
        for g in groups:
            rows.append((cc, g, spec.get(g, spec["all"])))
    return pd.DataFrame(rows, columns=["cost_centre", "cost_type_group", "driver"])


# ------------------------------------------------------------------- individual costs


def individual(ind: pd.DataFrame, primary_by_account: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Individual costs per visit: encounter_key, cost_centre, account, cost_type_group,
    amount. Drugs count when the visit's cost of one drug reaches the threshold (4b);
    implants (5) and procedure sets (6b) always. Valued at documented prices, scaled down
    where they exceed the cost centre's ledger for the account; implants scaled to the
    ledger in full."""
    ic = cfg["individual_costs"]
    drug = ind[ind["kind"] == "drug"]
    per_case = drug.groupby([OBJ, "item"], dropna=False)["amount"].transform("sum")
    drug = drug[(per_case >= ic["drug_threshold_per_case"]) & drug[OBJ].notna()].assign(cost_type_group="4b")
    mat = ind[ind["kind"].isin(["implant", "set"])].copy()
    mat["cost_type_group"] = np.where(mat["kind"] == "implant", "5", "6b")
    x = pd.concat([drug, mat], ignore_index=True)
    x = x.groupby([OBJ, "cost_centre", "account", "cost_type_group"], dropna=False, as_index=False)["amount"].sum()
    doc = x.groupby(["cost_centre", "account"], as_index=False)["amount"].sum().rename(columns={"amount": "documented"})
    led = primary_by_account.groupby(["cost_centre", "account"], as_index=False)["amount"].sum().rename(columns={"amount": "ledger"})
    f = doc.merge(led, on=["cost_centre", "account"], how="left")
    f["ledger"] = f["ledger"].fillna(0.0).clip(lower=0)
    full = f["account"] == ic["implant_account"]
    f["factor"] = np.where(full | (f["documented"] > f["ledger"]), f["ledger"] / f["documented"], 1.0)
    x = x.merge(f[["cost_centre", "account", "factor"]], on=["cost_centre", "account"])
    x["amount"] = x["amount"] * x["factor"]
    return x.drop(columns=["factor"])


# ------------------------------------------------------------------------- absorption


def rates(pools: pd.DataFrame, refmap: pd.DataFrame, qty: pd.DataFrame) -> pd.DataFrame:
    """Rate per unit of reference quantity: cost_centre, cost_type_group, driver, amount,
    quantity, rate (NaN where the quantity is zero)."""
    p = pools.merge(refmap, on=["cost_centre", "cost_type_group"], how="left")
    if p["driver"].isna().any():
        bad = p.loc[p["driver"].isna(), "cost_centre"].unique()
        raise ValueError(f"no reference variable for cost centre(s) {', '.join(map(str, bad))}")
    q = qty.groupby(["cost_centre", "driver"], as_index=False)["quantity"].sum()
    p = p.merge(q, on=["cost_centre", "driver"], how="left")
    p["quantity"] = p["quantity"].fillna(0.0)
    p["rate"] = np.where(p["quantity"] > 0, p["amount"] / p["quantity"].where(p["quantity"] > 0, 1.0), np.nan)
    return p


def absorb(pools: pd.DataFrame, refmap: pd.DataFrame, qty: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """InEK absorption costing. Returns (cost per visit, cost centre and cost-type group;
    pools without any reference quantity)."""
    r = rates(pools, refmap, qty)
    unabsorbed = r[r["rate"].isna() & (r["amount"] != 0)][["cost_centre", "cost_type_group", "driver", "amount"]]
    r = r[r["rate"].notna()]
    c = qty.merge(r[["cost_centre", "driver", "cost_type_group", "rate"]], on=["cost_centre", "driver"])
    c["amount"] = c["quantity"] * c["rate"]
    c = c.groupby([OBJ, "cost_centre", "cost_type_group"], dropna=False, as_index=False)["amount"].sum()
    return c, unabsorbed.reset_index(drop=True)


def absorb_totals(pools: pd.DataFrame, refmap: pd.DataFrame, qty: pd.DataFrame) -> tuple[pd.DataFrame, float]:
    """Totals per visit only (cheaper): encounter_key, amount; and the unabsorbed sum."""
    r = rates(pools, refmap, qty)
    unabsorbed = float(r.loc[r["rate"].isna(), "amount"].sum())
    per_driver = r[r["rate"].notna()].groupby(["cost_centre", "driver"], as_index=False)["rate"].sum()
    c = qty.merge(per_driver, on=["cost_centre", "driver"])
    c["amount"] = c["quantity"] * c["rate"]
    return c.groupby(OBJ, dropna=False, as_index=False)["amount"].sum(), unabsorbed


# ---------------------------------------------------------------------------- TDABC


def tdabc(pools: pd.DataFrame, refmap: pd.DataFrame, qty: pd.DataFrame, capacity: pd.DataFrame,
          material_groups: list[str]) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Time-driven activity-based costing.

    capacity   cost_centre, usage_driver, capacity_minutes (practical capacity)
    For a cost centre with a capacity resource, the capacity cost (all groups except
    materials) is charged at capacity cost / practical capacity per minute used;
    materials are absorbed by their reference quantity as in InEK. Cost centres without
    a resource keep the InEK result. Returns (cost per visit and cost centre; capacity
    table with used and unused capacity; unabsorbed cost).
    """
    has = pools["cost_centre"].isin(capacity["cost_centre"])
    cap_part = has & ~pools["cost_type_group"].isin(material_groups)
    absorbed, unabsorbed = absorb(pools[~cap_part], refmap, qty)
    absorbed = absorbed.groupby([OBJ, "cost_centre"], dropna=False, as_index=False)["amount"].sum()

    cc = pools[cap_part].groupby("cost_centre", as_index=False)["amount"].sum().rename(columns={"amount": "capacity_cost"})
    cap = capacity.merge(cc, on="cost_centre", how="left")
    cap["capacity_cost"] = cap["capacity_cost"].fillna(0.0)
    used = qty.merge(cap[["cost_centre", "usage_driver"]], left_on=["cost_centre", "driver"],
                     right_on=["cost_centre", "usage_driver"])
    um = used.groupby("cost_centre", as_index=False)["quantity"].sum().rename(columns={"quantity": "used_minutes"})
    cap = cap.merge(um, on="cost_centre", how="left")
    cap["used_minutes"] = cap["used_minutes"].fillna(0.0)
    cap["rate_per_minute"] = cap["capacity_cost"] / cap["capacity_minutes"]
    cap["used_cost"] = cap["used_minutes"] * cap["rate_per_minute"]
    cap["unused_cost"] = cap["capacity_cost"] - cap["used_cost"]
    cap["utilisation"] = cap["used_minutes"] / cap["capacity_minutes"]
    used = used.merge(cap[["cost_centre", "rate_per_minute"]], on="cost_centre")
    used["amount"] = used["quantity"] * used["rate_per_minute"]
    per_visit = pd.concat([absorbed, used[[OBJ, "cost_centre", "amount"]]], ignore_index=True)
    per_visit = per_visit.groupby([OBJ, "cost_centre"], dropna=False, as_index=False)["amount"].sum()
    return per_visit, cap, float(unabsorbed["amount"].sum())


# -------------------------------------------------------------------------- capacity


def practical_capacity(cfg_costing: dict, hospital: dict, kinds: dict[str, str], codes: dict[str, str],
                       beds: dict[str, float], staff_hours: dict[tuple[str, str], float],
                       booked_minutes: float, working_days: int, days: int) -> pd.DataFrame:
    """Practical capacity in minutes per cost centre with a time-driven resource.

    beds          finance cost centre -> beds
    staff_hours   (finance cost centre, staff group) -> hours worked in the year
    working_days  working days in the year (sessions); days: calendar days
    """
    td = cfg_costing["tdabc"]
    res = hospital["resources"]

    def minutes(start: str, end: str) -> float:
        h0, m0 = map(int, start.split(":"))
        h1, m1 = map(int, end.split(":"))
        return (h1 * 60 + m1) - (h0 * 60 + m0)

    session = minutes(res["or_session"]["start"], res["or_session"]["end"])
    day_care = minutes(td["day_care_hours"]["start"], td["day_care_hours"]["end"])
    full_day = 24 * 60
    rows = []
    for cc, code in codes.items():
        spec = td["resources"].get(code) or td["resources"].get(kinds[cc])
        if spec is None:
            continue
        kind = spec["capacity"]
        if kind == "beds_24h":
            m = (beds.get(cc) or 0) * full_day * days
        elif kind == "ed_cubicles_24h":
            m = res["ed_cubicles"] * full_day * days
        elif kind == "delivery_rooms_24h":
            m = res["delivery_rooms"] * full_day * days
        elif kind == "day_care_places":
            m = res["day_care_places"] * day_care * working_days
        elif kind == "or_rooms":
            emergency = res["or_emergency_rooms_24h"]
            m = (res["or_rooms"] - emergency) * session * working_days + emergency * full_day * days
        elif kind == "cath_labs":
            m = res["cath_labs"] * session * working_days
        elif kind == "endoscopy_rooms":
            m = res["endoscopy_rooms"] * session * working_days
        elif kind == "staff_minutes":
            m = staff_hours.get((cc, spec["staff_group"]), 0.0) * 60 * td["staff_practical_share"]
        elif kind == "booked_slots":
            m = booked_minutes
        else:
            raise ValueError(f"unknown capacity kind {kind!r} for {code}")
        rows.append((cc, code, kind, spec["usage"], float(m)))
    cap = pd.DataFrame(rows, columns=["cost_centre", "cost_centre_code", "capacity_kind", "usage_driver",
                                      "capacity_minutes"])
    return cap[cap["capacity_minutes"] > 0].reset_index(drop=True)
