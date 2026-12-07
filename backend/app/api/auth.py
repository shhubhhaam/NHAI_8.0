import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser,
    SupabaseIdentity,
    get_current_user,
    get_supabase_identity,
)
from app.database.session import get_db
from app.models.core import UserRole

router = APIRouter(prefix="/api/auth", tags=["authentication"])
logger = logging.getLogger(__name__)


class AuthenticatedUserRead(BaseModel):
    user_id: str
    email: str
    role: str


@router.get("/me", response_model=AuthenticatedUserRead)
def get_authenticated_user(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUserRead:
    """Return the verified Supabase identity and database-assigned application role."""
    return AuthenticatedUserRead(
        user_id=str(user.user_id),
        email=user.email,
        role=user.role,
    )


@router.post(
    "/register",
    response_model=AuthenticatedUserRead,
    status_code=status.HTTP_201_CREATED,
)
def register_reviewer(
    identity: SupabaseIdentity = Depends(get_supabase_identity),
    db: Session = Depends(get_db),
) -> AuthenticatedUserRead:
    """Assign the reviewer role to the owner of a verified, previously unassigned account."""
    if db.get(UserRole, identity.user_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account already has an assigned role. Sign in instead.",
        )

    db.add(UserRole(user_id=identity.user_id, email=identity.email, role="reviewer"))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if db.get(UserRole, identity.user_id) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This account already has an assigned role. Sign in instead.",
            ) from exc
        logger.exception("Could not register reviewer account %s", identity.user_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not assign reviewer access. Try again later.",
        ) from exc

    return AuthenticatedUserRead(
        user_id=str(identity.user_id),
        email=identity.email,
        role="reviewer",
    )
