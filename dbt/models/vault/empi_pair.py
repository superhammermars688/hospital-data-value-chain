"""Patient index: candidate record pairs with their comparison levels, match weight, match
probability and decision (match, review, non-match). MinHash/LSH blocking and
Fellegi-Sunter scoring; see src/hdvc/platform/empi.py. Restricted: holds MRNs."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    from hdvc.config import load_config
    from hdvc.platform.empi import link

    cfg = load_config(os.environ["HDVC_ROOT"]).platform["empi"]
    records = dbt.ref("int_patient_record").df()
    records = records[records["registered"]]
    pairs = link(records, cfg)["pairs"]
    return pairs.sort_values(["mrn_a", "mrn_b"]).reset_index(drop=True)
