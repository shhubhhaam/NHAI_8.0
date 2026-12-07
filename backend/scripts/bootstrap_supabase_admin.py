"""Create the first NHAI app admin in Supabase Auth and core.user_roles.

Run after applying the app migration from the backend directory:
    python -m scripts.bootstrap_supabase_admin
"""
import uuid
from getpass import getpass

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.core import UserRole


def main() -> None:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise RuntimeError(
            "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the backend environment."
        )

    email = input("Admin email: ").strip().lower()
    password = getpass("Admin password (minimum 12 characters): ")
    confirmation = getpass("Confirm admin password: ")
    if len(password) < 12:
        raise ValueError("Admin password must contain at least 12 characters.")
    if password != confirmation:
        raise ValueError("Passwords do not match.")

    with SessionLocal() as db:
        if db.scalar(select(UserRole.user_id).where(UserRole.role == "admin")) is not None:
            raise RuntimeError("An application admin is already configured.")

    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Content-Type": "application/json",
    }
    response = httpx.post(
        f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users",
        headers=headers,
        json={"email": email, "password": password, "email_confirm": True},
        timeout=15.0,
    )
    response.raise_for_status()
    try:
        user_id = uuid.UUID(str(response.json()["id"]))
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Supabase created a user but returned no user ID.") from exc

    try:
        with SessionLocal() as db:
            db.add(UserRole(user_id=user_id, email=email, role="admin"))
            db.commit()
    except Exception as role_error:
        cleanup_response = httpx.delete(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users/{user_id}",
            headers=headers,
            timeout=15.0,
        )
        if cleanup_response.is_error:
            raise RuntimeError(
                "Could not assign the admin role or remove the newly created Auth user; "
                f"manual cleanup is required for user ID {user_id}."
            ) from role_error
        raise RuntimeError("Could not save the admin role; the Auth user was removed.") from role_error

    print(f"Admin account created for {email}. Keep service-role credentials private.")


if __name__ == "__main__":
    main()
