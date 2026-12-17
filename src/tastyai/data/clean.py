"""Parse the stringified list columns and drop broken, thin and duplicate recipes."""

import ast
import json

import pandas as pd

LIST_COLUMNS = {"ingredients": "ingredients", "directions": "directions", "NER": "ner"}
MIN_INGREDIENTS = 3
MAX_INGREDIENTS = 30
MIN_STEPS = 2


def parse_list(value: object) -> list[str] | None:
    """Parse a stringified list of strings; None when it isn't one."""
    if not isinstance(value, str):
        return None
    try:
        parsed = json.loads(value)
    except ValueError:
        try:
            parsed = ast.literal_eval(value)
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            return None
    if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
        return None
    return [item.strip() for item in parsed if item.strip()]


def parse_lists(df: pd.DataFrame) -> pd.DataFrame:
    """Turn the list columns into real lists and drop rows where any of them can't be parsed.

    Rows without a usable title are dropped here too: they're broken in the same way.
    """
    out = df.copy()
    for raw_name, name in LIST_COLUMNS.items():
        out[name] = out[raw_name].map(parse_list)
    if "NER" in out.columns:
        out = out.drop(columns="NER")
    ok = out[list(LIST_COLUMNS.values())].notna().all(axis=1) & _has_title(out["title"])
    out = out[ok].reset_index(drop=True)
    out["title"] = out["title"].str.strip()
    return out


def _has_title(titles: pd.Series) -> pd.Series:
    return titles.map(lambda t: isinstance(t, str) and bool(t.strip()))


def _list_len(value: object) -> int:
    """Length of the parsed list, or -1 when it can't be parsed."""
    parsed = parse_list(value)
    return -1 if parsed is None else len(parsed)


def _right_size(n_ingredients: pd.Series, n_steps: pd.Series) -> pd.Series:
    return n_ingredients.between(MIN_INGREDIENTS, MAX_INGREDIENTS) & (n_steps >= MIN_STEPS)


def title_key(title: str) -> str:
    return " ".join(title.lower().split())


def dedupe_titles(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the first recipe (in original row order) for each normalized title."""
    ordered = df.sort_values("row_index", kind="stable")
    keys = ordered["title"].map(title_key)
    return ordered[~keys.duplicated(keep="first")].reset_index(drop=True)


def clean_recipes(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Drop unparseable, thin and duplicate recipes (in that order) and parse the survivors.

    The filters only look at list lengths, so the full raw data is never held as Python
    lists at once; only the survivors are parsed for real. Returns row counts per step.
    """
    lengths = {name: df[raw_name].map(_list_len) for raw_name, name in LIST_COLUMNS.items()}
    parsed = _has_title(df["title"])
    for n in lengths.values():
        parsed &= n >= 0
    not_thin = parsed & _right_size(lengths["ingredients"], lengths["directions"])
    survivors = dedupe_titles(df[not_thin])
    counts = {
        "parsed": int(parsed.sum()),
        "not_thin": int(not_thin.sum()),
        "deduped": len(survivors),
    }
    out = parse_lists(survivors)
    out = out.assign(id=out["row_index"].astype("int64"))
    return out, counts
