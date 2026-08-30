# Architecture

## Runtime flow

```text
PatientCase
   │
   ▼
DataProfiler ──► Safety pre-check
   │
   ▼
ParadigmRouter ──► scored alternatives + rejection trace
   │
   ▼
Team design ──► local triggers (+ optional Luna proposal) ──► allowlist validation
   │
   ▼
Coordinator ──► deterministic baseline for every bounded agent
   │                         │
   │ AI mode only            └──► independent Luna-low call per approved agent
   ▼
Validated findings ──► lifecycle + live NDJSON execution trace
   │
   ▼
ConsensusEngine ──► four tier results + conflict/abstention handling
   │
   ▼
ExplainabilityEngine ──► route, agent, feature, confidence, consistency traces
   │
   ├──► JSON audit repository
   └──► API/UI response
```

## Trust boundaries

- Patient notes, uploaded JSON/CSV, model files, and LLM text are untrusted inputs.
- The router, tool allowlist, emergency rules, model feature maps, consensus checks, and confidence calculation are local code.
- Optional LLM output is parsed into a strict Pydantic schema and can only paraphrase supplied evidence.
- Every AI specialist is a separate `gpt-5.6-luna` Responses API request with `reasoning.effort=low`, `store=false`, a pseudonymous safety identifier, and a small structured output schema.
- The application coordinator—not the model—owns spawning, concurrency, tool permissions, timeouts, fallback, retirement, and trace emission. This makes the generated team inspectable and testable.
- The LLM cannot choose tools, call external systems, change risk scores, suppress safety notices, or add treatment instructions.
- Every specialist can abstain. An exception becomes a visible failed lifecycle event and a confidence penalty.

## Persistence

Each audit record includes the normalized request, SHA-256 input hash, execution mode, module versions, model/provider metadata, decisions, agent lifecycle, streamed execution events, outputs, warnings, and elapsed time. Files are stored atomically under `data/runs`.

## Two execution modes

- `deterministic`: no external request. The planner, every agent, consensus, and explanations execute locally.
- `ai-agents`: local safety/profile/route/model logic runs first; Luna proposes optional specialists; the local allowlist approves the final roster; each approved role receives an independent Luna-low call on top of its deterministic baseline; a final bounded Luna call may rewrite tier narratives. Every failed or unsafe call retains the local baseline and becomes a visible fallback event.

The API exposes both regular `POST /api/v1/analyze` and live `POST /api/v1/analyze/stream` endpoints. The streaming endpoint emits newline-delimited JSON progress records followed by one result record.

## Extensibility contracts

- New paradigm: add an enum value, score function, rationale, and tests.
- New agent: register an `AgentDefinition`, allowlisted tools, trigger, executor, and result schema.
- New model: add a feature adapter and generated model card; the registry handles load/abstain behavior.
- New provider: implement the narrow narrative-enrichment protocol; it never receives authority over numeric results.
