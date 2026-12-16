"""Diagnosis-related groups of the synthetic grouper (SynDRG) with their major diagnostic
category (MDC), cost weight, and the disease group they belong to: the DRG without its
split letter, with a plain name and the level of complications the letter stands for."""

LEVELS = {"A": (3, "Major"), "B": (2, "Some"), "C": (1, "None")}


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    import pandas as pd

    from hdvc.config import load_config

    cfg = load_config(os.environ["HDVC_ROOT"])
    mdc = pd.DataFrame([{"mdc": int(k), "mdc_label": v} for k, v in cfg.syndrg["mdc"].items()])
    drg = dbt.ref("stg_ref__drg").df()
    drg["mdc"] = pd.to_numeric(drg["mdc"]).astype("Int64")
    mdc["mdc"] = mdc["mdc"].astype("Int64")
    out = drg.merge(mdc, on="mdc", how="left")
    out["base_drg"] = out["drg"].str[:5]
    out["disease"] = out["base_drg"].map(cfg.syndrg["plain_names"])
    if out["disease"].isna().any():
        raise ValueError(f"no plain name for {sorted(out.loc[out['disease'].isna(), 'base_drg'].unique())} "
                         "(plain_names in config/syndrg.yaml)")
    letter = out["drg"].str[5]
    out["level_order"] = letter.map({k: v[0] for k, v in LEVELS.items()}).astype("Int64")
    out["complications"] = letter.map({k: v[1] for k, v in LEVELS.items()}).astype("string")
    return out[["drg", "label", "mdc", "mdc_label", "partition", "relative_weight", "mean_los", "base_rate",
                "base_drg", "disease", "level_order", "complications"]] \
        .rename(columns={"label": "drg_label"}).sort_values("drg").reset_index(drop=True)
