"""Patient index: the Fellegi-Sunter parameters (m, u and weight per field and level) and
the prior lambda, re-estimated from the stored pairs and the registered records."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    from hdvc.config import load_config
    from hdvc.platform.empi import parameter_table, parameters_from_pairs

    cfg = load_config(os.environ["HDVC_ROOT"]).platform["empi"]
    records = dbt.ref("int_patient_record").df()
    params = parameters_from_pairs(records[records["registered"]], dbt.ref("empi_pair").df(), cfg)
    out = parameter_table(params)
    out["prior_lambda"] = params["lambda"]
    out["em_iterations"] = params["iterations"]
    return out
