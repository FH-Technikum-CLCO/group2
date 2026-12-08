"""Azure Key Vault secret loader (Managed Identity in Azure, ephemeral fallback locally)."""

from dataclasses import dataclass
import logging
import secrets

from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

from config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SecretLoadResult:
    secret_value: str
    status: str  # "connected" | "local" | "degraded"


def load_session_secret(settings: Settings) -> SecretLoadResult:
    """Load the session signing secret from Azure Key Vault if configured.

    PR #1 verifies the Managed Identity -> Key Vault RBAC connection at startup;
    PR #2 uses `app.state.session_secret` to sign HttpOnly session cookies.
    """
    if not settings.key_vault_url:
        return SecretLoadResult(
            secret_value=secrets.token_urlsafe(32),
            status="local",
        )

    try:
        credential = DefaultAzureCredential()
        client = SecretClient(vault_url=settings.key_vault_url, credential=credential)
        secret = client.get_secret(settings.session_secret_name)
        if not secret.value:
            raise ValueError("Key Vault returned an empty secret value.")
        return SecretLoadResult(secret_value=secret.value, status="connected")
    except Exception as exc:  # pragma: no cover - depends on live Azure Key Vault
        logger.warning(
            "Failed to load '%s' from Key Vault '%s' (%s); using ephemeral fallback.",
            settings.session_secret_name,
            settings.key_vault_url,
            exc,
        )
        return SecretLoadResult(
            secret_value=secrets.token_urlsafe(32),
            status="degraded",
        )
