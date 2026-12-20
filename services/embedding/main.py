import hmac
import math
import os
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from app.embedding_config import (
    EMBEDDING_DIMENSION,
    EMBEDDING_MODEL_NAME,
    MAX_EMBEDDING_TEXT_LENGTH,
)

load_dotenv()

_model = None
_model_lock = Lock()


class EmbeddingRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_EMBEDDING_TEXT_LENGTH)


def _load_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(EMBEDDING_MODEL_NAME, device="cpu")
    return _model


@asynccontextmanager
async def lifespan(_app: FastAPI):
    def load_model():
        with _model_lock:
            _load_model()

    await run_in_threadpool(load_model)
    yield


app = FastAPI(
    title="HealthGuard Urdu embedding service",
    docs_url=None,
    redoc_url=None,
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok", "model": EMBEDDING_MODEL_NAME}


@app.post("/embed")
def embed(payload: EmbeddingRequest, request: Request):
    expected_token = os.environ.get("EMBEDDING_API_TOKEN", "")
    authorization = request.headers.get("Authorization", "")
    supplied_token = authorization.removeprefix("Bearer ").strip()
    if not expected_token:
        raise HTTPException(status_code=503, detail="Embedding service is not configured")
    if not authorization.startswith("Bearer ") or not hmac.compare_digest(
        supplied_token, expected_token
    ):
        raise HTTPException(status_code=401, detail="Unauthorized")

    with _model_lock:
        encoded = _load_model().encode(payload.text)
    vector = [float(value) for value in encoded.tolist()]
    if len(vector) != EMBEDDING_DIMENSION or any(not math.isfinite(value) for value in vector):
        raise HTTPException(status_code=500, detail="Embedding model returned an invalid vector")
    return {"model": EMBEDDING_MODEL_NAME, "embedding": vector}
