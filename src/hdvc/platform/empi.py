"""Enterprise master patient index: find medical record numbers that belong to one person.

Two steps, as in probabilistic record linkage practice (Christen, 2012):

1. Candidate pairs (blocking) with MinHash signatures and locality-sensitive hashing
   (Broder, 1997; Leskovec, Rajaraman & Ullman, 2020, ch. 3). Each record becomes a set
   of tokens; the probability that two records share a band of r MinHash values in one of
   b bands is 1 - (1 - J^r)^b for Jaccard similarity J, so similar records meet in a
   bucket and dissimilar ones rarely do, without comparing all n(n-1)/2 pairs.
   Tokens combine a distinctive attribute with a common one (date of birth with sex, date
   of birth with region, ...), and include the neighbouring days and the swapped day and
   month of the birth date, so that typical keying errors still share tokens.
2. Scoring with the Fellegi-Sunter model (Fellegi & Sunter, 1969), parameterised as in
   Splink (Linacre et al., 2022). Each candidate pair gets a comparison vector (agreement
   levels per attribute). The u-probabilities P(level | non-match) are computed exactly
   from the value frequencies of the register; the m-probabilities P(level | match) and
   the prior lambda (the probability that two random records belong to one person) are
   estimated with the EM algorithm under conditional independence (Winkler, 1988). The
   match weight is sum_k log2(m_k / u_k), and the match probability follows from the
   prior odds lambda/(1-lambda) times 2^weight. A missing insurance number is a level of
   its own: registrations without one turn out to be duplicates far more often than
   chance, and the model learns that from the data. Pairs above the upper probability
   are linked; pairs between the thresholds go to clerical review.

Linked pairs are closed transitively (union-find); the record seen first that has an
insurance number survives as the person's representative record.
"""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

PRIME = (1 << 31) - 1  # Mersenne prime for universal hashing (a*x + b) mod p

# Comparison fields and their agreement levels.
LEVELS = {
    "insurance_no": ["agree", "disagree", "missing"],
    "birth_date": ["exact", "one_day", "day_month_swapped", "other"],
    "sex": ["agree", "disagree"],
    "region": ["agree", "disagree", "missing"],
    "insurer": ["agree", "disagree", "missing"],
}


# ----------------------------------------------------------------------------- tokens

def _h(token: str) -> int:
    """A stable 31-bit hash of a token (Python's hash() is salted per process)."""
    return int.from_bytes(hashlib.blake2b(token.encode(), digest_size=8).digest(), "big") % PRIME


def tokens(rec: dict, insurance_weight: int = 4) -> list[str]:
    """Token set of a record. The insurance number is repeated (weighted MinHash by
    duplication), since it alone identifies a person; birth-date tokens cover the
    neighbouring days and the swapped day and month."""
    out = []
    dob, sex, region = rec.get("birth_date"), rec.get("sex"), rec.get("region")
    if rec.get("insurance_no"):
        out += [f"i{k}:{rec['insurance_no']}" for k in range(insurance_weight)]
    if dob is not None and not pd.isna(dob):
        d = pd.Timestamp(dob)
        dm = f"{d.year}|{min(d.day, d.month)}-{max(d.day, d.month)}"
        out += [f"n:{(d + pd.Timedelta(days=k)):%Y-%m-%d}|{sex}" for k in (-1, 0, 1)]
        out += [f"dr:{d:%Y-%m-%d}|{region}", f"s:{dm}|{sex}", f"sr:{dm}|{region}", f"m:{d:%Y-%m}|{sex}|{region}"]
    return out


# ----------------------------------------------------------------------------- MinHash and LSH

def minhash_signatures(token_lists: list[list[str]], n_perm: int, seed: int) -> np.ndarray:
    """MinHash signature matrix (records x permutations) with h_i(x) = (a_i x + b_i) mod p."""
    rng = np.random.default_rng(seed)
    a = rng.integers(1, PRIME, n_perm, dtype=np.uint64)
    b = rng.integers(0, PRIME, n_perm, dtype=np.uint64)
    lengths = np.array([len(t) for t in token_lists])
    if (lengths == 0).any():
        raise ValueError("every record needs at least one token")
    x = np.array([_h(t) for ts in token_lists for t in ts], dtype=np.uint64)
    starts = np.concatenate([[0], np.cumsum(lengths)[:-1]])
    sig = np.empty((len(token_lists), n_perm), dtype=np.uint64)
    for i in range(n_perm):
        hv = (a[i] * x + b[i]) % np.uint64(PRIME)
        sig[:, i] = np.minimum.reduceat(hv, starts)
    return sig


def lsh_candidates(sig: np.ndarray, bands: int, rows: int, max_bucket: int = 500) -> tuple[np.ndarray, dict]:
    """Pairs (i < j) of records that share all `rows` values of at least one band."""
    n, k = sig.shape
    if bands * rows > k:
        raise ValueError("bands x rows exceeds the signature length")
    keys = []
    skipped = 0
    for band in range(bands):
        cols = [f"v{k}" for k in range(rows)]
        df = pd.DataFrame(sig[:, band * rows:(band + 1) * rows], columns=cols)
        df["i"] = np.arange(n)
        size = df.groupby(cols)["i"].transform("size")
        df = df[(size > 1) & (size <= max_bucket)]
        skipped += int(((size > max_bucket).groupby([sig[:, band * rows + k] for k in range(rows)]).any()).sum())
        for _, idx in df.groupby(cols)["i"]:
            v = np.sort(idx.to_numpy())
            ii, jj = np.triu_indices(len(v), 1)
            keys.append(v[ii].astype(np.int64) * n + v[jj])
    pairs = np.unique(np.concatenate(keys)) if keys else np.empty(0, dtype=np.int64)
    out = np.column_stack([pairs // n, pairs % n]) if len(pairs) else np.empty((0, 2), dtype=np.int64)
    return out, {"bands": bands, "rows": rows, "skipped_buckets": skipped}


def collision_probability(j: float, bands: int, rows: int) -> float:
    return 1.0 - (1.0 - j ** rows) ** bands


# ----------------------------------------------------------------------------- comparison

def compare(rec: pd.DataFrame, pairs: np.ndarray) -> pd.DataFrame:
    """Agreement level (index into LEVELS[field]) per candidate pair and field."""
    a = rec.iloc[pairs[:, 0]].reset_index(drop=True)
    b = rec.iloc[pairs[:, 1]].reset_index(drop=True)
    out = pd.DataFrame(index=a.index)
    for f in ("insurance_no", "region", "insurer"):
        missing = a[f].isna() | b[f].isna()
        out[f] = np.where(missing, 2, np.where(a[f] == b[f], 0, 1))
    da, db = pd.to_datetime(a["birth_date"]), pd.to_datetime(b["birth_date"])
    exact = da == db
    one = (da - db).abs() == pd.Timedelta(days=1)
    swapped = (da.dt.year == db.dt.year) & (da.dt.day == db.dt.month) & (da.dt.month == db.dt.day) & ~exact
    out["birth_date"] = np.select([exact, one, swapped], [0, 1, 2], 3)
    out["sex"] = np.where(a["sex"] == b["sex"], 0, 1)
    return out[list(LEVELS)].astype(np.int8)


# ----------------------------------------------------------------------------- Fellegi-Sunter with EM

def u_probabilities(rec: pd.DataFrame) -> dict:
    """u-probabilities P(level | non-match), computed exactly from the value frequencies of
    the whole register: two records drawn at random agree on a field with probability
    sum_v f_v^2 (nearly all random pairs are non-matches)."""
    u = {}
    for f in ("insurance_no", "region", "insurer"):
        q = rec[f].isna().mean()
        freq = rec[f].value_counts(normalize=True)
        agree = float((freq ** 2).sum())
        both = (1 - q) ** 2
        u[f] = np.array([both * agree, both * (1 - agree), 1 - both])
    freq = rec["sex"].value_counts(normalize=True)
    agree = float((freq ** 2).sum())
    u["sex"] = np.array([agree, 1 - agree])
    d = pd.to_datetime(rec["birth_date"]).value_counts(normalize=True)
    exact = float((d ** 2).sum())
    nxt = d.reindex(d.index + pd.Timedelta(days=1)).fillna(0).to_numpy()
    one_day = 2 * float((d.to_numpy() * nxt).sum())
    swap_idx = pd.to_datetime({"year": d.index.year, "month": d.index.day.where(d.index.day <= 12, 0),
                               "day": d.index.month}, errors="coerce")
    valid = swap_idx.notna().to_numpy() & (swap_idx.to_numpy() != d.index.to_numpy())
    sw = d.reindex(pd.DatetimeIndex(swap_idx[valid])).fillna(0).to_numpy()
    swapped = float((d.to_numpy()[valid] * sw).sum())
    u["birth_date"] = np.array([exact, one_day, swapped, 1 - exact - one_day - swapped])
    return {f: np.clip(u[f], 1e-12, 1.0) for f in LEVELS}


def fellegi_sunter_em(gamma: pd.DataFrame, u: dict, n_all_pairs: int, insurance_m_agree: float,
                      iterations: int = 100, tol: float = 1e-10) -> dict:
    """EM for the Fellegi-Sunter model (Winkler, 1988; Jaro, 1989) with the u-probabilities
    of the register held fixed, the m-probabilities estimated from the candidate pairs and
    the prior lambda, the probability that two records drawn at random belong to one person,
    estimated over all n(n-1)/2 pairs (pairs the blocking does not propose count as
    non-matches). This is the parameterisation of Splink (Linacre et al., 2022).

    The insurance number anchors the model: given that it is recorded on both records, it
    agrees for the same person with the stated probability (a typing error otherwise); its
    share of missing values among matches is estimated. EM starts from the pairs that
    share an insurance number as provisional matches.
    """
    fields = list(gamma.columns)
    g = gamma.to_numpy()
    eps = 1e-9
    k_ins = fields.index("insurance_no")
    post = (g[:, k_ins] == 0).astype(float)
    m: dict = {}
    lam = 0.0
    for it in range(iterations + 1):
        sw = post.sum()
        for k, f in enumerate(fields):
            c = np.bincount(g[:, k], weights=post, minlength=len(LEVELS[f])) + eps
            m[f] = c / c.sum()
        miss = m["insurance_no"][2]
        m["insurance_no"] = np.array([(1 - miss) * insurance_m_agree, (1 - miss) * (1 - insurance_m_agree), miss])
        lam = min(max(sw / n_all_pairs, 1e-15), 0.5)
        if it == iterations:
            break
        logit = np.full(len(g), np.log(lam / (1 - lam)))
        for k, f in enumerate(fields):
            logit += np.log(m[f][g[:, k]] / u[f][g[:, k]])
        new = 1.0 / (1.0 + np.exp(-np.clip(logit, -700, 700)))
        done = np.abs(new - post).max() < tol
        post = new
        if done:
            break
    return {"m": m, "u": u, "lambda": lam, "iterations": it + 1}


def match_weights(gamma: pd.DataFrame, params: dict) -> np.ndarray:
    """Fellegi-Sunter match weight sum_k log2(m_k / u_k)."""
    w = np.zeros(len(gamma))
    for f in gamma.columns:
        w += np.log2(params["m"][f] / params["u"][f])[gamma[f].to_numpy()]
    return w


def match_probability(weight: np.ndarray, lam: float) -> np.ndarray:
    """Posterior probability of a match: prior odds lambda/(1-lambda) times 2^weight."""
    logit = np.log2(lam / (1 - lam)) + weight
    return 1.0 / (1.0 + np.exp2(-np.clip(logit, -1000, 1000)))


# ----------------------------------------------------------------------------- clusters

def clusters(n: int, pairs: np.ndarray) -> np.ndarray:
    """Connected components (union-find with path halving); returns a root index per record."""
    parent = np.arange(n)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in pairs:
        ri, rj = find(int(i)), find(int(j))
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    return np.array([find(i) for i in range(n)])


# ----------------------------------------------------------------------------- all steps

def link(records: pd.DataFrame, cfg: dict) -> dict:
    """records: one row per MRN with mrn, birth_date, sex, region, insurer, insurance_no,
    first_seen_utc. Returns the candidate pairs (levels, weight, match probability,
    decision), the record-to-person assignment, the model parameters and blocking
    statistics."""
    rec = records.sort_values("mrn", kind="stable").reset_index(drop=True)
    n = len(rec)
    mh = cfg["minhash"]
    tok = [tokens(r) for r in rec.to_dict("records")]
    sig = minhash_signatures(tok, mh["permutations"], mh["seed"])
    cand, stats = lsh_candidates(sig, mh["bands"], mh["rows"])
    gamma = compare(rec, cand)
    u = u_probabilities(rec)
    params = fellegi_sunter_em(gamma, u, n * (n - 1) // 2, cfg["insurance_no_m_agree"], cfg["em_iterations"])
    w = match_weights(gamma, params)
    prob = match_probability(w, params["lambda"])
    decision = np.where(prob >= cfg["match_probability"], "match",
                        np.where(prob >= cfg["review_probability"], "review", "non-match"))
    pairs = pd.DataFrame({"mrn_a": rec["mrn"].to_numpy()[cand[:, 0]], "mrn_b": rec["mrn"].to_numpy()[cand[:, 1]]})
    for f in LEVELS:
        pairs[f"{f}_level"] = [LEVELS[f][x] for x in gamma[f]]
    pairs["weight"] = np.round(w, 4)
    pairs["match_probability"] = np.round(prob, 6)
    pairs["decision"] = decision
    # Persons: transitive closure of matches; the survivor is the first-seen record with an
    # insurance number (else the first seen).
    roots = clusters(n, cand[decision == "match"])
    order = rec.assign(root=roots, has_ins=rec["insurance_no"].notna())
    order = order.sort_values(["root", "has_ins", "first_seen_utc", "mrn"], ascending=[True, False, True, True])
    survivor = order.groupby("root")["mrn"].first()
    persons = pd.DataFrame({"mrn": rec["mrn"], "survivor_mrn": survivor.reindex(roots).to_numpy()})
    persons["cluster_size"] = persons.groupby("survivor_mrn")["mrn"].transform("size")
    stats.update({"records": n, "candidate_pairs": len(cand), "all_pairs": n * (n - 1) // 2,
                  "reduction_ratio": 1 - len(cand) / max(n * (n - 1) // 2, 1),
                  "em_iterations": params["iterations"], "lambda": params["lambda"],
                  "matches": int((decision == "match").sum()), "reviews": int((decision == "review").sum())})
    return {"pairs": pairs, "persons": persons, "params": params, "stats": stats}


def parameters_from_pairs(records: pd.DataFrame, pairs: pd.DataFrame, cfg: dict) -> dict:
    """Re-estimate the model from stored pairs (their comparison levels) and the records."""
    gamma = pd.DataFrame({f: pairs[f"{f}_level"].map({lev: k for k, lev in enumerate(levels)}).astype("int8")
                          for f, levels in LEVELS.items()})
    n = len(records)
    return fellegi_sunter_em(gamma, u_probabilities(records), n * (n - 1) // 2, cfg["insurance_no_m_agree"],
                             cfg["em_iterations"])


def parameter_table(params: dict) -> pd.DataFrame:
    """m, u and the match weight log2(m/u) per field and level."""
    rows = []
    for f, levels in LEVELS.items():
        for k, lev in enumerate(levels):
            m, u = float(params["m"][f][k]), float(params["u"][f][k])
            rows.append({"field": f, "level": lev, "m": m, "u": u, "weight": float(np.log2(m / u))})
    return pd.DataFrame(rows)
