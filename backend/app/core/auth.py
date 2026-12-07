from dataclasses import dataclass
import uuid

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models.core import Document, Project, Submission, UserRole

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class SupabaseIdentity:
    user_id: uuid.UUID
    email: str


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: uuid.UUID
    email: str
    role: str


def get_supabase_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> SupabaseIdentity:
    """Validate a Supabase access token and return its verified identity."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth is not configured on the API.",
        )

    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
            headers={
                "apikey": settings.supabase_anon_key,
                "Authorization": f"Bearer {credentials.credentials}",
            },
            timeout=5.0,
        )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth could not be reached.",
        ) from exc

    if response.status_code in {401, 403}:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session is invalid or expired. Sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Auth could not validate the session.",
        )

    try:
        auth_user = response.json()
        user_id = uuid.UUID(str(auth_user["id"]))
        email = auth_user["email"]
        if not isinstance(email, str) or not email:
            raise ValueError("Supabase user has no email address")
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Supabase returned an invalid user session.",
        ) from exc

    return SupabaseIdentity(user_id=user_id, email=email)


def get_current_user(
    identity: SupabaseIdentity = Depends(get_supabase_identity),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    """Load the server-assigned application role for the verified Supabase identity."""
    role_record = db.scalar(select(UserRole).where(UserRole.user_id == identity.user_id))
    if role_record is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has not been assigned an application role.",
        )

    return AuthenticatedUser(
        user_id=identity.user_id,
        email=identity.email,
        role=role_record.role,
    )


def require_reviewer(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if user.role != "reviewer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is available to reviewers only.",
        )
    return user


def require_admin(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is available to administrators only.",
        )
    return user


def get_project_for_user(
    db: Session, project_id: uuid.UUID, user: AuthenticatedUser
) -> Project:
    statement = select(Project).where(Project.id == project_id)
    if user.role != "admin":
        statement = statement.where(Project.owner_user_id == user.user_id)
    project = db.scalar(statement)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def get_submission_for_user(
    db: Session, submission_id: uuid.UUID, user: AuthenticatedUser
) -> Submission:
    statement = (
        select(Submission)
        .join(Project, Project.id == Submission.project_id)
        .where(Submission.id == submission_id)
    )
    if user.role != "admin":
        statement = statement.where(Project.owner_user_id == user.user_id)
    submission = db.scalar(statement)
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    return submission


def get_document_for_user(
    db: Session, document_id: uuid.UUID, user: AuthenticatedUser
) -> Document:
    statement = (
        select(Document)
        .join(Project, Project.id == Document.project_id)
        .where(Document.id == document_id)
    )
    if user.role != "admin":
        statement = statement.where(Project.owner_user_id == user.user_id)
    document = db.scalar(statement)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document
