"""Horizon sweep — the measurement behind /learn/why-the-next-15-minutes-and-not-the-next-5-or-the-next-120

WHY THIS FILE IS IN THE REPO
The article publishes numbers nobody outside could otherwise check: 140,319 decision points, five
candidate horizons. The raw bars are not redistributed here — they are licensed
market data, ~800MB (see data/README.md) — so committing the script alone would not
make the numbers reproducible. `results/horizon_sweep.json` is committed beside it for that reason: the
script lets anyone with the data re-derive the numbers, the JSON lets anyone without it audit them.

⚠️ Run by hand, never in a build. It needs a local bar directory; see data/README.md.

WHY UNFILTERED
The published bank is already filtered so the 15-MINUTE move is 1-3x ATR and balanced 50/50 at 15
minutes. Measuring horizons on it would answer a question the bank has already assumed. This scans
every decision point with no magnitude filter, so the horizons are compared on equal terms.

Inputs: cached 1-minute bars, 5-minute buckets aligned to the wall clock,
sessions split by calendar date, regular session only, ATR over 14 trailing 5-minute bars.

Decision points are spaced 30 minutes apart so neighbouring samples do not share outcome windows.
Windows for different horizons still overlap with each other by construction — that is what makes
them comparable, and it is why the figures here are descriptive rather than tests.

    python research/horizon_sweep.py
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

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

# ⚠️ PINNED, not globbed. The cache is a shared directory and it GREW: on 2026-08-11 it held 50
# symbols because the question bank had been regenerated over a wider universe. A glob over the
# directory would silently have scanned all 50 and produced numbers that no longer matched the
# published article — the exact drift data/README.md warns about, arriving from a direction
# it did not anticipate. The measurement is defined by this list, not by whatever is on disk.
# To measure a different universe, write a new list and a new output file; do not edit this one.
UNIVERSE = [
    "AAPL", "AMD", "AMZN", "COIN", "DIA", "GOOGL", "IWM", "JNJ", "KO", "MSFT", "NVDA", "PG", "PLTR", "QQQ", "SMH", "SPY", "TSLA", "WMT", "XLE", "XLF", "XLU", "XLV"
]

OUT = Path(_ARGS.out) if _ARGS.out else ROOT / "results" / "horizon_sweep.json"

START, END = "2022-03-07", "2026-06-30"
HORIZONS = {"5m": 1, "15m": 3, "30m": 6, "60m": 12, "120m": 24}
ATR_BARS = 14
STEP = 6                # 30 minutes between decision points
SESSION = (570, 959)    # 09:30-15:59 ET, minutes past midnight


def load(path: Path) -> pd.DataFrame | None:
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
        "day": ts.dt.date.values, "bucket": mod.values // 5,
        "o": df[cols["open"]].to_numpy(float), "h": df[cols["high"]].to_numpy(float),
        "l": df[cols["low"]].to_numpy(float), "c": df[cols["close"]].to_numpy(float),
    })
    return (frame.groupby(["day", "bucket"], sort=True)
            .agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last")).reset_index())


def main() -> None:
    if not CACHE.is_dir():
        raise SystemExit(f"No bar directory at {CACHE}. See data/README.md for the input format.")
    rows = []
    longest = max(HORIZONS.values())
    for symbol in UNIVERSE:
        path = CACHE / f"{symbol}-clean.parquet"
        if not path.is_file():
            raise SystemExit(f"{path} missing — the pinned universe is not fully cached.")
        agg = load(path)
        if agg is None:
            continue
        for _day, g in agg.groupby("day", sort=True):
            b = g["bucket"].to_numpy()
            o, h, l, c = (g[k].to_numpy() for k in "ohlc")
            n = len(c)
            if n < ATR_BARS + 1 + longest:
                continue
            prev_c = np.concatenate([[c[0]], c[:-1]])
            tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
            atr = pd.Series(tr).rolling(ATR_BARS).mean().to_numpy() / c
            for i in range(ATR_BARS, n - longest, STEP):
                lo, hi = i - ATR_BARS, i + longest
                if b[hi] - b[lo] != hi - lo:      # gap-free through the longest horizon
                    continue
                a = atr[i]
                if not np.isfinite(a) or a <= 0:
                    continue
                rec = {"sym": symbol, "last_up": c[i] >= o[i], "mom_up": c[i] >= c[max(0, i - 19)]}
                for label, k in HORIZONS.items():
                    r = (c[i + k] - c[i]) / c[i]
                    rec[f"r_{label}"], rec[f"n_{label}"] = r, abs(r) / a
                rows.append(rec)

    d = pd.DataFrame(rows)
    out = {"samples": int(len(d)), "symbols": int(d["sym"].nunique()), "range": [START, END],
           "spacing_minutes": STEP * 5, "per_horizon": {}}
    for label in HORIZONS:
        up, nrm = d[f"r_{label}"] >= 0, d[f"n_{label}"]
        # ⚠️ THE SAME NAIVE RULE, WITH AND WITHOUT THE BANK'S MAGNITUDE FILTER, ON IDENTICAL ROWS.
        # Added 2026-08-17 to correct a published claim. /learn/the-last-candle-reverses-about-60-
        # percent-of-the-time said the ~60% fade rate was "there in the raw candidate pool before any
        # filtering". It is not: unfiltered it is a coin. The band is doing the work, and the only way
        # to show that without arguing about universes is to compute both here, on one scan.
        in_band = (nrm >= 1) & (nrm <= 3)
        out["per_horizon"][label] = {
            "anti_last_bar_in_1_to_3_atr_band_pct": round(
                100 * float(((~d["last_up"]) == up).loc[in_band].mean()), 2),
            "in_band_samples": int(in_band.sum()),
            "up_share_pct": round(100 * float(up.mean()), 2),
            "median_move_in_atr": round(float(nrm.median()), 3),
            "share_under_quarter_atr_pct": round(100 * float((nrm < 0.25).mean()), 2),
            "share_in_1_to_3_atr_band_pct": round(100 * float(((nrm >= 1) & (nrm <= 3)).mean()), 2),
            "anti_last_bar_pct": round(100 * float((((~d["last_up"]) == up)).mean()), 2),
            "momentum_pct": round(100 * float((d["mom_up"] == up).mean()), 2),
        }
    base = d["r_15m"] >= 0
    for label in HORIZONS:
        if label != "15m":
            out["per_horizon"][label]["agrees_with_15m_pct"] = round(
                100 * float(((d[f"r_{label}"] >= 0) == base).mean()), 2)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
