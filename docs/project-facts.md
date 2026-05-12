# Project facts (evidence sheet)

A one-page, auditable summary of what is actually in this repository. Every
claim links to the file or workflow that proves it, so reviewers do not have
to take any of it on faith.

Repo: <https://github.com/Zuhebibrahim/project-Al-Workflow-Automation>

## At a glance

| Metric | Count | Where to verify |
|---|---|---|
| Alembic migrations | 5 | [`alembic/versions/`](../alembic/versions/) (`0001_initial_schema` through `0005_eval_results`) |
| Python modules (backend) | 32 | `apps/api/**/*.py` |
| Python modules (shared packages) | 32 | `packages/**/*.py` |
| Test files | 18 | `tests/test_*.py` |
| Pytest suite | 95 passing | `pytest -q` (run locally, gated in CI) |
| Lint | clean | `ruff check .` |
| Frontend build | clean | `tsc --noEmit && vite build` |

## Architecture (what runs)

- **API**: FastAPI app in [`apps/api/app/main.py`](../apps/api/app/main.py),
  with a secure-by-default router factory in
  [`apps/api/app/security/router.py`](../apps/api/app/security/router.py) and a
  matching regression test in
  [`tests/test_security_router.py`](../tests/test_security_router.py).
- **Console**: typed React app in
  [`apps/web/src/`](../apps/web/src/) (Vite + TypeScript).
- **Agents**: workflow runtime, skills, guardrails, budgets, and the LLM
  contract in [`packages/agents/`](../packages/agents/).
- **RAG**: tenant-scoped ingestion + retrieval + optional S3 SSE-KMS document
  storage in [`packages/rag/`](../packages/rag/).
- **Connectors**: registry, SSRF/URL allowlist, idempotency, and a per-tenant
  circuit breaker in [`packages/connectors/`](../packages/connectors/).
- **Evals**: golden runner + RAG-as-judge in [`packages/evals/`](../packages/evals/),
  including [`judge.py`](../packages/evals/judge.py) and
  [`judge_runner.py`](../packages/evals/judge_runner.py).

## Production-readiness features (Phases A–F)

| Feature | Code | Migration / workflow |
|---|---|---|
| Per-tenant OIDC SSO with JIT | [`apps/api/app/sso/`](../apps/api/app/sso/) | [`alembic/versions/20260512_0002_oidc.py`](../alembic/versions/20260512_0002_oidc.py) |
| Document encryption at rest (S3 SSE-KMS) | [`packages/rag/storage.py`](../packages/rag/storage.py) | [`alembic/versions/20260513_0003_raw_uri.py`](../alembic/versions/20260513_0003_raw_uri.py) |
| Dead-letter queue + admin replay | [`apps/api/app/admin/dlq.py`](../apps/api/app/admin/dlq.py), [`apps/api/worker.py`](../apps/api/worker.py) | [`alembic/versions/20260514_0004_dlq.py`](../alembic/versions/20260514_0004_dlq.py) |
| RAG-as-judge nightly evaluation | [`packages/evals/judge.py`](../packages/evals/judge.py), [`packages/evals/judge_runner.py`](../packages/evals/judge_runner.py) | [`alembic/versions/20260515_0005_eval_results.py`](../alembic/versions/20260515_0005_eval_results.py), [`.github/workflows/nightly-evals.yml`](../.github/workflows/nightly-evals.yml) |
| Frontend security parity (toasts, banners, error boundary) | [`apps/web/src/components/`](../apps/web/src/components/) | — |
| Secure-by-default router | [`apps/api/app/security/router.py`](../apps/api/app/security/router.py) | [`tests/test_security_router.py`](../tests/test_security_router.py) |
| Strict LLM contract | [`packages/agents/llm.py`](../packages/agents/llm.py) | [`tests/test_security_llm.py`](../tests/test_security_llm.py) |
| Migration-driven tests | [`tests/test_migrations.py`](../tests/test_migrations.py) | wired into CI `backend` job |
| KMS-backed RDS + S3 | [`infra/terraform/main.tf`](../infra/terraform/main.tf) | — |

## CI gates (see [`.github/workflows/ci.yml`](../.github/workflows/ci.yml))

- `ruff check .` — lint.
- `alembic upgrade head` against a SQLite CI DB — migrations apply cleanly.
- `pytest tests/test_migrations.py` — migration drift gate.
- `pytest -q` — full suite (95 passing as of the latest run).
- `python -m packages.evals.runner --threshold 80` — golden eval gate.
- `python -m packages.evals.prompt_injection_cli` — prompt-injection regression gate.
- Security job: `pip-audit`, `bandit`, ruff `S` ruleset.
- Frontend job: `tsc --noEmit`, `vite build`.
- Docker job: Trivy filesystem + image scans, SBOM (SPDX) uploaded as artifacts.

## One concrete engineering decision worth flagging

In [`apps/api/worker.py`](../apps/api/worker.py), when a job exhausts its
retries we persist the `DeadLetterJob` row **and** its audit event in a
**dedicated SQLAlchemy session** that is independent of the main job
transaction. Without that split, the surrounding rollback (the same exception
that triggered the DLQ path) would wipe out the very row that documents the
failure. The fix is small, but it is the kind of decision that distinguishes a
production-shaped system from a demo: rollbacks must not erase your audit
trail.

## How to reproduce locally

```bash
cp .env.example .env
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
alembic upgrade head
pytest -q                                    # expect 95 passing
ruff check .                                 # expect "All checks passed!"
cd apps/web && npm install && npm run build  # expect clean tsc + vite build
```
