"""The chat API routes. Everything a page needs comes back as JSON, errors included."""

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from tastyai.memory.store import normalize_user
from tastyai.server.models import ChatRequest, ChatResponse, ProfileOut, ThreadOut
from tastyai.server.sessions import SessionManager, ThreadOwnedByAnother


def create_app(manager: SessionManager | None = None) -> FastAPI:
    """The app around `manager` (tests pass one with fake sessions)."""
    if manager is None:
        from tastyai.server.sessions import default_manager

        manager = default_manager()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await manager.start()
        try:
            yield
        finally:
            await manager.close_all()  # every open chat saves its profile

    app = FastAPI(title="TastyAI chat API", lifespan=lifespan)
    app.state.manager = manager

    @app.post("/api/chat", response_model=ChatResponse)
    async def chat(request: ChatRequest) -> ChatResponse:
        try:
            return await manager.turn(request.user, request.thread_id, request.message)
        except ThreadOwnedByAnother as error:
            raise HTTPException(403, f"thread {error} belongs to another user") from error

    @app.get("/api/threads/{thread_id}", response_model=ThreadOut)
    async def thread(thread_id: str) -> ThreadOut:
        found = await manager.thread(thread_id)
        if found is None:
            raise HTTPException(404, f"no thread {thread_id}")
        return found

    @app.get("/api/profile/{user}", response_model=ProfileOut)
    async def profile(user: str) -> ProfileOut:
        found: Any = await manager.profile(user)
        if found is not None and hasattr(found, "model_dump"):
            found = found.model_dump()
        return ProfileOut(user=normalize_user(user), profile=found)

    @app.delete("/api/profile/{user}", response_model=ProfileOut)
    async def forget(user: str) -> ProfileOut:
        await manager.forget(user)
        return ProfileOut(user=normalize_user(user), profile=None)

    @app.get("/api/images/{recipe_id}")
    async def image(recipe_id: int) -> FileResponse:
        path = manager.image_path(recipe_id)
        if path is None:
            raise HTTPException(404, f"no image for recipe {recipe_id}")
        return FileResponse(path, media_type="image/png")

    return app
