"""FastAPI entry point for the Enterprise AI Workflow Automation Platform."""

from __future__ import annotations

from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.app.admin.dlq import router as dlq_router
from apps.api.app.auth import Principal, ensure_organization, get_principal, require_roles
from apps.api.app.config import get_settings
from apps.api.app.db.models import ConnectorConfigModel, EvalResult
from apps.api.app.db.session import init_engine
from apps.api.app.dependencies import get_db_session
from apps.api.app.observability.logging import bind_correlation, configure_logging, get_logger
from apps.api.app.observability.metrics_registry import get_metrics_registry
from apps.api.app.observability.middleware import CorrelationMiddleware
from apps.api.app.observability.tracing import setup_tracing
from apps.api.app.queue_factory import get_queue
from apps.api.app.schemas import (
    ConnectorConfigIn,
    ConnectorConfigOut,
    HumanDecision,
    KnowledgeDocumentIn,
    KnowledgeDocumentOut,
    KnowledgeRetrieveRequest,
    Metrics,
    WorkflowRequest,
    WorkflowRun,
)
from apps.api.app.security.middleware import install_security_middleware
from apps.api.app.security.router import make_secure_router
from apps.api.app.security.secrets_vault import get_secrets_vault
from apps.api.app.services.workflow_service import WorkflowService
from apps.api.app.sso.admin import router as sso_admin_router
from apps.api.app.sso.routes import router as sso_router
from packages.connectors import build_default_registry
from packages.evals.metrics import compute_metrics
from packages.rag.ingestion import KnowledgeIngestionService
from packages.rag.retriever import TenantAwareRetriever

logger = get_logger("api")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(level=settings.log_level, json_output=(settings.log_format == "json"))
    setup_tracing()
    init_engine()
    logger.info("startup", extra={"env": settings.app_env})
    _ensure_demo_org()
    yield
    logger.info("shutdown")


app = FastAPI(
    title="Enterprise AI Workflow Automation Platform",
    version="0.2.0",
    description=(
        "Production-shaped workflow automation API: durable persistence, tenant-aware auth, "
        "Redis-backed queue, LangGraph workflow runtime, RAG with citations, and audit trails."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins or [settings.web_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Organization-Id",
        "X-Request-Id",
        "Idempotency-Key",
    ],
    expose_headers=["X-Request-Id"],
    max_age=600,
)
if settings.allowed_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
install_security_middleware(app, settings)
app.add_middleware(CorrelationMiddleware)


def _ensure_demo_org() -> None:
    """Make sure the default org row exists so dev API keys/tokens have a tenant."""

    from apps.api.app.db.session import session_scope

    try:
        with session_scope() as session:
            ensure_organization(session, settings.auth_default_org, name="Demo Organization")
    except Exception as exc:  # pragma: no cover - dev convenience
        logger.warning("Could not ensure demo org: %s", exc)


# ---------------------------------------------------------------------------
# Routers (secure-by-default factory)
# ---------------------------------------------------------------------------
# Each router inherits an authentication dependency so future routes added
# to the router cannot accidentally be public. Explicit ``public=True`` is
# only used for the health and Prometheus endpoints, both of which are
# exempted from auth by design.

public_router = make_secure_router(public=True)
workflows_router = make_secure_router(prefix="/workflows", tags=["workflows"])
reviewers_workflows_router = make_secure_router(
    prefix="/workflows", tags=["workflows"], require_role="reviewer"
)
knowledge_router = make_secure_router(prefix="/knowledge", tags=["knowledge"])
knowledge_writer_router = make_secure_router(
    prefix="/knowledge", tags=["knowledge"], require_role="member"
)
knowledge_admin_router = make_secure_router(
    prefix="/knowledge", tags=["knowledge"], require_role="admin"
)
connectors_router = make_secure_router(prefix="/connectors", tags=["connectors"])
connectors_admin_router = make_secure_router(
    prefix="/connectors", tags=["connectors"], require_role="admin"
)
metrics_router = make_secure_router(tags=["metrics"])
auth_router = make_secure_router(prefix="/auth", tags=["auth"])
members_admin_router = make_secure_router(
    prefix="/admin", tags=["admin-members"], require_role="admin"
)


# ---------------------------------------------------------------------------
# Public endpoints (health + prometheus only; everything else requires auth)
# ---------------------------------------------------------------------------


@public_router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.app_env}


@public_router.get("/metrics/prometheus", response_class=PlainTextResponse)
def prometheus_metrics() -> PlainTextResponse:
    """Prometheus exposition format for scraping process-level metrics."""

    return PlainTextResponse(get_metrics_registry().render_prometheus())


# ---------------------------------------------------------------------------
# Identity endpoints
# ---------------------------------------------------------------------------


@auth_router.get("/me")
def whoami(principal: Principal = Depends(get_principal)) -> dict:
    """Return the authenticated principal so the SPA can branch its nav.

    Exposes only fields the client legitimately needs: ``organization_id``,
    ``role`` (used for nav filtering and ``<RequireRole>`` guards), and
    ``principal`` (a short label like an email, ``dev-token``, or service
    account id). API key ids are never returned.
    """

    return {
        "organization_id": principal.organization_id,
        "role": principal.role,
        "principal": principal.principal,
        "is_admin": principal.has_role("admin"),
    }


@members_admin_router.get("/members")
def list_members(
    principal: Principal = Depends(require_roles("admin")),
    session: Session = Depends(get_db_session),
) -> list[dict]:
    """List API key principals for the tenant (no secrets, no hashes).

    Powers the admin Settings > Members panel. We return the per-row label,
    role, principal string, revoked flag, and created_at — never the key
    hash. This is the only authoritative record of "who can authenticate"
    until the project grows a real User table.
    """

    from apps.api.app.db.models import ApiKey

    stmt = select(ApiKey).where(ApiKey.organization_id == principal.organization_id)
    rows = session.scalars(stmt).all()
    return [
        {
            "id": row.id,
            "label": row.label,
            "role": row.role,
            "principal": row.principal,
            "revoked": bool(row.revoked),
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Workflow endpoints
# ---------------------------------------------------------------------------


@workflows_router.get("", response_model=list[WorkflowRun])
def list_workflows(
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
) -> list[WorkflowRun]:
    bind_correlation(organization_id=principal.organization_id, actor=principal.principal)
    service = WorkflowService(session)
    runs = service.list_runs(principal.organization_id)
    if not runs and settings.app_env in {"local", "dev"}:
        runs = _seed_demo_runs(service, principal)
    return runs


@workflows_router.post("", status_code=201, response_model=WorkflowRun)
def create_workflow(
    request: WorkflowRequest,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> WorkflowRun:
    bind_correlation(
        organization_id=principal.organization_id,
        actor=principal.principal,
        workflow_type=request.workflow_type.value,
    )
    if idempotency_key and not request.idempotency_key:
        request = request.model_copy(update={"idempotency_key": idempotency_key})
    if settings.require_idempotency_key and not request.idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "idempotency_key_required", "message": "Idempotency-Key header is required"},
        )
    service = WorkflowService(session)
    return service.submit(
        request=request,
        organization_id=principal.organization_id,
        principal=principal.principal,
    )


@workflows_router.get("/{run_id}", response_model=WorkflowRun)
def get_workflow(
    run_id: str,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
) -> WorkflowRun:
    service = WorkflowService(session)
    run = service.repo.get(principal.organization_id, run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Workflow run not found"},
        )
    return run


@reviewers_workflows_router.post("/{run_id}/decision", response_model=WorkflowRun)
def submit_human_decision(
    run_id: str,
    decision: HumanDecision,
    principal: Principal = Depends(require_roles("reviewer", "admin")),
    session: Session = Depends(get_db_session),
) -> WorkflowRun:
    service = WorkflowService(session)
    try:
        return service.submit_decision(
            organization_id=principal.organization_id,
            run_id=run_id,
            decision=decision,
            principal=principal.principal,
        )
    except LookupError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Workflow run not found"},
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "decision_conflict", "message": str(exc)},
        )


# ---------------------------------------------------------------------------
# Knowledge endpoints
# ---------------------------------------------------------------------------


@knowledge_router.get("/documents", response_model=list[KnowledgeDocumentOut])
def list_knowledge(
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
) -> list[KnowledgeDocumentOut]:
    service = KnowledgeIngestionService(session)
    return service.list(principal.organization_id)


@knowledge_writer_router.post("/documents", response_model=KnowledgeDocumentOut, status_code=201)
def upsert_knowledge(
    document: KnowledgeDocumentIn,
    principal: Principal = Depends(require_roles("member", "reviewer", "admin")),
    session: Session = Depends(get_db_session),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> KnowledgeDocumentOut:
    if settings.require_idempotency_key and not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "idempotency_key_required", "message": "Idempotency-Key header is required"},
        )
    ensure_organization(session, principal.organization_id)
    service = KnowledgeIngestionService(session)
    return service.upsert(principal.organization_id, document)


@knowledge_admin_router.delete("/documents/{source_id}", status_code=204)
def delete_knowledge(
    source_id: str,
    principal: Principal = Depends(require_roles("admin")),
    session: Session = Depends(get_db_session),
) -> None:
    service = KnowledgeIngestionService(session)
    if not service.delete(principal.organization_id, source_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Document not found"},
        )


@knowledge_router.post("/retrieve")
def preview_retrieval(
    payload: KnowledgeRetrieveRequest,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
) -> dict:
    retriever = TenantAwareRetriever(session=session)
    citations = retriever.retrieve(
        organization_id=principal.organization_id,
        role=principal.role,
        query=payload.query,
        workflow_type=payload.workflow_type,
        limit=payload.limit,
    )
    return {"citations": [c.model_dump() for c in citations]}


# ---------------------------------------------------------------------------
# Connector endpoints
# ---------------------------------------------------------------------------


@connectors_router.get("")
def list_connectors(principal: Principal = Depends(get_principal)) -> dict:
    registry = build_default_registry()
    return {
        "connectors": [
            {
                "name": name,
                "requires_approval": registry.get(name).requires_approval if registry.get(name) else True,
            }
            for name in registry.names()
        ]
    }


@connectors_router.get("/configs", response_model=list[ConnectorConfigOut])
def list_connector_configs(
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
) -> list[ConnectorConfigOut]:
    stmt = select(ConnectorConfigModel).where(
        ConnectorConfigModel.organization_id == principal.organization_id
    )
    vault = get_secrets_vault()
    return [
        ConnectorConfigOut(
            id=row.id,
            organization_id=row.organization_id,
            connector=row.connector,
            enabled=row.enabled,
            config=vault.public_view(row.config or {}),
            secrets_ref=row.secrets_ref,
            updated_at=row.updated_at,
        )
        for row in session.scalars(stmt).all()
    ]


@connectors_admin_router.put("/configs", response_model=ConnectorConfigOut)
def upsert_connector_config(
    payload: ConnectorConfigIn,
    principal: Principal = Depends(require_roles("admin")),
    session: Session = Depends(get_db_session),
) -> ConnectorConfigOut:
    ensure_organization(session, principal.organization_id)
    stmt = select(ConnectorConfigModel).where(
        ConnectorConfigModel.organization_id == principal.organization_id,
        ConnectorConfigModel.connector == payload.connector,
    )
    row = session.scalars(stmt).first()

    vault = get_secrets_vault()
    encrypted_config = vault.encrypt(payload.config or {})

    if row is None:
        row = ConnectorConfigModel(
            organization_id=principal.organization_id,
            connector=payload.connector,
            enabled=payload.enabled,
            config=encrypted_config,
            secrets_ref=payload.secrets_ref,
        )
        session.add(row)
    else:
        row.enabled = payload.enabled
        row.config = encrypted_config
        row.secrets_ref = payload.secrets_ref
        row.updated_at = datetime.utcnow()
    session.flush()
    return ConnectorConfigOut(
        id=row.id,
        organization_id=row.organization_id,
        connector=row.connector,
        enabled=row.enabled,
        config=vault.public_view(row.config or {}),
        secrets_ref=row.secrets_ref,
        updated_at=row.updated_at,
    )


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


@metrics_router.get("/metrics", response_model=Metrics)
def metrics(
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
) -> Metrics:
    service = WorkflowService(session)
    runs = service.list_runs(principal.organization_id, limit=200)
    backlog = service.queue_backlog()
    payload = compute_metrics(runs, queue_backlog=backlog)
    return Metrics(**payload)


@metrics_router.get("/metrics/budget")
def budget_status(principal: Principal = Depends(get_principal)) -> dict:
    """Return the tenant's current LLM token + USD usage and budget caps.

    Powers the BudgetExceededBanner on the frontend so the user gets a
    proactive warning before an LLM-driven workflow degrades into the
    deterministic fallback.
    """

    from packages.agents.budgets import get_budget_tracker

    tracker = get_budget_tracker()
    tokens_used, usd_used = tracker.usage(principal.organization_id)
    token_cap = settings.llm_daily_token_budget
    usd_cap = settings.llm_daily_usd_budget
    token_pct = (tokens_used / token_cap) if token_cap else 0.0
    usd_pct = (usd_used / usd_cap) if usd_cap else 0.0
    pct = max(token_pct, usd_pct)
    if pct >= 1.0:
        code = "budget_exceeded"
    elif pct >= 0.8:
        code = "budget_near_limit"
    else:
        code = "ok"
    return {
        "code": code,
        "tokens_used": tokens_used,
        "tokens_cap": token_cap,
        "usd_used": round(usd_used, 4),
        "usd_cap": usd_cap,
        "percent_used": round(pct * 100, 1),
    }


@metrics_router.get("/metrics/evals")
def eval_trends(
    days: int = 7,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_db_session),
) -> dict:
    """Return per-day mean scores for the RAG-as-judge metrics.

    Powers the sparkline in the React MetricsView. Buckets by UTC day so
    the chart matches the schedule of the nightly judge workflow.
    """

    days = max(1, min(int(days), 90))
    since = datetime.utcnow() - timedelta(days=days)
    stmt = select(EvalResult).where(
        EvalResult.organization_id == principal.organization_id,
        EvalResult.evaluated_at >= since,
    )
    rows = session.scalars(stmt).all()

    buckets: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        bucket_key = row.evaluated_at.strftime("%Y-%m-%d")
        buckets[bucket_key][row.metric].append(float(row.score))

    series: dict[str, list[dict[str, float | str]]] = defaultdict(list)
    for bucket_key in sorted(buckets):
        for metric, scores in buckets[bucket_key].items():
            series[metric].append(
                {"date": bucket_key, "score": round(sum(scores) / len(scores), 3)}
            )
    return {"days": days, "series": dict(series)}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _seed_demo_runs(service: WorkflowService, principal: Principal) -> list[WorkflowRun]:
    """Best-effort demo seeding so a fresh local environment has examples."""

    demo_requests = [
        WorkflowRequest(
            workflow_type="ticket_triage",
            title="Urgent billing incident from enterprise customer",
            description="Customer reports invoices are failing during renewal and asks for urgent escalation.",
            priority="high",
            payload={"ticket_id": "TCK-1042"},
        ),
        WorkflowRequest(
            workflow_type="document_analysis",
            title="Claims exception packet review",
            description="Uploaded packet requests $32,400 exception and is missing a signature page.",
        ),
        WorkflowRequest(
            workflow_type="reporting",
            title="Weekly operations summary",
            description="Summarize automation health and reliability for the operations leadership meeting.",
        ),
        WorkflowRequest(
            workflow_type="approval",
            title="Regulated market claims exception",
            description="Request asks for an exception over $25,000 in a regulated market.",
        ),
    ]
    seeded: list[WorkflowRun] = []
    for request in demo_requests:
        try:
            seeded.append(
                service.submit(
                    request=request,
                    organization_id=principal.organization_id,
                    principal=principal.principal,
                )
            )
        except Exception as exc:  # pragma: no cover - dev convenience
            logger.warning("Failed to seed demo run: %s", exc)
    return seeded


# ---------------------------------------------------------------------------
# Register routers
# ---------------------------------------------------------------------------

app.include_router(public_router)
app.include_router(auth_router)
app.include_router(workflows_router)
app.include_router(reviewers_workflows_router)
app.include_router(knowledge_router)
app.include_router(knowledge_writer_router)
app.include_router(knowledge_admin_router)
app.include_router(connectors_router)
app.include_router(connectors_admin_router)
app.include_router(metrics_router)
app.include_router(sso_router)
app.include_router(sso_admin_router)
app.include_router(dlq_router)
app.include_router(members_admin_router)


# Ensure queue lazy init so dependencies don't fail when missing Redis.
try:
    get_queue()
except Exception:  # pragma: no cover
    pass
