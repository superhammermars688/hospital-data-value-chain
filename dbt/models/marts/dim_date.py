"""Date dimension: one row per local calendar day from the start of the simulation to the
extract, with the working calendar of the fictional state (public holidays)."""


def model(dbt, session):
    dbt.config(materialized="table")
    import os

    import pandas as pd

    from hdvc.config import load_config
    from hdvc.world.calendar import WorkCalendar

    cfg = load_config(os.environ["HDVC_ROOT"])
    cal = WorkCalendar.from_config(cfg.simulation)
    start = pd.Timestamp(dbt.config.get("date_start"))
    a0, a1 = pd.Timestamp(dbt.config.get("analysis_start")), pd.Timestamp(dbt.config.get("analysis_end"))
    extract = pd.Timestamp(dbt.config.get("extract_utc")).tz_localize("UTC").tz_convert(dbt.config.get("timezone"))
    days = pd.date_range(start, extract.tz_localize(None).normalize() - pd.Timedelta(days=1), freq="D")
    iso = days.isocalendar()
    out = pd.DataFrame({
        "date": days.date,
        "year": days.year,
        "quarter": [f"{d.year}-Q{d.quarter}" for d in days],
        "month": days.to_period("M").to_timestamp().date,
        "month_label": days.strftime("%Y-%m"),
        "month_name": days.strftime("%B"),
        "iso_year": iso["year"].to_numpy(),
        "iso_week": iso["week"].to_numpy(),
        "day_of_week": days.day_of_week + 1,
        "weekday_name": days.strftime("%A"),
        "is_weekend": days.day_of_week >= 5,
        "is_public_holiday": [d in cal.holidays for d in days],
        "is_working_day": [cal.is_working_day(d) for d in days],
        "in_analysis_period": (days >= a0) & (days < a1),
    })
    return out
