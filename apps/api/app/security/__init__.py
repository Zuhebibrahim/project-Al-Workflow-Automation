"""Security middleware, guardrails, secret vault, and anomaly detectors."""

from apps.api.app.security.anomaly import (
    AuthFailureBurstDetector,
    LlmCostSpikeDetector,
    get_cost_spike_detector,
)
from apps.api.app.security.middleware import (
    RateLimitMiddleware,
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
    install_security_middleware,
)
from apps.api.app.security.router import PUBLIC_PATHS, make_secure_router
from apps.api.app.security.secrets_vault import SecretsVault, get_secrets_vault

__all__ = [
    "AuthFailureBurstDetector",
    "LlmCostSpikeDetector",
    "PUBLIC_PATHS",
    "RateLimitMiddleware",
    "RequestSizeLimitMiddleware",
    "SecurityHeadersMiddleware",
    "SecretsVault",
    "get_cost_spike_detector",
    "get_secrets_vault",
    "install_security_middleware",
    "make_secure_router",
]
