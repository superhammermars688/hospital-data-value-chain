"""D3 Forecasting: how many emergency patients will come in the next four weeks?

Two daily series from the data platform: emergency department visits and emergency
inpatient admissions (stays that began in the ED). Three forecasters are compared on the
same rolling origins (Hyndman and Athanasopoulos, 2021, ch. 5.10): at each origin the
model is fitted on all days before it and forecasts the next `horizon` days.

    seasonal naive  the same weekday one week earlier; the yardstick of MASE
    SARIMAX         seasonal ARIMA on the weekly cycle with regressors for the yearly
                    cycle (one Fourier pair: there is only a little over a year of data)
                    and public holidays (dynamic harmonic regression, Hyndman and
                    Athanasopoulos, 2021, ch. 10.5); orders chosen once by AIC on the
                    first training window; 80% and 95% prediction intervals
    TCN             temporal convolutional network (Bai, Kolter and Koltun, 2018):
                    dilated causal convolutions over the last `lookback` days with
                    residual blocks; the calendar of the forecast days enters the
                    output layer; trained with the L1 loss; mean of a few seeds; run
                    single-threaded and deterministic, so results repeat exactly

Errors: MAE, RMSE, MASE (Hyndman and Koehler, 2006, scaled by the in-sample MAE of the
weekly seasonal naive forecast), bias, the error of the four-week total, and the
coverage of the SARIMAX intervals.
"""

from __future__ import annotations

import warnings

import duckdb
import numpy as np
import pandas as pd

from ..config import Config


def series(con: duckdb.DuckDBPyConnection, start, end) -> pd.DataFrame:
    """Daily counts with the calendar: date, ed_visits, emergency_admissions, holiday."""
    cal = con.execute("""select date, is_public_holiday from marts.dim_date
                         where date >= ? and date < ? order by date""", [start, end]).df()
    ed = con.execute("""select admit_date as date, count(*) as n from marts.fct_encounter
                        where encounter_class = 'emergency' group by 1 order by 1""").df()
    adm = con.execute("""select admit_date as date, count(*) as n from marts.fct_encounter
                         where encounter_class = 'inpatient' and ed_encounter_key is not null
                         group by 1 order by 1""").df()
    d = cal.rename(columns={"is_public_holiday": "holiday"})
    d["date"] = pd.to_datetime(d["date"])
    for name, s in (("ed_visits", ed), ("emergency_admissions", adm)):
        s["date"] = pd.to_datetime(s["date"])
        d = d.merge(s.rename(columns={"n": name}), on="date", how="left")
    return d.fillna({"ed_visits": 0, "emergency_admissions": 0}).astype(
        {"ed_visits": float, "emergency_admissions": float, "holiday": float})


def calendar(dates: pd.Series) -> np.ndarray:
    """Calendar features: weekday and yearly cycle (sine, cosine)."""
    dow = dates.dt.day_of_week.to_numpy()
    doy = dates.dt.day_of_year.to_numpy()
    return np.column_stack([np.sin(2 * np.pi * dow / 7), np.cos(2 * np.pi * dow / 7),
                            np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)])


def seasonal_naive(y: np.ndarray, h: int, m: int = 7) -> np.ndarray:
    last = y[-m:]
    return np.array([last[i % m] for i in range(h)])


def _exog(d: pd.DataFrame) -> np.ndarray:
    return np.column_stack([calendar(d["date"])[:, 2:], d["holiday"].to_numpy()])


def sarimax_select(y: np.ndarray, X: np.ndarray, candidates: list) -> tuple:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    best = None
    for order, seasonal in candidates:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fit = SARIMAX(y, exog=X, order=tuple(order), seasonal_order=(*seasonal, 7), trend="n").fit(disp=False)
        if best is None or fit.aic < best[0]:
            best = (fit.aic, tuple(order), tuple(seasonal))
    return best[1], best[2]


def sarimax_forecast(y, X, Xf, order, seasonal) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = SARIMAX(y, exog=X, order=order, seasonal_order=(*seasonal, 7), trend="n").fit(disp=False)
        f = fit.get_forecast(len(Xf), exog=Xf)
    mean = f.predicted_mean
    return mean, f.conf_int(alpha=0.2), f.conf_int(alpha=0.05)


def tcn_job(d_train: pd.DataFrame, col: str, d_future: pd.DataFrame, tcfg: dict) -> dict:
    """Training windows and the forecast input for the TCN (one series, one origin)."""
    L, h = int(tcfg["lookback"]), len(d_future)
    y = d_train[col].to_numpy()
    mu, sd = float(y.mean()), float(y.std())
    feats = np.column_stack([(y - mu) / sd, calendar(d_train["date"]), d_train["holiday"].to_numpy()])
    cal = np.column_stack([calendar(d_train["date"]), d_train["holiday"].to_numpy()])
    fut = np.column_stack([calendar(d_future["date"]), d_future["holiday"].to_numpy()])
    starts = range(L, len(y) - h + 1)
    return {"X": np.stack([feats[t - L:t].T for t in starts]).astype(np.float32),     # N x C x L
            "F": np.stack([cal[t:t + h].ravel() for t in starts]).astype(np.float32),  # known calendar ahead
            "Y": np.stack([(y[t:t + h] - mu) / sd for t in starts]).astype(np.float32),
            "x_last": feats[-L:].T[None].astype(np.float32), "f_last": fut.ravel()[None].astype(np.float32),
            "mu": mu, "sd": sd, "h": h, "cfg": tcfg}


def tcn_train(job: dict, seed: int) -> np.ndarray:
    """Train one TCN (one seed, one thread, deterministic) and return its forecast."""
    import torch
    from torch import nn

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    tcfg, h = job["cfg"], job["h"]
    n_feat, n_fut = job["X"].shape[1], job["F"].shape[1] // h

    class Block(nn.Module):
        def __init__(self, cin, cout, k, dil):
            super().__init__()
            self.pad = (k - 1) * dil
            self.c1 = nn.Conv1d(cin, cout, k, dilation=dil)
            self.c2 = nn.Conv1d(cout, cout, k, dilation=dil)
            self.skip = nn.Conv1d(cin, cout, 1) if cin != cout else nn.Identity()

        def forward(self, x):
            z = torch.relu(self.c1(nn.functional.pad(x, (self.pad, 0))))
            z = torch.relu(self.c2(nn.functional.pad(z, (self.pad, 0))))
            return torch.relu(z + self.skip(x))

    class TCN(nn.Module):
        def __init__(self):
            super().__init__()
            ch, k = int(tcfg["channels"]), int(tcfg["kernel"])
            layers, cin = [], n_feat
            for dil in tcfg["dilations"]:
                layers.append(Block(cin, ch, k, int(dil)))
                cin = ch
            self.body = nn.Sequential(*layers)
            self.head = nn.Sequential(nn.Linear(ch + h * n_fut, 64), nn.ReLU(), nn.Linear(64, h))

        def forward(self, x, f):
            return self.head(torch.cat([self.body(x)[:, :, -1], f], dim=1))

    torch.manual_seed(int(seed))
    net = TCN()
    opt = torch.optim.Adam(net.parameters(), lr=float(tcfg["learning_rate"]), weight_decay=float(tcfg["weight_decay"]))
    X, F, Y = (torch.from_numpy(job[k]) for k in ("X", "F", "Y"))
    for _ in range(int(tcfg["epochs"])):
        opt.zero_grad()
        loss = torch.mean(torch.abs(net(X, F) - Y))
        loss.backward()
        opt.step()
    with torch.no_grad():
        out = net(torch.from_numpy(job["x_last"]), torch.from_numpy(job["f_last"])).numpy()[0]
    return out * job["sd"] + job["mu"]


def _tcn_task(args: tuple) -> np.ndarray:
    job, seed = args
    return tcn_train(job, seed)


def tcn_forecasts(jobs: list[dict], seeds: list[int], workers: int) -> list[np.ndarray]:
    """Mean forecast over the seeds for every job; the trainings run in parallel processes,
    each single-threaded, so the result does not depend on the scheduling."""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor

    tasks = [(job, int(s)) for job in jobs for s in seeds]
    with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn")) as ex:
        out = list(ex.map(_tcn_task, tasks))
    n = len(seeds)
    return [np.mean(out[i * n:(i + 1) * n], axis=0) for i in range(len(jobs))]


def _scores(y, f, scale) -> dict:
    e = f - y
    return {"mae": float(np.mean(np.abs(e))), "rmse": float(np.sqrt(np.mean(e ** 2))),
            "mase": float(np.mean(np.abs(e)) / scale), "bias": float(np.mean(e)),
            "total_error": float((f.sum() - y.sum()) / y.sum())}


def run(cfg: Config, con: duckdb.DuckDBPyConnection, scale: str, log=print) -> tuple[dict, dict[str, pd.DataFrame]]:
    fc = cfg.decision["forecast"]
    period = cfg.simulation["scales"][scale]
    d = series(con, period["start"], period["analysis_end"])
    h, folds = int(fc["horizon_days"]), int(fc["origins"])
    need = int(fc["min_training_days"]) + h * folds
    if len(d) < need:
        return {"skipped": f"{len(d)} days of data; the rolling-origin evaluation needs {need} "
                           f"({fc['min_training_days']} for training and {folds} x {h} for testing); "
                           "run the full scale"}, {}
    log(f"    D3: SARIMAX and TCN against the seasonal naive forecast, {folds} rolling origins")
    origins = [len(d) - h * (folds - k) for k in range(folds)]
    rows, fcs, specs, jobs = [], [], {}, []
    for col in fc["series"]:
        first = d.iloc[:origins[0]]
        order, seasonal = sarimax_select(first[col].to_numpy(), _exog(first), fc["sarimax_candidates"])
        specs[col] = {"order": list(order), "seasonal_order": [*seasonal, 7]}
        for k, o in enumerate(origins):
            tr, te = d.iloc[:o], d.iloc[o:o + h]
            y, yt = tr[col].to_numpy(), te[col].to_numpy()
            scale_ = float(np.mean(np.abs(y[7:] - y[:-7])))
            sn = seasonal_naive(y, h)
            sm, i80, i95 = sarimax_forecast(y, _exog(tr), _exog(te), order, seasonal)
            rows.append({"series": col, "origin": te["date"].iloc[0], "fold": k + 1, "model": "seasonal naive",
                         **_scores(yt, sn, scale_)})
            rows.append({"series": col, "origin": te["date"].iloc[0], "fold": k + 1, "model": "SARIMAX",
                         **_scores(yt, sm, scale_),
                         "coverage_80": float(np.mean((yt >= i80[:, 0]) & (yt <= i80[:, 1]))),
                         "coverage_95": float(np.mean((yt >= i95[:, 0]) & (yt <= i95[:, 1])))})
            jobs.append((col, k, te, yt, scale_, tcn_job(tr, col, te, fc["tcn"])))
            fcs.append(pd.DataFrame({"series": col, "fold": k + 1, "date": te["date"].to_numpy(), "actual": yt,
                                     "seasonal_naive": sn, "sarimax": sm, "sarimax_lo80": i80[:, 0],
                                     "sarimax_hi80": i80[:, 1], "sarimax_lo95": i95[:, 0],
                                     "sarimax_hi95": i95[:, 1]}))
    preds = tcn_forecasts([j[-1] for j in jobs], fc["tcn"]["seeds"], int(fc["tcn"]["workers"]))
    for (col, k, te, yt, scale_, _), tc, f in zip(jobs, preds, fcs, strict=True):
        rows.append({"series": col, "origin": te["date"].iloc[0], "fold": k + 1, "model": "TCN",
                     **_scores(yt, tc, scale_)})
        f["tcn"] = tc
    order_ = {"seasonal naive": 0, "SARIMAX": 1, "TCN": 2}
    ev = pd.DataFrame(rows)
    ev = ev.sort_values(["series", "fold", "model"], key=lambda c: c.map(order_) if c.name == "model" else c,
                        kind="stable").reset_index(drop=True)
    summary = (ev.groupby(["series", "model"], sort=False)
               .agg(mae=("mae", "mean"), rmse=("rmse", "mean"), mase=("mase", "mean"), bias=("bias", "mean"),
                    total_error_abs=("total_error", lambda s: float(np.mean(np.abs(s)))),
                    coverage_80=("coverage_80", "mean"), coverage_95=("coverage_95", "mean"))
               .reset_index())
    best = {s: g.sort_values("mase").iloc[0]["model"] for s, g in summary.groupby("series", sort=False)}
    res = {"series": fc["series"], "horizon_days": h, "origins": [str(d["date"].iloc[o].date()) for o in origins],
           "training_from": str(d["date"].iloc[0].date()), "sarimax": specs,
           "summary": summary.to_dict(orient="records"), "best_by_mase": best}
    return res, {"forecast_evaluation": ev, "forecast_backtest": pd.concat(fcs, ignore_index=True),
                 "forecast_summary": summary}
