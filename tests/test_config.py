import copy

import pytest

from hdvc.config import Config, load_config


def test_config_loads_and_validates(cfg):
    assert sum(w.beds for w in cfg.wards.values()) == 334
    assert len(cfg.inpatient_groups) >= 50
    assert all(cfg.wards_of(d) for d in cfg.departments)


def test_broken_reference_is_reported():
    good = load_config()
    casemix = copy.deepcopy(good.casemix)
    casemix["inpatient"][0]["lab"] = "no_such_profile"
    bad = Config(root=good.root, hospital=good.hospital, casemix=casemix, catalogues=good.catalogues,
                 simulation=good.simulation, finance=good.finance, syndrg=good.syndrg, calibration=good.calibration)
    with pytest.raises(ValueError, match="unknown lab profile"):
        bad.validate()
