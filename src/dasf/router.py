from __future__ import annotations

from dasf.schemas import DataProfile, Paradigm, ParadigmAlternative, ParadigmDecision, PatientCase


class ParadigmRouter:
    version = "router-1.0"

    def route(self, case: PatientCase, profile: DataProfile, emergency: bool = False) -> ParadigmDecision:
        numeric_count = sum(
            isinstance(value, int | float) and not isinstance(value, bool)
            for value in profile.normalized_observations.values()
        )
        note = (case.clinical_note or "").casefold()
        intervention_language = any(
            term in note for term in ("after starting", "after stopping", "before and after", "intervention", "caused")
        )

        scores: dict[Paradigm, float] = {
            Paradigm.SUPERVISED: 0.12
            + 0.52 * bool(profile.available_model_families)
            + 0.22 * profile.quality_score
            - 0.18 * profile.uncertainty_score,
            Paradigm.UNSUPERVISED: 0.12
            + 0.22 * (numeric_count >= 6)
            + 0.24 * profile.rare_case_signal
            + 0.12 * (not profile.available_model_families),
            Paradigm.STATISTICAL: 0.15
            + 0.28 * (numeric_count >= 3)
            + 0.18 * (profile.temporal_span_hours is not None)
            + 0.12 * profile.quality_score,
            Paradigm.RULE_BASED: 0.20
            + 0.46 * emergency
            + 0.18 * (profile.quality_score < 0.55)
            + 0.12 * (numeric_count < 3),
            Paradigm.CAUSAL: 0.08
            + 0.28 * (len(case.timeline) >= 5)
            + 0.28 * intervention_language
            + 0.10 * (profile.temporal_span_hours is not None),
        }
        scores = {key: round(max(0.01, min(0.99, value)), 3) for key, value in scores.items()}
        selected = Paradigm.RULE_BASED if emergency else max(scores, key=scores.get)  # type: ignore[arg-type]

        rationale = self._rationale(selected, profile, numeric_count, emergency, intervention_language)
        alternatives = [
            ParadigmAlternative(
                paradigm=paradigm,
                score=score,
                reason_not_selected=self._rejection_reason(paradigm, selected, profile, case),
            )
            for paradigm, score in sorted(scores.items(), key=lambda item: item[1], reverse=True)
            if paradigm is not selected
        ]
        task = self._task_definition(selected, profile, emergency)
        return ParadigmDecision(
            selected=selected,
            scores=scores,
            rationale=rationale,
            alternatives=alternatives,
            task_definition=task,
            decision_version=self.version,
        )

    def _rationale(
        self,
        selected: Paradigm,
        profile: DataProfile,
        numeric_count: int,
        emergency: bool,
        intervention_language: bool,
    ) -> list[str]:
        if emergency:
            return [
                "A safety trigger is present, so deterministic escalation rules take precedence.",
                "Predictive and narrative components may add context but cannot weaken the escalation.",
            ]
        reasons = {
            Paradigm.SUPERVISED: [
                f"Feature coverage supports: {', '.join(profile.available_model_families)}.",
                f"Data quality is {profile.quality_score:.0%}; benchmark inference can run with visible limitations.",
            ],
            Paradigm.UNSUPERVISED: [
                "The case does not map cleanly to a supported supervised benchmark.",
                f"The rare-case signal is {profile.rare_case_signal:.0%}; anomaly-oriented comparison is preferred.",
            ],
            Paradigm.STATISTICAL: [
                f"The case has {numeric_count} numeric observations suitable for descriptive/statistical analysis.",
                "No stronger labeled task or causal contrast is available.",
            ],
            Paradigm.RULE_BASED: [
                "Available evidence is sparse or requires deterministic safety/range reasoning.",
                "The route avoids presenting a weak model score as a diagnosis.",
            ],
            Paradigm.CAUSAL: [
                "The timeline and intervention language define an explicit before/after question.",
                f"Temporal coverage is {profile.temporal_span_hours or 0:.1f} hours; causal assumptions remain visible.",
            ],
        }
        result = reasons[selected]
        if intervention_language and selected is not Paradigm.CAUSAL:
            result.append("Intervention language was detected, but the temporal evidence was insufficient for causal routing.")
        return result

    def _rejection_reason(
        self, paradigm: Paradigm, selected: Paradigm, profile: DataProfile, case: PatientCase
    ) -> str:
        if paradigm is Paradigm.SUPERVISED and not profile.available_model_families:
            return "Insufficient feature coverage for a supported labeled benchmark model."
        if paradigm is Paradigm.CAUSAL and len(case.timeline) < 5:
            return "No sufficiently dense intervention-aware timeline or counterfactual design."
        if paradigm is Paradigm.UNSUPERVISED and profile.rare_case_signal < 0.35:
            return "Little evidence that anomaly discovery is more useful than the selected route."
        if paradigm is Paradigm.STATISTICAL and not profile.normalized_observations:
            return "Too few quantitative observations for a useful statistical summary."
        if paradigm is Paradigm.RULE_BASED and selected is not Paradigm.RULE_BASED:
            return "No overriding safety trigger; richer evidence supports the selected analytical route."
        return f"Scored below {selected.value} for this case's data quality, task fit, and uncertainty."

    def _task_definition(self, selected: Paradigm, profile: DataProfile, emergency: bool) -> str:
        if emergency:
            return "Escalate safety-critical evidence and restrict all downstream actions to urgent clinician review."
        if selected is Paradigm.SUPERVISED:
            return "Estimate dataset-specific risk scores where feature coverage permits, then reconcile with case evidence."
        if selected is Paradigm.UNSUPERVISED:
            return "Identify atypical feature combinations and unresolved evidence without assigning a disease label."
        if selected is Paradigm.STATISTICAL:
            return "Summarize distributions, ranges, trends, and uncertainty without unsupported prediction."
        if selected is Paradigm.CAUSAL:
            return "Evaluate a stated temporal contrast while exposing assumptions and avoiding causal overclaiming."
        return "Apply transparent rules for data quality, safety escalation, and evidence-based next-data actions."

