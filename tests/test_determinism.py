"""S1: two runs with the same seed give byte-identical files."""

from hdvc.pipeline import run


def test_two_runs_give_identical_hashes(cfg, tmp_path):
    a = run("demo", out_root=tmp_path / "a", cfg=cfg, log=lambda *x: None)
    b = run("demo", out_root=tmp_path / "b", cfg=cfg, log=lambda *x: None)
    assert a["manifest"]["files"] == b["manifest"]["files"]
    assert a["manifest"]["combined_sha256"] == b["manifest"]["combined_sha256"]
