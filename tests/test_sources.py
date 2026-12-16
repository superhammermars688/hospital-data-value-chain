"""Contracts of the source-system emulators."""

import pandas as pd

from hdvc.sources import _wall_clock
from hdvc.sources.base import luhn_valid
from hdvc.timeutil import to_utc, wall_clock


def test_sources_hold_no_truth_keys(demo):
    _, sources, _ = demo
    for system, tables in sources.items():
        for name, df in tables.items():
            assert "person_id" not in df.columns and "encounter_id" not in df.columns, (system, name)


def test_mrns_carry_valid_check_digits(demo):
    _, sources, _ = demo
    assert sources["pas"]["patients"]["mrn"].map(luhn_valid).all()


def test_clock_conventions(demo):
    truth, sources, _ = demo
    spec = sources["lis"]["specimens"].dropna(subset=["placer_order_no"]).drop_duplicates("placer_order_no").iloc[:200]
    lab = truth.tables["lab_results"].groupby("order_id")["collected_at"].first()
    cpoe = sources["cpoe"]["orders"]
    # Winter months: local time (CET) is UTC + 1 hour.
    ordered = cpoe.set_index("placer_order_no").loc[spec["placer_order_no"], "ordered_dt"]
    delta = (spec["collected_utc"].to_numpy() - ordered.to_numpy()) / pd.Timedelta(minutes=1)
    assert (delta < 0).mean() > 0.5          # UTC clock reads one hour behind local order times
    assert sources["ris"]["exams"]["exam_start"].str.endswith("+01:00").all()
    del lab


def test_local_clocks_skip_the_summer_time_gap():
    tz = "Europe/Brussels"
    # The simulation clock ignores summer time; a source clock does not show 02:00-02:59
    # on the last Sunday of March, and agrees with to_utc on the instant.
    sim = pd.Series(pd.to_datetime(["2025-03-30 01:59:00", "2025-03-30 02:30:40", "2025-03-30 03:11:00",
                                    "2025-10-26 02:30:00", None]))
    shown = wall_clock(sim, tz)
    assert shown.tolist()[:4] == [pd.Timestamp("2025-03-30 01:59:00"), pd.Timestamp("2025-03-30 03:00:00"),
                                  pd.Timestamp("2025-03-30 03:11:00"), pd.Timestamp("2025-10-26 02:30:00")]
    assert pd.isna(shown.iloc[4])
    assert to_utc(shown, tz).equals(to_utc(sim, tz))
    assert to_utc(shown, tz).dropna().is_monotonic_increasing
    tables = {"t": pd.DataFrame({"event_dt": sim, "sent_utc": sim})}
    _wall_clock(tables, tz)
    assert tables["t"]["event_dt"].equals(shown)
    assert tables["t"]["sent_utc"].equals(sim)          # UTC columns are left alone


def test_defect_log_matches_records(demo):
    _, sources, defects = demo
    n = defects.groupby(["system", "defect_type"]).size()
    assert n[("lis", "unlinked_patient")] == sources["lis"]["lab_patients"]["mrn"].isna().sum()
    assert n[("theatre", "missing_incision_time")] == sources["theatre"]["or_cases"]["incision_dt"].isna().sum()
    dup = sources["pas"]["patients"]["mrn"].isin(defects.loc[defects["defect_type"] == "duplicate_patient", "record_key"])
    assert dup.sum() == n[("pas", "duplicate_patient")]


def test_ledger_personnel_equals_payroll(demo):
    _, sources, _ = demo
    gl = sources["erp"]["gl_entries"]
    pay = sources["hr"]["payroll"]
    periods = set(pay["period"])
    gl_pay = gl[(gl["doc_type"] == "PAY") & gl["period"].isin(periods)]["amount"].sum()
    assert abs(gl_pay - (pay["gross_pay"] + pay["employer_social"]).sum()) < 1.0


def test_rejected_claims_are_ungroupable(demo):
    _, sources, defects = demo
    claims = sources["coding"]["claims"]
    assert (claims.loc[claims["status"] == "rejected", "drg"] == "S9999Z").all()
    assert (claims["status"] == "rejected").sum() <= (defects["defect_type"] == "missing_principal_dx").sum()


def test_office_work_happens_in_office_hours(cfg, demo):
    """Letters and outpatient reports are signed in office hours; coding and claims on working days."""
    from hdvc.world.calendar import WorkCalendar

    _, sources, _ = demo
    cal = WorkCalendar.from_config(cfg.simulation)
    h0, h1 = cfg.simulation["times"]["letter_signing_hours"]
    signed = sources["epr"]["discharge_letters"]["signed_dt"].dropna()
    hour = signed.dt.hour + signed.dt.minute / 60
    assert ((hour >= h0) & (hour < h1)).all()
    assert signed.dt.normalize().map(cal.is_working_day).all()
    for table, col in (("coded_cases", "coded_dt"), ("claims", "claim_dt")):
        assert sources["coding"][table][col].map(cal.is_working_day).all()
