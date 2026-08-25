# Methodology

What every study in this repository shares, and what none of them can tell you. Read the limitations
first — several of the studies are *about* the limitations.

## 1. Scope

| | |
|---|---|
| Universe | 22 US equities and ETFs (listed in `data/README.md`), pinned per script |
| Period | 2022-03-07 to 2026-06-30 |
| Session | Regular hours only, 09:30–15:59 ET. No overnight, no extended hours |
| Bars | 1-minute bars aggregated to 5-minute buckets on the wall clock |
| Horizon | 15 minutes (3 buckets), close to close, unless the study is sweeping the horizon |
| Outcome | Direction only: was the close higher or lower |

## 2. What is deliberately not modelled

No stop, no target, no position sizing, no slippage, no commission, no borrow, no capacity. A "hit
rate" here is the share of occurrences where price closed in the called direction 15 minutes later.
Nothing more.

This matters more than it sounds. The largest effect any of these studies finds is about **one
percentage point** on a directional call. A one-point directional edge at a 15-minute horizon does not
survive contact with costs, and none of these results should be read as a strategy.

## 3. Statistical choices, and why

### The null is an unselected bar, not a coin

Over this universe and period an ordinary 5-minute bar is followed by a higher close 15 minutes later
**51.73%** of the time (`results/engulfing_definitions.json` → `baseline_all_bars.up_share_pct`).
Prices drifted up; every scan run over the period inherits that drift.

A pattern scoring 51% is therefore **behind** an unselected bar from the same tape — but a z-test
against 50% will report it as significant and positive. Many published pattern success rates are edges
of exactly this size, so the choice of null decides the sign of the answer.

### The control is matched, not unconditional

An unconditional baseline is still not a counterfactual: the occurrences being tested may cluster in
symbols, years, sessions or volatility regimes that drift differently from the average. Each
occurrence is therefore compared with non-pattern bars in the same
**symbol × year × hour × ATR-tercile** cell, and expected counts are summed across strata. ATR
terciles are cut *within* each symbol, so a low-volatility name is not compared against a
high-volatility one.

On this data the matching moved the answer by a few hundredths of a point. That is the result, not a
reason to skip it.

### The stratum must contain whatever the treatment selects on

`confirmation_rules.py` originally left the call's own direction out of the cell key. Because price
drifts up, an up call hits more often than a down call — and every direction-aware rule ("trade with
the trend", "long only above VWAP") changes the up/down mix of the rows it fires on. So the drift
arrived as the rule's effect. Adding call direction to the cell key **halved** two of the five
measured effects.

Generalisation: ask what the treatment changes about the *composition* of the treated group, and
stratify on that.

### The normaliser is carried over, not computed in place

A same-session rolling ATR is unavailable for the first hour *and* is stretched by the opening bars it
would be used to judge — so any study using it silently excludes the open, which is the part of the
session with the largest moves. `session_readability.py` therefore averages ATR over the previous five
complete sessions, which puts every bar from 09:35 in scope.

⚠️ The two estimators share a name and are **not the same quantity**. Band shares computed with a
same-session ATR (`horizon_sweep.py`, `confirmation_rules.py`) must never be compared with those
computed with a carried-over ATR (`session_readability.py`).

### Intervals are bootstrapped over days, not rows

22 correlated large-cap US names break out together. Treating rows as independent produces intervals
that are far too narrow, and they would then be quoted as though they were not. Bootstraps resample
**trading days**, keeping every row within a day together.

### Gap handling

A decision point is used only if bucket indices are contiguous across its full lookback and forecast
window. This is checked per row, so a partially-missing symbol yields fewer rows rather than wrong
ones.

## 4. Limitations, stated plainly

1. **One market, one regime.** 22 US large caps and sector ETFs over four years that were mostly a
   bull market. The upward drift that makes the baseline 51.73% is a property of that period, not a
   law.
2. **One bar size and one horizon.** 5-minute buckets, 15-minute forecast. `horizon_sweep.py` exists
   because the horizon changes the question, not just the answer.
3. **Regular session only.** Nothing here describes the overnight session, where a large share of
   index return actually accrues.
4. **Survivorship in the universe.** The symbols were chosen for liquidity as of construction, not
   sampled from a point-in-time index membership file.
5. **Vendor revisions.** The bars are a cached snapshot. Re-running against a re-fetched cache can
   move a figure in the fourth digit.
6. **Multiple comparisons.** Across these studies many rules were tested. p-values are reported
   per-test and are not corrected family-wise. The reason the conclusions do not lean on them is that
   the *effect sizes* are around half a percentage point regardless.

## 5. Reproducibility contract

- The committed JSON in `results/` is the source of truth for any number quoted in an article. Prose
  rounds it; it never restates it from memory.
- Every script is deterministic: fixed date range, fixed universe, fixed seed wherever anything is
  resampled, no network access at run time, no interactive input.
- The universe is an explicit list inside each script, never a glob over a directory. A glob redefines
  the measurement the moment the directory grows.
- If a re-run changes a value, every article quoting it is wrong until it is edited — the prose, the
  summary, the source line and the chart, not whichever one is remembered.

## 6. Corrections

This section exists because both of these reached readers.

**2026-08-11 — `opening_range.py`, event count.** The published article said 20,630 opening-range
breakouts; the first committed run produced 20,650. The article's figures had come from two scratch
scripts with slightly different sampling, and nothing tied them together. The article was corrected to
the committed script, which became the single source of truth.

**2026-08-17 — a claim that was never measured.** An article published on 2 August asserted that a
~60% fade rate was "not an artifact of our selection — it is there in the raw candidate pool before
any filtering". It was not: unfiltered, the rate is **49.99%**.

The sentence stood for **fifteen days**, and a second article was written on top of it. For the last
**nine** of those days the contradicting measurement already existed — `horizon_sweep.py`, run on
8 August — and nobody reconciled the two. Once we did start looking, the cause was attributed to the
wrong stage twice (the magnitude band, then the one-per-session pick) before it was located in the
spacing rule. Both articles were corrected on 17 August.

Three things came out of that, and all three are cheap:

1. A new measurement can falsify an old article. When a new script measures anything an existing
   article asserts, the articles have to be re-read, not just the new output.
2. "It is not a selection effect" is a claim requiring a measurement, exactly like a percentage is.
   That sentence was written from intuition and shipped through a linter that only checks numbers.
3. A chart caption is where a number gets quoted from, because the chart travels without the article.
   Captions now carry the reference line.
