# Validation protocol

## Software verification

1. Unit-test normalization, profiling, routing, blueprint triggers, agent outputs, consensus, explanations, and repository behavior.
2. Exercise all API endpoints through FastAPI's test client.
3. Run representative low-risk, cardiometabolic, incomplete, temporal, rare-signal, and emergency cases.
4. Confirm provider/model failure produces explicit fallback or abstention.
5. Smoke-test the browser UI against a live local server.

### Verified reference run (2026-08-19)

- `pytest`: 14 passed, including the two-mode API, real NDJSON progress stream, persisted trace, Luna-low request parameters, one independent call per approved agent, provider fallback, and identifier blocking.
- `ruff check .`: passed.
- `node --check frontend/app.js`: passed.
- Five synthetic end-to-end scenarios exercised supervised, unsupervised, statistical, rule-based, and causal routes; all four explainability consistency gates passed for every scenario.
- Live-browser desktop analysis completed without console errors. The 390 × 844 responsive check had no horizontal overflow.

### Live OpenAI verification (2026-08-19)

- Confirmed the configured key can call `gpt-5.6-luna` through the Responses API.
- Confirmed structured outputs with `reasoning.effort=low` and `text.verbosity=low`; the current API rejects the legacy top-level `verbosity` parameter, and the provider uses the current nested form.
- Completed a real AI-agent run on the synthetic cardiometabolic case: one Luna team-planning call, nine independent Luna specialist calls, and one Luna consensus call.
- Eight specialist narratives passed the local safety boundary. One temporal narrative was rejected and visibly retained its deterministic baseline, demonstrating the per-agent fallback path.
- The persisted run recorded provider `openai:gpt-5.6-luna:low`, 40 execution-trace events, and a 16.8-second end-to-end runtime.

## UCI baseline evaluation

The training script uses a fixed stratified train/test split and a leakage-safe preprocessing pipeline. Reports include:

- cohort size and positive-class prevalence;
- accuracy, balanced accuracy, ROC AUC, average precision;
- sensitivity, specificity, precision, F1;
- Brier score and log loss;
- confusion matrix;
- seed, split, features, missingness handling, and dataset DOI.

The metrics establish only that the software pipeline runs reproducibly on these cohorts. They are not clinical performance claims.

The fixed-seed reference run produced ROC AUC 0.9422 (Brier score 0.0981) for the Heart Disease holdout and ROC AUC 0.9647 (Brier score 0.0675) for the Early Stage Diabetes holdout. The complete generated report is stored in `data/models/pipeline-evaluation.json`; model cards preserve cohort, split, preprocessing, feature, and limitation details.

## MIMIC boundary

The open MIMIC-IV-ED demo is used for schema and temporal-profiling smoke tests. Full MIMIC validation requires credentialed PhysioNet access, approved human-subjects training, a signed DUA, a pre-registered cohort/label definition, temporal splitting, leakage controls, and institution-specific governance. DASF does not download or redistribute restricted MIMIC data.

The reference smoke test loaded 222 triage rows and 1,038 timestamped vital-sign rows across 64 demo subjects. These counts verify ingestion only; they are not an outcome-model evaluation.
