"""Automated tests for the Lab 3 multi-user FastAPI ToDo app."""

import sys
import types
from unittest.mock import MagicMock

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.data.tables import UpdateMode
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from auth import (
    SESSION_COOKIE_NAME,
    create_session_token,
    hash_password,
    verify_password,
    verify_session_token,
)
from config import Settings
from main import create_app
from storage import (
    AzureTableTodoRepository,
    AzureTableUserRepository,
    InMemoryTodoRepository,
    InMemoryUserRepository,
    UserAlreadyExistsError,
)
import telemetry


@pytest.fixture
def app() -> FastAPI:
    return create_app(
        settings=Settings(),
        todo_repo=InMemoryTodoRepository(),
        user_repo=InMemoryUserRepository(),
    )


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def register_user(client: TestClient, username: str, password: str = "secret123") -> None:
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    assert response.status_code == 201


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
        "telemetry": "local",
    }


def test_protected_endpoints_require_authentication(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/todos").status_code == 401
    assert client.post("/api/todos", json={"title": "Unauthorized"}).status_code == 401
    assert client.patch("/api/todos/some-id", json={"completed": True}).status_code == 401
    assert client.delete("/api/todos/some-id").status_code == 401


def test_register_duplicate_logout_and_login_lifecycle(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={"username": "  Alice_01  ", "password": "strong-password"},
    )
    assert reg.status_code == 201
    assert reg.json() == {"username": "alice_01"}
    set_cookie = reg.headers.get("set-cookie", "")
    assert f"{SESSION_COOKIE_NAME}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"username": "alice_01"}

    # Duplicate registration (case-insensitive) returns 409 Conflict
    dup = client.post(
        "/api/auth/register",
        json={"username": "ALICE_01", "password": "another-password"},
    )
    assert dup.status_code == 409

    # Logout clears session cookie
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    # Login with wrong password returns 401
    bad_pw = client.post(
        "/api/auth/login",
        json={"username": "alice_01", "password": "wrong-password"},
    )
    assert bad_pw.status_code == 401

    # Login with unknown username returns 401
    unknown = client.post(
        "/api/auth/login",
        json={"username": "nonexistent", "password": "strong-password"},
    )
    assert unknown.status_code == 401

    # Valid login restores session
    login = client.post(
        "/api/auth/login",
        json={"username": "Alice_01", "password": "strong-password"},
    )
    assert login.status_code == 200
    assert login.json() == {"username": "alice_01"}
    assert client.get("/api/auth/me").json() == {"username": "alice_01"}


def test_auth_validation_rejects_invalid_credentials(client: TestClient) -> None:
    assert client.post("/api/auth/register", json={"username": "ab", "password": "secret123"}).status_code == 422
    assert (
        client.post("/api/auth/register", json={"username": "alice@mail.com", "password": "secret123"}).status_code
        == 422
    )
    assert (
        client.post("/api/auth/register", json={"username": "alice/bob", "password": "secret123"}).status_code == 422
    )
    assert client.post("/api/auth/register", json={"username": "alice", "password": "12345"}).status_code == 422


def test_tampered_session_cookie_is_rejected(client: TestClient) -> None:
    client.cookies.set(SESSION_COOKIE_NAME, "forged.token.value")
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/todos").status_code == 401


def test_secure_cookie_flag_respects_forwarded_proto(client: TestClient) -> None:
    http_res = client.post(
        "/api/auth/register",
        json={"username": "http_user", "password": "secret123"},
    )
    assert http_res.status_code == 201
    assert "Secure" not in http_res.headers.get("set-cookie", "")

    https_res = client.post(
        "/api/auth/register",
        json={"username": "https_user", "password": "secret123"},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert https_res.status_code == 201
    assert "Secure" in https_res.headers.get("set-cookie", "")


def test_todo_crud_toggle_and_filter_lifecycle(client: TestClient) -> None:
    register_user(client, "alice")

    assert client.get("/api/todos").json() == []

    first = client.post("/api/todos", json={"title": "  Deploy Lab 3 to Azure  "})
    assert first.status_code == 201
    todo1 = first.json()
    assert todo1["title"] == "Deploy Lab 3 to Azure"
    assert todo1["completed"] is False
    assert todo1["id"]
    assert todo1["created_at"]

    second = client.post("/api/todos", json={"title": "Write pytest suite"})
    assert second.status_code == 201
    todo2 = second.json()

    # Toggle todo1 to completed
    patched = client.patch(f"/api/todos/{todo1['id']}", json={"completed": True})
    assert patched.status_code == 200
    assert patched.json()["completed"] is True
    assert patched.json()["title"] == "Deploy Lab 3 to Azure"

    # Status filtering: all, open, done
    all_items = client.get("/api/todos?status=all")
    assert all_items.status_code == 200
    assert len(all_items.json()) == 2

    open_items = client.get("/api/todos?status=open")
    assert open_items.status_code == 200
    assert [item["id"] for item in open_items.json()] == [todo2["id"]]

    done_items = client.get("/api/todos?status=done")
    assert done_items.status_code == 200
    assert [item["id"] for item in done_items.json()] == [todo1["id"]]

    assert client.get("/api/todos?status=invalid").status_code == 422

    # Toggle todo1 back to open
    reopened = client.patch(f"/api/todos/{todo1['id']}", json={"completed": False})
    assert reopened.status_code == 200
    assert reopened.json()["completed"] is False
    assert len(client.get("/api/todos?status=open").json()) == 2
    assert client.get("/api/todos?status=done").json() == []

    # Delete todo1
    deleted = client.delete(f"/api/todos/{todo1['id']}")
    assert deleted.status_code == 204
    assert [item["id"] for item in client.get("/api/todos").json()] == [todo2["id"]]


def test_missing_todo_patch_and_delete_return_404(client: TestClient) -> None:
    register_user(client, "alice")
    assert client.patch("/api/todos/nonexistent-id", json={"completed": True}).status_code == 404
    assert client.delete("/api/todos/nonexistent-id").status_code == 404


def test_create_todo_rejects_blank_or_oversized_title(client: TestClient) -> None:
    register_user(client, "alice")
    assert client.post("/api/todos", json={"title": "   "}).status_code == 422
    assert client.post("/api/todos", json={"title": ""}).status_code == 422
    assert client.post("/api/todos", json={"title": "x" * 201}).status_code == 422


def test_strict_user_isolation_between_two_users(app: FastAPI) -> None:
    with TestClient(app) as client_a, TestClient(app) as client_b:
        register_user(client_a, "user_a")
        register_user(client_b, "user_b")

        created = client_a.post("/api/todos", json={"title": "User A private task"})
        assert created.status_code == 201
        todo_a_id = created.json()["id"]

        # User B sees an empty list and cannot toggle or delete User A's ToDo
        assert client_b.get("/api/todos").json() == []
        assert client_b.patch(f"/api/todos/{todo_a_id}", json={"completed": True}).status_code == 404
        assert client_b.delete(f"/api/todos/{todo_a_id}").status_code == 404

        # User A's ToDo remains untouched
        todos_a = client_a.get("/api/todos").json()
        assert len(todos_a) == 1
        assert todos_a[0]["id"] == todo_a_id
        assert todos_a[0]["completed"] is False


def test_password_hashing_and_session_token_helpers() -> None:
    hash1 = hash_password("my-secret-password")
    hash2 = hash_password("my-secret-password")
    assert hash1 != hash2  # unique random salt per hash
    assert verify_password("my-secret-password", hash1) is True
    assert verify_password("wrong-password", hash1) is False
    assert verify_password("my-secret-password", "malformed-hash") is False
    assert verify_password("my-secret-password", "bcrypt$1$2$3$a$b") is False

    token = create_session_token("alice", "super-secret-key")
    assert verify_session_token(token, "super-secret-key") == "alice"
    assert verify_session_token(token, "different-secret-key") is None
    assert verify_session_token("invalid-token", "super-secret-key") is None


def test_azure_table_repositories_sync_operations() -> None:
    # Verify AzureTableTodoRepository.update_todo uses PartitionKey=owner & UpdateMode.MERGE
    todo_repo = object.__new__(AzureTableTodoRepository)
    mock_todo_client = MagicMock()
    mock_todo_client.get_entity.return_value = {
        "PartitionKey": "alice",
        "RowKey": "todo-1",
        "title": "Test",
        "completed": False,
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    todo_repo._client = mock_todo_client

    updated = todo_repo._update_sync("todo-1", True, "alice")
    assert updated is not None
    assert updated.completed is True
    mock_todo_client.get_entity.assert_called_once_with(partition_key="alice", row_key="todo-1")
    mock_todo_client.update_entity.assert_called_once_with(
        entity={"PartitionKey": "alice", "RowKey": "todo-1", "completed": True},
        mode=UpdateMode.MERGE,
    )

    mock_todo_client.get_entity.side_effect = ResourceNotFoundError("not found")
    assert todo_repo._update_sync("missing", True, "alice") is None

    # Verify AzureTableUserRepository handles PartitionKey="user" and duplicate ResourceExistsError
    user_repo = object.__new__(AzureTableUserRepository)
    mock_user_client = MagicMock()
    user_repo._client = mock_user_client

    created = user_repo._create_sync("Alice", "hashed-pw")
    assert created.username == "alice"
    mock_user_client.create_entity.assert_called_once()
    entity_arg = mock_user_client.create_entity.call_args.kwargs["entity"]
    assert entity_arg["PartitionKey"] == "user"
    assert entity_arg["RowKey"] == "alice"
    assert entity_arg["password_hash"] == "hashed-pw"

    mock_user_client.create_entity.side_effect = ResourceExistsError("exists")
    with pytest.raises(UserAlreadyExistsError):
        user_repo._create_sync("alice", "hashed-pw")

    mock_user_client.get_entity.side_effect = ResourceNotFoundError("missing")
    assert user_repo._get_sync("ghost") is None


def test_configure_telemetry_returns_local_without_connection_string() -> None:
    assert telemetry.configure_telemetry(Settings()) == "local"


def test_configure_telemetry_connected_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    fake_module = types.ModuleType("azure.monitor.opentelemetry")

    def fake_configure_azure_monitor(*, connection_string: str) -> None:
        calls.append(connection_string)

    fake_module.configure_azure_monitor = fake_configure_azure_monitor  # type: ignore[attr-defined]
    monkeypatch.setattr(telemetry, "_telemetry_configured", False)
    monkeypatch.setitem(sys.modules, "azure.monitor.opentelemetry", fake_module)

    settings = Settings(appinsights_connection_string="InstrumentationKey=test-key")
    assert telemetry.configure_telemetry(settings) == "connected"
    assert telemetry.configure_telemetry(settings) == "connected"
    assert calls == ["InstrumentationKey=test-key"]


def test_configure_telemetry_degraded_fallback_keeps_health_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_module = types.ModuleType("azure.monitor.opentelemetry")

    def failing_configure_azure_monitor(*, connection_string: str) -> None:
        raise RuntimeError("telemetry init failed")

    fake_module.configure_azure_monitor = failing_configure_azure_monitor  # type: ignore[attr-defined]
    monkeypatch.setattr(telemetry, "_telemetry_configured", False)
    monkeypatch.setitem(sys.modules, "azure.monitor.opentelemetry", fake_module)

    app = create_app(
        settings=Settings(appinsights_connection_string="InstrumentationKey=broken"),
        todo_repo=InMemoryTodoRepository(),
        user_repo=InMemoryUserRepository(),
    )
    with TestClient(app) as test_client:
        response = test_client.get("/health")
        assert response.status_code == 200
        assert response.json()["telemetry"] == "degraded"
