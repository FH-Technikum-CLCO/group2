"""Pydantic v2 request and response schemas for the ToDo API."""

from pydantic import BaseModel, Field, field_validator


class TodoCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def strip_and_require_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title must not be empty or whitespace only.")
        return cleaned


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
