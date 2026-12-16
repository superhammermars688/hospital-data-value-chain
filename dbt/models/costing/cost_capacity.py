"""Time-driven activity-based costing (Kaplan & Anderson, 2004): per cost centre with a
time-driven resource, the practical capacity, the minutes used by patients, the
capacity cost rate per minute, and the cost of the unused capacity."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    import pandas as pd

    from hdvc.config import load_config
    from hdvc.costing import model as cm
    from hdvc.world.calendar import WorkCalendar

    cfg = load_config(os.environ["HDVC_ROOT"])
    a0, a1 = pd.Timestamp(dbt.config.get("analysis_start")), pd.Timestamp(dbt.config.get("analysis_end"))
    working = len(WorkCalendar.from_config(cfg.simulation).working_days(a0, a1))
    table, _, _ = cm.capacity(cm.read(dbt.ref("cost_centre_primary")), cm.read(dbt.ref("cost_allocation")),
                              cm.read(dbt.ref("cost_activity")), cm.read(dbt.ref("cost_individual")),
                              cm.read(dbt.ref("dim_cost_centre")), cm.read(dbt.ref("cost_allocation_base")),
                              cm.read(dbt.ref("cost_staff_hours")), cfg.costing, cfg.hospital,
                              cfg.catalogues["procedures"], working, (a1 - a0).days)
    return table
