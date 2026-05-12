# FDE Case Study

## Customer Context

Northstar Claims Group has high-volume operational workflows across support, claims, compliance, and finance. Employees know where decisions should go, but the knowledge is fragmented across systems and policies. The prototype focuses on helping teams move faster without surrendering control over sensitive customer or compliance decisions.

## Discovery

Initial discovery identifies four pain points:

- Support tickets are routed inconsistently.
- Claim packets take too long to review.
- Weekly reporting requires manual metric collection and narrative writing.
- Approval decisions lack consistent policy grounding and audit logs.

Ticket triage becomes the flagship because it has measurable volume, obvious integration points, and clear before-and-after impact.

## Prototype

The first prototype ships as a workflow console with four demos. The ticket triage flow retrieves routing guidance, classifies queue and priority, drafts a customer-safe response, and prepares tool calls behind a human review gate.

Secondary workflows reuse the same platform primitives:

- Document analysis extracts fields and risk flags.
- Reporting generates metric-grounded executive summaries.
- Approval assistance compares requests against policy and logs reasoning.

## Production Hardening

The platform is designed around the concerns enterprise customers raise after a successful demo:

- Authentication and tenancy boundaries.
- Explicit workflow APIs instead of raw chat.
- Auditable retrievals, model outputs, tool calls, and reviewer decisions.
- Regression evals for workflow behavior.
- Review gates for low confidence or external actions.
- Docker and AWS deployment paths.

## Tradeoffs

Autonomy versus control: the system can plan actions, but customer-visible and high-risk actions stay review-gated by default.

Speed versus trust: RAG answers include citations and stale-source warnings, even when a faster ungrounded answer would be simpler.

Platform versus point solution: ticket triage is the deep flagship, while shared state, skills, tools, and evals make the platform credible beyond one demo.

## Demo Script

1. Open the dashboard and show workflow volume, automation rate, citation faithfulness, and eval score.
2. Select the urgent billing ticket.
3. Walk through the agent timeline: intake, retrieval, reasoning, tool planning, completion.
4. Show the recommendation, confidence, and human review state.
5. Explain how the same primitives power document analysis, reporting, and approvals.
6. Run `python -m packages.evals.runner` to show regression checks.
7. Close with deployment and customer customization path.
