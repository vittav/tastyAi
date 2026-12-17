"""Download RecipeNLG and load only the Gathered rows with the columns we need."""

from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds
from huggingface_hub import hf_hub_download

REPO_ID = "Mahimas/recipenlg"
# Hugging Face's auto-converted Parquet export of RecipeNLG.csv.
REVISION = "refs/convert/parquet"
RAW_FILES = tuple(f"default/train/{i:04d}.parquet" for i in range(5))

ROW_INDEX_COLUMN = "Unnamed: 0"
COLUMNS = [ROW_INDEX_COLUMN, "title", "ingredients", "directions", "link", "source", "NER"]
KEPT_SOURCE = "Gathered"


def download_raw(
    raw_dir: Path,
    downloader: Callable[..., str] = hf_hub_download,
) -> list[Path]:
    """Return the raw Parquet files under `raw_dir`, downloading only the missing ones."""
    paths = []
    for filename in RAW_FILES:
        path = raw_dir / filename
        if not path.exists():
            downloader(
                repo_id=REPO_ID,
                repo_type="dataset",
                revision=REVISION,
                filename=filename,
                local_dir=str(raw_dir),
            )
        paths.append(path)
    return paths


def load_gathered(paths: list[Path]) -> pd.DataFrame:
    """Read only the needed columns, filtering `source == "Gathered"` while scanning."""
    dataset = ds.dataset([str(p) for p in paths], format="parquet")
    table = dataset.to_table(columns=COLUMNS, filter=ds.field("source") == KEPT_SOURCE)
    df = table.to_pandas()
    return df.rename(columns={ROW_INDEX_COLUMN: "row_index"}).reset_index(drop=True)
