"""Indirect cost centres allocated to the final cost centres by the direct, step-down and
reciprocal methods (InEK Kap. 5.2.1), with the keys of Anlagen 8 and 9. One row per
method, sender, receiver and account. See src/hdvc/costing/allocation.py."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    from hdvc.config import load_config
    from hdvc.costing import model as cm

    cfg = load_config(os.environ["HDVC_ROOT"])
    return cm.allocation(cm.read(dbt.ref("cost_centre_primary")), cm.read(dbt.ref("cost_allocation_base")),
                         cm.read(dbt.ref("dim_cost_centre")), cfg.costing)
