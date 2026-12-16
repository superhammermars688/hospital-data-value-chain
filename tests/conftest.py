"""Shared fixtures: one demo-scale run reused by all tests in the session."""

from __future__ import annotations

import pytest

from hdvc.config import load_config
from hdvc.simulation.run import simulate
from hdvc.sources import run_all


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def demo(cfg):
    truth = simulate(cfg, "demo", log=lambda *a: None)
    sources, defects = run_all(cfg, truth, log=lambda *a: None)
    return truth, sources, defects
