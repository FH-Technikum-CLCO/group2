"""Pydantic v2 request and response schemas for the ToDo API."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

USERNAME_PATTERN = re.compile(r"^[a-z0-9_-]{3,32}$")

TodoStatus = Literal["all", "open", "done"]


class AuthCredentials(BaseModel):
    username: str
    password: str = Field(min_length=6, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_and_validate_username(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not USERNAME_PATTERN.fullmatch(cleaned):
            raise ValueError(
                "Username must be 3–32 characters and contain only lowercase letters, "
                "digits, underscores, or hyphens."
            )
        return cleaned


class UserResponse(BaseModel):
    username: str


class TodoCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def strip_and_require_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title must not be empty or whitespace only.")
        return cleaned


class TodoUpdate(BaseModel):
    completed: bool


class TodoResponse(BaseModel):
    id: str
    title: str
    completed: bool
    created_at: str


class HealthResponse(BaseModel):
    status: str
    version: str
    storage_backend: str
    key_vault: str
    telemetry: str
