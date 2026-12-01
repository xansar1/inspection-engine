"""FastAPI read-only API for the Inspection Engine knowledge layer.

Run from the repository root:
    uvicorn api:app --app-dir ml-engine/src --host 127.0.0.1 --port 8000 --reload

This API exposes reference guidance only. It does not make inspection decisions.
"""
from __future__ import annotations

import logging
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from knowledge_engine import InspectionKnowledgeEngine

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Inspection Engine Knowledge API",
    description=(
        "Read-only retrieval of inspection checkpoint reference guidance. "
        "It does not determine Pass/Fail, approve repairs, or assess roadworthiness."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
        "http://127.0.0.1:3002",
        "https://inspection-engine-two.vercel.app",
    ],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

engine: InspectionKnowledgeEngine | None = None
startup_error: str | None = None


@app.on_event("startup")
def load_knowledge_base() -> None:
    """Load and validate the knowledge base once when the API starts."""
    global engine, startup_error

    try:
        logger.info(
            "Loading knowledge base from configured path: %s",
            os.getenv("INSPECTION_KNOWLEDGE_BASE_PATH", "DEFAULT_KB")
        )

        engine = InspectionKnowledgeEngine()
        startup_error = None

        logger.info(
            "Knowledge base loaded successfully. Checkpoints: %s",
            engine.status_summary()["checkpoint_count"]
        )

    except Exception as exc:
        engine = None
        startup_error = f"{type(exc).__name__}: {exc}"
        logger.exception("KNOWLEDGE BASE STARTUP FAILED")


def get_engine() -> InspectionKnowledgeEngine:
    if engine is None:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Knowledge base is unavailable.",
                "reason": startup_error or "Engine has not been initialised.",
            },
        )
    return engine


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Inspection Engine Knowledge API",
        "status": "available",
        "docs": "/docs",
    }


@app.get("/health")
def health() -> JSONResponse:
    """Report API and knowledge-base readiness."""
    if engine is None:
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "knowledge_base": "unavailable",
                "reason": startup_error or "Engine has not been initialised.",
            },
        )

    summary = engine.status_summary()
    return JSONResponse(
        content={
            "status": "ok",
            "knowledge_base": "loaded",
            "checkpoint_count": summary["checkpoint_count"],
        }
    )


@app.get("/checkpoints/{checkpoint_no}")
def get_checkpoint(checkpoint_no: int) -> dict[str, Any]:
    """Return reference guidance for one checkpoint."""
    knowledge_engine = get_engine()
    result = knowledge_engine.get_guidance(checkpoint_no)
    if result is None:
        raise HTTPException(status_code=404, detail="Checkpoint not found.")
    return result


@app.get("/search")
def search_checkpoints(
    q: str = Query(..., min_length=1, max_length=200, description="Search term or checkpoint number"),
    limit: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    """Search checkpoint names, sections, and available guidance text."""
    knowledge_engine = get_engine()
    results = knowledge_engine.search(q, limit=limit)
    return {
        "query": q,
        "count": len(results),
        "results": results,
    }


@app.get("/sources")
def get_sources() -> dict[str, Any]:
    """Return the source register stored in the knowledge base."""
    knowledge_engine = get_engine()
    sources = knowledge_engine.list_sources()
    return {
        "count": len(sources),
        "sources": sources,
        "notice": "Source registration does not by itself mean independent verification.",
    }


@app.get("/status")
def get_status() -> dict[str, Any]:
    """Return checkpoint and research coverage metadata."""
    return get_engine().status_summary()
