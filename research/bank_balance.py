"""Is the question bank actually 50/50? — the measurement behind a claim we kept asserting.

WHY THIS FILE IS IN THE REPO: see the repository README.

⚠️ Run by hand, never in a build. It reads the shipped question bank; see data/README.md.

── THE CLAIM THIS CHECKS ─────────────────────────────────────────────────────────────────────────
Several articles cite `coin_vs_skill.py` "against the question bank's 50/50 split", and that script
assumes p0 = 0.5 everywhere — every sample size, every streak probability, every "a coin would score
this" figure rests on it. The assumption was never measured. It was inherited from the generator's
balancing stage, which forces an equal up/down count by construction.

That is a good reason to expect balance. It is not a measurement, and it is not the thing players
answer: that stage balances the SELECTED pool, and what ships is a slice of that pool.
A slice of a balanced set is not balanced unless something keeps it so.

⚠️ AND THE HEADLINE NUMBER IS THE WRONG ONE TO CHECK ALONE. A bank that is 50.0% up overall can be
58% up in the opening half hour, or on one symbol, or in one year — and a player who mostly answers
one slice meets that slice's rate, not the headline. The stratification here exists for the same
reason it does in confirmation_rules.py: an aggregate can be exactly right and still be wrong
everywhere you actually look.

⚠️ THE SYMBOL CUT IS COMPUTED BUT NOT PUBLISHED. It is the live universe and its per-symbol
inventory. It also carries no finding: across 50 symbols at alpha = 0.05, the two cells under
p = 0.05 are what testing 50 things looks like. results/bank_balance.json reports the
time-bucket and year cuts only.

WHAT IS AND IS NOT MEASURED. This counts the outcome label the bank ships with each question. It
says nothing about whether the questions are equally *hard* in each direction, which is a different
claim and needs answer data to test.

    python research/bank_balance.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import NormalDist

ROOT = Path(__file__).resolve().parents[1]
_ap = argparse.ArgumentParser(description=(__doc__ or "").strip().splitlines()[0])
_ap.add_argument("--pool", default=os.environ.get("BANK_JSONL", "data/bank.jsonl"),
                 help="the shipped question bank, one JSON object per line; see data/README.md")
_ap.add_argument("--out", default=None, help="override the output JSON path")
_ARGS, _ = _ap.parse_known_args()
POOL = Path(_ARGS.pool) if Path(_ARGS.pool).is_absolute() else ROOT / _ARGS.pool
OUT = Path(_ARGS.out) if _ARGS.out else ROOT / "results" / "bank_balance.json"

# Field-level regexes rather than json.loads per line: each record carries four OHLCV arrays and the
# file is ~500MB, so parsing it whole costs minutes for four fields. ⚠️ `answer` is matched with its
# key so the 'up'/'down' values inside `baselines` cannot be picked up by mistake.
RE_ANSWER = re.compile(rb'"answer":\s*"(up|down)"')
RE_SYMBOL = re.compile(rb'"symbol":\s*"([A-Z.]+)"')
RE_BUCKET = re.compile(rb'"time_bucket":\s*"([a-z-]+)"')
RE_YEAR = re.compile(rb'"decision_ts":\s*"(\d{4})')

# A slice smaller than this is not evidence of anything; reporting its percentage as a finding is how
# a 12-question cell becomes a headline.
MIN_SLICE = 500


def two_sided_p(up: int, n: int) -> float:
    """Normal approximation to the binomial against p0 = 0.5. n is in the thousands here."""
    if n == 0:
        return 1.0
    z = abs(up - n / 2) / (0.5 * n ** 0.5)
    return round(2 * (1 - NormalDist().cdf(z)), 6)


def share(c: Counter) -> float:
    n = c["up"] + c["down"]
    return round(100 * c["up"] / n, 3) if n else 0.0


def main() -> None:
    if not POOL.is_file():
        raise SystemExit(f"No question bank at {POOL}. See data/README.md for the input format.")

    total = Counter()
    by_symbol: dict[str, Counter] = defaultdict(Counter)
    by_bucket: dict[str, Counter] = defaultdict(Counter)
    by_year: dict[str, Counter] = defaultdict(Counter)

    with POOL.open("rb") as fh:
        for line in fh:
            m = RE_ANSWER.search(line)
            if not m:
                continue
            answer = m.group(1).decode()
            total[answer] += 1
            for regex, table in ((RE_SYMBOL, by_symbol), (RE_BUCKET, by_bucket), (RE_YEAR, by_year)):
                hit = regex.search(line)
                if hit:
                    table[hit.group(1).decode()][answer] += 1

    n = total["up"] + total["down"]
    if not n:
        raise SystemExit(f"{POOL} parsed to zero questions — check the record format.")

    def cut(table: dict[str, Counter]) -> dict:
        out = {}
        for key, c in sorted(table.items()):
            size = c["up"] + c["down"]
            if size < MIN_SLICE:
                continue
            out[key] = {"n": size, "up_share_pct": share(c), "p_vs_50": two_sided_p(c["up"], size)}
        return out

    symbols, buckets, years = cut(by_symbol), cut(by_bucket), cut(by_year)
    slices = [{"cut": name, "key": k, **v}
              for name, table in (("symbol", symbols), ("time_bucket", buckets), ("year", years))
              for k, v in table.items()]
    worst = sorted(slices, key=lambda s: abs(50 - s["up_share_pct"]), reverse=True)[:5]

    result = {
        "method": {
            "measures": "the outcome label shipped with each question, not its difficulty",
            "test": "two-sided normal approximation to the binomial against p0 = 0.5",
            "min_slice": MIN_SLICE,
            "min_slice_note": "smaller cells are counted in the total but not reported as slices",
        },
        "bank": {"file": POOL.name, "questions": n},
        "overall": {
            "up": total["up"], "down": total["down"],
            "up_share_pct": share(total), "p_vs_50": two_sided_p(total["up"], n),
        },
        "by_time_bucket": buckets,
        "by_year": years,
        "by_symbol": symbols,
        "most_skewed_slices": worst,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("bank", "overall", "by_time_bucket", "most_skewed_slices")},
                     indent=2))
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
