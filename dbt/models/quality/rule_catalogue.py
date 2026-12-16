"""The rules of the monitor (config/platform.yaml), with their parsed form."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    import pandas as pd

    from hdvc.config import load_config
    from hdvc.platform.rules import parse

    rules = load_config(os.environ["HDVC_ROOT"]).platform["rules"]
    return pd.DataFrame([{"rule_id": r["id"], "entity_type": r["entity"], "rule": r["text"], "formula": r["formula"],
                          "parsed": repr(parse(r["formula"]))} for r in rules])
