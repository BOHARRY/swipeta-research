# Input data

**The market data is not in this repository and cannot be.** The 1-minute bars these studies scan are
licensed from a commercial vendor; redistributing them is not something the licence allows. It is
about 800MB for the universe and period below.

What is published instead: the code, the exact universe, the exact date range, and the aggregated
outputs in `results/`. That is enough to audit every number in an article. To *re-derive* one you need
equivalent bars of your own — from any vendor, in the format below.

## Expected format

One Parquet file per symbol, named `<SYMBOL>-clean.parquet`, in the directory passed as `--bars` (or
`BARS_DIR`):

```
data/bars/AAPL-clean.parquet
data/bars/AMD-clean.parquet
...
```

Each file holds **1-minute bars**. Column names are matched case-insensitively, and the loader accepts
any one of `datetime` / `timestamp` / `date` / `time` for the timestamp:

| Column | Type | Notes |
|---|---|---|
| `datetime` (or `timestamp` / `date` / `time`) | timestamp | **US/Eastern wall clock.** If tz-aware it is localized away, so a UTC column will silently shift the session — convert to ET first |
| `open`, `high`, `low`, `close` | float | |
| `volume` | float | only `confirmation_rules.py` reads it |

Extra columns are ignored. Bars outside the regular session are filtered out by each script
(09:30–15:59 ET, i.e. minutes 570–959 past midnight), so the file may contain extended hours.

The scripts aggregate 1-minute bars into 5-minute buckets themselves — first open, max high, min low,
last close — bucketed on the wall clock, not on a rolling window. **Do not pre-aggregate.**

## Gaps

Every study requires its decision window to be **gap-free**: bucket indices must be contiguous across
the lookback and the forecast horizon, or the row is dropped. This is checked rather than assumed, so
a sparse or partially-missing symbol produces fewer rows rather than wrong ones.

## Universe and period used for the published numbers

```
AAPL AMD AMZN COIN DIA GOOGL IWM JNJ KO MSFT NVDA PG
PLTR QQQ SMH SPY TSLA WMT XLE XLF XLU XLV
```

22 symbols, **2022-03-07 to 2026-06-30**, regular session only.

The start date is not arbitrary and should not be moved earlier: before 2022-03-07 the source feed's
consolidated coverage differs, and bars from that era would be mixed in with nothing marking them as
different.

**The universe is pinned in each script as an explicit list, never globbed from disk.** A glob over a
shared bar directory silently redefines the measurement when the directory grows — which happened once
here, and is why the lists are hard-coded. To measure a wider universe, write a new list and a new
output file rather than editing an existing one.

---

# The question bank (`bank_balance.py` only)

`bank_balance.py` does not read bars. It reads the shipped question bank — one JSON object per line —
passed as `--pool` (or `BANK_JSONL`):

```bash
python research/bank_balance.py --pool /path/to/bank.jsonl
```

It touches four fields and ignores everything else, so any file with these will work:

| Field | Type | Notes |
|---|---|---|
| `answer` | `"up"` or `"down"` | the outcome the question settles to |
| `symbol` | string | used for a cut that is computed but not published |
| `decision_ts` | ISO timestamp | only the year is read |
| `tags.time_bucket` | string | `open` / `morning` / `midday` / `afternoon` / `power-hour` |

⚠️ The `answer` key is matched **with its key name**, because `up` and `down` also appear as values
elsewhere in a record. A looser match counts those and quietly shifts the result.

The bank itself is not published here: it is the product. What is published is the balance
measurement computed from it, in `results/bank_balance.json`.
