"""Automated tests for the Lab 3 base FastAPI ToDo app."""

import pytest
from fastapi.testclient import TestClient

from config import Settings
from main import create_app
from storage import InMemoryTodoRepository


@pytest.fixture
def client() -> TestClient:
    app = create_app(
        settings=Settings(),
        todo_repo=InMemoryTodoRepository(),
    )
    with TestClient(app) as test_client:
        yield test_client


def test_index_serves_html(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "ToDo List" in response.text


def test_health_reports_local_backends(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "0.1.0",
        "storage_backend": "memory",
        "key_vault": "local",
    }


def test_todo_crud_lifecycle(client: TestClient) -> None:
    assert client.get("/api/todos").json() == []

    created = client.post("/api/todos", json={"title": "  Deploy Lab 3 to Azure  "})
    assert created.status_code == 201
    todo = created.json()
    assert todo["title"] == "Deploy Lab 3 to Azure"
    assert todo["completed"] is False
    assert todo["id"]
    assert todo["created_at"]

    listed = client.get("/api/todos")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == todo["id"]

    deleted = client.delete(f"/api/todos/{todo['id']}")
    assert deleted.status_code == 204

    assert client.get("/api/todos").json() == []


def test_delete_missing_todo_returns_404(client: TestClient) -> None:
    response = client.delete("/api/todos/nonexistent-id")
    assert response.status_code == 404


def test_create_todo_rejects_blank_or_oversized_title(client: TestClient) -> None:
    assert client.post("/api/todos", json={"title": "   "}).status_code == 422
    assert client.post("/api/todos", json={"title": ""}).status_code == 422
    assert client.post("/api/todos", json={"title": "x" * 201}).status_code == 422
