# Customer Scenario

## Fictional Customer

Northstar Claims Group is a mid-market insurance operations company with 1,200 employees across support, compliance, claims, and finance. The company has useful internal knowledge, but it is fragmented across Confluence pages, ticket histories, policy PDFs, Slack channels, and CRM records.

The pilot customer problem is operational drag: teams spend too much time reading context, routing work, summarizing documents, and deciding whether requests need approval.

## Personas

- Maya, Support Operations Lead: owns ticket quality, escalation rules, and team throughput.
- Jonah, Claims Analyst: reviews documents and needs reliable extraction with citations.
- Priya, Compliance Manager: needs policy-aware recommendations and auditable decisions.
- Leo, Engineering Integrations Lead: evaluates security, APIs, deployment, and customization effort.
- Nora, Executive Sponsor: wants measurable automation, lower cycle time, and fewer manual handoffs.

## Workflow Pain Points

- Ticket triage depends on tribal knowledge and inconsistent routing rules.
- Document review requires manual extraction from long PDFs and emails.
- Weekly reporting is assembled manually from support, workflow, and incident systems.
- Approval decisions lack consistent policy grounding and audit-ready reasoning.
- Existing enterprise systems are useful but isolated.

## Success Metrics

- Reduce median ticket triage time by 40%.
- Automate or pre-draft decisions for at least 55% of eligible workflow items.
- Keep human override rate below 15% for low-risk recommendations.
- Achieve at least 90% citation faithfulness on document and knowledge-grounded outputs.
- Keep p95 agent run latency under 20 seconds for standard workflow runs.
- Provide complete audit logs for retrievals, model outputs, tool calls, and human decisions.

## Demo Narrative

The FDE narrative starts with a customer discovery session, identifies ticket triage as the first workflow with high volume and clear ROI, and then extends the same platform primitives to document analysis, reporting, and approvals. The project demonstrates how a prototype becomes production-minded through evals, permissions, tool safety, observability, and customer-specific configuration.
