# Visuals

Open this file in **GitHub**, **VS Code / Cursor Markdown preview**, or any Mermaid-capable viewer so the diagrams render.

---

## 1. Workflow (lifecycle and runtime)

How a single workflow run moves through the system from API submission to a terminal state, including the agent graph inside execution.

```mermaid
flowchart TB
  subgraph client["Client"]
    UI["React console"]
    API_CLIENT["API client / curl"]
  end

  subgraph api["FastAPI"]
    ROUTES["/workflows routers"]
    AUTH["authenticate: OIDC cookie or Bearer"]
    SVC["WorkflowService"]
  end

  subgraph persist["Persistence"]
    REPO["SqlWorkflowRepository"]
    JOBS["JobRecord + audit_events"]
    DB[("PostgreSQL / SQLite")]
  end

  subgraph exec["Execution path"]
    Q{{"ENABLE_ASYNC_EXECUTION?"}}
    INLINE["_execute_inline in API process"]
    REDIS[("Redis queue")]
    WORKER["apps.api.worker"]
    RUN["packages.agents.workflows.run_workflow"]
  end

  subgraph graph["Agent graph (conceptual steps)"]
    INTAKE["intake"]
    RET["retrieval → RAG"]
    REASON["reasoning"]
    TOOLS["tool planning"]
    HUMAN{{"requires_human_review or high-impact tools?"}}
    DONE["completion"]
  end

  subgraph terminal["Terminal states"]
    COMP["completed"]
    WFH["waiting_for_human"]
    FAIL["failed"]
    DLQ["dead_letter → DeadLetterJob + admin replay"]
  end

  UI --> ROUTES
  API_CLIENT --> ROUTES
  ROUTES --> AUTH --> SVC
  SVC --> REPO --> DB
  SVC --> JOBS

  SVC --> Q
  Q -->|false| INLINE
  Q -->|true| REDIS
  REDIS --> WORKER
  WORKER --> RUN
  INLINE --> RUN

  RUN --> INTAKE --> RET --> REASON --> TOOLS --> HUMAN
  HUMAN -->|no| DONE
  HUMAN -->|yes| WFH
  WFH -->|"POST /workflows/{id}/decision"| COMP

  RUN -->|exception, retries left| REDIS
  RUN -->|exception, exhausted| DLQ
  RUN -->|exception, no queue| FAIL
  DONE --> COMP
  DLQ -->|"POST /admin/dlq/{id}/replay"| REDIS
```

**Legend**

- **Async on** (`ENABLE_ASYNC_EXECUTION=true`): after `submit`, a `Job` is enqueued; `worker` calls `WorkflowService.execute` which runs `run_workflow`.
- **Async off** (typical local dev): `submit` calls `_execute_inline` immediately; no separate worker process required.
- **Human gate**: if the result needs review or a connector requires approval, status becomes `waiting_for_human` until a reviewer calls the decision endpoint.
- **DLQ**: after `max_attempts`, the worker persists `dead_letter_jobs` and audit in a dedicated session; admins replay via `/admin/dlq/{id}/replay`.

---

## 2. How the code works (architecture)

How the monorepo is layered and how a request flows through modules.

```mermaid
flowchart TB
  subgraph web["apps/web — React"]
    APP["App.tsx, views"]
    API_TS["api.ts fetch + ApiError"]
  end

  subgraph api_app["apps/api — FastAPI"]
    MAIN["app/main.py — routers, /metrics, /knowledge, SSO, DLQ admin"]
    SEC["app/security — middleware, router factory, vault, anomaly"]
    AUTH_MOD["app/auth.py — Principal, OIDC session cookie path"]
    SSO["app/sso — oidc.py, routes, admin"]
    ADMIN["app/admin/dlq.py"]
    DEPS["app/dependencies.py — DB session"]
    SVC_WF["app/services/workflow_service.py"]
    REPO_PY["app/repository.py — SqlWorkflowRepository"]
    MODELS["app/db/models.py + Alembic migrations"]
  end

  subgraph worker_py["apps/api/worker.py"]
    POLL["poll queue"]
    PROC["_process_job → WorkflowService.execute"]
  end

  subgraph packages["packages/ — shared libraries"]
    AGENTS["agents/ — graphs, skills, llm, guardrails, budgets, tools"]
    RAG["rag/ — ingestion, retriever, storage S3"]
    CONN["connectors/ — registry, security, adapters"]
    EVALS["evals/ — golden runner, judge, judge_runner CLI"]
  end

  subgraph data["Data & infra"]
    DB[("SQLAlchemy → DB")]
    REDIS2[("Redis or InMemoryJobQueue")]
    S3[("S3 optional — raw_uri")]
  end

  APP --> API_TS
  API_TS -->|"HTTP + Bearer + X-Organization-Id"| MAIN

  MAIN --> SEC
  MAIN --> AUTH_MOD
  MAIN --> SSO
  MAIN --> ADMIN
  MAIN --> DEPS --> SVC_WF
  SVC_WF --> REPO_PY --> MODELS --> DB

  MAIN -->|"enqueue"| REDIS2
  POLL --> REDIS2
  PROC --> SVC_WF

  SVC_WF -->|"run_workflow"| AGENTS
  AGENTS --> RAG
  AGENTS --> CONN
  AGENTS -->|"optional"| S3

  EVALS -.->|"reads runs / writes eval_results"| DB
  SEC -.->|"429 / 413 structured detail"| API_TS
```

**Reading order for new contributors**

1. `apps/api/app/main.py` — which routes exist and which router factory (`make_secure_router`) they use.
2. `apps/api/app/auth.py` — how `Principal` is resolved (OIDC session vs bearer).
3. `apps/api/app/services/workflow_service.py` — submit, inline vs queue, `execute`, human decision.
4. `packages/agents/workflows.py` (and related graph modules) — what `run_workflow` actually runs.
5. `apps/api/worker.py` — job polling, retries, DLQ handoff.
6. `alembic/versions/` — schema the API and worker assume.

---

## Plain-text sketch (no Mermaid)

**Workflow**

`POST /workflows` → auth → `WorkflowService.submit` → DB row + job row → (queue **or** inline) → `run_workflow` → steps + RAG + tools → update run → `completed` | `waiting_for_human` | `failed` | DLQ path.

**Code**

`apps/web` → HTTP → `apps/api/app` (routers, security, auth) → `WorkflowService` + `repository` → DB; optional `worker` + Redis; `packages/agents` + `packages/rag` + `packages/connectors` do the heavy lifting; `packages/evals` for quality gates and nightly judge.
