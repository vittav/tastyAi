"""Requirement: Clean the recipes."""

from tastyai.data.clean import clean_recipes, dedupe_titles, parse_list, parse_lists

from conftest import raw_row


def test_stringified_lists_are_parsed() -> None:
    assert parse_list('["1 c. sugar", "2 eggs"]') == ["1 c. sugar", "2 eggs"]


def test_parse_lists_turns_columns_into_lists(make_raw) -> None:
    df = parse_lists(make_raw([raw_row(0, ingredients=["1 c. sugar", "2 eggs", "salt"])]))

    assert df.loc[0, "ingredients"] == ["1 c. sugar", "2 eggs", "salt"]
    assert isinstance(df.loc[0, "directions"], list)
    assert isinstance(df.loc[0, "ner"], list)


def test_titles_are_stripped(make_raw) -> None:
    df = parse_lists(make_raw([raw_row(0, title="Fudge(Microwave)  ")]))

    assert df.loc[0, "title"] == "Fudge(Microwave)"


def test_unparseable_value_returns_none() -> None:
    assert parse_list('["1 c. sugar", "2 eggs"') is None
    assert parse_list("not a list") is None
    assert parse_list('{"a": 1}') is None


def test_unparseable_rows_are_dropped(make_raw) -> None:
    df = make_raw(
        [
            raw_row(0),
            raw_row(1, ingredients='["broken", '),
            raw_row(2, directions="nope"),
            raw_row(3, ner="[1, 2"),
        ]
    )

    assert parse_lists(df)["row_index"].tolist() == [0]


def test_thin_recipes_are_dropped(make_raw) -> None:
    three = ["a", "b", "c"]
    two_steps = ["one", "two"]
    df = make_raw(
        [
            raw_row(0, title="R0", ingredients=three, directions=two_steps),
            raw_row(1, title="R1", ingredients=["a", "b"], directions=two_steps),
            raw_row(2, title="R2", ingredients=three, directions=["only one"]),
            raw_row(3, title="R3", ingredients=[f"i{n}" for n in range(31)], directions=two_steps),
            raw_row(4, title="R4", ingredients=[f"i{n}" for n in range(30)], directions=two_steps),
            raw_row(5, title="R5", ingredients=["a", "b", "c", "  "], directions=["one", ""]),
        ]
    )

    cleaned, _ = clean_recipes(df)

    assert cleaned["id"].tolist() == [0, 4]


def test_duplicate_titles_keep_the_first(make_raw) -> None:
    df = parse_lists(
        make_raw(
            [
                raw_row(0, title="Apple Pie"),
                raw_row(1, title="  apple   PIE "),
                raw_row(2, title="Cherry Pie"),
            ]
        )
    )

    assert dedupe_titles(df)["row_index"].tolist() == [0, 2]


def test_dedupe_happens_after_thin_filter(make_raw) -> None:
    df = make_raw(
        [
            raw_row(0, title="Apple Pie", ingredients=["a"]),  # too thin, dropped first
            raw_row(1, title="Apple Pie"),
        ]
    )

    cleaned, _ = clean_recipes(df)

    assert cleaned["id"].tolist() == [1]


def test_stable_id_from_original_row_index(make_raw) -> None:
    df = make_raw([raw_row(10), raw_row(11, ingredients=["a"]), raw_row(42, title="Other")])

    cleaned, _ = clean_recipes(df)

    assert cleaned["id"].tolist() == [10, 42]
    again, _ = clean_recipes(df)
    assert again["id"].tolist() == cleaned["id"].tolist()


def test_clean_reports_row_counts_per_step(make_raw) -> None:
    df = make_raw(
        [
            raw_row(0),
            raw_row(1, ingredients="broken"),
            raw_row(2, ingredients=["a"]),
            raw_row(3, title="some recipe"),
        ]
    )

    _, counts = clean_recipes(df)

    assert counts == {"parsed": 3, "not_thin": 2, "deduped": 1}
