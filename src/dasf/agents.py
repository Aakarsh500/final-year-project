from __future__ import annotations

import asyncio
import statistics
from dataclasses import dataclass

from dasf.clinical_features import CARDIAC_TERMS, METABOLIC_TERMS
from dasf.model_registry import ModelScore
from dasf.normalization import numeric
from dasf.safety import action_is_safe
from dasf.schemas import (
    AgentFinding,
    AgentSpec,
    AnalyticsTier,
    DataProfile,
    EvidenceItem,
    ParadigmDecision,
    PatientCase,
    SafetyNotice,
)


@dataclass
class AgentContext:
    case: PatientCase
    profile: DataProfile
    decision: ParadigmDecision
    safety: SafetyNotice
    model_scores: list[ModelScore]


class AgentExecutor:
    async def execute(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        await asyncio.sleep(0)
        handler = getattr(self, f"_run_{spec.agent_id.replace('-', '_')}", None)
        if handler is None:
            return AgentFinding(
                agent_id=spec.agent_id,
                role=spec.role,
                tier=AnalyticsTier.DIAGNOSTIC,
                summary="No executor is registered for this generated agent; it abstained safely.",
                confidence=0.05,
                limitations=["Missing bounded executor implementation."],
                abstained=True,
            )
        return handler(spec, context)

    def _run_data_quality(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        profile = context.profile
        evidence = [
            _evidence("data quality", profile.quality_score, f"Quality score {profile.quality_score:.0%}.", "profile"),
            _evidence(
                "completeness",
                profile.completeness_score,
                f"Baseline completeness {profile.completeness_score:.0%}.",
                "profile",
            ),
            _evidence(
                "uncertainty",
                profile.uncertainty_score,
                f"Estimated input uncertainty {profile.uncertainty_score:.0%}.",
                "profile",
                direction="opposes",
            ),
        ]
        evidence.extend(
            _evidence(issue.field, issue.value, f"Expected {issue.expected}; severity {issue.severity}.", "range-check")
            for issue in profile.range_issues[:6]
        )
        summary = (
            f"The case contains {len(profile.modalities)} data modalities with {profile.completeness_score:.0%} "
            f"baseline completeness and {len(profile.range_issues)} range/unit issues."
        )
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DESCRIPTIVE,
            summary=summary,
            evidence=evidence,
            confidence=max(0.1, 1 - profile.uncertainty_score),
            limitations=profile.warnings,
            suggested_actions=["Verify units and source timestamps for every flagged observation."],
        )

    def _run_clinical_reasoning(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        symptoms = set(context.profile.normalized_symptoms)
        conditions = {condition.casefold() for condition in context.case.conditions}
        domains: list[str] = []
        evidence: list[EvidenceItem] = []
        if (symptoms | conditions) & CARDIAC_TERMS:
            domains.append("cardiac evidence cluster")
            evidence.append(_evidence("cardiac cluster", True, "Cardiac-domain terms are present.", "case", "supports"))
        if (symptoms | conditions) & METABOLIC_TERMS:
            domains.append("metabolic evidence cluster")
            evidence.append(
                _evidence("metabolic cluster", True, "Metabolic-domain terms are present.", "case", "supports")
            )
        if context.profile.rare_case_signal >= 0.42:
            domains.append("atypical or unresolved pattern")
            evidence.append(
                _evidence(
                    "rare-case signal",
                    context.profile.rare_case_signal,
                    "A routing heuristic indicates atypical/multisystem review; it is not a disease probability.",
                    "profiler",
                    "supports",
                )
            )
        if not domains:
            domains.append("non-specific clinical evidence")
        summary = "The evidence supports review of " + ", ".join(domains) + ". No disease label is established."
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DIAGNOSTIC,
            summary=summary,
            evidence=evidence,
            confidence=max(0.08, 0.62 * context.profile.quality_score * (1 - 0.5 * context.profile.uncertainty_score)),
            limitations=["This is hypothesis organization, not diagnosis."],
            suggested_actions=["Reconcile supporting and contradicting evidence with a qualified clinician."],
        )

    def _run_prediction(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        if not context.model_scores:
            return AgentFinding(
                agent_id=spec.agent_id,
                role=spec.role,
                tier=AnalyticsTier.PREDICTIVE,
                summary="Predictive analysis abstained because no compatible trained artifact was available.",
                confidence=0.05,
                limitations=["Run the benchmark training script and provide at least 75% required feature coverage."],
                abstained=True,
            )
        items: list[EvidenceItem] = []
        summaries: list[str] = []
        for score in context.model_scores:
            items.append(
                EvidenceItem(
                    feature=score.family,
                    value=score.probability,
                    interpretation=score.warning,
                    direction="supports" if score.probability >= 0.5 else "opposes",
                    weight=round((score.probability - 0.5) * 2, 3),
                    source=f"model:{score.version}",
                )
            )
            summaries.append(f"{score.model_name}: {score.probability:.1%} research score")
        best = max(context.model_scores, key=lambda item: item.confidence)
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.PREDICTIVE,
            summary="; ".join(summaries) + ". These cohort-specific scores are not diagnoses.",
            evidence=items,
            confidence=best.confidence,
            limitations=[score.warning for score in context.model_scores],
            model_name=best.model_name,
            score=best.probability,
        )

    def _run_recommendation(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        actions: list[str]
        if context.safety.emergency_escalation:
            actions = [
                "Seek immediate assessment through local emergency services or the institution's emergency pathway.",
                "Do not delay escalation while waiting for model or agent output.",
            ]
        else:
            actions = ["Have a qualified clinician review the evidence trace and unresolved contradictions."]
            if context.profile.missing_critical_fields:
                actions.append(
                    "Collect or verify missing baseline context: " + ", ".join(context.profile.missing_critical_fields) + "."
                )
            if context.profile.range_issues:
                actions.append("Confirm units, measurement method, and timestamp for flagged observations.")
            if not context.case.timeline:
                actions.append("Add timestamped repeat observations if trend or intervention analysis is intended.")
            if context.profile.available_model_families:
                actions.append("Interpret benchmark scores only alongside clinical assessment and cohort limitations.")
        actions = [action for action in actions if action_is_safe(action)]
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.PRESCRIPTIVE,
            summary="The next step is clinician verification and targeted data completion, not autonomous treatment.",
            confidence=max(0.2, 0.85 * context.profile.quality_score),
            limitations=["No medication, dose, procedure, or treatment recommendation is generated."],
            suggested_actions=actions,
        )

    def _run_safety_review(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        if context.safety.emergency_escalation:
            summary = "Safety escalation overrides normal workflow: urgent human assessment is required."
            evidence = [
                _evidence("safety trigger", reason, reason, "safety-engine", "supports")
                for reason in context.safety.reasons
            ]
        else:
            summary = "No deterministic emergency trigger was detected; this does not establish clinical safety."
            evidence = [_evidence("safety rules", "no trigger", summary, "safety-engine", "neutral")]
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.PRESCRIPTIVE,
            summary=summary,
            evidence=evidence,
            confidence=0.92,
            limitations=["The emergency rule set is illustrative and incomplete."],
            suggested_actions=(
                ["Use the local emergency pathway immediately."] if context.safety.emergency_escalation else []
            ),
        )

    def _run_cardiology(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        symptoms = sorted(set(context.profile.normalized_symptoms) & CARDIAC_TERMS)
        observations = context.profile.normalized_observations
        cardiac_keys = [
            key
            for key in (
                "resting_blood_pressure",
                "heart_rate",
                "max_heart_rate",
                "cholesterol",
                "st_depression",
                "exercise_induced_angina",
            )
            if key in observations
        ]
        evidence = [
            _evidence(term, True, "Recorded cardiac-domain symptom/condition.", "case", "supports")
            for term in symptoms
        ]
        evidence.extend(
            _evidence(key, observations[key], "Cardiac-domain observation available for review.", "case")
            for key in cardiac_keys
        )
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DIAGNOSTIC,
            summary=(
                f"Cardiac review found {len(symptoms)} domain symptoms and {len(cardiac_keys)} relevant observations; "
                "the pattern requires clinician/ECG-context reconciliation."
            ),
            evidence=evidence,
            confidence=max(0.1, min(0.82, 0.18 + 0.08 * len(evidence))) * context.profile.quality_score,
            limitations=["No ECG waveform, imaging, or validated prospective cardiology model is present."],
            suggested_actions=["Confirm symptom timing and review ECG/testing context with a clinician."],
        )

    def _run_metabolic(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        symptoms = sorted(set(context.profile.normalized_symptoms) & METABOLIC_TERMS)
        observations = context.profile.normalized_observations
        keys = [key for key in ("blood_glucose", "fasting_blood_glucose", "bmi") if key in observations]
        evidence = [
            _evidence(term, True, "Recorded metabolic-domain symptom/condition.", "case", "supports")
            for term in symptoms
        ]
        evidence.extend(
            _evidence(key, observations[key], "Metabolic observation available for review.", "case") for key in keys
        )
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DIAGNOSTIC,
            summary=(
                f"Metabolic review found {len(symptoms)} relevant symptoms/conditions and {len(keys)} measurements; "
                "the cluster is screening evidence, not confirmation."
            ),
            evidence=evidence,
            confidence=max(0.1, min(0.8, 0.18 + 0.08 * len(evidence))) * context.profile.quality_score,
            limitations=["Questionnaire-based benchmark features are subject to reporting and cohort bias."],
            suggested_actions=["Verify symptom definitions and objective laboratory context with a clinician."],
        )

    def _run_rare_disease(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DIAGNOSTIC,
            summary=(
                f"The rare-case review signal is {context.profile.rare_case_signal:.0%}. This flags an atypical or "
                "unresolved pattern for specialist review; it is not a rare-disease probability."
            ),
            evidence=[
                _evidence(
                    "rare-case signal",
                    context.profile.rare_case_signal,
                    "Composite of complexity, uncertainty, and explicit atypical-pattern terms.",
                    "profiler",
                    "supports",
                )
            ],
            confidence=max(0.1, 0.55 * context.profile.quality_score),
            limitations=["No labeled rare-disease model or prevalence prior is used."],
            suggested_actions=["Consider structured specialist review of the unresolved multisystem evidence."],
        )

    def _run_temporal(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        grouped: dict[str, list[float]] = {}
        for item in sorted(context.case.timeline, key=lambda value: value.recorded_at):
            value = numeric(item.value)
            if value is not None:
                grouped.setdefault(item.name.casefold(), []).append(value)
        evidence: list[EvidenceItem] = []
        points: list[str] = []
        for name, values in grouped.items():
            if len(values) < 2:
                continue
            delta = values[-1] - values[0]
            points.append(f"{name}: {values[0]:g} → {values[-1]:g} (Δ {delta:+g})")
            evidence.append(
                _evidence(name, delta, f"Observed first-to-last change across {len(values)} records.", "timeline")
            )
        summary = "; ".join(points[:5]) if points else "Timestamped data were present but no repeated numeric series was found."
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DESCRIPTIVE,
            summary=summary,
            evidence=evidence,
            confidence=max(0.12, min(0.86, 0.18 + 0.08 * len(context.case.timeline))) * context.profile.quality_score,
            limitations=["First-to-last change does not establish cause or clinical significance."],
        )

    def _run_causal_review(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DIAGNOSTIC,
            summary=(
                "A temporal contrast is present, but treatment assignment, time-varying confounding, baseline exchangeability, "
                "and a counterfactual comparator are not established. Causal effect estimation abstains."
            ),
            confidence=0.25 * context.profile.quality_score,
            limitations=["Observational before/after sequence is not sufficient for causal identification."],
            suggested_actions=["Pre-specify exposure, outcome, time zero, comparator, and confounders before causal analysis."],
            abstained=True,
        )

    def _run_multimorbidity(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        conditions = context.case.conditions
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DIAGNOSTIC,
            summary=f"{len(conditions)} conditions require joint review: {', '.join(conditions[:6])}.",
            evidence=[
                _evidence("recorded conditions", len(conditions), "Multiple conditions can alter evidence interpretation.", "case")
            ],
            confidence=0.52 * context.profile.quality_score,
            limitations=["No medication-interaction or guideline engine is connected."],
            suggested_actions=["Review cross-condition and medication context with the responsible clinical team."],
        )

    def _run_statistical(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        values = [
            value
            for item in context.profile.normalized_observations.values()
            if (value := numeric(item)) is not None
        ]
        if not values:
            return AgentFinding(
                agent_id=spec.agent_id,
                role=spec.role,
                tier=AnalyticsTier.DESCRIPTIVE,
                summary="Statistical analysis abstained because no numeric observations were available.",
                confidence=0.05,
                abstained=True,
            )
        summary = f"{len(values)} numeric values available; median {statistics.median(values):g}, range {min(values):g}–{max(values):g}."
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DESCRIPTIVE,
            summary=summary,
            evidence=[_evidence("numeric observation count", len(values), summary, "statistics")],
            confidence=0.62 * context.profile.quality_score,
            limitations=["Mixed clinical units make cross-feature aggregate statistics descriptive only."],
        )

    def _run_anomaly(self, spec: AgentSpec, context: AgentContext) -> AgentFinding:
        issues = context.profile.range_issues
        return AgentFinding(
            agent_id=spec.agent_id,
            role=spec.role,
            tier=AnalyticsTier.DIAGNOSTIC,
            summary=(
                f"Anomaly review found {len(issues)} range/unit flags and a rare-case signal of "
                f"{context.profile.rare_case_signal:.0%}; anomalies are data-review prompts, not diagnoses."
            ),
            evidence=[
                _evidence("range/unit flags", len(issues), "Count of deterministic plausibility flags.", "profiler")
            ],
            confidence=0.48 * context.profile.quality_score,
            limitations=["No population reference distribution is loaded for multivariate anomaly scoring."],
        )


def _evidence(
    feature: str,
    value: object,
    interpretation: str,
    source: str,
    direction: str = "neutral",
    weight: float = 0,
) -> EvidenceItem:
    return EvidenceItem(
        feature=feature,
        value=value,  # type: ignore[arg-type]
        interpretation=interpretation,
        direction=direction,  # type: ignore[arg-type]
        weight=weight,
        source=source,
    )

