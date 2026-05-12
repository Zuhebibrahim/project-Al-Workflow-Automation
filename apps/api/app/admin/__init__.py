"""Admin-only API endpoints (DLQ replay, etc.)."""

from apps.api.app.admin.dlq import router as dlq_router

__all__ = ["dlq_router"]
