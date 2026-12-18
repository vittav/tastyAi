"""The brief's Spanish conversation through the chat API, with the real models, the real MCP
server and Qdrant. Costs a few cents (one image unless cached); skipped without a key.

Run only this: uv run --env-file .env pytest -m integration tests/test_server_integration.py
"""

import os

import pytest
from fastapi.testclient import TestClient

from tastyai.server.app import create_app
from tastyai.server.sessions import default_manager

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("OPENROUTER_MODEL")),
        reason="needs OPENROUTER_API_KEY and OPENROUTER_MODEL",
    ),
]
BRIEF = [
    "Hola, busco una cena italiana que sea baja en carbohidratos",
    "Me gusta el primero, pero no tengo mucho tiempo. ¿Algo más rápido?",
    "¿Cómo se compara el tiempo de preparación del primero con el segundo?",
    "Me quedo con el segundo",
]


def test_brief_conversation_through_the_api(tmp_path) -> None:
    manager = default_manager(
        checkpoints_path=tmp_path / "checkpoints.sqlite", profiles_path=tmp_path / "p.sqlite"
    )
    with TestClient(create_app(manager)) as client:
        turns, thread = [], None
        for message in BRIEF:
            body = {"user": "api-test", "message": message}
            if thread:
                body["thread_id"] = thread
            response = client.post("/api/chat", json=body)
            assert response.status_code == 200, response.text
            turns.append(response.json())
            thread = turns[-1]["thread_id"]
            assert turns[-1]["metrics"]["error"] is None, turns[-1]["metrics"]

        search, refine, compare, choose = turns
        assert all(t["language"] == "es" for t in turns)
        assert 2 <= len(search["options"]) <= 3
        for o in search["options"]:
            assert o["carb_level"] == "low" and o["carbs_g"] is not None
        assert refine["options"] and refine["metrics"]["intent"] == "refine"
        assert compare["comparison"] and compare["options"] is None
        assert len(compare["comparison"]["recipes"]) == 2
        recipe = choose["recipe"]
        assert recipe and recipe["ingredients"] and recipe["steps"]
        assert recipe["image_url"] and client.get(recipe["image_url"]).status_code == 200
        assert all(t["metrics"]["tokens"]["total"] > 0 for t in turns)

        resumed = client.get(f"/api/threads/{thread}").json()
        assert len(resumed["messages"]) == 8 and resumed["recipe"]["id"] == recipe["id"]
