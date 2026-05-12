from datetime import datetime
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from apps.api.app.config import get_settings
from apps.api.app.schemas import AgentStep, HumanDecision, WorkflowRequest, WorkflowRun, WorkflowStatus
from apps.api.app.store import workflow_store
from packages.agents.workflows import run_workflow
from packages.evals.metrics import demo_metrics

settings = get_settings()

app = FastAPI(
    title="Enterprise AI Workflow Automation Platform",
    version="0.1.0",
    description="FDE-oriented workflow automation API with agent runs, RAG, tools, evals, and auditability.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin, "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.app_env}


@app.get("/workflows")
def list_workflows() -> list[WorkflowRun]:
    if not workflow_store.list():
        seed_demo_runs()
    return workflow_store.list()


@app.post("/workflows", status_code=201)
def create_workflow(request: WorkflowRequest) -> WorkflowRun:
    run = WorkflowRun(
        id=str(uuid4()),
        workflow_type=request.workflow_type,
        status=WorkflowStatus.running,
        title=request.title,
    )
    workflow_store.save(run)

    try:
        state = run_workflow(request)
    except Exception as exc:  # pragma: no cover - API converts agent errors into run state.
        run.status = WorkflowStatus.failed
        run.updated_at = datetime.utcnow()
        workflow_store.save(run)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    run.steps = state.steps
    run.result = state.result
    run.status = (
        WorkflowStatus.waiting_for_human
        if state.result and state.result.requires_human_review
        else WorkflowStatus.completed
    )
    run.updated_at = datetime.utcnow()
    return workflow_store.save(run)


@app.get("/workflows/{run_id}")
def get_workflow(run_id: str) -> WorkflowRun:
    run = workflow_store.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    return run


@app.post("/workflows/{run_id}/decision")
def submit_human_decision(run_id: str, decision: HumanDecision) -> WorkflowRun:
    run = workflow_store.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Workflow run not found")

    if run.status != WorkflowStatus.waiting_for_human:
        raise HTTPException(status_code=409, detail="Workflow is not waiting for human review")

    run.steps.append(
        AgentStep(
            name="human_review",
            status="completed",
            summary=f"{decision.reviewer} submitted decision: {decision.decision}. {decision.notes}",
            started_at=datetime.utcnow(),
            completed_at=datetime.utcnow(),
        )
    )
    run.status = WorkflowStatus.completed
    run.updated_at = datetime.utcnow()
    return workflow_store.save(run)


@app.get("/metrics")
def metrics() -> dict:
    return demo_metrics(workflow_store.list())


def seed_demo_runs() -> None:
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

    for request in demo_requests:
        create_workflow(request)
