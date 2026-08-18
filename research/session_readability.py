"""Is the open actually different? — readability of a chart by time of session.

WHY THIS FILE IS IN THE REPO: see the repository README. An article publishes these numbers, and the raw
bars are not redistributed here (see data/README.md) — so `results/session_readability.json` is committed
beside the script. That is what makes the numbers checkable without the data.

⚠️ Run by hand, never in a build. It needs a local bar directory; see data/README.md.

THE QUESTION, AND THE DEBT IT PAYS. Two of our studies could not see the opening period at all.
`horizon_sweep.py` needs 14 bars of ATR; `confirmation_rules.py` needs 20 bars of volume history on
top, so nothing before 11:10 ET was in scope — and /learn/every-rule-was-significant-almost-none-of-
them-mattered says so in its own body. The open is where a large share of intraday trading happens.
Excluding it and then generalising would be the sort of quiet omission this directory exists to
prevent.

🔴 THE FIX THAT MAKES THE OPEN MEASURABLE: ATR IS CARRIED OVER FROM PRIOR SESSIONS.
A same-session rolling ATR is unavailable until the session is already an hour old, and worse, it is
CONTAMINATED at the open — the first bars are the most volatile of the day, so a 14-bar window
starting at 09:30 measures the open with a yardstick the open itself just stretched. Here the
normaliser is the mean true range over the previous PRIOR_DAYS complete sessions, known before the
bell. Every bar from 09:35 onward is therefore in scope, measured against a yardstick it did not
influence.

⚠️ That also means this study's ATR is NOT the same quantity as horizon_sweep's or the question
bank's, and its band shares are not directly comparable with theirs. Same name, different estimator.

WHAT IS MEASURED, per 30-minute bucket of the session:
  · drift            share of decision points followed by a higher close 15 minutes later
  · size             median absolute 15-minute move, in prior-session ATR
  · readable share   share landing in the 1-3x ATR band the question bank selects for — below it the
                     outcome is inside the noise, above it the move is a shock
  · follow / fade    hit rate of the two naive reads, and the matched difference against the REST OF
                     THE SESSION (cells are symbol × year × ATR tercile; time of day cannot be in
                     the cell key, because time of day is the treatment)

⚠️ WHAT IS NOT MEASURED. Direction and size at one fixed horizon, close to close. No stop, no target,
no costs, no position management. "Readable" here is a property of the outcome distribution, not a
claim that anyone can read it.

    python research/session_readability.py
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

# ⚠️ PINNED, not globbed — same list and same reason as the other scripts here.
UNIVERSE = [
    "AAPL", "AMD", "AMZN", "COIN", "DIA", "GOOGL", "IWM", "JNJ", "KO", "MSFT", "NVDA", "PG",
    "PLTR", "QQQ", "SMH", "SPY", "TSLA", "WMT", "XLE", "XLF", "XLU", "XLV"
]

OUT = Path(_ARGS.out) if _ARGS.out else ROOT / "results" / "session_readability.json"

START, END = "2022-03-07", "2026-06-30"
HORIZON = 3             # 3 x 5-minute bars = 15 minutes, the settlement horizon used throughout
PRIOR_DAYS = 5          # complete sessions the carried-over ATR averages
SESSION = (570, 959)    # 09:30-15:59 ET, minutes past midnight
OPEN_BUCKET = 114       # 09:30 as a 5-minute bucket index
BAND = (1.0, 3.0)       # the "readable" band, in ATR — the magnitude window treated as legible
ATR_BUCKETS = 3


def load(path: Path) -> pd.DataFrame | None:
    """Cached 1-minute bars → 5-minute buckets aligned to the wall clock."""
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


def label(b30: int) -> str:
    """A 30-minute bucket index back into a clock range, for the output."""
    start = SESSION[0] + b30 * 30
    end = start + 30
    fmt = lambda m: f"{m // 60:02d}:{m % 60:02d}"
    return f"{fmt(start)}-{fmt(end)}"


def matched_difference(treated: pd.DataFrame, rate: pd.Series) -> dict:
    """Stratified comparison of one bucket's hit rate against the rest of the session."""
    n = len(treated)
    if n == 0:
        return {"n": 0}
    hit = treated["hit"].to_numpy(bool)
    p = rate.to_numpy(float)
    observed, expected = int(hit.sum()), float(p.sum())
    var = float((p * (1 - p)).sum())
    z = (observed - expected) / (var ** 0.5) if var > 0 else float("nan")
    return {
        "observed_pct": round(100 * observed / n, 2),
        "matched_expected_pct": round(100 * expected / n, 2),
        "difference_points": round(100 * (observed - expected) / n, 2),
        "p_value": round(2 * (1 - NormalDist().cdf(abs(z))), 4),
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
            continue

        # One pass to get each session's mean true range, then a trailing mean over completed
        # sessions. ⚠️ `.shift(1)` before the rolling mean is what keeps today out of today's
        # yardstick; without it the open would be normalised by its own volatility.
        daily = []
        groups = list(agg.groupby("day", sort=True))
        for day, g in groups:
            c = g["c"].to_numpy(float)
            h, l = g["h"].to_numpy(float), g["l"].to_numpy(float)
            if len(c) < 10:
                daily.append((day, np.nan))
                continue
            prev_c = np.concatenate([[c[0]], c[:-1]])
            tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
            daily.append((day, float(np.mean(tr) / np.mean(c))))
        d_atr = pd.DataFrame(daily, columns=["day", "atr"]).set_index("day")["atr"]
        carried = d_atr.shift(1).rolling(PRIOR_DAYS, min_periods=PRIOR_DAYS).mean()

        for day, g in groups:
            a = carried.get(day, np.nan)
            if not np.isfinite(a) or a <= 0:
                continue
            b = g["bucket"].to_numpy()
            o, c = g["o"].to_numpy(float), g["c"].to_numpy(float)
            n = len(c)
            year = pd.Timestamp(day).year
            for i in range(0, n - HORIZON):
                if b[i + HORIZON] - b[i] != HORIZON:      # gap-free through the outcome window
                    continue
                if c[i] == o[i]:                          # no body, so `follow` has no direction
                    continue
                r = (c[i + HORIZON] - c[i]) / c[i]
                rows.append((
                    symbol, year, int((b[i] - OPEN_BUCKET) // 6), float(a),
                    bool(r >= 0), bool(c[i] > o[i]), float(abs(r) / a),
                ))

    d = pd.DataFrame(rows, columns=["sym", "year", "b30", "atr", "up", "up_bar", "size"])
    if d.empty:
        raise SystemExit("No decision points — check the cache and the date range.")
    d = d.loc[(d["b30"] >= 0) & (d["b30"] <= 12)]

    d["atrq"] = (d.groupby("sym")["atr"]
                 .transform(lambda s: pd.qcut(s, ATR_BUCKETS, labels=False, duplicates="drop"))
                 .fillna(-1).astype(int))
    cells = ["sym", "year", "atrq"]      # ⚠️ time of day is the treatment, so it cannot be a cell key
    d["readable"] = (d["size"] >= BAND[0]) & (d["size"] <= BAND[1])
    d["hit"] = np.where(d["up_bar"].to_numpy(bool), d["up"].to_numpy(bool), ~d["up"].to_numpy(bool))

    out = {
        "method": {
            "bars": "cached 1-minute bars bucketed to 5 minutes on the wall clock, regular session only",
            "horizon": "15 minutes (3 bars), close to close",
            "atr": f"mean true range over the previous {PRIOR_DAYS} COMPLETE sessions, normalised by "
                   f"price — known before the bell, so the opening bars are in scope and are not "
                   f"normalised by their own volatility. ⚠️ Not the same estimator as horizon_sweep's "
                   f"same-session rolling ATR; band shares are not comparable across the two.",
            "readable_band": f"{BAND[0]}-{BAND[1]}x that ATR, the band the question bank selects for",
            "matched": f"one bucket against the REST of the session, cells are {' × '.join(cells)}; "
                       f"time of day is the treatment and so cannot be a cell key",
            "not_measured": "no stop, no target, no costs; direction and size only",
        },
        "universe": {"symbols": int(d["sym"].nunique()), "range": [START, END],
                     "decision_points": int(len(d))},
        "whole_session": {
            "up_share_pct": round(100 * float(d["up"].mean()), 2),
            "median_move_in_atr": round(float(d["size"].median()), 3),
            "readable_share_pct": round(100 * float(d["readable"].mean()), 2),
            "follow_hit_pct": round(100 * float(d["hit"].mean()), 2),
        },
        "by_half_hour": {},
    }

    for b30, g in d.groupby("b30", sort=True):
        rest = d.loc[d["b30"] != b30]
        rate = rest.groupby(cells, observed=True)["hit"].mean().rename("cell_rate")
        joined = g.join(rate, on=cells)
        ok = joined["cell_rate"].notna()
        out["by_half_hour"][label(int(b30))] = {
            "decision_points": int(len(g)),
            "up_share_pct": round(100 * float(g["up"].mean()), 2),
            "median_move_in_atr": round(float(g["size"].median()), 3),
            "readable_share_pct": round(100 * float(g["readable"].mean()), 2),
            "follow_vs_rest_of_session": matched_difference(joined.loc[ok], joined.loc[ok, "cell_rate"]),
        }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # ⚠️ ensure_ascii=True on the console only: Windows terminals default to cp950 here
    # and a ⚠ in the method block killed the script AFTER it had written the file.
    print(json.dumps(out, indent=2))
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
