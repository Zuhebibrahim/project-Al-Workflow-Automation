# Enterprise AI Workflow Automation Platform

An FDE-oriented enterprise AI platform scaffold for workflow automation. It demonstrates how embedded agents can retrieve company knowledge, reason over operational workflows, call enterprise tools, require human approval for risky actions, and expose evaluation and reliability metrics.

## What This Shows

- FastAPI workflow APIs with production-minded service boundaries.
- TypeScript React operations console with inbox, agent timeline, knowledge, skills, analytics, and configuration views.
- LangGraph-style Python agent workflows for ticket triage, document analysis, reporting, and approvals.
- RAG utilities with citations and stale-document signals.
- Mock enterprise tools for ticket routing, response drafting, report publishing, and approval logging.
- Regression eval runner and sample golden datasets.
- Docker Compose foundation for API, web, PostgreSQL, Redis, and worker services.

## Project Structure

```text
apps/
  api/        FastAPI application
  web/        React dashboard
packages/
  agents/     Workflow graphs, skills, tools, and state models
  rag/        Knowledge retrieval utilities
  evals/      Golden datasets and eval runner
infra/        Docker and deployment notes
docs/         Customer scenario, architecture, and case study
```

## Quick Start

```bash
cp .env.example .env
docker compose -f infra/docker-compose.yml up --build
```

API docs are available at `http://localhost:8000/docs`. The web dashboard runs at `http://localhost:5173`.

## Local Development

Backend:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn apps.api.app.main:app --reload
```

Frontend:

```bash
cd apps/web
npm install
npm run dev
```

Evals:

```bash
python -m packages.evals.runner
```

## FDE Case Study

The fictional customer is Northstar Claims Group, a claims operations company with fragmented knowledge and high manual workflow volume. Ticket triage is the flagship workflow because it demonstrates RAG, classification, enterprise tool calls, human review, metrics, and auditability. Document analysis, reporting, and approvals prove the platform can generalize from one customer pain point into reusable enterprise AI infrastructure.
