"""How good does a player with no skill at all look? — the measurement behind
/learn/why-swipeta-is-not-duolingo-for-trading

WHY THIS FILE IS IN THE REPO: see the repository README. Unlike the other scripts here this one needs
no market data at all — it is exact combinatorics — but it is committed for the same reason: an
article publishes the numbers, so the derivation has to be readable and re-runnable.

⚠️ Run by hand, never in a build.

THE QUESTION. In a language app a correct answer means you knew the word: the answer existed before
you were asked. In a chart-reading app the "correct" answer is what the market happened to do next,
which was not determined at the decision point — so a correct answer is evidence about you only in
aggregate. This quantifies "only in aggregate": what a coin-flipping player scores, how long a coin's
winning streaks get, and how many answers it takes before real skill is distinguishable from luck.

Exact throughout. Scores are binomial; longest-run probabilities come from a dynamic program over
(answers used, current run, best run so far), not simulation, so there is no seed and no noise.
Sample sizes use the standard one-sample proportion test against p0 = 0.5, which is the bank's
deliberate 50/50 split — the same formula the app uses to decide when a lean is real.

    python research/coin_vs_skill.py
"""
from __future__ import annotations

import argparse
import json
import os
from math import comb, sqrt
from pathlib import Path
from statistics import NormalDist

ROOT = Path(__file__).resolve().parents[1]
_ap = argparse.ArgumentParser(description=(__doc__ or "").strip().splitlines()[0])
_ap.add_argument("--out", default=None, help="override the output JSON path")
_ARGS, _ = _ap.parse_known_args()
OUT = Path(_ARGS.out) if _ARGS.out else ROOT / "results" / "coin_vs_skill.json"
SESSIONS = [20, 50, 100]
STREAKS = [5, 7, 10]
SKILLS = [0.70, 0.65, 0.60, 0.55, 0.52]
POWER, ALPHA = 0.80, 0.05


def at_least(n: int, k: int, p: float = 0.5) -> float:
    """P(at least k correct out of n)."""
    return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


def longest_run_at_least(n: int, r: int, p: float = 0.5) -> float:
    """P(longest run of correct answers >= r), exact.

    DP over (current run length) with an absorbing state once r has been reached. Cheap and exact,
    which matters here: this number is the whole point of the article's central paragraph and a
    Monte Carlo estimate would put a confidence interval on something that has a closed form.
    """
    if r > n:
        return 0.0
    state = {0: 1.0}          # current trailing run length -> probability (absorbing state kept out)
    reached = 0.0
    for _ in range(n):
        nxt: dict[int, float] = {}
        for run, prob in state.items():
            hit = run + 1
            if hit >= r:
                reached += prob * p
            else:
                nxt[hit] = nxt.get(hit, 0.0) + prob * p
            nxt[0] = nxt.get(0, 0.0) + prob * (1 - p)
        state = nxt
    return reached


def answers_needed(p1: float, p0: float = 0.5) -> int:
    """One-sample proportion test: answers to detect p1 against p0 at the given power/alpha."""
    za = NormalDist().inv_cdf(1 - ALPHA / 2)
    zb = NormalDist().inv_cdf(POWER)
    n = (za * sqrt(p0 * (1 - p0)) + zb * sqrt(p1 * (1 - p1))) ** 2 / (p1 - p0) ** 2
    return int(-(-n // 1))


def per_side_needed(p1: float, p2: float) -> int:
    """TWO-sample proportion test: answers PER SIDE to tell two situation slices apart.

    ⚠️ A DIFFERENT TEST FROM `answers_needed`, and the two are easy to confuse because the numbers
    land near each other. `answers_needed` asks "is this player above 50%?" against a fixed p0.
    This asks "is slice A different from slice B?", where both sides are estimated and both carry
    error — which is why it needs a sample on each side rather than one total. Detecting a
    ten-point gap (55 vs 45) needs ~391 per side; detecting a 55% player against the bank's 50%
    needs ~783 answers in total. That 783 ≈ 2 × 391 is a coincidence of these particular inputs,
    not a derivation, and no article may present it as one.
    """
    za = NormalDist().inv_cdf(1 - ALPHA / 2)
    zb = NormalDist().inv_cdf(POWER)
    pbar = (p1 + p2) / 2
    n = (za * sqrt(2 * pbar * (1 - pbar)) + zb * sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p1 - p2) ** 2
    return int(-(-n // 1))


def main() -> None:
    pct = lambda x: round(100 * x, 2)
    out = {
        "method": {
            "scores": "exact binomial, p = 0.5",
            "streaks": "exact dynamic program over run length, p = 0.5",
            "sample_size": f"one-sample proportion test against p0 = 0.5, {int(POWER*100)}% power, "
                           f"{int(ALPHA*100)}% two-sided",
            "slice_comparison": f"TWO-sample proportion test between two situation slices, "
                                f"{int(POWER*100)}% power, {int(ALPHA*100)}% two-sided, reported "
                                f"per side",
        },
        "a_coin_flipping_player": {
            f"{n}_answers": {
                "scores_at_least_60pct": pct(at_least(n, -(-int(0.6 * n) // 1))),
                "scores_at_least_65pct": pct(at_least(n, -(-int(0.65 * n) // 1))),
                "scores_at_least_70pct": pct(at_least(n, -(-int(0.7 * n) // 1))),
                "longest_streak": {f"at_least_{r}": pct(longest_run_at_least(n, r)) for r in STREAKS},
            }
            for n in SESSIONS
        },
        "answers_to_detect_real_skill": {f"{int(p*100)}pct_player": answers_needed(p) for p in SKILLS},
        "answers_per_side_to_separate_two_slices": {
            f"{int(gap*100)}pt_gap": per_side_needed(0.5 + gap / 2, 0.5 - gap / 2)
            for gap in (0.20, 0.10, 0.05)
        },
    }
    # The single sentence the article is built on.
    out["headline"] = {
        "n": 20,
        "coin_scores_13_or_more_pct": pct(at_least(20, 13)),
        "coin_gets_a_run_of_5_pct": pct(longest_run_at_least(20, 5)),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
