"""ToDo persistence layer: Azure Table Storage (Managed Identity) + In-Memory fallback."""

import asyncio
from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from azure.core.exceptions import ResourceNotFoundError
from azure.data.tables import TableClient
from azure.identity import DefaultAzureCredential

from config import Settings
from schemas import TodoResponse

# PR #1 stores items under a shared default partition; PR #2 passes the logged-in username.
DEFAULT_OWNER = "default"


class TodoRepository(Protocol):
    backend_name: str

    async def list_todos(self, owner: str = DEFAULT_OWNER) -> list[TodoResponse]: ...

    async def create_todo(self, title: str, owner: str = DEFAULT_OWNER) -> TodoResponse: ...

    async def delete_todo(self, todo_id: str, owner: str = DEFAULT_OWNER) -> bool: ...


class InMemoryTodoRepository:
    """In-memory repository for local development and automated tests."""

    backend_name = "memory"

    def __init__(self) -> None:
        self._items: dict[tuple[str, str], TodoResponse] = {}

    async def list_todos(self, owner: str = DEFAULT_OWNER) -> list[TodoResponse]:
        items = [item for (item_owner, _), item in self._items.items() if item_owner == owner]
        return sorted(items, key=lambda item: item.created_at, reverse=True)

    async def create_todo(self, title: str, owner: str = DEFAULT_OWNER) -> TodoResponse:
        todo = TodoResponse(
            id=uuid4().hex,
            title=title,
            completed=False,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        self._items[(owner, todo.id)] = todo
        return todo

    async def delete_todo(self, todo_id: str, owner: str = DEFAULT_OWNER) -> bool:
        return self._items.pop((owner, todo_id), None) is not None


class AzureTableTodoRepository:
    """Azure Table Storage repository authenticated passwordlessly via Managed Identity."""

    backend_name = "azure_table_storage"

    def __init__(self, endpoint: str, table_name: str) -> None:
        credential = DefaultAzureCredential()
        self._client = TableClient(
            endpoint=endpoint,
            table_name=table_name,
            credential=credential,
        )

    def _list_sync(self, owner: str) -> list[TodoResponse]:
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
        return sorted(todos, key=lambda item: item.created_at, reverse=True)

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

    def _delete_sync(self, todo_id: str, owner: str) -> bool:
        try:
            self._client.delete_entity(partition_key=owner, row_key=todo_id)
            return True
        except ResourceNotFoundError:
            return False

    async def list_todos(self, owner: str = DEFAULT_OWNER) -> list[TodoResponse]:
        return await asyncio.to_thread(self._list_sync, owner)

    async def create_todo(self, title: str, owner: str = DEFAULT_OWNER) -> TodoResponse:
        return await asyncio.to_thread(self._create_sync, title, owner)

    async def delete_todo(self, todo_id: str, owner: str = DEFAULT_OWNER) -> bool:
        return await asyncio.to_thread(self._delete_sync, todo_id, owner)


def create_todo_repository(settings: Settings) -> TodoRepository:
    if settings.storage_table_endpoint:
        return AzureTableTodoRepository(
            endpoint=settings.storage_table_endpoint,
            table_name=settings.todos_table_name,
        )
    return InMemoryTodoRepository()
