"""RecipeNLG -> data/recipes_clean.parquet.

Usage: python -m tastyai.data.pipeline --sample-size 30000
"""

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from tastyai.data.carbs import carb_level
from tastyai.data.clean import clean_recipes
from tastyai.data.cooking_time import estimate_time
from tastyai.data.cuisine import tag_cuisine
from tastyai.data.diet import diet_tags
from tastyai.data.load import download_raw, load_gathered
from tastyai.data.sample import SampleResult, sample_recipes

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"
OUTPUT_PATH = DATA_DIR / "recipes_clean.parquet"
DEFAULT_SAMPLE_SIZE = 30_000
DEFAULT_SEED = 42

OUTPUT_COLUMNS = [
    "id",
    "title",
    "ingredients",
    "directions",
    "ner",
    "link",
    "total_time_min",
    "time_is_estimated",
    "carb_level",
    "cuisine",
    "diet_tags",
]


@dataclass
class PipelineResult:
    recipes: pd.DataFrame
    sample: SampleResult
    counts: dict[str, int] = field(default_factory=dict)


def add_derived_fields(df: pd.DataFrame) -> pd.DataFrame:
    times = df["directions"].map(estimate_time)
    return df.assign(
        total_time_min=times.map(lambda t: t[0]).astype("int64"),
        time_is_estimated=times.map(lambda t: t[1]).astype(bool),
        carb_level=df["ner"].map(carb_level),
        cuisine=[tag_cuisine(t, n) for t, n in zip(df["title"], df["ner"], strict=True)],
        diet_tags=[diet_tags(n, i) for n, i in zip(df["ner"], df["ingredients"], strict=True)],
    )


def run_pipeline(raw: pd.DataFrame, sample_size: int, seed: int) -> PipelineResult:
    """Clean, derive fields and sample. `raw` holds only Gathered rows (see load_gathered)."""
    counts = {"loaded": len(raw)}
    cleaned, clean_counts = clean_recipes(raw)
    counts.update(clean_counts)
    derived = add_derived_fields(cleaned)
    sample = sample_recipes(derived, sample_size, seed)
    counts["sampled"] = len(sample.recipes)
    return PipelineResult(recipes=sample.recipes[OUTPUT_COLUMNS], sample=sample, counts=counts)


def print_report(result: PipelineResult) -> None:
    recipes = result.recipes
    print("Row counts per step:")
    for step, count in result.counts.items():
        print(f"  {step:<10} {count:>10,}")

    sample = result.sample
    if sample.short_by:
        print(
            f"Note: fewer recipes survived cleaning than the sample size "
            f"({len(recipes):,} < {sample.requested:,}); kept all of them."
        )
    if sample.topped_up_other:
        print(f"Note: not enough known-cuisine recipes; topped up with "
              f"{sample.topped_up_other:,} extra 'other' recipes.")  # fmt: skip
    if sample.topped_up_known:
        print(f"Note: not enough 'other' recipes; topped up with "
              f"{sample.topped_up_known:,} extra known-cuisine recipes.")  # fmt: skip

    for column in ["carb_level", "cuisine", "time_is_estimated"]:
        print(f"\n{column}:")
        for value, count in recipes[column].value_counts().items():
            print(f"  {str(value):<14} {count:>8,}")

    if len(recipes):
        quantiles = recipes["total_time_min"].quantile([0.1, 0.25, 0.5, 0.75, 0.9]).astype(int)
        print("\ntotal_time_min quantiles:")
        for q, minutes in quantiles.items():
            print(f"  p{int(q * 100):<3} {minutes:>6} min")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args(argv)

    raw = load_gathered(download_raw(args.raw_dir))
    result = run_pipeline(raw, sample_size=args.sample_size, seed=args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.recipes.to_parquet(args.output, index=False)
    print_report(result)
    print(f"\nWrote {len(result.recipes):,} recipes to {args.output}")


if __name__ == "__main__":
    main()
