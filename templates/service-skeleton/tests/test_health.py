
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.main import app
from app.api.deps import get_db
from app.core.config import get_settings


client = TestClient(app)


def test_health_success():
    # Check whether the health endpoint returns success
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == get_settings().service_name


def test_health_database_failure():
    # Simulate an unavailable database
    class BrokenDatabase:
        def execute(self, statement):
            raise SQLAlchemyError("Simulated database failure")

    def override_get_db():
        yield BrokenDatabase()

    app.dependency_overrides[get_db] = override_get_db

    try:
        response = client.get("/health")

        assert response.status_code == 503
        assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

    finally:
        app.dependency_overrides.pop(get_db, None)


def test_health_response_schema():
    response = client.get("/openapi.json")

    assert response.status_code == 200

    schema = response.json()

    health_schema = (
        schema["paths"]["/health"]["get"]
        ["responses"]["200"]["content"]
        ["application/json"]["schema"]
    )

    assert health_schema["$ref"] == (
        "#/components/schemas/HealthResponse"
    )

    properties = (
        schema["components"]["schemas"]
        ["HealthResponse"]["properties"]
    )

    assert properties["status"]["type"] == "string"
    assert properties["service"]["type"] == "string"

    assert "503" in schema["paths"]["/health"]["get"]["responses"]
