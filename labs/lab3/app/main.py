"""FastAPI application entry point for the Lab 3 ToDo app."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse

from config import Settings
from keyvault import load_session_secret
from schemas import HealthResponse, TodoCreate, TodoResponse
from storage import DEFAULT_OWNER, TodoRepository, create_todo_repository
from telemetry import configure_telemetry

STATIC_DIR = Path(__file__).resolve().parent / "static"


def get_todo_repo(request: Request) -> TodoRepository:
    return request.app.state.todo_repo


TodoRepoDep = Annotated[TodoRepository, Depends(get_todo_repo)]


def create_app(
    settings: Settings | None = None,
    todo_repo: TodoRepository | None = None,
) -> FastAPI:
    app_settings = settings or Settings.from_env()
    telemetry_status = configure_telemetry(app_settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.settings = app_settings
        application.state.todo_repo = todo_repo or create_todo_repository(app_settings)
        secret_result = load_session_secret(app_settings)
        application.state.session_secret = secret_result.secret_value
        application.state.key_vault_status = secret_result.status
        application.state.telemetry_status = telemetry_status
        yield

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        lifespan=lifespan,
    )

    @application.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    async def health(request: Request, repo: TodoRepoDep) -> HealthResponse:
        return HealthResponse(
            status="ok",
            version=app_settings.app_version,
            storage_backend=repo.backend_name,
            key_vault=request.app.state.key_vault_status,
            telemetry=request.app.state.telemetry_status,
        )

    @application.get("/api/todos", response_model=list[TodoResponse], tags=["todos"])
    async def list_todos(repo: TodoRepoDep) -> list[TodoResponse]:
        return await repo.list_todos(owner=DEFAULT_OWNER)

    @application.post(
        "/api/todos",
        response_model=TodoResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["todos"],
    )
    async def create_todo(payload: TodoCreate, repo: TodoRepoDep) -> TodoResponse:
        return await repo.create_todo(title=payload.title, owner=DEFAULT_OWNER)

    @application.delete(
        "/api/todos/{todo_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["todos"],
    )
    async def delete_todo(todo_id: str, repo: TodoRepoDep) -> Response:
        deleted = await repo.delete_todo(todo_id=todo_id, owner=DEFAULT_OWNER)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="ToDo item not found.",
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return application


app = create_app()
