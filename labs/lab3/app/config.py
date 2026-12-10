"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    app_name: str = "Group 2 ToDo App (Lab 3)"
    app_version: str = "0.1.0"
    storage_table_endpoint: str = ""
    todos_table_name: str = "todos"
    users_table_name: str = "users"
    key_vault_url: str = ""
    session_secret_name: str = "session-secret"
    appinsights_connection_string: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            storage_table_endpoint=os.getenv("STORAGE_TABLE_ENDPOINT", "").strip(),
            todos_table_name=os.getenv("TODOS_TABLE_NAME", "todos").strip() or "todos",
            users_table_name=os.getenv("USERS_TABLE_NAME", "users").strip() or "users",
            key_vault_url=os.getenv("KEY_VAULT_URL", "").strip(),
            session_secret_name=os.getenv("SESSION_SECRET_NAME", "session-secret").strip()
            or "session-secret",
            appinsights_connection_string=os.getenv(
                "APPLICATIONINSIGHTS_CONNECTION_STRING", ""
            ).strip(),
        )
