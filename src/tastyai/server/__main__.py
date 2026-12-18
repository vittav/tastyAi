"""Run the chat API: python -m tastyai.server, then open http://localhost:8000

Needs Qdrant with the recipes (python -m tastyai.store.load) and OPENROUTER_API_KEY in .env.
"""

import argparse

import uvicorn

from tastyai.server.app import create_app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="TastyAI chat API.")
    parser.add_argument("--host", default="127.0.0.1", help="localhost only by default")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    uvicorn.run(create_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
