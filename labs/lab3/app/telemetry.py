"""Azure Monitor OpenTelemetry configuration with graceful local/degraded fallback."""

import logging

from config import Settings

logger = logging.getLogger(__name__)

_telemetry_configured = False


def configure_telemetry(settings: Settings) -> str:
    """Configure Azure Monitor OpenTelemetry when a connection string is present.

    Returns:
        "local"     - APPLICATIONINSIGHTS_CONNECTION_STRING is unset (local dev / tests).
        "connected" - Azure Monitor OpenTelemetry is configured (idempotent).
        "degraded"  - Configuration failed; warning logged and app continues normally.
    """
    global _telemetry_configured

    if not settings.appinsights_connection_string:
        return "local"

    if _telemetry_configured:
        return "connected"

    try:
        from azure.monitor.opentelemetry import configure_azure_monitor

        configure_azure_monitor(
            connection_string=settings.appinsights_connection_string,
        )
        _telemetry_configured = True
        return "connected"
    except Exception as exc:
        logger.warning(
            "Failed to configure Azure Monitor OpenTelemetry (%s); "
            "continuing without telemetry.",
            exc,
        )
        return "degraded"
