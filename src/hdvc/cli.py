"""Command-line interface: `hdvc run --scale demo`."""

from __future__ import annotations

from pathlib import Path

import typer

from . import SYNTHETIC_NOTICE, __version__
from .config import load_config

app = typer.Typer(add_completion=False, help="Hospital Data Value Chain: a synthetic European hospital.")


@app.command()
def run(scale: str = typer.Option("demo", help="demo (one month) or full (one year)"),
        out: Path = typer.Option(None, help="Output root (default: the project folder)")) -> None:
    """Simulate the hospital, emulate its source systems, validate, and write data/<scale>/."""
    from .pipeline import run as run_pipeline

    typer.echo(SYNTHETIC_NOTICE)
    run_pipeline(scale, out_root=out)


@app.command()
def platform(scale: str = typer.Option("demo", help="demo or full"),
             out: Path = typer.Option(None, help="Output root used by `run` (default: the project folder)")) -> None:
    """Rebuild the data platform (L4), the full-cost system (L5) and the decision platform (L6)
    from a finished run: raw layer, dbt build with tests, lineage, BI export, the decision
    modules and the evaluations (S4, S5, S6)."""
    import json

    from .decision import run_decision
    from .io import RunPaths
    from .pipeline import manifest
    from .platform import run_platform

    cfg = load_config()
    paths = RunPaths(Path(out) if out else cfg.root, scale)
    if not (paths.integration / "deliveries.parquet").exists():
        raise typer.BadParameter(f"no integration output under {paths.base}; run `hdvc run --scale {scale}` first")
    typer.echo(SYNTHETIC_NOTICE)
    run_platform(cfg, paths, typer.echo)
    run_decision(cfg, paths, typer.echo)
    man = manifest(paths.base)
    (paths.base / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")


@app.command()
def costing(scale: str = typer.Option("demo", help="demo or full"),
            out: Path = typer.Option(None, help="Output root used by `run` (default: the project folder)")) -> None:
    """Rebuild only the full-cost system (L5) on a finished platform: the dbt models tagged
    costing with their tests, the BI export and reports/costing.{md,json}."""
    import json

    from .costing import report_costing
    from .io import RunPaths
    from .pipeline import manifest
    from .platform.dbt_runner import dbt_vars, run_dbt
    from .platform.export_bi import export_bi
    from .platform.lineage import write_lineage

    cfg = load_config()
    paths = RunPaths(Path(out) if out else cfg.root, scale)
    warehouse = paths.platform / "warehouse.duckdb"
    if not warehouse.exists():
        raise typer.BadParameter(f"no warehouse under {paths.platform}; run `hdvc run --scale {scale}` first")
    typer.echo(SYNTHETIC_NOTICE)
    artifacts = paths.platform / "dbt"
    nodes = run_dbt(cfg, warehouse, artifacts, dbt_vars(cfg, scale), ["build", "--select", "tag:costing"], typer.echo)
    typer.echo(f"[{scale}] dbt build (costing): {len(nodes)} nodes pass")
    write_lineage(artifacts, warehouse, paths.platform / "lineage.json")
    export_bi(cfg, warehouse, artifacts / "target" / "manifest.json", paths.base / "bi", typer.echo)
    report_costing(cfg, paths, warehouse, typer.echo)
    man = manifest(paths.base)
    (paths.base / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")


@app.command()
def decide(scale: str = typer.Option("demo", help="demo or full"),
           out: Path = typer.Option(None, help="Output root used by `run` (default: the project folder)")) -> None:
    """Rerun only the decision modules (L6, D1 to D7) on a built warehouse: data/<scale>/decision/
    and reports/decision.{md,json}."""
    import json

    from .decision import run_decision
    from .io import RunPaths
    from .pipeline import manifest

    cfg = load_config()
    paths = RunPaths(Path(out) if out else cfg.root, scale)
    if not (paths.platform / "warehouse.duckdb").exists():
        raise typer.BadParameter(f"no warehouse under {paths.platform}; run `hdvc run --scale {scale}` first")
    typer.echo(SYNTHETIC_NOTICE)
    run_decision(cfg, paths, typer.echo)
    man = manifest(paths.base)
    (paths.base / "manifest.json").write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")


@app.command()
def scenarios(scale: str = typer.Option("full", help="demo or full"),
              out: Path = typer.Option(None, help="Output root used by `run` (default: the project folder)")) -> None:
    """Scenarios (D8): rerun the hospital simulation with changed parameters (config/decision.yaml),
    several seeds each; writes data/<scale>/scenarios/ and reports/scenarios.{md,json}."""
    from .decision import run_scenario_study
    from .io import RunPaths

    cfg = load_config()
    paths = RunPaths(Path(out) if out else cfg.root, scale)
    typer.echo(SYNTHETIC_NOTICE)
    run_scenario_study(cfg, paths, typer.echo)


@app.command("export-web")
def export_web_cmd(scale: str = typer.Option("full", help="demo or full"),
                   out: Path = typer.Option(None, help="Output root used by `run` (default: the project folder)"),
                   dest: Path = typer.Option(None, help="Folder for the JSON files (default: web/data)")) -> None:
    """Write the website's data (web/data/*.json) from a finished run, its decision layer and
    its scenarios (`hdvc run`, `hdvc scenarios`)."""
    import time

    from .export import export_web
    from .io import RunPaths

    cfg = load_config()
    paths = RunPaths(Path(out) if out else cfg.root, scale)
    if not (paths.reports / "scenarios.json").exists():
        raise typer.BadParameter(f"no scenarios under {paths.reports}; run `hdvc scenarios --scale {scale}` first")
    typer.echo(SYNTHETIC_NOTICE)
    t0 = time.time()
    res = export_web(cfg, paths, Path(dest) if dest else None, typer.echo)
    typer.echo(f"[{scale}] website data written in {time.time() - t0:.0f}s: {res['megabytes']:.2f} MB")


@app.command("export-tableau")
def export_tableau_cmd(scale: str = typer.Option("full", help="full only; the demo month has groups with fewer than 10 cases"),
                       out: Path = typer.Option(None, help="Output root used by `run` (default: the project folder)"),
                       dest: Path = typer.Option(None, help="Output folder (default: bi/dashboards)")) -> None:
    """Write the two Tableau workbooks, DRG cost analysis and operations overview, with their data
    (counts, totals and means of groups, no cases) from a finished full run."""
    from .export import export_tableau
    from .io import RunPaths

    if scale != "full":
        raise typer.BadParameter("the dashboards need the full year; in the demo month some groups have fewer than 10 cases")
    cfg = load_config()
    paths = RunPaths(Path(out) if out else cfg.root, scale)
    if not (paths.platform / "warehouse.duckdb").exists():
        raise typer.BadParameter(f"no warehouse under {paths.platform}; run `hdvc run --scale {scale}` first")
    typer.echo(SYNTHETIC_NOTICE)
    export_tableau(cfg, paths, Path(dest) if dest else None, typer.echo)


@app.command("validate-hl7")
def validate_hl7(scale: str = typer.Option("demo", help="demo or full"),
                 workers: int = typer.Option(8, help="Parallel processes"),
                 out: Path = typer.Option(None, help="Output root used by `run` (default: the project folder)")) -> None:
    """Validate every HL7 v2 message of a finished run with hl7apy (STRICT); writes reports/hl7_strict.*."""
    import time

    import pandas as pd

    from .integration.validate import strict_all, strict_markdown
    from .io import RunPaths, read_table, write_json
    from .pipeline import messages_sha256

    cfg = load_config()
    paths = RunPaths(Path(out) if out else cfg.root, scale)
    files = [p for p in sorted((paths.integration / "messages").glob("IF-*.parquet")) if not p.name.startswith("._")]
    if not files:
        raise typer.BadParameter(f"no messages under {paths.integration}; run `hdvc run --scale {scale}` first")
    t0 = time.time()
    msgs = pd.concat([read_table(p) for p in files], ignore_index=True)
    res = strict_all(msgs, workers=workers)
    res["messages_sha256"] = messages_sha256(paths.integration)
    write_json(res, paths.reports / "hl7_strict.json")
    (paths.reports / "hl7_strict.md").write_text(strict_markdown(res, scale), encoding="utf-8")
    typer.echo(f"{res['messages']:,} HL7 v2 messages checked in {time.time() - t0:.0f}s: {res['invalid']} invalid")


@app.command()
def check() -> None:
    """Load and cross-check the configuration."""
    cfg = load_config()
    beds = sum(w.beds for w in cfg.wards.values())
    typer.echo(f"hdvc {__version__}: configuration OK")
    typer.echo(f"  {len(cfg.departments)} departments, {len(cfg.cost_centres)} cost centres, {beds} ward beds")
    typer.echo(f"  {len(cfg.inpatient_groups)} inpatient groups, {len(cfg.daycase_groups)} day-case groups, "
               f"{len(cfg.ed_only_groups)} ED groups, {len(cfg.outpatient_clinics)} clinics")
    typer.echo(f"  {len(cfg.procedures)} procedures, {len(cfg.catalogues['lab_tests'])} lab tests, "
               f"{len(cfg.catalogues['drugs'])} drugs, {len(cfg.catalogues['materials'])} materials")


if __name__ == "__main__":
    app()
