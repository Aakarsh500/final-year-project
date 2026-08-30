# Safety and privacy boundary

## Intended use

DASF is a retrospective research and education prototype. A qualified clinician must independently verify every output. The system is not intended for patient self-service or time-critical care.

## Hard safety rules

- Emergency signals produce a visible escalation banner and stop normal "prescriptive" suggestions.
- The application never recommends a medication, dose, procedure, or stopping existing care.
- Predictive output abstains when required features or model artifacts are unavailable.
- A model probability is described as a dataset-specific research score, never an individual diagnosis.
- The rare-case signal is a routing heuristic, not disease prevalence or posterior probability.
- Notes cannot override system rules, tool permissions, or schemas.
- Each AI-agent or consensus failure automatically falls back to its local baseline and is shown in the execution trace.
- AI text is parsed through strict structured-output schemas and rejected if it crosses diagnosis, certainty, medication, dosage, procedure, or treatment boundaries.

## Privacy defaults

- Deterministic mode always remains local and makes zero OpenAI requests, even when a server key exists.
- AI mode must be selected for each run and requires a per-run deidentification confirmation.
- AI mode sends age, sex at birth, symptoms, conditions, medications, observations, timeline, clinical note, derived profile/route/safety information, benchmark scores, and deterministic agent baselines to OpenAI. It omits case ID and title.
- The UI warns users not to enter direct identifiers, and a server-side identifier heuristic blocks AI transmission when triggered.
- The OpenAI key is read only by the server from `.env`; it is never returned to or stored by the browser. Requests use `store=false`.
- Run files are ignored by Git.
- Production deployment would additionally require authentication, encryption, retention controls, access logs, key management, institutional review, and a formal data-protection assessment.

## Known limitations

- Small, historical UCI cohorts and domain shift.
- No prospective or external validation.
- No governed guideline-retrieval corpus.
- No imaging model despite a radiology blueprint capability.
- Rule-based emergency detection is illustrative and incomplete.
- LLM narrative faithfulness is bounded by schema and evidence but is not clinically validated.
