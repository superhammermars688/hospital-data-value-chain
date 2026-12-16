"""Step 1 of the full-cost system: cost types to cost centres.

The ledger books each cost where it was paid. Two cost types are moved to where they
were used before any allocation:

    personnel   the cost of the clinical services (physicians, nursing, functional and
                medical-technical staff) leaves the paying cost centre in proportion to
                the hours each employee worked elsewhere (InEK Kap. 4.2);
    energy      electricity and heating, booked centrally, go to the cost centres by the
                zone meters and, within a zone, by floor area (Anlage 9).

Every euro keeps its account, so the result can still be read by cost type. The
functions are pure: tables in, tables out, totals preserved.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def spread(rows: pd.DataFrame, key: pd.DataFrame, on: list[str], weight: str, step: str) -> pd.DataFrame:
    """Move `amount` of each row to the target cost centres of the key with the same `on`
    values, in proportion to `weight`. Rows without a key (or a key of zero) stay where
    they are. Returns the rows with `cost_centre` set to the target and `step` set where
    the amount moved."""
    k = key[key[weight] > 0]
    k = k.assign(_share=k[weight] / k.groupby(on)[weight].transform("sum"))
    k = k[[*on, "cost_centre", "_share"]].rename(columns={"cost_centre": "_target"})
    m = rows.merge(k, on=on, how="left")
    has = m["_share"].notna()
    moved = m[has].copy()
    moved["amount"] = moved["amount"] * moved["_share"]
    moved["step"] = np.where(moved["_target"] == moved["cost_centre"], moved["step"], step)
    moved["cost_centre"] = moved["_target"]
    out = pd.concat([m[~has], moved], ignore_index=True)
    return out.drop(columns=["_target", "_share"])


def social_by_group(ledger: pd.DataFrame, key: pd.DataFrame, social_account: str) -> pd.DataFrame:
    """Split employer social contributions (one account per cost centre) over staff
    groups in proportion to the payroll's employer contributions of the same cost centre
    and month."""
    soc = ledger[ledger["account"] == social_account]
    w = key.groupby(["month", "home_cost_centre", "staff_group"], as_index=False)["employer_social"].sum()
    w = w.rename(columns={"home_cost_centre": "cost_centre"})
    return spread_groups(soc, w)


def spread_groups(rows: pd.DataFrame, w: pd.DataFrame) -> pd.DataFrame:
    w = w[w["employer_social"] > 0]
    w = w.assign(_share=w["employer_social"] / w.groupby(["month", "cost_centre"])["employer_social"].transform("sum"))
    m = rows.drop(columns=["staff_group"]).merge(w[["month", "cost_centre", "staff_group", "_share"]],
                                                 on=["month", "cost_centre"], how="left")
    m["amount"] = m["amount"] * m["_share"].fillna(1.0)
    return m.drop(columns=["_share"])


def primary_costs(ledger: pd.DataFrame, personnel_key: pd.DataFrame, energy_key: pd.DataFrame,
                  staff_accounts: dict[str, str], social_account: str, staff_groups: list[str],
                  energy_accounts: dict[str, str], energy_cost_centre: str,
                  personnel_weight: str = "payroll_cost") -> pd.DataFrame:
    """Ledger (month, cost_centre, account, amount) to cost per final location.

    staff_accounts   account -> staff group of its salaries
    staff_groups     the groups whose cost moves with their hours
    energy_accounts  account -> meter column of the energy key (electricity_kwh, heat_kwh)
    Returns month, cost_centre, booked_cost_centre, account, staff_group, step, amount.
    """
    led = ledger[["month", "cost_centre", "account", "amount"]].copy()
    led["booked_cost_centre"] = led["cost_centre"]
    led["staff_group"] = led["account"].map(staff_accounts)
    led["step"] = "ledger"
    social = led[led["account"] == social_account]
    other = led[led["account"] != social_account]
    social = social_by_group(social, personnel_key, social_account)
    led = pd.concat([other, social], ignore_index=True)

    # Personnel: clinical services move with their hours.
    key = personnel_key.rename(columns={"home_cost_centre": "_home"})
    key = key.assign(booked_cost_centre=key["_home"])
    is_staff = led["staff_group"].isin(staff_groups)
    moved = spread(led[is_staff], key[["month", "booked_cost_centre", "staff_group", "cost_centre", personnel_weight]],
                   ["month", "booked_cost_centre", "staff_group"], personnel_weight, "personnel")
    led = pd.concat([led[~is_staff], moved], ignore_index=True)

    # Energy: from the central cost centre to the users, by meter and area.
    parts = [led[~(led["account"].isin(list(energy_accounts)) & (led["cost_centre"] == energy_cost_centre))]]
    for account, meter in energy_accounts.items():
        rows = led[(led["account"] == account) & (led["cost_centre"] == energy_cost_centre)]
        ek = energy_key[["month", "cost_centre", meter]].rename(columns={"cost_centre": "_cc"})
        ek = ek.assign(account=account)
        r = rows.rename(columns={"cost_centre": "_from"})
        r["cost_centre"] = r["_from"]
        moved = spread(r.drop(columns=["_from"]), ek.rename(columns={"_cc": "cost_centre"}),
                       ["month", "account"], meter, "energy")
        parts.append(moved)
    out = pd.concat(parts, ignore_index=True)
    out = out.groupby(["month", "cost_centre", "booked_cost_centre", "account", "staff_group", "step"],
                      dropna=False, as_index=False)["amount"].sum()
    return out


def cost_type_groups(df: pd.DataFrame, account_groups: dict[str, str], overrides: list[dict],
                     staff_group_types: dict[str, str], code_of: dict[str, str]) -> pd.Series:
    """Cost-type group of each row (InEK Anlage 4.1) from its account, with the
    cost-centre exceptions and, for accounts mapped to `staff`, the row's staff group."""
    g = df["account"].map(account_groups)
    staff = g == "staff"
    g = g.where(~staff, df["staff_group"].map(staff_group_types))
    code = df["cost_centre"].map(code_of)
    for o in overrides:
        g = g.where(~((df["account"] == o["account"]) & (code == o["cost_centre"])), o["group"])
    missing = df.loc[g.isna(), "account"].unique()
    if len(missing):
        raise ValueError(f"no cost-type group for account(s) {', '.join(map(str, missing))}")
    return g
