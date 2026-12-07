import uuid

import pytest

from app.core.auth import AuthenticatedUser, get_current_user
from app.main import app

TEST_REVIEWER = AuthenticatedUser(
    user_id=uuid.UUID("fbb7b302-2982-4c9f-b8d0-13cf63f586d6"),
    email="reviewer@example.test",
    role="reviewer",
)


@pytest.fixture(autouse=True)
def authenticate_api_tests():
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_current_user] = lambda: TEST_REVIEWER
    try:
        yield
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
