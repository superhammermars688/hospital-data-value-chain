"""Rule monitor: every instance of every rule with its time robustness (minutes) and
verdict; see src/hdvc/platform/rules.py. Restricted: entity ids are source keys."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    import pandas as pd

    from hdvc.config import load_config
    from hdvc.platform.rules import check_all

    rules = load_config(os.environ["HDVC_ROOT"]).platform["rules"]
    horizon = pd.Timestamp(dbt.config.get("extract_utc"))
    events = dbt.ref("rule_event").df()
    return check_all(rules, events, horizon)
