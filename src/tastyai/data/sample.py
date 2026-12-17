"""Seeded sample: two thirds (rounded up) known cuisine, the rest "other"."""

import math
from dataclasses import dataclass

import pandas as pd

from tastyai.data.cuisine import OTHER


@dataclass(frozen=True)
class SampleResult:
    recipes: pd.DataFrame
    requested: int
    short_by: int = 0  # fewer recipes survived cleaning than requested
    topped_up_known: int = 0  # known-cuisine recipes taken beyond their share
    topped_up_other: int = 0  # "other" recipes taken beyond their share


def sample_recipes(df: pd.DataFrame, n: int, seed: int) -> SampleResult:
    ordered = df.sort_values("id", kind="stable").reset_index(drop=True)
    if len(ordered) <= n:
        return SampleResult(ordered, requested=n, short_by=n - len(ordered))

    is_known = ordered["cuisine"] != OTHER
    known, other = ordered[is_known], ordered[~is_known]
    want_known = math.ceil(2 * n / 3)
    want_other = n - want_known

    take_known = min(want_known, len(known))
    take_other = min(n - take_known, len(other))
    take_known = n - take_other  # fills the gap when "other" is short

    picked = pd.concat(
        [
            known.sample(n=take_known, random_state=seed),
            other.sample(n=take_other, random_state=seed),
        ]
    )
    return SampleResult(
        recipes=picked.sort_values("id", kind="stable").reset_index(drop=True),
        requested=n,
        topped_up_known=max(0, take_known - want_known),
        topped_up_other=max(0, take_other - want_other),
    )
