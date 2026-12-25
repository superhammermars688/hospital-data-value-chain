"""S1: two runs with the same seed give byte-identical files, wherever the project folder stands."""

import shutil

from hdvc.config import load_config
from hdvc.pipeline import run


def test_two_runs_give_identical_hashes(cfg, tmp_path):
    # The second run reads a copy of the project in another folder, as on another computer.
    copy = tmp_path / "another place" / "project"
    for folder in ("config", "dbt", "resources"):
        shutil.copytree(cfg.root / folder, copy / folder)
    (copy / "bi").mkdir()
    shutil.copy(cfg.root / "bi" / "metrics.yaml", copy / "bi")
    elsewhere = load_config(copy)
    assert elsewhere.root == copy.resolve()

    a = run("demo", out_root=tmp_path / "a", cfg=cfg, log=lambda *x: None)
    b = run("demo", out_root=tmp_path / "b", cfg=elsewhere, log=lambda *x: None)
    assert a["manifest"]["files"] == b["manifest"]["files"]
    assert a["manifest"]["combined_sha256"] == b["manifest"]["combined_sha256"]

    # No file behind the run number holds a path of this computer.
    for res, root in ((a, cfg.root), (b, elsewhere.root)):
        base = res["paths"].base
        for name in res["manifest"]["files"]:
            if name.endswith(".csv"):
                text = (base / name).read_bytes()
                assert str(root).encode() not in text and str(tmp_path).encode() not in text, name
