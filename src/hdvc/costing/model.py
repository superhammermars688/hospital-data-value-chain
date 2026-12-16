"""The full-cost system as table functions, one per dbt model of the costing layer.

The dbt Python models in dbt/models/costing/ read their inputs from the warehouse and
call these functions; the functions read the method parameters from
config/costing.yaml. Cost centres are the finance codes of the ledger; the
configuration names them by their clinical codes (W1A, OR, FAC, ...).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import allocation as al
from . import cases as cs
from . import primary as pr

GROUPS = ["1", "2", "3", "4a", "4b", "5", "6a", "6b", "6c", "7", "8", "dep"]
INDIRECT_KINDS = ("med_infra", "nonmed_infra")


def read(relation) -> pd.DataFrame:
    """A warehouse relation as a frame in a fixed row order. The warehouse returns rows in
    thread order; sorting them first keeps the floating-point sums below the same from
    run to run (D-034)."""
    df = relation.df()
    if df.empty:
        return df
    return df.sort_values(list(df.columns), na_position="last", kind="mergesort").reset_index(drop=True)


class CostCentres:
    """Finance cost centres with their clinical code, kind, beds and group (dim_cost_centre)."""

    def __init__(self, dim: pd.DataFrame):
        d = dim[dim["is_current"]] if "is_current" in dim else dim
        self.frame = d.reset_index(drop=True)
        self.code = dict(zip(d["cost_centre"], d["units"], strict=True))
        self.kind = dict(zip(d["cost_centre"], d["cost_centre_kind"], strict=True))
        self.group = dict(zip(d["cost_centre"], d["cost_centre_group"], strict=True))
        self.beds = {k: float(v) for k, v in zip(d["cost_centre"], d["beds"], strict=True) if pd.notna(v)}
        self.of_code = {v: k for k, v in self.code.items()}

    def finance(self, code: str) -> str:
        return self.of_code[code]

    def senders(self) -> list[str]:
        return sorted(c for c, k in self.kind.items() if k in INDIRECT_KINDS)

    def finals(self) -> list[str]:
        return sorted(c for c, k in self.kind.items() if k not in INDIRECT_KINDS)


def _staff_accounts(finance: dict) -> dict[str, str]:
    return {a: v["staff_group"] for a, v in finance["accounts"].items() if v.get("staff_group")}


def _social_account(finance: dict) -> str:
    acc = [a for a, v in finance["accounts"].items() if v["type"] == "personnel" and not v.get("staff_group")]
    if len(acc) != 1:
        raise ValueError("expected one personnel account without staff group (social contributions)")
    return acc[0]


def primary(ledger: pd.DataFrame, personnel_key: pd.DataFrame, energy_key: pd.DataFrame, dim: pd.DataFrame,
            costing: dict, finance: dict, personnel_weight: str = "payroll_cost",
            move_personnel: bool = True) -> pd.DataFrame:
    """Step 1: cost per cost centre and account after the personnel and energy moves,
    with the cost-type group of each row."""
    cc = CostCentres(dim)
    en = costing["energy"]
    out = pr.primary_costs(ledger, personnel_key, energy_key, _staff_accounts(finance), _social_account(finance),
                           costing["personnel"]["staff_groups"] if move_personnel else [],
                           en["accounts"], cc.finance(en["booked_on"]), personnel_weight)
    out = out.groupby(["cost_centre", "booked_cost_centre", "account", "staff_group", "step"], dropna=False,
                      as_index=False)["amount"].sum()
    out["cost_type_group"] = pr.cost_type_groups(out, costing["account_groups"], costing.get("account_group_overrides", []),
                                                 costing["staff_group_of_cost_type"], cc.code)
    out["cost_centre_code"] = out["cost_centre"].map(cc.code)
    out["cost_centre_kind"] = out["cost_centre"].map(cc.kind)
    return out.sort_values(["cost_centre", "account", "booked_cost_centre", "staff_group", "step"]).reset_index(drop=True)


def keys(base: pd.DataFrame, prim: pd.DataFrame, dim: pd.DataFrame, costing: dict) -> pd.DataFrame:
    """Key quantities per sender and receiver (long: sender, receiver, key, quantity)."""
    cc = CostCentres(dim)
    al_cfg = costing["allocation"]
    ic = costing["individual_costs"]
    q = {k: g.set_index("cost_centre")["quantity"] for k, g in base.groupby("key")}
    drug = prim[prim["account"].isin(ic["drug_accounts"])].groupby("cost_centre")["amount"].sum()
    excl = {cc.finance(c) for c in al_cfg.get("cleaned_area_excludes", [])}
    source = {"area": q.get("area", pd.Series(dtype=float)),
              "cleaned_area": q.get("area", pd.Series(dtype=float)).drop(labels=list(excl), errors="ignore"),
              "fte": q.get("fte_hours", pd.Series(dtype=float)),
              "patient_days": q.get("patient_days", pd.Series(dtype=float)),
              "drug_cost": drug.clip(lower=0),
              "sterile_units": q.get("sterile_units", pd.Series(dtype=float)),
              "cases": q.get("cases", pd.Series(dtype=float))}
    rows = []
    for code, key in al_cfg["keys"].items():
        sender = cc.finance(code)
        for receiver, v in source[key].items():
            if receiver != sender and receiver in cc.code and v > 0:
                rows.append((sender, receiver, key, float(v)))
    return pd.DataFrame(rows, columns=["sender", "receiver", "key", "quantity"])


def allocation(prim: pd.DataFrame, base: pd.DataFrame, dim: pd.DataFrame, costing: dict) -> pd.DataFrame:
    """Step 2 by every configured method: method, sender, receiver, account,
    cost_type_group, amount. A flow keeps the account it was booked on; on the receiving
    cost centre it counts as medical (7) or non-medical (8) infrastructure, by the kind
    of the sender, except depreciation, which stays outside the InEK scope."""
    cc = CostCentres(dim)
    senders, finals = cc.senders(), cc.finals()
    outside = {cc.finance(c) for c in costing["allocation"].get("outside_scope", [])}
    if any(o in senders for o in outside):
        raise ValueError("an outside-scope cost centre cannot be an indirect cost centre")
    k = keys(base, prim, dim, costing)
    S = al.key_matrix(k, senders, finals)
    on_senders = prim[prim["cost_centre"].isin(senders)]
    layers = sorted(on_senders["account"].unique())
    C = (on_senders.pivot_table(index="cost_centre", columns="account", values="amount", aggfunc="sum")
         .reindex(index=senders, columns=layers).fillna(0.0).to_numpy())
    dep = {a for a, g in costing["account_groups"].items() if g == "dep"}
    out = []
    for method in costing["allocation"]["methods"]:
        order = al.order_by_cost(C, senders) if method == "step_down" else None
        res = al.allocate(C, S, method, senders, finals, layers, order)
        f = res.frame().rename(columns={"layer": "account"})
        f["cost_type_group"] = np.where(f["account"].isin(dep), "dep",
                                        np.where(f["sender"].map(cc.kind) == "med_infra", "7", "8"))
        f["step_order"] = f["sender"].map({s: i + 1 for i, s in enumerate(res.order)})
        out.append(f)
    return pd.concat(out, ignore_index=True)


def final_pools(prim: pd.DataFrame, flows: pd.DataFrame, method: str, dim: pd.DataFrame,
                taken: pd.DataFrame | None = None) -> pd.DataFrame:
    """Full cost per final cost centre and cost-type group after allocation by `method`:
    the primary cost of the final cost centres (less the individual costs `taken` from
    their accounts) plus what they receive. Returns cost_centre, cost_type_group, amount."""
    cc = CostCentres(dim)
    p = prim[prim["cost_centre"].isin(set(cc.finals()))]
    p = p.groupby(["cost_centre", "account", "cost_type_group"], as_index=False)["amount"].sum()
    if taken is not None and len(taken):
        dup = p[p["account"].isin(taken["account"])].duplicated(["cost_centre", "account"])
        if dup.any():
            raise ValueError("an account with individual costs maps to two cost-type groups on one cost centre")
        p = p.merge(taken.rename(columns={"amount": "taken"}), on=["cost_centre", "account"], how="left")
        p["amount"] = p["amount"] - p["taken"].fillna(0.0)
    f = flows[flows["method"] == method].rename(columns={"receiver": "cost_centre"})
    out = pd.concat([p[["cost_centre", "cost_type_group", "amount"]], f[["cost_centre", "cost_type_group", "amount"]]],
                    ignore_index=True)
    out = out.groupby(["cost_centre", "cost_type_group"], as_index=False)["amount"].sum()
    return out[out["amount"] != 0].reset_index(drop=True)


def _turnover(procedures: dict) -> dict[str, float]:
    return {p["code"]: float(p.get("turnover", 0)) for p in procedures.values()}


def case_inputs(prim, flows, activity, ind, dim, costing, procedures, method):
    """Pools after individual costs, the reference map, quantities and individual costs."""
    cc = CostCentres(dim)
    direct = prim[prim["cost_centre"].isin(set(cc.finals()))]
    indiv = cs.individual(ind, direct, costing)
    taken = indiv.groupby(["cost_centre", "account"], as_index=False)["amount"].sum()
    pools = final_pools(prim, flows, method, dim, taken)
    qty = cs.drivers(activity, cc.kind, cc.code, costing, _turnover(procedures))
    refmap = cs.reference_map(costing, cc.kind, cc.code, GROUPS)
    return pools, refmap, qty, indiv


def case_detail(prim, flows, activity, ind, dim, costing, procedures) -> pd.DataFrame:
    """InEK case costs by the configured allocation method: encounter_key, cost_centre,
    cost_type_group, amount. Rows with an empty key are not attributable to a visit."""
    method = costing["allocation"]["case_costing_method"]
    pools, refmap, qty, indiv = case_inputs(prim, flows, activity, ind, dim, costing, procedures, method)
    absorbed, unabsorbed = cs.absorb(pools, refmap, qty)
    un = unabsorbed.drop(columns=["driver"]).assign(**{cs.OBJ: None})
    out = pd.concat([absorbed, indiv[[cs.OBJ, "cost_centre", "cost_type_group", "amount"]], un], ignore_index=True)
    out = out.groupby([cs.OBJ, "cost_centre", "cost_type_group"], dropna=False, as_index=False)["amount"].sum()
    return out.sort_values([cs.OBJ, "cost_centre", "cost_type_group"], na_position="last").reset_index(drop=True)


def capacity(prim, flows, activity, ind, dim, base, staff_hours, costing, hospital, procedures,
             working_days: int, days: int) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """TDABC with the pools of the case-costing method: (capacity table, cost per visit and
    cost centre, unabsorbed)."""
    cc = CostCentres(dim)
    method = costing["allocation"]["case_costing_method"]
    pools, refmap, qty, indiv = case_inputs(prim, flows, activity, ind, dim, costing, procedures, method)
    hours = staff_hours.groupby(["cost_centre", "staff_group"])["hours"].sum().to_dict()
    booked = float(base.loc[base["key"] == "booked_clinic_minutes", "quantity"].sum())
    cap = cs.practical_capacity(costing, hospital, cc.kind, cc.code, cc.beds, hours, booked, working_days, days)
    per_visit, table, unabsorbed = cs.tdabc(pools, refmap, qty, cap, costing["tdabc"]["material_groups"])
    ind_v = indiv.groupby([cs.OBJ, "cost_centre"], dropna=False, as_index=False)["amount"].sum()
    per_visit = pd.concat([per_visit, ind_v], ignore_index=True)
    per_visit = per_visit.groupby([cs.OBJ, "cost_centre"], dropna=False, as_index=False)["amount"].sum()
    return table, per_visit, unabsorbed


def method_totals(prim, flows, activity, ind, dim, base, staff_hours, costing, hospital, procedures,
                  working_days: int, days: int) -> pd.DataFrame:
    """Cost per visit under every method: encounter_key, inek_direct, inek_step_down,
    inek_reciprocal, tdabc (individual costs included). The row with an empty key holds
    what is not attributable to a visit."""
    cols = {}
    for method in costing["allocation"]["methods"]:
        pools, refmap, qty, indiv = case_inputs(prim, flows, activity, ind, dim, costing, procedures, method)
        tot, unabsorbed = cs.absorb_totals(pools, refmap, qty)
        iv = indiv.groupby(cs.OBJ, dropna=False, as_index=False)["amount"].sum()
        t = pd.concat([tot, iv, pd.DataFrame({cs.OBJ: [None], "amount": [unabsorbed]})], ignore_index=True)
        cols[f"inek_{method}"] = t.groupby(cs.OBJ, dropna=False)["amount"].sum()
    _, per_visit, unabsorbed = capacity(prim, flows, activity, ind, dim, base, staff_hours, costing, hospital,
                                        procedures, working_days, days)
    t = pd.concat([per_visit.groupby(cs.OBJ, dropna=False)["amount"].sum(),
                   pd.Series([unabsorbed], index=pd.Index([None], name=cs.OBJ))])
    cols["tdabc"] = t.groupby(level=0, dropna=False).sum()
    out = pd.DataFrame(cols).fillna(0.0).rename_axis(cs.OBJ).reset_index()
    return out.sort_values(cs.OBJ, na_position="last").reset_index(drop=True)
