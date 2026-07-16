"""HTTP API for other services (Telegram bot, analysis engine).

Run: uv run python -m services.kb.api   (host/port берутся из настроек KB_API_*)
or:  uv run uvicorn services.kb.api:app --host 127.0.0.1 --port 8010
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request

from .embedder import EmbeddingError
from .factory import build_search_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings, store, service = build_search_service()
    app.state.settings = settings
    app.state.store = store
    app.state.service = service
    yield


app = FastAPI(title="KB Service", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health(request: Request) -> dict:
    return {"status": "ok", "chunks": request.app.state.store.count()}


@app.get("/search")
def search(
    request: Request,
    q: str = Query(..., min_length=1),
    k: int = Query(8, ge=1, le=50),
    folder: str | None = None,
) -> dict:
    try:
        hits = request.app.state.service.query(q, k=k, folder=folder)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EmbeddingError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"query": q, "hits": hits}


@app.get("/stats")
def stats(request: Request) -> dict:
    store = request.app.state.store
    return {"chunks": store.count(), "folders": store.folders()}


if __name__ == "__main__":
    import uvicorn

    from .config import get_settings

    settings = get_settings()
    uvicorn.run("services.kb.api:app", host=settings.api_host, port=settings.api_port)
