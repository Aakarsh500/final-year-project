# Dynamic Agentic Scout Framework (DASF)

DASF is an end-to-end research prototype for **dynamic clinical analytics and explainable decision support**. It profiles a patient case, selects an analytical paradigm before inference, generates a case-specific agent blueprint, provisions only the agents needed for that case, coordinates four analytics tiers, and exposes the complete decision trace.

> **Research use only.** DASF is not a medical device, does not diagnose or prescribe, and must not be used for emergency or treatment decisions. Its "prescriptive" tier is deliberately limited to clinician-review, safety-escalation, and next-data actions.

## What is implemented

- Data Profiler: schema validation, completeness, range checks, temporal coverage, uncertainty, and rare-case signals.
- Paradigm Router: supervised, unsupervised, statistical, rule-based, and causal routes with scored alternatives and rejection reasons.
- Blueprint Generator: fixed safety/core agents plus dynamically selected cardiology, metabolic, rare-disease, temporal, causal, and data-quality specialists.
- Multi-Agent Runtime: concurrent agent execution, explicit lifecycle events, failure isolation, retirement, and a separate consensus engine.
- Four-Tier Analytics: descriptive, diagnostic-hypothesis, predictive-risk, and clinician-action tiers.
- Explainability Engine: paradigm trace, agent-selection trace, model feature contributions, confidence decomposition, rejected alternatives, cross-tier consistency checks, and audit provenance.
- Benchmark pipeline: UCI Heart Disease and Early Stage Diabetes Risk Prediction model training/evaluation; MIMIC-IV-ED demo ingestion profiling.
- Web application: guided input, demo cases, advanced JSON, pipeline timeline, agent roster, four-tier results, explanations, safety notices, and run history.
- Optional AI-agent mode: separate OpenAI Responses API calls using `gpt-5.6-luna` at `low` reasoning for team design, every approved specialist, and consensus narration. It is off until a server-side key is configured and is never required for deterministic mode.
- Live transparency stream: real backend events expose the stage, selected role, permitted field names, bounded tools, result source, latency, and any deterministic fallback. The persisted audit record keeps the same trace.

## Quick start

Fastest PowerShell start (the script creates/repairs the virtual environment when needed):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). API documentation is at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

The application also starts without downloaded models. In that mode, predictive agents abstain and explain exactly which model inputs or artifacts are unavailable.

## Enable the AI agent team

First revoke any API key that has been pasted into a chat, screenshot, issue, or source file. Create a fresh project key, then keep it only in the Git-ignored server-side `.env`:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set these values in `.env`:

```text
OPENAI_API_KEY=your-new-key-here
DASF_OPENAI_MODEL=gpt-5.6-luna
DASF_OPENAI_REASONING_EFFORT=low
```

Restart the server. The page header will say `Local + gpt-5.6-luna low`, and **AI agent team** becomes selectable. The key never enters the page or browser storage.

| Mode | External API calls | What produces the findings |
|---|---:|---|
| Deterministic | 0 | Local rules, benchmark models, bounded specialist functions, and local consensus |
| AI agent team | 1 planner + 1 per approved agent + 1 consensus writer | Local authoritative baselines enriched by independent Luna-low structured-output calls |

AI mode is intentionally orchestrated by the application instead of delegating an opaque, self-directed agent tree to one model call. The coordinator creates a case-specific roster, validates every role/tool against a local allowlist, gives each approved agent its own Luna-low request, and displays each lifecycle event. Local code retains authority over emergency signals, routing, scores, confidence, tool permissions, and treatment boundaries. If an AI request fails or violates a boundary, that agent visibly falls back to its deterministic baseline.

Implementation references: [GPT-5.6 Luna model](https://developers.openai.com/api/docs/models/gpt-5.6-luna), [reasoning effort guidance](https://developers.openai.com/api/docs/guides/latest-model), and [Responses multi-agent guide](https://developers.openai.com/api/docs/guides/responses-multi-agent).

## Useful commands

```powershell
dasf serve
dasf analyze --sample complex-cardiometabolic --mode deterministic
dasf analyze --sample complex-cardiometabolic --mode ai-agents
dasf doctor
pytest
ruff check .
python scripts\evaluate_pipeline.py
```

The verified reference run and exact benchmark metrics are recorded in [docs/validation.md](docs/validation.md) and `data/models/pipeline-evaluation.json`.

## Repository map

```text
src/dasf/                API, schemas, orchestration, agents, and explainability
frontend/                Dependency-free single-page clinician/research UI
scripts/                 Benchmark download, training, and evaluation
tests/                   Unit and end-to-end API tests
data/samples/            Synthetic, non-identifying demonstration cases
data/models/             Generated model artifacts and evaluation reports
data/runs/               Local JSON audit records (ignored by Git)
docs/                    Requirements, architecture, safety, and validation notes
```

## Benchmark and data boundaries

- Heart model: [UCI Heart Disease dataset](https://doi.org/10.24432/C52P4X), CC BY 4.0.
- Diabetes model: [UCI Early Stage Diabetes Risk Prediction dataset](https://doi.org/10.24432/C5VG8H), CC BY 4.0.
- MIMIC adapter smoke test: [MIMIC-IV-ED Demo v2.2](https://doi.org/10.13026/jzz5-vs76), an open, deidentified 100-patient derivative dataset.
- Full MIMIC-III/IV validation is intentionally not claimed. Full data requires PhysioNet credentialing, approved training, and a signed data-use agreement.

Model metrics are cohort-specific research measurements, not clinical validation. Training creates a dated model card with dataset DOI, split, feature definitions, missingness handling, discrimination, calibration loss, and limitations.

## Design decisions made from the project deck

- The canonical paradigm set is the five-item set on the research-gap slide.
- Core agents are stable safety scaffolding; specialists are generated per case.
- The central Coordinator owns execution; the Consensus Engine only aggregates findings.
- The duplicate "Temporal Feature Extraction" architecture box is treated as uncertainty estimation.
- "Attention visualisation" is implemented as an auditable evidence-influence map. The UI never labels model internals as causal attention.
- Disease classification cannot feed paradigm selection. Routing uses data properties and task availability to avoid circularity and label leakage.

See [docs/requirements.md](docs/requirements.md), [docs/architecture.md](docs/architecture.md), [docs/safety.md](docs/safety.md), and [docs/validation.md](docs/validation.md).
