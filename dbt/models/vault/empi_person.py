"""Patient index: every MRN with the representative (surviving) MRN of its person.
Matched pairs are closed transitively; the first-seen record with an insurance number
survives. Pairs in clerical review are not merged."""


def model(dbt, session):
    dbt.config(materialized="table")
    import numpy as np
    import pandas as pd

    from hdvc.platform.empi import clusters

    rec = dbt.ref("int_patient_record").df().sort_values("mrn", kind="stable").reset_index(drop=True)
    pairs = dbt.ref("empi_pair").df()
    pairs = pairs[pairs["decision"] == "match"]
    pos = pd.Series(np.arange(len(rec)), index=rec["mrn"])
    roots = clusters(len(rec), np.column_stack([pos[pairs["mrn_a"]].to_numpy(), pos[pairs["mrn_b"]].to_numpy()]))
    order = rec.assign(root=roots, has_ins=rec["insurance_no"].notna())
    order = order.sort_values(["root", "has_ins", "first_seen_utc", "mrn"], ascending=[True, False, True, True])
    survivor = order.groupby("root")["mrn"].first()
    out = pd.DataFrame({"mrn": rec["mrn"], "survivor_mrn": survivor.reindex(roots).to_numpy()})
    out["cluster_size"] = out.groupby("survivor_mrn")["mrn"].transform("size")
    return out
