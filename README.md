# swipeta-research

Reproducible research on chart-reading, market patterns, and noisy feedback behind SwipeTA.

Every quantitative claim published at [swipeta.net/learn](https://www.swipeta.net/learn) is backed by
a script in `research/` and its committed output in `results/`. This repository exists so that a
number in an article can be checked rather than taken on trust.

**It is a research appendix, not the product.** No application code, no backend, no question bank.

## Layout

```
research/   the measurement scripts — one per study, no shared framework
results/    each script's committed JSON output, aggregated statistics only
data/       README describing the expected input; the bars themselves are NOT here
docs/       methodology, scope and known limitations
```

## What each script measures

| Script | Output | Question | Article |
|---|---|---|---|
| [`engulfing_definitions.py`](research/engulfing_definitions.py) | [`engulfing_definitions.json`](results/engulfing_definitions.json) | What is the unconditional base rate, and do four published readings of the engulfing candle beat a matched control? | [An ordinary bar goes up 51.73% of the time](https://www.swipeta.net/learn/an-ordinary-bar-goes-up-51-percent-of-the-time) |
| [`confirmation_rules.py`](research/confirmation_rules.py) | [`confirmation_rules.json`](results/confirmation_rules.json) | Do five common confirmation rules improve a directional read once you stratify properly? | [Every rule was significant. Almost none of them mattered.](https://www.swipeta.net/learn/every-rule-was-significant-almost-none-of-them-mattered) |
| [`opening_range.py`](research/opening_range.py) | [`opening_range.json`](results/opening_range.json) | Does an opening-range breakout predict direction, and what does the false-breakout rate actually measure? | [An opening-range breakout tells you almost nothing about direction](https://www.swipeta.net/learn/an-opening-range-breakout-tells-you-almost-nothing-about-direction) |
| [`session_readability.py`](research/session_readability.py) | [`session_readability.json`](results/session_readability.json) | How does move size, and the share of moves that go up, vary across the session? | [The open is not easier to call. It is easier to see.](https://www.swipeta.net/learn/the-open-is-not-easier-to-call-it-is-easier-to-see) |
| [`horizon_sweep.py`](research/horizon_sweep.py) | [`horizon_sweep.json`](results/horizon_sweep.json) | What changes when the forecast horizon moves from 5 minutes to 120? | [Why the next 15 minutes, and not the next 5 or the next 120](https://www.swipeta.net/learn/why-the-next-15-minutes-and-not-the-next-5-or-the-next-120) |
| [`coin_vs_skill.py`](research/coin_vs_skill.py) | [`coin_vs_skill.json`](results/coin_vs_skill.json) | How good does a player with no skill look, and how many calls before skill is distinguishable from luck? | [How many calls before your record means anything](https://www.swipeta.net/learn/how-many-calls-before-your-record-means-anything), [We celebrate a streak that a coin gets 81 percent of the time](https://www.swipeta.net/learn/we-celebrate-a-streak-that-a-coin-gets-81-percent-of-the-time) and four others |
| [`bank_balance.py`](research/bank_balance.py) | [`bank_balance.json`](results/bank_balance.json) | Is the question bank actually the 50/50 split several articles assume, and is it balanced inside each slice as well as overall? | the assumption behind [How many calls before your record means anything](https://www.swipeta.net/learn/how-many-calls-before-your-record-means-anything) and seven others |

`coin_vs_skill.py` is exact combinatorics and needs no market data — it runs anywhere in under a
second, and is the quickest way to check that a published figure matches its derivation.

`bank_balance.py` takes the question bank rather than bars, and its output is published in part:
the time-bucket and year cuts are here, the per-symbol cut is not. The reason is in the script's
header — it is the live universe and its inventory, and it carries no finding anyway.

## Running one

```bash
pip install -r requirements.txt
python research/opening_range.py --bars /path/to/bars
```

`--bars` (or the `BARS_DIR` environment variable) points at a directory of 1-minute bars; see
[`data/README.md`](data/README.md) for the expected format. Each script prints its result and
rewrites its file in `results/`. Minutes, not seconds — they scan four years of 1-minute bars across
22 symbols.

## Scope, and what it does not license

The universe is **22 US equities and ETFs**, 5-minute buckets aggregated from 1-minute bars,
**regular session only**, **2022-03-07 to 2026-06-30**. Nothing here is evidence about other markets,
other periods, other bar sizes or the overnight session — and several of the studies are about
exactly that distinction. [`docs/methodology.md`](docs/methodology.md) states the limitations before
the results.

One exception: `bank_balance.py` measures the question bank rather than the tape, so its universe is
the bank's, not the 22 symbols above. It is a check on a stated property of the product, not a
market finding.

None of these studies model a stop, a target, position sizing, slippage or commission. They measure
direction over a fixed horizon. **A directional edge measured this way is not a trading strategy and
is not investment advice.**

## Why the raw bars are not here

The underlying 1-minute market data is licensed from a commercial vendor and cannot be redistributed.
What is published instead is the code, the exact universe and date range, and the aggregated outputs
— which is enough to audit every number in an article, and enough for anyone with equivalent data to
re-derive it. See [`data/README.md`](data/README.md).

## Reproducibility and AI assistance

The analysis here was produced by the committed scripts. The market data they read is licensed and
cannot be redistributed, so what is committed beside each script is its **output**: every figure
quoted in an article can be checked against `results/` without access to the bars, and re-derived
from equivalent bars by anyone who has them.

Each publication set is tagged by date — `v2026.08.25` is the first. A tag pins the exact scripts and
outputs that produced the figures live at that moment, which is what to cite when a number needs to
be checked against the state it came from. Links in this README always point at the latest.

AI tools assisted with parts of the implementation, as disclosed in the `Co-Authored-By` trailers in
this repository's commit history. The authors reviewed the methodology, validated the outputs, and
remain responsible for every published claim.

We do not ask readers to trust how the code was written. We ask them to inspect the assumptions,
re-derive the results with equivalent data, and challenge what they find. If a number here is wrong,
this repository should hold what is needed to demonstrate it.

### What that looks like when it catches us

An article published on 2 August asserted that a ~60% "fade the last candle" rate was "there in the
raw candidate pool before any filtering". It was not. Unfiltered, on the same symbols and period,
the rate is 49.99% — a coin.

The sentence stood for fifteen days, and a second article was written on top of it. **For the last
nine of those days we already had the measurement that contradicted it** — `horizon_sweep.py`, run
on 8 August — and nobody reconciled the two. Once we started looking we then blamed the wrong stage
twice, first the magnitude band and then the one-per-session pick, before locating it in the spacing
rule. Both articles were corrected on 17 August, and the second one is about the error:

https://www.swipeta.net/learn/the-line-we-added-to-keep-answers-independent-made-them-biased

Both corrections, and the practices that changed because of them, are recorded in
[`docs/methodology.md`](docs/methodology.md#6-corrections).

## Conventions these scripts follow

Stated here because they are the part worth copying, and because two of them were learned by
publishing the mistake first:

- **The committed JSON is the source of truth for a published number.** Prose rounds it; it never
  restates it from memory.
- **The null hypothesis is an unselected bar, never a coin.** Over this universe an ordinary 5-minute
  bar is followed by a higher close 15 minutes later 51.73% of the time. A rule scoring 51% is
  *behind* an average bar — but a z-test against 50% will call it significant and positive.
- **Better still, match the control.** Compare each occurrence with non-pattern bars in the same
  symbol × year × hour × ATR-tercile cell, and sum expected counts across strata.
- **The stratum must include the thing being chosen.** Leaving the call's own direction out of the
  cell key let upward drift arrive as the rule's effect; adding it halved two measured effects.
- **A normaliser must not be computed from the thing it is normalising.** A same-session rolling ATR
  is stretched by the opening bars it would be used to judge, and silently excludes the open.
- **Say what the unit of independence is.** 22 correlated symbols break out together, so intervals
  are bootstrapped over trading days, not over rows.

## Licence

Code in `research/` is MIT (see `LICENSE`). The contents of `results/` and `docs/` are CC BY 4.0 —
reuse them with attribution to SwipeTA and a link to this repository (see `LICENSE-DATA.md`).
Neither licence covers the underlying market data, which is not distributed here.

## Contact

Corrections are welcome as issues, including corrections that make a published article wrong — that
has happened twice, and both times the article was edited. One of the two is written up above.
