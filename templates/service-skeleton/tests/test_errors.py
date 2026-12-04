import io
import json
import logging

from app.core.logging import JsonFormatter
from fastapi.testclient import TestClient

from app.main import app
from app.core.errors import AppError


client = TestClient(app, raise_server_exceptions=False)


# Test-only endpoints
@app.get("/test/conflict")
def conflict():
    raise AppError(
        409,
        "CONFLICT",
        "Record already exists"
    )


@app.get("/test/items/{item_id}")
def get_item(item_id: int):
    return {"item_id": item_id}


@app.get("/test/unexpected")
def unexpected():
    raise RuntimeError("Private internal information")


def test_custom_error():
    response = client.get("/test/conflict")

    assert response.status_code == 409

    error = response.json()["error"]

    assert error["code"] == "CONFLICT"
    assert error["message"] == "Record already exists"
    assert error["details"] == []
    assert error["request_id"]


def test_validation_error():
    response = client.get("/test/items/abc")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_not_found():
    response = client.get("/non-existing-endpoint")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_unexpected_error():
    response = client.get("/test/unexpected")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL"

    # Internal information must not appear in the response
    assert "Private internal information" not in response.text



def test_secure_error_logging():
    stream = io.StringIO()

    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())

    logger = logging.getLogger("crmai.errors")
    logger.addHandler(handler)

    try:
        response = client.get(
            "/test/unexpected",
            headers={"X-Request-ID": "secure-error-test-001"}
        )

        assert response.status_code == 500

        log_data = json.loads(stream.getvalue().strip())

        assert log_data["event"] == "unexpected_error"
        assert log_data["code"] == "INTERNAL"
        assert log_data["exception_type"] == "RuntimeError"
        assert log_data["request_id"] == "secure-error-test-001"
        assert response.headers["X-Request-ID"] == log_data["request_id"]

        assert log_data["stack_trace"]

        for frame in log_data["stack_trace"]:
            assert set(frame) == {"file", "line", "function"}

        assert "Private internal information" not in stream.getvalue()
        assert "Private internal information" not in response.text

    finally:
        logger.removeHandler(handler)
        handler.close()
