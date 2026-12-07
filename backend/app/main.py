from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.extraction import router as extraction_router
from app.api.ingestion_status import router as ingestion_status_router
from app.api.knowledge import router as knowledge_router
from app.api.peer_reviews import router as peer_reviews_router
from app.api.projects import router as projects_router
from app.api.publishing import router as publishing_router
from app.api.reviews import router as reviews_router
from app.api.verification import router as verification_router
from app.core.config import get_settings
from app.database.session import check_db_connection, get_db

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects_router)
app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(extraction_router)
app.include_router(ingestion_status_router)
app.include_router(reviews_router)
app.include_router(publishing_router)
app.include_router(knowledge_router)
app.include_router(verification_router)
app.include_router(peer_reviews_router)


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Liveness probe for the API service."""
    return {"status": "ok", "environment": settings.app_env}


@app.get("/health/db", tags=["system"])
def database_health_check(db: Session = Depends(get_db)) -> dict[str, str]:
    """Readiness probe verifying PostgreSQL connectivity."""
    try:
        check_db_connection(db)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc
    return {"status": "ok", "database": "connected"}
