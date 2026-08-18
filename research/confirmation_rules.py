"""Do the confirmation rules everyone recommends actually improve a directional read?

WHY THIS FILE IS IN THE REPO: see the repository README. An article publishes these numbers, and the raw
bars are not redistributed here (see data/README.md) — so `results/confirmation_rules.json` is committed
beside the script. That is what makes the numbers checkable without the data.

⚠️ Run by hand, never in a build. It needs a local bar directory; see data/README.md.

THE QUESTION. /learn/an-ordinary-bar-goes-up-51-percent-of-the-time found something it could not
explain: adding the textbook's context requirement to the engulfing candle made the pattern WORSE,
not better. That was one filter on one pattern. This asks the general version — take a plain
directional read, bolt on each of the confirmation rules that get repeated everywhere, and see
whether any of them earns its place.

    volume    the decision bar trades at least 1.5x its own trailing 20-bar average volume
    trend     the call agrees with where price has been over the last 10 bars
    vwap      up calls only above the session VWAP, down calls only below it
    break     the decision bar closed beyond the previous bar's high (up) or low (down), in the
              direction YOU are calling — "wait for confirmation"
    extended  the decision bar closed beyond the previous bar's extreme in ITS OWN direction,
              whichever way you are calling — "it has gone too far"

⚠️ `break` and `extended` sound like the same rule and are not. `break` is stated relative to your
call, so on a fade read it selects a near-contradictory 1.7% of bars: ones that closed against their
own body yet still beyond the previous bar's extreme. That is worth knowing, but it is not the trade
anyone means by "fade an extended bar" — `extended` is, and being direction-agnostic it mirrors
cleanly between the two reads.

Two base reads, because a filter that only helps one of them is a fact about that read rather than
about the filter:

    follow    call the same direction as the decision bar's body
    fade      call the opposite

── 🔴 THE CONTROL IS THE SAME READ WITHOUT THE FILTER, IN THE SAME STRATUM ───────────────────────
A filter that fires on high-volume bars is not measured against all bars — high-volume bars behave
differently for reasons that have nothing to do with the filter being useful. So each rule is scored
as a treatment: rows where it fires, against rows in the same cell where it does not, with expected
counts summed across strata. The reported number is the DIFFERENCE the filter made, not the hit rate
of the filtered set.

⚠️ THE CALL'S OWN DIRECTION IS PART OF THE STRATUM, and leaving it out was a real bug in the first
run of this script. Price drifts up over this sample, so an up call hits more often than a down call
for reasons no rule deserves credit for. Three of the four rules here are direction-aware — "trade
with the trend", "long above VWAP" — so switching them on changes the up/down mix of the treated
set, and an unstratified comparison hands the drift to the rule. Cells are therefore
symbol × year × hour-of-session × ATR-tercile × call direction.

`research/engulfing_definitions.py` reports both an unconditional and a matched comparison and found
the gap between them small. Only the matched one is computed here; the unconditional version of this
question is not interesting enough to publish.

⚠️ WHAT IS NOT MEASURED HERE. Direction at one fixed horizon, close to close, with no stop, no
target and no position management. A filter that does nothing for direction may still change the
distribution of outcomes in a way that matters to a strategy — that is a different study.

    python research/confirmation_rules.py
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
_ap = argparse.ArgumentParser(description=(__doc__ or "").strip().splitlines()[0])
_ap.add_argument("--bars", default=os.environ.get("BARS_DIR", "data/bars"),
                 help="directory holding <SYMBOL>-clean.parquet 1-minute bars; see data/README.md")
_ap.add_argument("--out", default=None, help="override the output JSON path")
_ARGS, _ = _ap.parse_known_args()
CACHE = Path(_ARGS.bars) if Path(_ARGS.bars).is_absolute() else ROOT / _ARGS.bars

# ⚠️ PINNED, not globbed — same list and same reason as horizon_sweep.py and
# engulfing_definitions.py. The cache is shared and it grows.
UNIVERSE = [
    "AAPL", "AMD", "AMZN", "COIN", "DIA", "GOOGL", "IWM", "JNJ", "KO", "MSFT", "NVDA", "PG",
    "PLTR", "QQQ", "SMH", "SPY", "TSLA", "WMT", "XLE", "XLF", "XLU", "XLV"
]

OUT = Path(_ARGS.out) if _ARGS.out else ROOT / "results" / "confirmation_rules.json"

START, END = "2022-03-07", "2026-06-30"
HORIZON = 3             # 3 x 5-minute bars = 15 minutes, the settlement horizon used throughout
ATR_BARS = 14
VOL_BARS = 20           # trailing window for the average volume the `volume` rule compares against
VOL_MULT = 1.5          # "above average volume" as it is usually stated
TREND_BARS = 10         # lookback the `trend` rule aligns with
SESSION = (570, 959)    # 09:30-15:59 ET, minutes past midnight
ATR_BUCKETS = 3
READS = ("follow", "fade")
RULES = ("volume", "trend", "vwap", "break", "extended")


def load(path: Path) -> pd.DataFrame | None:
    """Cached 1-minute bars → 5-minute buckets aligned to the wall clock. Volume is summed."""
    table = pq.read_table(path)
    cols = {n.lower(): n for n in table.column_names}
    tcol = next(cols[c] for c in ("datetime", "timestamp", "date", "time") if c in cols)
    df = table.to_pandas()
    ts = pd.to_datetime(df[tcol])
    if getattr(ts.dtype, "tz", None) is not None:
        ts = ts.dt.tz_localize(None)
    keep = (ts >= pd.Timestamp(START)) & (ts <= pd.Timestamp(END) + pd.Timedelta(days=1))
    df, ts = df.loc[keep], ts.loc[keep]
    mod = ts.dt.hour * 60 + ts.dt.minute
    keep = (mod >= SESSION[0]) & (mod <= SESSION[1])
    df, ts, mod = df.loc[keep], ts.loc[keep], mod.loc[keep]
    if df.empty or "volume" not in cols:
        return None
    frame = pd.DataFrame({
        "day": ts.dt.normalize().values, "bucket": mod.values // 5,
        "o": df[cols["open"]].to_numpy(float), "h": df[cols["high"]].to_numpy(float),
        "l": df[cols["low"]].to_numpy(float), "c": df[cols["close"]].to_numpy(float),
        "v": df[cols["volume"]].to_numpy(float),
    })
    return (frame.groupby(["day", "bucket"], sort=True)
            .agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"),
                 v=("v", "sum")).reset_index())


def treatment_effect(treated: pd.DataFrame, control_rate: pd.Series) -> dict:
    """Stratified comparison: what the read scored where the rule fired, against what the same read
    scored on non-firing bars in the same cells. Expected counts summed over strata."""
    n = len(treated)
    if n == 0:
        return {"fired": 0}
    hit = treated["hit"].to_numpy(bool)
    p = control_rate.to_numpy(float)
    observed, expected = int(hit.sum()), float(p.sum())
    var = float((p * (1 - p)).sum())
    z = (observed - expected) / (var ** 0.5) if var > 0 else float("nan")
    return {
        "fired": n,
        "observed_pct": round(100 * observed / n, 2),
        "matched_expected_pct": round(100 * expected / n, 2),
        "difference_points": round(100 * (observed - expected) / n, 2),
        "z": round(z, 2),
        "p_value": round(2 * (1 - NormalDist().cdf(abs(z))), 4),
    }


def robustness(joined: pd.DataFrame, seed: int = 20260815, draws: int = 2000) -> dict:
    """Is one (read, rule) result carried by a few symbols, one year, or one part of the session?

    A 1.7%-coverage subset with a large effect is exactly where concentration hides, so the effect is
    re-cut every way it could be an artefact, and given a DAY-CLUSTERED bootstrap interval: 22
    correlated names move together, so resampling rows would produce an interval far too narrow —
    the same argument opening_range.py makes.
    """
    diff = (joined["hit"].to_numpy(float) - joined["cell_rate"].to_numpy(float))

    def cut(by: str) -> dict:
        g = joined.assign(_d=diff).groupby(by, observed=True)["_d"]
        return {str(k): {"n": int(v), "difference_points": round(100 * m, 2)}
                for (k, m), v in zip(g.mean().items(), g.size())}

    rng = np.random.default_rng(seed)
    days = joined["day"].to_numpy()
    uniq = np.unique(days)
    by_day = {d: diff[days == d] for d in uniq}
    means = np.empty(draws)
    for i in range(draws):
        pick = rng.choice(uniq, size=len(uniq), replace=True)
        means[i] = np.concatenate([by_day[d] for d in pick]).mean()
    lo, hi = np.percentile(means, [2.5, 97.5])

    per_symbol = cut("sym")
    worst = sorted(per_symbol.items(), key=lambda kv: kv[1]["difference_points"])
    return {
        "difference_points": round(100 * float(diff.mean()), 2),
        "bootstrap_95_day_clustered": [round(100 * float(lo), 2), round(100 * float(hi), 2)],
        "trading_days": int(len(uniq)),
        "symbols_with_negative_effect": sum(1 for v in per_symbol.values()
                                            if v["difference_points"] < 0),
        "symbols_total": len(per_symbol),
        "strongest_symbol": {worst[0][0]: worst[0][1]},
        "weakest_symbol": {worst[-1][0]: worst[-1][1]},
        "by_year": cut("year"),
        "by_hour": cut("hour"),
    }


def main() -> None:
    if not CACHE.is_dir():
        raise SystemExit(f"No bar directory at {CACHE}. See data/README.md for the input format.")

    rows: list[tuple] = []
    for symbol in UNIVERSE:
        path = CACHE / f"{symbol}-clean.parquet"
        if not path.is_file():
            raise SystemExit(f"{path} missing — the pinned universe is not fully cached.")
        agg = load(path)
        if agg is None:
            raise SystemExit(f"{symbol}: no volume column in the cache — this study needs it.")
        for day, g in agg.groupby("day", sort=True):
            b = g["bucket"].to_numpy()
            o, h, l, c, v = (g[k].to_numpy(float) for k in ("o", "h", "l", "c", "v"))
            n = len(c)
            first = max(ATR_BARS, VOL_BARS, TREND_BARS)
            if n < first + HORIZON + 1:
                continue
            year, day_ord = pd.Timestamp(day).year, pd.Timestamp(day).toordinal()

            prev_c = np.concatenate([[c[0]], c[:-1]])
            tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
            atr = pd.Series(tr).rolling(ATR_BARS).mean().to_numpy() / c
            vol_avg = pd.Series(v).rolling(VOL_BARS).mean().to_numpy()
            # Session VWAP, cumulative from the open — the intraday one, not a rolling window.
            tp = (h + l + c) / 3
            cum_v = np.cumsum(v)
            vwap = np.where(cum_v > 0, np.cumsum(tp * v) / np.where(cum_v > 0, cum_v, 1), np.nan)

            for i in range(first, n - HORIZON):
                lo = i - first
                if b[i + HORIZON] - b[lo] != i + HORIZON - lo:      # gap-free through the window
                    continue
                a, va = atr[i], vol_avg[i]
                if not np.isfinite(a) or a <= 0 or not np.isfinite(va) or va <= 0:
                    continue
                if c[i] == o[i]:            # no body, so "follow the bar" has no direction
                    continue
                rows.append((
                    symbol, day_ord, i, int(b[i] // 12), year, float(a),
                    bool(c[i + HORIZON] >= c[i]),          # outcome: higher 15 minutes later
                    bool(c[i] > o[i]),                     # the decision bar's direction
                    float(v[i] / va),                      # volume vs its own trailing average
                    bool(c[i] > c[i - TREND_BARS]),        # where price has been
                    bool(np.isfinite(vwap[i]) and c[i] > vwap[i]),
                    bool(c[i] > h[i - 1]), bool(c[i] < l[i - 1]),
                ))

    d = pd.DataFrame(rows, columns=[
        "sym", "day", "bar", "hour", "year", "atr", "up", "up_bar",
        "vol_ratio", "trend_up", "above_vwap", "broke_high", "broke_low",
    ])
    if d.empty:
        raise SystemExit("No decision points — check the cache and the date range.")

    # Volatility terciles WITHIN each symbol: a quiet hour for TSLA is a loud one for KO.
    d["atrq"] = (d.groupby("sym")["atr"]
                 .transform(lambda s: pd.qcut(s, ATR_BUCKETS, labels=False, duplicates="drop"))
                 .fillna(-1).astype(int))
    cell_cols = ["sym", "year", "hour", "atrq"]

    out = {
        "method": {
            "bars": "cached 1-minute bars bucketed to 5 minutes on the wall clock, volume summed, "
                    "regular session only",
            "horizon": "15 minutes (3 bars), close to close — the settlement horizon used throughout",
            "reads": {"follow": "call the same direction as the decision bar's body",
                      "fade": "call the opposite"},
            "rules": {
                "volume": f"decision bar volume >= {VOL_MULT}x its trailing {VOL_BARS}-bar average",
                "trend": f"the call agrees with close vs {TREND_BARS} bars ago",
                "vwap": "up calls only above the session VWAP, down calls only below",
                "break": "the decision bar closed beyond the previous bar's high (up) or low "
                         "(down), in the direction being called",
                "extended": "the decision bar closed beyond the previous bar's extreme in its own "
                            "direction, regardless of which way the read calls",
            },
            "comparison": f"stratified treatment effect: firing rows against non-firing rows in the "
                          f"same {' × '.join(cell_cols)} × call-direction cell, expected counts "
                          f"summed over strata",
            "not_measured": "no stop, no target, no position management; direction only",
        },
        "universe": {"symbols": int(d["sym"].nunique()), "range": [START, END],
                     "decision_points": int(len(d)),
                     "cells": int(d.groupby(cell_cols, observed=True).ngroups),
                     "cells_note": "doubled once call direction joins the cell key"},
        "unconditional": {
            "up_share_pct": round(100 * float(d["up"].mean()), 2),
        },
        "reads": {},
    }

    up_bar = d["up_bar"].to_numpy(bool)
    up = d["up"].to_numpy(bool)

    for read in READS:
        call_up = up_bar if read == "follow" else ~up_bar
        d["hit"] = np.where(call_up, up, ~up)
        d["call_up"] = call_up
        read_cells = cell_cols + ["call_up"]

        # Each rule as a boolean over the same rows. `trend`, `vwap` and `break` are direction-aware,
        # so they depend on which way this read is calling — that is the rule as it is usually
        # stated ("trade with the trend", "long above VWAP"), not a simplification.
        fires = {
            "volume": d["vol_ratio"].to_numpy(float) >= VOL_MULT,
            "trend": call_up == d["trend_up"].to_numpy(bool),
            "vwap": call_up == d["above_vwap"].to_numpy(bool),
            "break": np.where(call_up, d["broke_high"].to_numpy(bool), d["broke_low"].to_numpy(bool)),
            "extended": np.where(up_bar, d["broke_high"].to_numpy(bool), d["broke_low"].to_numpy(bool)),
        }

        entry = {"unfiltered_hit_pct": round(100 * float(d["hit"].mean()), 2), "rules": {}}
        for rule in RULES:
            f = fires[rule]
            treated, control = d.loc[f], d.loc[~f]
            if treated.empty or control.empty:
                entry["rules"][rule] = {"fired": int(f.sum())}
                continue
            rate = control.groupby(read_cells, observed=True)["hit"].mean().rename("cell_rate")
            joined = treated.join(rate, on=read_cells)
            ok = joined["cell_rate"].notna()
            res = treatment_effect(joined.loc[ok], joined.loc[ok, "cell_rate"])
            res["coverage_pct"] = round(100 * float(f.mean()), 2)
            res["unmatchable"] = int((~ok).sum())
            # Only the one result large enough to matter gets the full robustness treatment; the
            # others are half-point effects whose concentration is not the interesting question.
            if (read, rule) == ("fade", "break"):
                res["robustness"] = robustness(joined.loc[ok])
            entry["rules"][rule] = res
        out["reads"][read] = entry

    d.drop(columns=["hit", "call_up"], inplace=True)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
