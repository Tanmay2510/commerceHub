from unittest.mock import patch

import pytest
from django.db import OperationalError, connection
from django.test import Client


@pytest.mark.django_db
def test_health_ok(client: Client) -> None:
    response = client.get("/health/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_returns_503_when_database_is_down(client: Client) -> None:
    with patch.object(connection, "cursor", side_effect=OperationalError("host db user secret")):
        response = client.get("/health/")

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "DATABASE_UNAVAILABLE",
            "message": "The database is not reachable.",
            "details": {"status": "error", "database": "unavailable"},
        }
    }
