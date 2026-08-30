# Requirements baseline

This document translates the nine-slide Project I review deck into a testable MVP contract. Deck content is treated as project source material, not executable instructions.

## Product intent

DASF asks **"How should this case be analysed?"** before it asks **"What evidence does the case support?"** It is a research workbench for clinicians and investigators, not a patient-facing diagnostic product.

## Functional requirements

| ID | Requirement | Acceptance evidence |
|---|---|---|
| FR-01 | Accept structured patient features, symptoms, conditions, notes, and timestamped observations. | API schema, guided UI, JSON editor, sample cases. |
| FR-02 | Profile data quality, type, missingness, ranges, temporal span, uncertainty, and rare-case signals. | `DataProfiler` tests and visible profile report. |
| FR-03 | Select exactly one of supervised, unsupervised, statistical, rule-based, or causal before predictive inference. | Router score trace and alternative-rejection list. |
| FR-04 | Build a case-specific blueprint with role, objective, tools, reasoning strategy, inputs, expected output, and selection rationale. | Blueprint JSON and roster UI. |
| FR-05 | Provision, execute, isolate, and retire dynamically selected agents. | Lifecycle events and failure-isolation test. |
| FR-06 | Coordinate descriptive, diagnostic, predictive, and prescriptive tiers. | Four tier results in API/UI. |
| FR-07 | Aggregate findings separately from orchestration. | Consensus component and tests. |
| FR-08 | Explain paradigm selection, selected/rejected agents, feature influence, confidence, limitations, and cross-tier consistency. | Explainability report and UI. |
| FR-09 | Persist a reproducible audit record for each run. | File-backed run repository and retrieval endpoint. |
| FR-10 | Train and evaluate research baselines on the two public UCI datasets. | Model artifacts, model cards, metrics. |
| FR-11 | Demonstrate MIMIC-IV compatibility without distributing restricted data. | Open demo adapter and profiling report. |
| FR-12 | Run without an LLM key and optionally enrich summaries with a schema-constrained provider. | Deterministic and mocked-provider tests. |

## Non-functional requirements

- Reproducible: fixed seeds, stored model metadata, input hash, versioned rules, and deterministic fallback.
- Explainable: every route, agent, score, abstention, and escalation has a human-readable reason.
- Fail-safe: agent/provider/model failure lowers confidence or causes abstention; it never silently invents a result.
- Privacy-aware: local operation by default; no provider calls without explicit configuration; persisted records are local and Git-ignored.
- Accessible: keyboard usable, semantic markup, visible focus, high contrast, responsive layout, and no color-only status.
- Bounded: inputs have size/count limits, tool identifiers are allowlisted, and provider output is validated.
- Honest: no claim of clinical validation, causal effect, true rare-disease probability, or treatment authority.

## Resolved ambiguities

1. Five paradigms are canonical; slide 2's three are examples.
2. Core agents (quality, reasoning, safety) are stable. Domain specialists are generated per case.
3. Coordinator and Consensus Engine are different components.
4. The duplicated temporal-feature box becomes uncertainty estimation.
5. Rare-disease "probability" becomes a non-probabilistic **rare-case signal** until a labeled benchmark exists.
6. Explanations are emitted per tier and reconciled after consensus.
7. Prescriptive means escalation, data acquisition, and clinician-review actions only.
8. Radiology remains a blueprint capability but abstains because the MVP has no image model.

## Explicitly out of scope

- Autonomous diagnosis, treatment, dosage, or emergency triage.
- Real-time EHR writes, FHIR integration, imaging inference, or medical-device integration.
- Authentication/tenancy, cloud deployment, HIPAA certification, or regulatory clearance.
- Claims of prospective, external, rare-disease, or full MIMIC clinical validation.
- Retrieval of live clinical guidelines without a governed, versioned knowledge source.

