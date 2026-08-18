"""Opening-range breakout — the measurement behind
/learn/an-opening-range-breakout-tells-you-almost-nothing-about-direction

WHY THIS FILE IS IN THE REPO: see the header of horizon_sweep.py. Same argument, same pair — the
script re-derives, the committed `results/opening_range.json` audits.

⚠️ Run by hand, never in a build. Needs a local bar directory; see data/README.md.

FOUR MEASUREMENTS, kept apart because they answer different questions:

  A. STATE   — at an arbitrary decision point price is above / inside / below the opening range.
               Which way over the next 15 minutes? This is the tag the question bank already carries.
  B. EVENT   — the FIRST bar of the session closing outside the range. One per symbol per session:
               the thing a trader would actually be reacting to. Also: does it hold, or come back?
  C. CONTROL — the median breakout lands at ~10:15 ET, one of the most volatile stretches of the
               day. Comparing a breakout against a session-wide average would credit the setup for
               the time of day it happens at, so each breakout is compared against the median move
               at the SAME BAR INDEX of the session.
  D. UNCERTAINTY — 22 symbols are highly correlated: on a CPI day twenty of them break out off one
               common factor. 20,630 rows is real; 20,630 independent experiments is not. Every
               interval here resamples TRADING DAYS with replacement, never rows, so the clustering
               shows up in the width of the interval.

    python research/opening_range.py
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

OUT = Path(_ARGS.out) if _ARGS.out else ROOT / "results" / "opening_range.json"

START, END = "2022-03-07", "2026-06-30"
SESSION = (570, 959)
OR_BARS, ATR_BARS, H15, H30 = 6, 14, 3, 6
BOOT_REPS, BOOT_SEED = 2000, 20260810
DIST_BINS = [(-9, 0.25), (0.25, 0.5), (0.5, 1.0), (1.0, 99)]
DIST_NAMES = ["under 0.25x ATR", "0.25 to 0.5x ATR", "0.5 to 1x ATR", "over 1x ATR"]


def sessions(path: Path):
    table = pq.read_table(path)
    cols = {n.lower(): n for n in table.column_names}
    tcol = next(cols[c] for c in ("datetime", "timestamp", "date", "time") if c in cols)
    df = table.to_pandas()
    ts = pd.to_datetime(df[tcol])
    if getattr(ts.dtype, "tz", None) is not None:
        ts = ts.dt.tz_localize(None)
    k = (ts >= pd.Timestamp(START)) & (ts <= pd.Timestamp(END) + pd.Timedelta(days=1))
    df, ts = df.loc[k], ts.loc[k]
    mod = ts.dt.hour * 60 + ts.dt.minute
    k = (mod >= SESSION[0]) & (mod <= SESSION[1])
    df, ts, mod = df.loc[k], ts.loc[k], mod.loc[k]
    if df.empty:
        return
    frame = pd.DataFrame({
        "day": ts.dt.date.values, "bucket": mod.values // 5,
        "o": df[cols["open"]].to_numpy(float), "h": df[cols["high"]].to_numpy(float),
        "l": df[cols["low"]].to_numpy(float), "c": df[cols["close"]].to_numpy(float)})
    agg = (frame.groupby(["day", "bucket"], sort=True)
           .agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last")).reset_index())
    yield from agg.groupby("day", sort=True)


def main() -> None:
    if not CACHE.is_dir():
        raise SystemExit(f"No bar directory at {CACHE}. See data/README.md for the input format.")
    ev, st, baseline = [], [], {}
    for symbol in UNIVERSE:
        path = CACHE / f"{symbol}-clean.parquet"
        if not path.is_file():
            raise SystemExit(f"{path} missing — the pinned universe is not fully cached.")
        for day, g in sessions(path):
            b = g["bucket"].to_numpy()
            o, h, l, c = (g[x].to_numpy() for x in "ohlc")
            n = len(c)
            if n < OR_BARS + ATR_BARS + H30:
                continue
            hi, lo = h[:OR_BARS].max(), l[:OR_BARS].min()
            if not np.isfinite(hi) or hi <= lo:
                continue
            prev_c = np.concatenate([[c[0]], c[:-1]])
            tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
            # min_periods=5: an early breakout has no 14 bars behind it yet.
            atr = (pd.Series(tr).rolling(ATR_BARS, min_periods=5).mean().to_numpy()) / c

            # C. per-bar-index baseline of the 15-minute move, for the time-of-day control
            for i in range(5, n - H15):
                a = atr[i]
                if np.isfinite(a) and a > 0 and b[i + H15] - b[i] == H15:
                    baseline.setdefault(i, []).append(abs((c[i + H15] - c[i]) / c[i]) / a)

            # A. state at arbitrary decision points, spaced 30 minutes
            for i in range(ATR_BARS, n - H15, H30):
                a = atr[i]
                if not np.isfinite(a) or a <= 0 or b[i + H15] - b[i - ATR_BARS] != H15 + ATR_BARS:
                    continue
                state = "above" if c[i] > hi else "below" if c[i] < lo else "inside"
                r = (c[i + H15] - c[i]) / c[i]
                st.append({"day": day, "state": state, "up": r >= 0, "n_atr": abs(r) / a})

            # B. the first close outside the range
            out = np.where((c[OR_BARS:] > hi) | (c[OR_BARS:] < lo))[0]
            if not len(out):
                continue
            j = OR_BARS + out[0]
            if j + H30 >= n or b[j + H30] - b[0] != j + H30:
                continue
            a = atr[j]
            if not np.isfinite(a) or a <= 0:
                continue
            side = "up" if c[j] > hi else "down"
            beyond = ((c[j] - hi) if side == "up" else (lo - c[j])) / c[j] / a
            r15, r30 = (c[j + H15] - c[j]) / c[j], (c[j + H30] - c[j]) / c[j]
            inside = lambda w: bool(((w <= hi) & (w >= lo)).any())
            ev.append({
                "day": day, "sym": symbol, "bar": j, "minute": int(b[j] * 5), "side": side,
                "beyond": beyond,
                "cont15": (r15 >= 0) if side == "up" else (r15 < 0),
                "cont30": (r30 >= 0) if side == "up" else (r30 < 0),
                "back15": inside(c[j + 1:j + 1 + H15]), "back30": inside(c[j + 1:j + 1 + H30]),
                "n15": abs(r15) / a})

    E, S = pd.DataFrame(ev), pd.DataFrame(st)
    med = {i: float(np.median(v)) for i, v in baseline.items() if len(v) >= 200}
    E["basel"] = E["bar"].map(med)
    Eb = E.dropna(subset=["basel"])
    E["bin"] = pd.cut(E["beyond"], [x[0] for x in DIST_BINS] + [DIST_BINS[-1][1]], labels=DIST_NAMES)

    days = np.array(sorted(set(E["day"]) | set(S["day"])))
    rng = np.random.default_rng(BOOT_SEED)

    def by_day(frame: pd.DataFrame, col: str) -> dict:
        return {d: g[col].to_numpy() for d, g in frame.groupby("day")}

    def ci(groups: dict) -> list:
        vals = []
        for _ in range(BOOT_REPS):
            arrs = [groups[d] for d in rng.choice(days, size=len(days), replace=True) if d in groups]
            if arrs:
                vals.append(100 * np.concatenate(arrs).mean())
        return [round(float(np.percentile(vals, p)), 2) for p in (2.5, 97.5)]

    cont_by_day, base_by_day = by_day(E, "cont15"), by_day(S, "up")
    diffs = []
    for _ in range(BOOT_REPS):
        pick = rng.choice(days, size=len(days), replace=True)
        a = [cont_by_day[d] for d in pick if d in cont_by_day]
        b_ = [base_by_day[d] for d in pick if d in base_by_day]
        if a and b_:
            diffs.append(100 * (np.concatenate(a).mean() - np.concatenate(b_).mean()))

    pct = lambda x: round(100 * float(x), 2)
    minute = int(E["minute"].median())
    out = {
        "meta": {"range": [START, END], "trading_days": int(len(days)),
                 "symbols": sorted(E["sym"].unique().tolist()),
                 "opening_range_bars": OR_BARS, "atr_bars": ATR_BARS,
                 "bootstrap": {"reps": BOOT_REPS, "seed": BOOT_SEED, "cluster": "trading day"}},
        "A_state": {
            "n": int(len(S)), "base_rate_up_pct": pct(S["up"].mean()),
            "base_rate_ci95": ci(base_by_day),
            "by_state": {k: {"n": int(len(g)), "up_pct": pct(g["up"].mean())}
                         for k, g in S.groupby("state")}},
        "B_event": {
            "n": int(len(E)), "median_breakout_time_ET": f"{minute // 60:02d}:{minute % 60:02d}",
            "breakouts_per_day_median": float(np.median([len(v) for v in cont_by_day.values()])),
            "side_split": {k: int(v) for k, v in E["side"].value_counts().items()},
            "continues_15m_pct": pct(E["cont15"].mean()), "continues_15m_ci95": ci(cont_by_day),
            "continues_30m_pct": pct(E["cont30"].mean()),
            "continuation_minus_base_pp": round(float(np.mean(diffs)), 2),
            "continuation_minus_base_ci95": [round(float(np.percentile(diffs, p)), 2) for p in (2.5, 97.5)],
            "back_inside_15m_pct": pct(E["back15"].mean()), "back_inside_30m_pct": pct(E["back30"].mean()),
            "by_side": {s: {"n": int(len(g)), "continues_15m_pct": pct(g["cont15"].mean()),
                            "ci95": ci(by_day(g, "cont15"))} for s, g in E.groupby("side")}},
        "C_time_matched_volatility": {
            "n": int(len(Eb)),
            "median_move_after_breakout_atr": round(float(Eb["n15"].median()), 3),
            "median_same_bar_baseline_atr": round(float(Eb["basel"].median()), 3),
            "breakout_above_its_own_baseline_pct": pct((Eb["n15"] > Eb["basel"]).mean())},
        "D_by_distance": {
            str(k): {"n": int(len(g)), "share_pct": pct(len(g) / len(E)),
                     "back_inside_15m_pct": pct(g["back15"].mean()),
                     "back_inside_30m_pct": pct(g["back30"].mean()),
                     "continues_15m_pct": pct(g["cont15"].mean()),
                     "continues_15m_ci95": ci(by_day(g, "cont15"))}
            for k, g in E.groupby("bin", observed=True)},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
