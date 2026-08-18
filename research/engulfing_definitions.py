"""Four definitions of an engulfing candle, measured against the same bars.

WHY THIS FILE IS IN THE REPO: see the repository README. An article publishes these numbers, and the raw
bars are not redistributed here (see data/README.md) — so `results/engulfing_definitions.json` is committed
beside the script. That is what makes the numbers checkable without the data.

⚠️ Run by hand, never in a build. It needs a local bar directory; see data/README.md.

THE QUESTION. "Does the engulfing candle work?" is unanswerable as posed, because the pattern has no
single definition. Published descriptions disagree on at least three axes: whether the bodies or the
whole ranges must engulf, whether the boundary counts as engulfing or must be strictly exceeded, and
whether prior context is part of the pattern or merely advice around it. Each choice is defensible.
Each produces a DIFFERENT SET OF BARS. So this measures four common readings on identical data:

    body      bodies engulf, boundary allowed to touch (the most widely reproduced wording)
    strict    bodies engulf, boundary must be strictly exceeded
    range     the whole bar engulfs the whole prior bar, wicks included
    context   `body`, plus the textbook requirement that it arrive after a move the other way

Both directions are measured. A bullish signal "resolves" when price is higher 15 minutes later; a
bearish one when price is lower. The 15-minute horizon and the 5-minute buckets match the app this data was collected for, so
the numbers speak to the same task the app asks about — see
/learn/why-the-next-15-minutes-and-not-the-next-5-or-the-next-120.

── 🔴 THE NULL HYPOTHESIS IS AN UNSELECTED BAR, NEVER A COIN ─────────────────────────────────────
Over this universe an ordinary 5-minute bar is followed by a higher close 15 minutes later slightly
MORE than half the time. A rule scoring 51% "up" is therefore behind an average bar — but a z-test
against 50% calls it significant and positive. The first version of this script made exactly that
mistake. Two baselines are reported and both are computed here:

  unconditional   the plain rate over every decision point in scope. Cheap, and enough to kill the
                  "51% beats a coin" claim, but not a controlled counterfactual: pattern bars may
                  cluster in symbols, years, times of day or volatility regimes that drift
                  differently from the average.
  matched         for each pattern occurrence, the rate among NON-pattern bars in the same
                  symbol × year × hour-of-day × ATR-tercile cell. Expected counts are summed over
                  occurrences and compared with what happened, so the comparison is within strata
                  rather than across them. ⚠️ THIS IS THE ONE AN ARTICLE MAY DRAW A CONCLUSION FROM.

⚠️ WHAT IS NOT MEASURED HERE. A directional test at one fixed horizon with no stop, no target and no
position management. It is not a test of a trading strategy that uses the pattern, and a null result
here is not evidence that no such strategy exists.

    python research/engulfing_definitions.py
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

# ⚠️ PINNED, not globbed — same list and same reason as horizon_sweep.py. The cache is shared and it
# grows; a glob would silently redefine the measurement. To measure a wider universe, write a new
# list and a new output file rather than editing this one.
UNIVERSE = [
    "AAPL", "AMD", "AMZN", "COIN", "DIA", "GOOGL", "IWM", "JNJ", "KO", "MSFT", "NVDA", "PG",
    "PLTR", "QQQ", "SMH", "SPY", "TSLA", "WMT", "XLE", "XLF", "XLU", "XLV"
]

OUT = Path(_ARGS.out) if _ARGS.out else ROOT / "results" / "engulfing_definitions.json"

START, END = "2022-03-07", "2026-06-30"
HORIZON = 3             # 3 x 5-minute bars = 15 minutes, the settlement horizon used throughout
ATR_BARS = 14
LOOKBACK = 5            # bars of prior move the `context` definition requires
SESSION = (570, 959)    # 09:30-15:59 ET, minutes past midnight
ATR_BUCKETS = 3         # volatility terciles, computed within each symbol
DEFS = ("body", "strict", "range", "context")


def load(path: Path) -> pd.DataFrame | None:
    """Cached 1-minute bars → 5-minute buckets aligned to the wall clock. Same as horizon_sweep."""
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
    if df.empty:
        return None
    frame = pd.DataFrame({
        "day": ts.dt.normalize().values, "bucket": mod.values // 5,
        "o": df[cols["open"]].to_numpy(float), "h": df[cols["high"]].to_numpy(float),
        "l": df[cols["low"]].to_numpy(float), "c": df[cols["close"]].to_numpy(float),
    })
    return (frame.groupby(["day", "bucket"], sort=True)
            .agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last")).reset_index())


def z_test(k: int, n: int, p0: float) -> dict:
    """Two-sided test of a proportion against a fixed p0. Normal approximation is ample at these n."""
    if n == 0:
        return {"share_pct": None, "z": None, "p_value": None}
    p = k / n
    z = (p - p0) / ((p0 * (1 - p0) / n) ** 0.5)
    return {"share_pct": round(100 * p, 2), "z": round(z, 2),
            "p_value": round(2 * (1 - NormalDist().cdf(abs(z))), 4)}


def matched(pattern: pd.DataFrame, rate: pd.Series, want_up: bool) -> dict:
    """Compare a set of pattern bars with the non-pattern bars in the same strata.

    `rate` is the control up-rate for each pattern row's cell. Expected counts are the sum of those
    rates, variance the sum of p(1-p) — a stratified (Cochran-Mantel-Haenszel style) comparison, not
    a test against one global number.
    """
    n = len(pattern)
    if n == 0:
        return {"occurrences": 0}
    up = pattern["up"].to_numpy(bool)
    p = rate.to_numpy(float)
    observed = int(up.sum()) if want_up else int((~up).sum())
    expected = float(p.sum()) if want_up else float((1 - p).sum())
    var = float((p * (1 - p)).sum())
    z = (observed - expected) / (var ** 0.5) if var > 0 else float("nan")
    return {
        "occurrences": n,
        "observed_pct": round(100 * observed / n, 2),
        "matched_expected_pct": round(100 * expected / n, 2),
        "difference_points": round(100 * (observed - expected) / n, 2),
        "z": round(z, 2),
        "p_value": round(2 * (1 - NormalDist().cdf(abs(z))), 4),
    }


def main() -> None:
    if not CACHE.is_dir():
        raise SystemExit(f"No bar directory at {CACHE}. See data/README.md for the input format.")

    # One flat row per decision point, pattern or not. Everything downstream — the baseline, the four
    # definitions, the overlap matrix and the matched comparison — is computed from this one table,
    # so no figure in the output can disagree with another about which bars were in scope.
    rows: list[tuple] = []

    for symbol in UNIVERSE:
        path = CACHE / f"{symbol}-clean.parquet"
        if not path.is_file():
            raise SystemExit(f"{path} missing — the pinned universe is not fully cached.")
        agg = load(path)
        if agg is None:
            continue
        for day, g in agg.groupby("day", sort=True):
            b = g["bucket"].to_numpy()
            o, h, l, c = (g[k].to_numpy() for k in "ohlc")
            n = len(c)
            first = max(ATR_BARS, LOOKBACK + 1)
            if n < first + HORIZON + 1:
                continue
            year = pd.Timestamp(day).year
            day_ord = pd.Timestamp(day).toordinal()
            prev_c = np.concatenate([[c[0]], c[:-1]])
            tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
            atr = pd.Series(tr).rolling(ATR_BARS).mean().to_numpy() / c

            for i in range(first, n - HORIZON):
                lo = i - LOOKBACK
                if b[i + HORIZON] - b[lo] != i + HORIZON - lo:   # gap-free through the window
                    continue
                a = atr[i]
                if not np.isfinite(a) or a <= 0:
                    continue
                r = (c[i + HORIZON] - c[i]) / c[i]

                red, green = c[i - 1] < o[i - 1], c[i - 1] > o[i - 1]
                up_bar, down_bar = c[i] > o[i], c[i] < o[i]
                body = (red and up_bar and o[i] <= c[i - 1] and c[i] >= o[i - 1]) or \
                       (green and down_bar and o[i] >= c[i - 1] and c[i] <= o[i - 1])
                strict = (red and up_bar and o[i] < c[i - 1] and c[i] > o[i - 1]) or \
                         (green and down_bar and o[i] > c[i - 1] and c[i] < o[i - 1])
                rng = (red and up_bar and h[i] >= h[i - 1] and l[i] <= l[i - 1]) or \
                      (green and down_bar and h[i] >= h[i - 1] and l[i] <= l[i - 1])
                # Context: the textbook insists the pattern only counts as a reversal after a move
                # the other way. Bullish needs a decline into it; bearish needs a rise.
                trend_ok = (c[i - 1] < c[i - 1 - LOOKBACK]) if up_bar else (c[i - 1] > c[i - 1 - LOOKBACK])

                rows.append((
                    symbol, day_ord, i, int(b[i] // 12), year, float(a),
                    bool(r >= 0), float(abs(r) / a), bool(up_bar),
                    bool(body), bool(strict), bool(rng), bool(body and trend_ok),
                ))

    d = pd.DataFrame(rows, columns=[
        "sym", "day", "bar", "hour", "year", "atr", "up", "size", "up_bar",
        "body", "strict", "range", "context",
    ])
    if d.empty:
        raise SystemExit("No decision points — check the cache and the date range.")

    # Volatility terciles WITHIN each symbol: a quiet hour for TSLA is a loud one for KO, so a
    # universe-wide cut would stratify on ticker identity rather than on regime.
    d["atrq"] = (d.groupby("sym")["atr"]
                 .transform(lambda s: pd.qcut(s, ATR_BUCKETS, labels=False, duplicates="drop"))
                 .fillna(-1).astype(int))
    cell_cols = ["sym", "year", "hour", "atrq"]

    base_up_share = float(d["up"].mean())
    out = {
        "method": {
            "bars": "cached 1-minute bars bucketed to 5 minutes on the wall clock, regular session only",
            "horizon": "15 minutes (3 bars), close to close — the settlement horizon used throughout",
            "resolved": "bullish signal resolves when price is higher 15 minutes later; bearish when lower",
            "unconditional_baseline": "the plain rate over every decision point in scope",
            "matched_baseline": f"non-pattern bars in the same {' × '.join(cell_cols)} cell; ATR "
                                f"terciles are cut within each symbol; expected counts summed over "
                                f"occurrences (a stratified comparison, not a test against one number)",
            "spacing_rule": f"the spaced figures keep only signals at least {HORIZON} bars apart "
                            f"within a symbol-DAY (bar indices restart each session), so no two "
                            f"outcome windows overlap",
            "not_measured": "no stop, no target, no position management; a directional test only",
        },
        "universe": {"symbols": int(d["sym"].nunique()), "range": [START, END],
                     "cells": int(d.groupby(cell_cols, observed=True).ngroups)},
        "baseline_all_bars": {
            "decision_points": int(len(d)),
            "up_share_pct": round(100 * base_up_share, 2),
            "down_share_pct": round(100 * (1 - base_up_share), 2),
            "median_move_in_atr": round(float(d["size"].median()), 3),
        },
        "definitions": {},
    }

    for name in DEFS:
        flag = d[name].to_numpy(bool)
        pat, ctl = d.loc[flag], d.loc[~flag]
        if pat.empty:
            out["definitions"][name] = {"occurrences": 0}
            continue

        # Spacing: within a symbol-DAY, keep a signal only if it is HORIZON bars past the last kept
        # one. ⚠️ `bar` restarts every morning, so keying this on symbol alone compares this
        # morning's bar 20 with yesterday's bar 60 and discards almost everything.
        keep, last = [], {}
        for sym, day, bar in zip(pat["sym"], pat["day"], pat["bar"]):
            k = (sym, day)
            ok = k not in last or bar - last[k] >= HORIZON
            keep.append(ok)
            if ok:
                last[k] = bar
        spaced = pat.loc[keep]

        # Control up-rate per stratum, then joined onto each pattern row.
        rate_by_cell = ctl.groupby(cell_cols, observed=True)["up"].mean().rename("cell_rate")
        joined = pat.join(rate_by_cell, on=cell_cols)
        matchable = joined["cell_rate"].notna()
        j = joined.loc[matchable]

        bull, bear = pat["up_bar"].to_numpy(bool), ~pat["up_bar"].to_numpy(bool)
        jb, jr = j["up_bar"].to_numpy(bool), ~j["up_bar"].to_numpy(bool)
        resolved = np.where(bull, pat["up"].to_numpy(bool), ~pat["up"].to_numpy(bool))

        out["definitions"][name] = {
            "occurrences": int(len(pat)),
            "share_of_all_bars_pct": round(100 * len(pat) / len(d), 2),
            "bullish": int(bull.sum()),
            "bearish": int(bear.sum()),
            "median_move_in_atr": round(float(pat["size"].median()), 3),
            # Against the unconditional baseline. Kept because it is the comparison every published
            # success rate implicitly makes — and because the gap between this and `50%` is the
            # article's opening argument. Not the basis for a conclusion.
            "vs_unconditional": {
                "resolved_pct": round(100 * float(resolved.mean()), 2),
                "bullish_up": z_test(int(pat.loc[bull, "up"].sum()), int(bull.sum()), base_up_share),
                "bearish_down": z_test(int((~pat.loc[bear, "up"]).sum()), int(bear.sum()),
                                       1 - base_up_share),
            },
            # 🔴 The comparison an article may conclude from.
            "vs_matched": {
                "matchable": int(matchable.sum()),
                "unmatchable": int((~matchable).sum()),
                "bullish_up": matched(j.loc[jb], j.loc[jb, "cell_rate"], want_up=True),
                "bearish_down": matched(j.loc[jr], j.loc[jr, "cell_rate"], want_up=False),
            },
            "spaced": {
                "occurrences": int(len(spaced)),
                "resolved_pct": round(100 * float(np.where(
                    spaced["up_bar"].to_numpy(bool), spaced["up"].to_numpy(bool),
                    ~spaced["up"].to_numpy(bool)).mean()), 2),
            },
        }

    # The point of the exercise: how much do these four "same" patterns actually agree?
    sets = {n: set(map(tuple, d.loc[d[n].to_numpy(bool), ["sym", "day", "bar"]].to_numpy())) for n in DEFS}
    out["overlap_pct"] = {a: {b: (round(100 * len(sets[a] & sets[b]) / len(sets[a]), 1) if sets[a] else None)
                              for b in DEFS} for a in DEFS}
    out["overlap_pct_note"] = "row ∩ column as a percentage of the ROW's occurrences; read asymmetrically"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2, ensure_ascii=False))
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
