"""Cost per cost centre and account after step 1 of the full-cost system: personnel
cost moved to where staff worked (InEK Kap. 4.2) and central energy cost to the users
by meter and floor area (Anlage 9), each row with its cost-type group (Anlage 4.1).
See src/hdvc/costing/primary.py."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    from hdvc.config import load_config
    from hdvc.costing import model as cm

    cfg = load_config(os.environ["HDVC_ROOT"])
    return cm.primary(cm.read(dbt.ref("cost_ledger")), cm.read(dbt.ref("cost_personnel_key")),
                      cm.read(dbt.ref("cost_energy_key")), cm.read(dbt.ref("dim_cost_centre")), cfg.costing, cfg.finance)
