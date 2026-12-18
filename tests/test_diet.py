"""Requirement: Tag diets."""

from tastyai.data.diet import diet_tags
from tastyai.data.pipeline import run_pipeline

from conftest import raw_row


def test_vegetarian() -> None:
    tags = diet_tags(["eggs", "cheddar cheese", "spinach", "flour"], ["2 eggs", "1 c. flour"])
    assert "vegetarian" in tags
    assert "vegan" not in tags


def test_vegan() -> None:
    ner = ["tofu", "broccoli", "soy sauce", "rice"]
    ingredients = ["1 block tofu", "2 c. broccoli", "2 Tbsp. soy sauce", "1 c. rice"]
    assert set(diet_tags(ner, ingredients)) >= {"vegetarian", "vegan"}


def test_honey_is_not_vegan() -> None:
    tags = diet_tags(["oats", "honey"], ["2 c. oats", "1/4 c. honey"])
    assert "vegetarian" in tags
    assert "vegan" not in tags


def test_gluten_free() -> None:
    ner = ["chicken", "rice", "rice flour", "corn tortillas"]
    ingredients = ["1 lb. chicken", "1 c. rice", "2 Tbsp. rice flour", "8 corn tortillas"]
    assert "gluten_free" in diet_tags(ner, ingredients)


def test_gluten_sources_remove_gluten_free() -> None:
    for item in ["flour", "bread", "spaghetti", "bread crumbs", "saltine crackers", "beer"]:
        assert "gluten_free" not in diet_tags(["salt", item], []), item


def test_meat_dish() -> None:
    tags = diet_tags(["chicken", "rice"], ["1 lb. chicken", "1 c. rice"])
    assert "vegetarian" not in tags
    assert "vegan" not in tags


def test_fish_and_seafood_are_not_vegetarian() -> None:
    for item in ["salmon fillets", "shrimp", "chicken broth", "bacon"]:
        assert "vegetarian" not in diet_tags([item], []), item


def test_gelatin_lard_and_suet_count_as_meat() -> None:
    for item in ["unflavored gelatin", "jello", "lard", "suet"]:
        assert "vegetarian" not in diet_tags([item], []), item
        assert "vegetarian" not in diet_tags([], [f"1 Tbsp. {item}"]), item


def test_pie_shell_has_gluten() -> None:
    assert "gluten_free" not in diet_tags(["graham cracker pie shells"], [])


def test_lookalike_items_do_not_count() -> None:
    ner = ["eggplant", "peanut butter", "coconut milk", "tomatoes"]
    ingredients = ["1 eggplant", "2 Tbsp. peanut butter", "1 can coconut milk", "2 tomatoes"]
    assert "vegan" in diet_tags(ner, ingredients)


def test_lookalikes_in_ingredient_lines_do_not_count() -> None:
    ingredients = [
        "2 ribs celery, chopped",
        "1 can butter beans",
        "1 c. oyster crackers",
        "1 bottle root beer",
        "1/2 tsp. cream of tartar",
    ]
    tags = diet_tags(["celery", "butter beans", "crackers", "root beer"], ingredients)
    assert "vegetarian" in tags
    assert "vegan" in tags


def test_ner_misses_something() -> None:
    tags = diet_tags(
        ["sugar", "cocoa", "vanilla"], ["1 c. sugar", "1/2 c. butter", "3 Tbsp. cocoa"]
    )
    assert "vegan" not in tags
    assert "vegetarian" in tags


def test_flour_only_in_the_ingredients_text() -> None:
    ner = ["All-purpose", "sugar", "salt"]
    assert "gluten_free" not in diet_tags(ner, ["2 c. flour", "1 c. sugar", "1 tsp. salt"])


def test_non_wheat_flour_in_ingredients_is_gluten_free() -> None:
    for flour in ["rice", "almond", "coconut", "corn"]:
        tags = diet_tags(["salt"], [f"2 c. {flour} flour", "1 tsp. salt"])
        assert "gluten_free" in tags, flour


def test_meat_only_in_the_ingredients_text() -> None:
    tags = diet_tags(["stack", "soup"], ["1 lb. ground beef", "1 can soup"])
    assert "vegetarian" not in tags


def test_pipeline_passes_ingredients_to_diet_tags(make_raw) -> None:
    raw = make_raw(
        [
            raw_row(
                0,
                ingredients=["1 c. sugar", "1/2 c. butter", "3 Tbsp. cocoa"],
                ner=["sugar", "cocoa", "vanilla"],
            )
        ]
    )

    tags = run_pipeline(raw, sample_size=10, seed=0).recipes.loc[0, "diet_tags"]

    assert "vegetarian" in tags
    assert "vegan" not in tags


def test_more_fish_poultry_and_gelatine_spellings() -> None:
    for item in ["4 grouper fillets", "1 duckling", "2 envelopes Knox gelatine", "1 lb. swordfish"]:
        assert "vegetarian" not in diet_tags([], [item]), item


def test_more_wheat_items() -> None:
    for item in ["6 english muffins", "1 pkg. sugar cookie dough", "1 tube biscuit dough"]:
        assert "gluten_free" not in diet_tags([], [item]), item


def test_utensils_and_brands_are_not_meat() -> None:
    ingredients = ["3 oranges, grinded in meat chopper", "1 c. Brer Rabbit molasses", "2 c. sugar"]
    assert "vegan" in diet_tags(["oranges", "molasses", "sugar"], ingredients)
