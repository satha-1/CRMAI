
import io
import json
import logging

from fastapi.testclient import TestClient

from app.main import app
from app.core.logging import JsonFormatter


client = TestClient(app)


@app.get("/test/logging/{item_id}")
def logging_endpoint(item_id: int):
    return {"item_id": item_id}


def test_request_id():
    request_id = "test-request-001"

    response = client.get(
        "/health",
        headers={"X-Request-ID": request_id}
    )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == request_id


def test_generated_request_id():
    response = client.get("/health")

    assert response.headers.get("X-Request-ID")


def test_structured_request_logging():
    stream = io.StringIO()

    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())

    logger = logging.getLogger("crmai.requests")
    logger.addHandler(handler)

    try:
        response = client.get(
            "/test/logging/123",
            headers={"X-Request-ID": "logging-test-001"}
        )

        assert response.status_code == 200

        log_data = json.loads(stream.getvalue().strip())

        assert log_data["event"] == "request_finished"
        assert log_data["request_id"] == "logging-test-001"
        assert log_data["method"] == "GET"
        assert log_data["status"] == 200
        assert log_data["path"] == "/test/logging/{item_id}"
        assert log_data["duration_ms"] >= 0

    finally:
        logger.removeHandler(handler)
        handler.close()
