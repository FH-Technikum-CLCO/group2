"""Persistence layer: Azure Table Storage (Managed Identity) + In-Memory fallback."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.data.tables import TableClient, UpdateMode
from azure.identity import DefaultAzureCredential

from config import Settings
from schemas import TodoResponse, TodoStatus

DEFAULT_OWNER = "default"
USER_PARTITION_KEY = "user"


class UserAlreadyExistsError(Exception):
    """Raised when attempting to register a username that already exists."""


@dataclass(frozen=True)
class UserRecord:
    username: str
    password_hash: str
    created_at: str


def _filter_todos(todos: list[TodoResponse], status_filter: TodoStatus) -> list[TodoResponse]:
    if status_filter == "open":
        return [item for item in todos if not item.completed]
    if status_filter == "done":
        return [item for item in todos if item.completed]
    return todos


class TodoRepository(Protocol):
    backend_name: str

    async def list_todos(
        self,
        owner: str = DEFAULT_OWNER,
        status_filter: TodoStatus = "all",
    ) -> list[TodoResponse]: ...

    async def create_todo(self, title: str, owner: str = DEFAULT_OWNER) -> TodoResponse: ...

    async def update_todo(
        self,
        todo_id: str,
        completed: bool,
        owner: str = DEFAULT_OWNER,
    ) -> TodoResponse | None: ...

    async def delete_todo(self, todo_id: str, owner: str = DEFAULT_OWNER) -> bool: ...


class UserRepository(Protocol):
    backend_name: str

    async def create_user(self, username: str, password_hash: str) -> UserRecord: ...

    async def get_user(self, username: str) -> UserRecord | None: ...


class InMemoryTodoRepository:
    """In-memory ToDo repository for local development and automated tests."""

    backend_name = "memory"

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], TodoResponse] = {}

    async def list_todos(
        self,
        owner: str = DEFAULT_OWNER,
        status_filter: TodoStatus = "all",
    ) -> list[TodoResponse]:
        items = [item for (item_owner, _), item in self._items.items() if item_owner == owner]
        filtered = _filter_todos(items, status_filter)
        return sorted(filtered, key=lambda item: item.created_at, reverse=True)

    async def create_todo(self, title: str, owner: str = DEFAULT_OWNER) -> TodoResponse:
        todo = TodoResponse(
            id=uuid4().hex,
            title=title,
            completed=False,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._items[(owner, todo.id)] = todo
        return todo

    async def update_todo(
        self,
        todo_id: str,
        completed: bool,
        owner: str = DEFAULT_OWNER,
    ) -> TodoResponse | None:
        existing = self._items.get((owner, todo_id))
        if existing is None:
            return None
        updated = existing.model_copy(update={"completed": completed})
        self._items[(owner, todo_id)] = updated
        return updated

    async def delete_todo(self, todo_id: str, owner: str = DEFAULT_OWNER) -> bool:
        return self._items.pop((owner, todo_id), None) is not None


class AzureTableTodoRepository:
    """Azure Table Storage ToDo repository authenticated passwordlessly via Managed Identity."""

    backend_name = "azure_table_storage"

    def __init__(self, endpoint: str, table_name: str) -> None:
        credential = DefaultAzureCredential()
        self._client = TableClient(
            endpoint=endpoint,
            table_name=table_name,
            credential=credential,
        )

    def _list_sync(self, owner: str, status_filter: TodoStatus) -> list[TodoResponse]:
        entities = self._client.query_entities(
            query_filter="PartitionKey eq @owner",
            parameters={"owner": owner},
        )
        todos = [
            TodoResponse(
                id=str(entity["RowKey"]),
                title=str(entity["title"]),
                completed=bool(entity.get("completed", False)),
                created_at=str(entity.get("created_at", "")),
            )
            for entity in entities
        ]
        filtered = _filter_todos(todos, status_filter)
        return sorted(filtered, key=lambda item: item.created_at, reverse=True)

    def _create_sync(self, title: str, owner: str) -> TodoResponse:
        todo_id = uuid4().hex
        created_at = datetime.now(timezone.utc).isoformat()
        entity = {
            "PartitionKey": owner,
            "RowKey": todo_id,
            "title": title,
            "completed": False,
            "created_at": created_at,
        }
        self._client.create_entity(entity=entity)
        return TodoResponse(
            id=todo_id,
            title=title,
            completed=False,
            created_at=created_at,
        )

    def _update_sync(self, todo_id: str, completed: bool, owner: str) -> TodoResponse | None:
        try:
            entity = self._client.get_entity(partition_key=owner, row_key=todo_id)
            self._client.update_entity(
                entity={
                    "PartitionKey": owner,
                    "RowKey": todo_id,
                    "completed": completed,
                },
                mode=UpdateMode.MERGE,
            )
        except ResourceNotFoundError:
            return None
        return TodoResponse(
            id=str(entity["RowKey"]),
            title=str(entity["title"]),
            completed=completed,
            created_at=str(entity.get("created_at", "")),
        )

    def _delete_sync(self, todo_id: str, owner: str) -> bool:
        try:
            self._client.delete_entity(partition_key=owner, row_key=todo_id)
            return True
        except ResourceNotFoundError:
            return False

    async def list_todos(
        self,
        owner: str = DEFAULT_OWNER,
        status_filter: TodoStatus = "all",
    ) -> list[TodoResponse]:
        return await asyncio.to_thread(self._list_sync, owner, status_filter)

    async def create_todo(self, title: str, owner: str = DEFAULT_OWNER) -> TodoResponse:
        return await asyncio.to_thread(self._create_sync, title, owner)

    async def update_todo(
        self,
        todo_id: str,
        completed: bool,
        owner: str = DEFAULT_OWNER,
    ) -> TodoResponse | None:
        return await asyncio.to_thread(self._update_sync, todo_id, completed, owner)

    async def delete_todo(self, todo_id: str, owner: str = DEFAULT_OWNER) -> bool:
        return await asyncio.to_thread(self._delete_sync, todo_id, owner)


class InMemoryUserRepository:
    """In-memory user repository for local development and automated tests."""

    backend_name = "memory"

    def __init__(self) -> None:
        self._users: dict[str, UserRecord] = {}

    async def create_user(self, username: str, password_hash: str) -> UserRecord:
        username_lower = username.strip().lower()
        if username_lower in self._users:
            raise UserAlreadyExistsError(f"User '{username_lower}' already exists.")
        record = UserRecord(
            username=username_lower,
            password_hash=password_hash,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._users[username_lower] = record
        return record

    async def get_user(self, username: str) -> UserRecord | None:
        return self._users.get(username.strip().lower())


class AzureTableUserRepository:
    """Azure Table Storage user repository authenticated passwordlessly via Managed Identity."""

    backend_name = "azure_table_storage"

    def __init__(self, endpoint: str, table_name: str) -> None:
        credential = DefaultAzureCredential()
        self._client = TableClient(
            endpoint=endpoint,
            table_name=table_name,
            credential=credential,
        )

    def _create_sync(self, username: str, password_hash: str) -> UserRecord:
        username_lower = username.strip().lower()
        created_at = datetime.now(timezone.utc).isoformat()
        entity = {
            "PartitionKey": USER_PARTITION_KEY,
            "RowKey": username_lower,
            "password_hash": password_hash,
            "created_at": created_at,
        }
        try:
            self._client.create_entity(entity=entity)
        except ResourceExistsError as exc:
            raise UserAlreadyExistsError(f"User '{username_lower}' already exists.") from exc
        return UserRecord(
            username=username_lower,
            password_hash=password_hash,
            created_at=created_at,
        )

    def _get_sync(self, username: str) -> UserRecord | None:
        username_lower = username.strip().lower()
        try:
            entity = self._client.get_entity(
                partition_key=USER_PARTITION_KEY,
                row_key=username_lower,
            )
        except ResourceNotFoundError:
            return None
        return UserRecord(
            username=str(entity["RowKey"]),
            password_hash=str(entity["password_hash"]),
            created_at=str(entity.get("created_at", "")),
        )

    async def create_user(self, username: str, password_hash: str) -> UserRecord:
        return await asyncio.to_thread(self._create_sync, username, password_hash)

    async def get_user(self, username: str) -> UserRecord | None:
        return await asyncio.to_thread(self._get_sync, username)


def create_todo_repository(settings: Settings) -> TodoRepository:
    if settings.storage_table_endpoint:
        return AzureTableTodoRepository(
            endpoint=settings.storage_table_endpoint,
            table_name=settings.todos_table_name,
        )
    return InMemoryTodoRepository()


def create_user_repository(settings: Settings) -> UserRepository:
    if settings.storage_table_endpoint:
        return AzureTableUserRepository(
            endpoint=settings.storage_table_endpoint,
            table_name=settings.users_table_name,
        )
    return InMemoryUserRepository()
