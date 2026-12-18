"""Eval suite: case files, runs and stores, deterministic checks, judge, report and exit code,
CI workflows. Fake models and hand-made turns; no API calls."""

from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import yaml
from langchain_core.messages import AIMessage
from test_finalize import FakeFormatModel, FakeImage, formatted
from test_orchestrator import FakeReplyModel, FakeUnderstandModel, understood

from tastyai.agents.orchestrator.session import open_chat
from tastyai.agents.search_models import Candidate, Filters, SearchResult
from tastyai.evals.cases import CaseError, Expect, fill_message, load_cases
from tastyai.evals.checks import MAX_COST, MAX_SECONDS, TurnRecord, run_checks
from tastyai.evals.fixture import FIXTURE, open_fixture_store
from tastyai.evals.judge import JudgeScores, judge_case, judge_turn
from tastyai.evals.report import CaseResult, combine_runs, exit_code, render
from tastyai.evals.runner import SuiteLimits, run_suite, turn_cost
from tastyai.observability import NoTracer

from conftest import ScriptedChatModel, search_call, submit_call

pytestmark = pytest.mark.anyio

CASES_DIR = Path("evals") / "cases"
ROOT = Path(__file__).parents[1]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# ---------------------------------------- Requirement: Eval cases


def write_case(directory: Path, name: str, body: dict) -> None:
    (directory / f"{name}.yaml").write_text(yaml.safe_dump(body, allow_unicode=True))


def test_case_loaded(tmp_path: Path) -> None:
    write_case(tmp_path, "a", {"name": "a", "language": "es", "turns": [
        {"say": "algo con pasta", "expect": {"options": "new", "constraints": {"diet": "vegan"}}},
        {"say": "¿cómo se compara {option1} con {option2}?", "expect": {"compare": True}},
    ]})  # fmt: skip
    write_case(tmp_path, "b", {"name": "b", "language": "en", "turns": [{"say": "hi"}]})

    a, b = load_cases(tmp_path)
    assert [a.name, b.name] == ["a", "b"]
    assert a.turns[0].expect.constraints == Filters(diet="vegan")
    assert a.turns[1].expect.compare and b.turns[0].expect == Expect()


@pytest.mark.parametrize(
    "body, problem",
    [
        ("name: x\nlanguage: es\nturns: [\n", "YAML"),
        ({"name": "x", "language": "es"}, "turns"),
        ({"name": "x", "language": "ca", "turns": [{"say": "hola"}]}, "language"),
        (
            {"name": "x", "language": "es", "turns": [{"say": "a", "expect": {"opts": "new"}}]},
            "opts",
        ),
        ({"name": "x", "language": "es", "turns": []}, "turns"),
    ],
)
def test_malformed_case_fails_early(tmp_path: Path, body, problem: str) -> None:
    write_case(tmp_path, "good", {"name": "good", "language": "en", "turns": [{"say": "hi"}]})
    path = tmp_path / "broken.yaml"
    path.write_text(body if isinstance(body, str) else yaml.safe_dump(body))
    with pytest.raises(CaseError) as error:
        load_cases(tmp_path)
    assert "broken.yaml" in str(error.value) and problem in str(error.value)


def test_no_cases(tmp_path: Path) -> None:
    with pytest.raises(CaseError, match="no case"):
        load_cases(tmp_path)


def test_shipped_cases() -> None:
    cases = load_cases(ROOT / CASES_DIR)
    assert len(cases) >= 8
    languages = {c.language for c in cases}
    assert {"es", "pt", "en"} <= languages
    expects = [t.expect for c in cases for t in c.turns]
    assert any(e.compare for e in expects) and any(e.final for e in expects)
    assert any(e.refine for e in expects) and any(e.options == "none" for e in expects)
    assert any(e.constraints.diet == "vegetarian" for e in expects)
    brief = next(c for c in cases if c.name == "brief-es")
    assert [t.say for t in brief.turns][0].startswith("Hola, busco una cena italiana")


def test_placeholders() -> None:
    options = [Candidate(id=1, title="Pasta A", total_time_min=10, carb_level="low", reason="")]
    assert fill_message("Me gusta el {option1}", options) == "Me gusta el Pasta A"
    with pytest.raises(CaseError, match="option2"):
        fill_message("y el {option2}?", options)


# ---------------------------------------------------------------- deterministic checks

RECIPES = {
    1: {"id": 1, "title": "Low Pasta", "carb_level": "low", "total_time_min": 20,
        "cuisine": "italian", "diet_tags": ["vegetarian"], "ingredients": ["a", "b", "c"],
        "directions": ["x", "y"]},
    2: {"id": 2, "title": "Mid Stew", "carb_level": "medium", "total_time_min": 40,
        "cuisine": "french", "diet_tags": [], "ingredients": ["a"], "directions": ["x"]},
    3: {"id": 3, "title": "Low Salad", "carb_level": "low", "total_time_min": 10,
        "cuisine": "italian", "diet_tags": ["vegetarian", "vegan"], "ingredients": ["a"],
        "directions": ["x"]},
}  # fmt: skip


def candidate(recipe_id: int) -> Candidate:
    r = RECIPES[recipe_id]
    return Candidate(
        id=r["id"],
        title=r["title"],
        total_time_min=r["total_time_min"],
        carb_level=r["carb_level"],
        diet_tags=r["diet_tags"],
        reason="fits",
    )


def record(
    ids=(1, 3), constraints=None, used=None, loosened=(), search=True, **kwargs
) -> TurnRecord:
    constraints = constraints or Filters(carb_level="low", cuisine="italian")
    options = [candidate(i) for i in ids]
    result = None
    if search:
        result = SearchResult(candidates=options, filters_used=used or constraints,
                              loosened=list(loosened), searches=1)  # fmt: skip
    defaults = dict(
        index=0, say="algo bajo en carbohidratos", reply="Aquí tienes dos opciones italianas.",
        language="es", expect=Expect(options="new"), constraints=constraints,
        search_result=result, options=options if search else [], shown_before=set(),
        recipes={i: RECIPES.get(i) for i in ids}, seconds=5.0, cost=0.002,
    )  # fmt: skip
    return TurnRecord(**(defaults | kwargs))


def results(rec: TurnRecord) -> dict[str, bool]:
    return {c.name: c.passed for c in run_checks(rec)}


def test_a_good_turn_passes_every_check() -> None:
    checks = results(record())
    assert checks == {
        "language": True, "constraints": True, "ids exist": True, "latency": True,
        "cost": True, "expected options": True,
    }  # fmt: skip


def test_constraint_broken() -> None:
    assert results(record(ids=(1, 2)))["constraints"] is False  # "medium" in a low-carb turn


def test_constraint_loosened_is_fine() -> None:
    used = Filters(carb_level="medium")  # cuisine and carbs were loosened
    rec = record(ids=(1, 2), used=used, loosened=["cuisine", "carb_level"])
    assert results(rec)["constraints"] is True


def test_filter_changed_without_saying_so() -> None:
    rec = record(ids=(1, 2), used=Filters(carb_level="medium"), loosened=["cuisine"])
    assert results(rec)["constraints"] is False


@pytest.mark.parametrize(
    "constraints, ids, ok",
    [
        (Filters(max_time=15), (3,), True),
        (Filters(max_time=15), (1,), False),  # 20 minutes
        (Filters(diet="vegetarian"), (1, 3), True),
        (Filters(diet="vegan"), (1,), False),
        (Filters(cuisine="italian"), (2,), False),
    ],
)
def test_each_constraint(constraints, ids, ok) -> None:
    assert results(record(ids=ids, constraints=constraints))["constraints"] is ok


def test_language_ignores_titles_and_the_table() -> None:
    titles = ["Blackened Chicken Bites", "Stuffed Chicken On The Grill", "Lip Smackin' Chicken"]
    options = [candidate(1).model_copy(update={"title": t}) for t in titles[:2]]
    reply = (
        "| | **Blackened Chicken Bites** | **Stuffed Chicken On The Grill** |\n|---|---|---|\n"
        "| Tempo | 30 min | 60 min |\n\n"
        "Encontrei mais opções:\n1. **Blackened Chicken Bites** - 30 min, baixo carboidrato.\n"
        "2. **Stuffed Chicken On The Grill** - 60 min, baixo carboidrato.\n"
        "3. **Lip Smackin' Chicken** - 215 min.\nQual delas parece boa?"
    )
    comparison = {"recipes": [{"id": 9, "title": titles[2]}]}
    rec = record(reply=reply, language="pt", options=options, comparison=comparison)
    assert results(rec)["language"] is True


def test_language_broken() -> None:
    rec = record(reply="Ecco due ricette italiane a basso contenuto di carboidrati, perfette.")
    assert results(rec)["language"] is False


def test_ids_exist() -> None:
    rec = record(ids=(1, 3), recipes={1: RECIPES[1], 3: None})
    assert results(rec)["ids exist"] is False


def test_refine_doesnt_repeat() -> None:
    expect = Expect(options="new", refine=True)
    assert results(record(expect=expect, shown_before={7, 8}))["no repeats"] is True
    assert results(record(expect=expect, shown_before={3}))["no repeats"] is False


def test_comparison_without_search() -> None:
    expect = Expect(compare=True)
    ok = record(search=False, expect=expect, comparison={"recipes": []}, recipes={})
    assert results(ok)["no search"] is True
    assert results(record(expect=expect, comparison={"recipes": []}))["no search"] is False


def test_recipe_counts() -> None:
    from tastyai.agents.finalize import FinalRecipe, Nutrition

    final = FinalRecipe(
        id=1, language="es", title="Pasta", description="", total_time_min=20,
        time_is_estimated=False, ingredients=["a", "b", "c"], steps=["x", "y"],
        nutrition=Nutrition(calories=1, protein_g=1, carbs_g=1, fat_g=1), translated=True,
    )  # fmt: skip
    expect = Expect(final=True)
    good = record(search=False, expect=expect, final=final, recipes={1: RECIPES[1]})
    assert results(good)["recipe counts"] is True and results(good)["expected final"] is True
    short = final.model_copy(update={"steps": ["x"]})
    assert results(record(search=False, expect=expect, final=short,
                          recipes={1: RECIPES[1]}))["recipe counts"] is False  # fmt: skip
    assert results(record(search=False, expect=expect, recipes={}))["expected final"] is False


def test_latency_and_cost() -> None:
    assert results(record(seconds=MAX_SECONDS + 1))["latency"] is False
    assert results(record(cost=MAX_COST + 0.001))["cost"] is False
    assert results(record(cost=0.004, image_cost=0.045))["cost"] is True  # a new image is apart


def test_expectations() -> None:
    assert results(record(expect=Expect(options="none")))["expected options"] is False
    none = record(search=False, expect=Expect(options="none"), recipes={})
    assert results(none)["expected options"] is True
    expect = Expect(options="new", constraints=Filters(carb_level="low"))
    assert results(record(expect=expect))["expected constraints"] is True
    other = record(expect=expect, constraints=Filters(cuisine="italian"))
    assert results(other)["expected constraints"] is False


def test_details_expected() -> None:
    from tastyai.agents.finalize import FinalRecipe

    shown = FinalRecipe(
        id=1, language="pt", title="Filé", description="", total_time_min=30,
        time_is_estimated=False, ingredients=["1 filé"], steps=["Grelhe."], translated=True,
        nutrition={},
    )  # fmt: skip
    expect = Expect(options="none", details=True)
    assert results(record(search=False, expect=expect, recipes={}))["expected details"] is False
    good = record(search=False, expect=expect, recipes={}, details=shown)
    assert results(good)["expected details"] is True
    chosen = record(search=False, expect=expect, recipes={}, details=shown, final=shown)
    assert results(chosen)["expected details"] is False  # details, not a choice


def test_meat_case_is_in_the_suite() -> None:
    [case] = [c for c in load_cases() if c.name == "meat-pt"]
    assert [t.say for t in case.turns][:3] == [
        "Estou com vontade de almoçar", "Gosto de coisas com carne", "Filet mignon, talvez",
    ]  # fmt: skip
    assert case.turns[3].expect.details


def test_ingredients_expected() -> None:
    expect = Expect(options="new", ingredients=["chicken", "spinach"])
    good = record(expect=expect, ingredients=["chicken", "spinach", "cream"])
    assert results(good)["expected ingredients"] is True
    missing = record(expect=expect, ingredients=["chicken"])
    assert results(missing)["expected ingredients"] is False


def test_options_use_the_listed_ingredients() -> None:
    lines = {1: ["1 lb chicken", "salt"], 3: ["2 tomatoes"]}
    recipes = {i: {**RECIPES[i], "ingredients": lines[i]} for i in (1, 3)}
    good = record(recipes=recipes, ingredients=["chicken", "tomatoes"])
    assert results(good)["ingredients used"] is True
    bad = record(recipes=recipes, ingredients=["chicken"])
    assert results(bad)["ingredients used"] is False  # the salad uses none
    assert "ingredients used" not in results(record())  # nothing listed


def test_nutrition_expected() -> None:
    expect = Expect(options="none", compare=True, nutrition=True)
    n = {"calories_kcal": 400, "protein_g": 30, "fat_g": 10, "carbs_g": 12, "estimated": True}
    full = {"recipes": [{"id": 1, "nutrition": n}, {"id": 3, "nutrition": n}]}
    good = record(search=False, expect=expect, recipes={}, comparison=full)
    assert results(good)["expected nutrition"] is True
    half = {"recipes": [{"id": 1, "nutrition": n}, {"id": 3}]}
    bad = record(search=False, expect=expect, recipes={}, comparison=half)
    assert results(bad)["expected nutrition"] is False


def test_new_cases_are_in_the_suite() -> None:
    cases = {c.name: c for c in load_cases()}

    ingredients = cases["ingredients-en"]
    assert ingredients.language == "en"
    assert ingredients.turns[0].expect.ingredients
    compare = cases["compare-nutrition-es"]
    assert compare.language == "es"
    assert any(t.expect.compare and not t.expect.nutrition for t in compare.turns)
    assert compare.turns[-1].expect.nutrition
    more = cases["more-options-pt"]
    assert more.language == "pt" and more.turns[-1].expect.refine


def test_cost_from_tokens() -> None:
    usage = {"openai/gpt-4o-mini": {"input_tokens": 1_000_000, "output_tokens": 100_000}}
    assert turn_cost(usage) == pytest.approx(0.15 + 0.06)


# ---------------------------------------- Requirement: LLM judge


class JudgeModel:
    """Scripted judge answers: text, in order."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list = []

    async def ainvoke(self, messages, config=None) -> AIMessage:
        self.prompts.append(messages)
        return AIMessage(self.answers.pop(0))


GOOD = '{"relevance": 5, "faithfulness": 4, "follow_up": null, "reason": "fine"}'


async def test_judge_parses_scores() -> None:
    model = JudgeModel("```json\n" + GOOD + "\n```")
    scores = await judge_turn(model, record())
    assert scores == JudgeScores(relevance=5, faithfulness=4, follow_up=None, reason="fine")
    shown = str(model.prompts[0])
    assert "Aquí tienes dos opciones" in shown and "Low Pasta" in shown  # reply and facts


async def test_judge_answer_broken() -> None:
    assert await judge_turn(JudgeModel("not json", GOOD), record()) is not None  # retried once
    model = JudgeModel("not json", '{"relevance": 9}')
    assert await judge_turn(model, record()) is None  # "not judged", no exception
    assert len(model.prompts) == 2


def test_judge_threshold() -> None:
    good = [JudgeScores(relevance=5, faithfulness=4, follow_up=None, reason=""),
            JudgeScores(relevance=4, faithfulness=4, follow_up=4, reason="")]  # fmt: skip
    averages, passed = judge_case(good + [None])  # a turn not judged doesn't count
    assert passed and averages == {"relevance": 4.5, "faithfulness": 4.0, "follow_up": 4.0}
    bad = good + [JudgeScores(relevance=5, faithfulness=2, follow_up=3, reason="")]
    averages, passed = judge_case(bad)
    assert not passed and averages["faithfulness"] == pytest.approx(10 / 3)
    assert judge_case([None, None]) == ({}, True)


# ---------------------------------------- Requirement: Runs and stores


def checks(*pairs) -> list[dict]:
    """One run: per turn, {check name: passed}."""
    return [dict(pairs)]


def test_flaky_check() -> None:
    result = combine_runs("c", [checks(("constraints", True)), checks(("constraints", False))])
    status = result.checks[(0, "constraints")]
    assert not status.passed and status.flaky
    steady = combine_runs("c", [checks(("language", False)), checks(("language", False))])
    assert not steady.checks[(0, "language")].flaky


async def test_ci_store() -> None:
    from conftest import FakeEmbedder

    assert (ROOT / FIXTURE).exists()
    async with open_fixture_store(ROOT / FIXTURE, embedder=FakeEmbedder()) as store:
        assert 250 <= store.count() <= 350
        hits = store.search("low carb italian chicken", carb_level="low", cuisine="italian")
        assert hits and all(h.carb_level == "low" for h in hits)


def test_cli_store_option() -> None:
    from tastyai.evals.runner import parse_args

    assert parse_args([]).store == "fixture"
    assert parse_args(["--store", "local"]).store == "local"
    with pytest.raises(SystemExit):
        parse_args(["--store", "s3"])


# ---------------------------------------------------------------- runner with fakes


def fake_session_opener(opener, tmp_path: Path, understand_script, search_script):
    @asynccontextmanager
    async def open_session(case, run):
        async with open_chat(
            opener=opener,
            understand_model=FakeUnderstandModel(list(understand_script)),
            reply_model=FakeReplyModel(reply="Aquí tienes unas opciones, ¿cuál te gusta?"),
            search_model=ScriptedChatModel(script=list(search_script)),
            format_model=FakeFormatModel(formatted(3, 2, lang="es")),
            image_generator=FakeImage(),
            images_dir=tmp_path / "images",
            tracer=NoTracer(),
        ) as session:
            yield session

    return open_session


def one_case(tmp_path: Path, expect: dict) -> list:
    write_case(tmp_path, "c1", {"name": "c1", "language": "es", "turns": [
        {"say": "busco una cena italiana baja en carbohidratos", "expect": expect},
    ]})  # fmt: skip
    return load_cases(tmp_path)


SEARCH = [search_call("chicken cacciatore caprese"), submit_call([(101, "a"), (103, "b")])]


async def test_runs_each_case_twice(opener, tmp_path: Path) -> None:
    cases = one_case(tmp_path, {"options": "new", "constraints": {"carb_level": "low"}})
    session = fake_session_opener(
        opener, tmp_path, [understood("search", cuisine="italian", carb_level="low")], SEARCH
    )
    judge = JudgeModel(GOOD, GOOD)

    suite = await run_suite(cases, session, judge, limits=SuiteLimits(runs=2), tracer=NoTracer())

    [case] = suite.cases
    assert case.runs == 2 and len(judge.prompts) == 2
    assert all(s.passed for s in case.checks.values()), render(suite.cases)
    assert exit_code(suite) == 0


async def test_cost_stop(opener, tmp_path: Path) -> None:
    cases = one_case(tmp_path, {"options": "new"})
    session = fake_session_opener(opener, tmp_path, [understood("search")], SEARCH)

    suite = await run_suite(cases, session, JudgeModel(GOOD, GOOD),
                            limits=SuiteLimits(runs=2, max_cost=-1), tracer=NoTracer())  # fmt: skip

    assert suite.stopped and "cost" in suite.stopped
    assert exit_code(suite) == 1


# ---------------------------------------- Requirement: Report and exit code


def case_result(name: str, passed: bool, faithfulness: float = 4.5) -> CaseResult:
    result = combine_runs(name, [checks(("language", True), ("constraints", passed))] * 2)
    result.judge = {"relevance": 4.5, "faithfulness": faithfulness, "follow_up": 4.0}
    result.judge_passed = faithfulness >= 4
    return result


class Suite:
    def __init__(self, *cases: CaseResult, stopped: str | None = None) -> None:
        self.cases, self.stopped, self.cost, self.seconds = list(cases), stopped, 0.12, 80.0


def test_all_good() -> None:
    assert exit_code(Suite(case_result("a", True), case_result("b", True))) == 0


def test_something_failed() -> None:
    suite = Suite(case_result("a", True), case_result("b", False))
    assert exit_code(suite) == 1
    table = render(suite.cases)
    line = next(row for row in table.splitlines() if "constraints" in row and "FAIL" in row)
    assert "turn 1" in line
    b = table[table.index("b") :]
    assert "FAIL" in b


def test_low_judge_average_fails() -> None:
    suite = Suite(case_result("a", True, faithfulness=3.5))
    assert exit_code(suite) == 1 and "3.5" in render(suite.cases)


# ---------------------------------------- Requirement: CI


def workflow(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text())


def test_push() -> None:
    tests = workflow("tests.yml")
    assert "push" in tests[True]  # YAML reads the key "on" as True
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    assert "secrets." not in text and "OPENROUTER" not in text
    assert "pytest" in text and "not integration" in text


def test_evals_on_manual_run() -> None:
    evals = workflow("evals.yml")
    assert list(evals[True]) == ["workflow_dispatch"]
    text = (ROOT / ".github" / "workflows" / "evals.yml").read_text()
    assert "secrets.OPENROUTER_API_KEY" in text and "--store fixture" in text
