"""Requirement: Load the raw dataset."""

from pathlib import Path

import pandas as pd

from tastyai.data.load import RAW_FILES, download_raw, load_gathered


def _write_raw_parquet(path: Path) -> None:
    pd.DataFrame(
        {
            "Unnamed: 0": [0, 1, 2],
            "title": ["A", "B", "C"],
            "ingredients": ['["a"]', '["b"]', '["c"]'],
            "directions": ['["x"]', '["y"]', '["z"]'],
            "link": ["l0", "l1", "l2"],
            "source": ["Gathered", "Recipes1M", "Gathered"],
            "NER": ['["a"]', '["b"]', '["c"]'],
        }
    ).to_parquet(path)


def test_only_gathered_recipes_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "0000.parquet"
    _write_raw_parquet(path)

    df = load_gathered([path])

    assert set(df["source"]) == {"Gathered"}
    assert df["row_index"].tolist() == [0, 2]
    assert set(df.columns) == {
        "row_index",
        "title",
        "ingredients",
        "directions",
        "link",
        "source",
        "NER",
    }


def test_cached_download_is_reused(tmp_path: Path) -> None:
    for name in RAW_FILES:
        cached = tmp_path / name
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(b"cached")

    calls: list[str] = []

    def fake_downloader(**kwargs: str) -> str:
        calls.append(kwargs["filename"])
        return ""

    paths = download_raw(tmp_path, downloader=fake_downloader)

    assert calls == []
    assert paths == [tmp_path / name for name in RAW_FILES]


def test_missing_files_are_downloaded(tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_downloader(**kwargs: str) -> str:
        calls.append(kwargs["filename"])
        target = Path(kwargs["local_dir"]) / kwargs["filename"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"downloaded")
        return str(target)

    download_raw(tmp_path, downloader=fake_downloader)

    assert calls == list(RAW_FILES)
