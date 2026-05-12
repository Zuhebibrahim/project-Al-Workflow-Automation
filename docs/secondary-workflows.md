# Secondary Workflow Demos

The secondary workflows intentionally reuse the same intake, retrieval, reasoning, review, and completion lifecycle from ticket triage. They are thinner than the flagship demo but prove the platform can generalize across enterprise operations.

## Document Analysis

Use case: claims analysts upload a policy packet, contract, or customer email bundle.

Agent responsibilities:

- Retrieve extraction standards and policy context.
- Extract customer name, policy ID, requested amount, effective date, and risk flags.
- Cite the evidence used for each important field.
- Mark missing signatures, threshold issues, or compliance risks.
- Send the result to an analyst if review is required.

## Automated Reporting

Use case: operations leadership needs weekly status updates without manually assembling metrics.

Agent responsibilities:

- Gather workflow metrics such as volume, automation rate, p95 latency, override rate, and failure causes.
- Retrieve reporting guidelines.
- Generate an executive summary with anomalies and recommended follow-ups.
- Prepare a review-gated publication action.

## Approval Assistance

Use case: managers receive exception requests and need policy-grounded recommendations.

Agent responsibilities:

- Retrieve approval policy and exception thresholds.
- Compare request details against policy.
- Recommend approval, conditional approval, or rejection.
- Require human review for regulated-market or high-value requests.
- Log the recommendation and reviewer decision for audit.

## Reused Platform Components

- Shared `WorkflowRequest` and `WorkflowRun` API contracts.
- Shared RAG citation model.
- Shared agent step timeline.
- Shared tool call audit model.
- Shared confidence and human-review threshold pattern.
- Shared dashboard views for metrics, workflow detail, and review state.
