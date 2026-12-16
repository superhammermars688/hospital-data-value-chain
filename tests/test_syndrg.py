from hdvc.world.syndrg import Grouper


def test_surgical_partition_and_split(cfg):
    g = Grouper(cfg)
    pci = cfg.procedures["pci"].code
    res = g.group("I21", 70, ["I50", "N17"], 30, [pci])
    assert res.drg == "S0511A" and res.partition == "O"
    assert g.group("I21", 50, [], 0, []).drg == "S0521C"


def test_severity_score_and_levels(cfg):
    g = Grouper(cfg)
    score, level = g.severity(["J96", "I50"], 40, 0)      # cc 4 and 3 -> 4 + 3 * 0.75
    assert abs(score - 6.25) < 1e-9 and level == 4
    score, level = g.severity([], 86, 100)                 # age 85+ (1.0) and ICU >= 96 h (2.0)
    assert score == 3.0 and level == 2


def test_age_decides_shared_codes_and_errors(cfg):
    g = Grouper(cfg)
    assert g.group("J18", 3, [], 0, []).drg == "S0424Z"    # child pneumonia
    assert g.group("J18", 70, [], 0, []).drg.startswith("S0421")
    assert g.group(None, 70, ["I10"], 0, []).drg == g.error_code
    assert g.group("XXX", 70, [], 0, []).drg == g.error_code


def test_catalogue_covers_every_code(cfg, demo):
    """Every code the grouper can return has a weight; only the error group has none."""
    truth, sources, _ = demo
    g = Grouper(cfg)
    cat = truth.world["drg_catalogue"].set_index("drg")
    assert set(g.labels) == set(cat.index)
    assert (cat.drop(index=g.error_code)["relative_weight"] > 0).all()
    assert set(sources["coding"]["coded_cases"]["drg"]) <= set(cat.index)
    claims = sources["coding"]["claims"]
    assert (claims.loc[claims["drg"] != g.error_code, "amount"] > 0).all()
