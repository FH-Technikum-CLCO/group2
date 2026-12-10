"""FastAPI application entry point for the Lab 3 ToDo app."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse

from auth import (
    CurrentUserDep,
    clear_session_cookie,
    hash_password,
    set_session_cookie,
    verify_password,
)
from config import Settings
from keyvault import load_session_secret
from schemas import (
    AuthCredentials,
    HealthResponse,
    TodoCreate,
    TodoResponse,
    TodoStatus,
    TodoUpdate,
    UserResponse,
)
from storage import (
    TodoRepository,
    UserAlreadyExistsError,
    UserRepository,
    create_todo_repository,
    create_user_repository,
)
from telemetry import configure_telemetry

STATIC_DIR = Path(__file__).resolve().parent / "static"


def get_todo_repo(request: Request) -> TodoRepository:
    return request.app.state.todo_repo


def get_user_repo(request: Request) -> UserRepository:
    return request.app.state.user_repo


TodoRepoDep = Annotated[TodoRepository, Depends(get_todo_repo)]
UserRepoDep = Annotated[UserRepository, Depends(get_user_repo)]


def create_app(
    settings: Settings | None = None,
    todo_repo: TodoRepository | None = None,
    user_repo: UserRepository | None = None,
) -> FastAPI:
    app_settings = settings or Settings.from_env()
    telemetry_status = configure_telemetry(app_settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.settings = app_settings
        application.state.todo_repo = todo_repo or create_todo_repository(app_settings)
        application.state.user_repo = user_repo or create_user_repository(app_settings)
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

    @application.post(
        "/api/auth/register",
        response_model=UserResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["auth"],
    )
    async def register(
        payload: AuthCredentials,
        request: Request,
        response: Response,
        users: UserRepoDep,
    ) -> UserResponse:
        password_hash = await asyncio.to_thread(hash_password, payload.password)
        try:
            user = await users.create_user(
                username=payload.username,
                password_hash=password_hash,
            )
        except UserAlreadyExistsError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username is already taken.",
            ) from exc

        set_session_cookie(
            response=response,
            request=request,
            username=user.username,
            secret=request.app.state.session_secret,
        )
        return UserResponse(username=user.username)

    @application.post(
        "/api/auth/login",
        response_model=UserResponse,
        tags=["auth"],
    )
    async def login(
        payload: AuthCredentials,
        request: Request,
        response: Response,
        users: UserRepoDep,
    ) -> UserResponse:
        user = await users.get_user(payload.username)
        is_valid = False
        if user is not None:
            is_valid = await asyncio.to_thread(
                verify_password,
                payload.password,
                user.password_hash,
            )
        if not is_valid or user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password.",
            )

        set_session_cookie(
            response=response,
            request=request,
            username=user.username,
            secret=request.app.state.session_secret,
        )
        return UserResponse(username=user.username)

    @application.post(
        "/api/auth/logout",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["auth"],
    )
    async def logout(request: Request) -> Response:
        response = Response(status_code=status.HTTP_204_NO_CONTENT)
        clear_session_cookie(response=response, request=request)
        return response

    @application.get("/api/auth/me", response_model=UserResponse, tags=["auth"])
    async def auth_me(current_user: CurrentUserDep) -> UserResponse:
        return UserResponse(username=current_user)

    @application.get("/api/todos", response_model=list[TodoResponse], tags=["todos"])
    async def list_todos(
        current_user: CurrentUserDep,
        repo: TodoRepoDep,
        status_filter: Annotated[TodoStatus, Query(alias="status")] = "all",
    ) -> list[TodoResponse]:
        return await repo.list_todos(owner=current_user, status_filter=status_filter)

    @application.post(
        "/api/todos",
        response_model=TodoResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["todos"],
    )
    async def create_todo(
        payload: TodoCreate,
        current_user: CurrentUserDep,
        repo: TodoRepoDep,
    ) -> TodoResponse:
        return await repo.create_todo(title=payload.title, owner=current_user)

    @application.patch(
        "/api/todos/{todo_id}",
        response_model=TodoResponse,
        tags=["todos"],
    )
    async def update_todo(
        todo_id: str,
        payload: TodoUpdate,
        current_user: CurrentUserDep,
        repo: TodoRepoDep,
    ) -> TodoResponse:
        updated = await repo.update_todo(
            todo_id=todo_id,
            completed=payload.completed,
            owner=current_user,
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="ToDo item not found.",
            )
        return updated

    @application.delete(
        "/api/todos/{todo_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["todos"],
    )
    async def delete_todo(
        todo_id: str,
        current_user: CurrentUserDep,
        repo: TodoRepoDep,
    ) -> Response:
        deleted = await repo.delete_todo(todo_id=todo_id, owner=current_user)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="ToDo item not found.",
            )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return application


app = create_app()
