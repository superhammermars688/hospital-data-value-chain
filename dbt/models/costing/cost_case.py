"""Case costs (InEK): every visit's cost per cost centre and cost-type group, from the
reference variables of Anlage 5 and the individual costs, after the allocation method
chosen in config/costing.yaml. Rows without a visit key are not attributable to a
visit. See src/hdvc/costing/cases.py."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    from hdvc.config import load_config
    from hdvc.costing import model as cm

    cfg = load_config(os.environ["HDVC_ROOT"])
    return cm.case_detail(cm.read(dbt.ref("cost_centre_primary")), cm.read(dbt.ref("cost_allocation")),
                          cm.read(dbt.ref("cost_activity")), cm.read(dbt.ref("cost_individual")),
                          cm.read(dbt.ref("dim_cost_centre")), cfg.costing, cfg.catalogues["procedures"])
