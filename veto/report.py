"""Turn a backtest result into the numbers a judge asks for."""
import json
import os

import numpy as np
import pandas as pd


def monthly_returns(equity: pd.Series) -> pd.DataFrame:
    """Calendar-month returns from a daily equity curve."""
    if equity.empty:
        return pd.DataFrame(columns=["month", "return_pct"])
    m = equity.resample("ME").last()
    first = equity.iloc[0]
    out = []
    prev = first
    for ts, val in m.items():
        out.append({"month": ts.strftime("%Y-%m"), "return_pct": round((val / prev - 1) * 100, 2)})
        prev = val
    return pd.DataFrame(out)


def drawdown_series(equity: pd.Series) -> pd.Series:
    peak = equity.cummax()
    return (equity / peak - 1.0) * 100.0


def metrics(res: dict) -> dict:
    eq = res["equity"]
    tr = res["trades"]
    n = len(tr)
    ret = (eq.iloc[-1] / eq.iloc[0] - 1.0) * 100.0
    days = max((eq.index[-1] - eq.index[0]).days, 1)
    cagr = ((eq.iloc[-1] / eq.iloc[0]) ** (365.25 / days) - 1.0) * 100.0
    dd = drawdown_series(eq)
    daily = eq.pct_change().dropna()
    sharpe = float(daily.mean() / daily.std() * np.sqrt(252)) if len(daily) > 2 and daily.std() > 0 else 0.0

    wins = tr[tr["net_pnl"] > 0] if n else tr
    losses = tr[tr["net_pnl"] <= 0] if n else tr
    gross_win = float(wins["net_pnl"].sum()) if n else 0.0
    gross_loss = float(abs(losses["net_pnl"].sum())) if n else 0.0
    gross_pnl = float(tr["gross_pnl"].sum()) if n else 0.0
    costs = float(tr["costs"].sum()) if n else 0.0
    monthly = monthly_returns(eq)

    def _concurrent(df):
        if df is None or len(df) == 0:
            return 0
        events = []
        for _, row in df.iterrows():
            events.append((row["entry_date"], 1))
            events.append((row["exit_date"], -1))
        events.sort()
        cur = best = 0
        for _, step in events:
            cur += step
            best = max(best, cur)
        return best

    worst = None
    best_trade = None
    if n:
        eq_by_date = {r["date"]: r["equity"] for r in res["equity_rows"]}
        wi = tr["return_pct"].idxmin()
        bi = tr["return_pct"].idxmax()
        entry_eq = eq_by_date.get(pd.Timestamp(tr.loc[wi, "entry_date"]), res["initial"])
        worst = {"symbol": tr.loc[wi, "symbol"],
                 "return_pct": round(float(tr.loc[wi, "return_pct"]), 2),
                 "equity_pct": round(float(tr.loc[wi, "net_pnl"]) / entry_eq * 100, 2),
                 "date": str(tr.loc[wi, "entry_date"])}
        best_trade = {"symbol": tr.loc[bi, "symbol"], "return_pct": round(float(tr.loc[bi, "return_pct"]), 2)}
    peak_exposure = max((r["exposure_pct"] for r in res["equity_rows"]), default=0.0)

    # Worst single session: the one risk question every reviewer asks.
    daily_ret = eq.pct_change() * 100.0
    if daily_ret.notna().any():
        wd = daily_ret.idxmin()
        worst_day = {"date": str(pd.Timestamp(wd).date()),
                     "pct": round(float(daily_ret.loc[wd]), 2),
                     "rupees": round(float(eq.loc[wd] - eq.shift(1).loc[wd]), 2)}
    else:
        worst_day = None

    return {
        "label": res["label"],
        "window": [res["start"], res["end"]],
        "attention_gate": res["attention_enabled"],
        "initial_equity": round(res["initial"], 2),
        "final_equity": round(res["final"], 2),
        "total_return_pct": round(ret, 2),
        "cagr_pct": round(cagr, 2),
        "max_drawdown_pct": round(float(dd.min()), 2),
        "worst_day": worst_day,
        "sharpe": round(sharpe, 2),
        "win_rate_pct": round(100.0 * len(wins) / n, 1) if n else 0.0,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
        "avg_win_pct": round(float(wins["return_pct"].mean()), 2) if len(wins) else 0.0,
        "avg_loss_pct": round(float(losses["return_pct"].mean()), 2) if len(losses) else 0.0,
        "trades": n,
        "candidates": res["candidates"],
        "declined": res["declined"],
        "taken": res["taken"],
        "capacity_declines": res["capacity_declines"],
        "decline_rate_pct": round(100.0 * res["declined"] / res["candidates"], 1)
        if res["candidates"] else 0.0,
        "veto_counts": res["veto_counts"],
        "exposure_avg_pct": round(res["exposure_avg_pct"], 1),
        "exposure_peak_pct": round(peak_exposure, 1),
        "max_concurrent": _concurrent(tr),
        "worst_trade": worst,
        "best_trade": best_trade,
        "gross_pnl": round(gross_pnl, 2),
        "total_costs": round(costs, 2),
        "cost_pct_of_gross": round(100.0 * costs / gross_pnl, 1) if gross_pnl > 0 else None,
        "halts": [e for e in res["events"]],
        "best_month_pct": round(float(monthly["return_pct"].max()), 2) if len(monthly) else 0.0,
        "worst_month_pct": round(float(monthly["return_pct"].min()), 2) if len(monthly) else 0.0,
        "months_positive": int((monthly["return_pct"] > 0).sum()) if len(monthly) else 0,
        "months_total": int(len(monthly)),
        "benchmark_return_pct": (
            round(float((res["benchmark"].iloc[-1] / res["benchmark"].iloc[0] - 1) * 100), 2)
            if res.get("benchmark") is not None and len(res["benchmark"]) else None),
    }


def write_outputs(results: dict, out_dir: str = "outputs") -> dict:
    """results: {"in_sample": res, "out_of_sample": res, ...} -> files on disk."""
    os.makedirs(out_dir, exist_ok=True)
    payload = {}
    for key, res in results.items():
        m = metrics(res)
        payload[key] = m
        res["trades"].to_csv(os.path.join(out_dir, f"trades_{key}.csv"), index=False)
        monthly_returns(res["equity"]).to_csv(
            os.path.join(out_dir, f"monthly_returns_{key}.csv"), index=False)
        eq = res["equity"]
        frame = pd.DataFrame({
            "date": eq.index,
            "equity": eq.values,
            "drawdown_pct": drawdown_series(eq).values,
        })
        if res.get("benchmark") is not None and len(res["benchmark"]):
            frame["benchmark"] = res["benchmark"].reindex(eq.index).values
        frame.to_csv(os.path.join(out_dir, f"equity_{key}.csv"), index=False)
        pd.DataFrame(
            [{"gate": k, "vetoes": v} for k, v in m["veto_counts"].items()],
            columns=["gate", "vetoes"],
        ).sort_values("vetoes", ascending=False).to_csv(
            os.path.join(out_dir, f"veto_counts_{key}.csv"), index=False)
    with open(os.path.join(out_dir, "metrics.json"), "w") as fh:
        json.dump(payload, fh, indent=2)
    return payload
