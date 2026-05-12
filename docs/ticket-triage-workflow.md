# Ticket Triage Flagship Workflow

## Pilot Goal

Reduce manual routing time for enterprise support and claims operations tickets while preserving human control over customer-visible actions.

## Input

An enterprise ticket contains:

- Ticket ID and source system.
- Customer name and account tier.
- Title and free-text description.
- Priority from the source system.
- Optional attachments and linked account records.

## Agent Flow

```mermaid
flowchart TD
  intake[Intake] --> retrieve[Retrieve Routing Knowledge]
  retrieve --> classify[Classify Queue And Severity]
  classify --> draft[Draft Internal And Customer Response]
  draft --> planTools[Plan Route And Response Tool Calls]
  planTools --> review[Human Review Gate]
  review --> complete[Complete And Audit]
```

## Routing Rules

- Billing, invoice, payment, and refund issues route to Revenue Operations.
- Outage, incident, down, and urgent production issues route to Platform Support.
- Compliance, regulated market, and audit issues route to Compliance Review.
- Unknown issues route to Customer Operations with medium priority.

## Safety Gates

The workflow requires human review when:

- Priority is high.
- Confidence is below 82%.
- The agent plans an external tool call.
- The ticket references compliance-sensitive or regulated-market language.

## Demo Outcome

For the sample ticket `TCK-1042`, the agent retrieves the routing matrix, classifies the item as a high-priority revenue operations issue, prepares a route action, drafts a customer-safe response, and waits for human approval before execution.
