from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from llm_gateway.api.exception_handlers import (
    register_exception_handlers,
)
from llm_gateway.api.middleware import RequestContextMiddleware
from llm_gateway.services.chat_completion import (
    GatewayModelNotFoundError,
)


def create_test_app():
    app = FastAPI()

    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    @app.get("/success")
    async def success(request: Request):
        return {
            "request_id": request.state.request_id,
        }

    @app.get("/service-error")
    async def service_error():
        raise GatewayModelNotFoundError("missing-model")

    @app.get("/http-error")
    async def http_error():
        raise HTTPException(
            status_code=401,
            detail="Invalid or inactive API key.",
        )

    return app


def test_success_response_uses_middleware_request_id():
    client = TestClient(create_test_app())

    response = client.get("/success")

    assert response.status_code == 200

    request_id = response.headers["x-request-id"]

    assert request_id.startswith("req_")
    assert len(request_id) == 36
    assert response.json()["request_id"] == request_id


def test_service_error_uses_same_request_id():
    client = TestClient(create_test_app())

    response = client.get("/service-error")

    assert response.status_code == 404

    request_id = response.headers["x-request-id"]

    assert response.json()["request_id"] == request_id


def test_http_error_uses_same_request_id():
    client = TestClient(create_test_app())

    response = client.get("/http-error")

    assert response.status_code == 401

    request_id = response.headers["x-request-id"]

    assert response.json()["request_id"] == request_id


def test_client_cannot_choose_request_id():
    client = TestClient(create_test_app())

    response = client.get(
        "/success",
        headers={"X-Request-ID": "req_client_supplied"},
    )

    assert response.status_code == 200
    assert response.headers["x-request-id"] != "req_client_supplied"
    assert response.json()["request_id"] == response.headers["x-request-id"]
