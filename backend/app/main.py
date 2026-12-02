from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import check_db_connection, get_db

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
)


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
