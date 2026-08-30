from __future__ import annotations

from dasf.model_registry import ModelScore
from dasf.safety import action_is_safe
from dasf.schemas import (
    AgentBlueprint,
    AgentFinding,
    AnalyticsTier,
    ConfidenceFactor,
    ConsensusResult,
    ConsistencyCheck,
    DataProfile,
    ExplainabilityReport,
    ParadigmDecision,
    SafetyNotice,
)


class ExplainabilityEngine:
    version = "explainability-1.0"

    def build(
        self,
        profile: DataProfile,
        decision: ParadigmDecision,
        blueprint: AgentBlueprint,
        findings: list[AgentFinding],
        consensus: ConsensusResult,
        safety: SafetyNotice,
        model_scores: list[ModelScore],
        provider_warning: str | None = None,
    ) -> ExplainabilityReport:
        paradigm_trace = [
            f"Selected {decision.selected.value} ({decision.scores[decision.selected]:.0%} route score).",
            *decision.rationale,
            *[
                f"Rejected {alternative.paradigm.value} ({alternative.score:.0%}): "
                f"{alternative.reason_not_selected}"
                for alternative in decision.alternatives
            ],
        ]
        agent_trace = [
            f"{agent.role} ({'dynamic' if agent.dynamic else 'core'}): {agent.selection_rationale}"
            for agent in blueprint.agents
        ]
        rejected = [f"{agent_id}: {reason}" for agent_id, reason in blueprint.rejected_agents.items()]
        attributions = [item for score in model_scores for item in score.attributions]
        confidence = [
            ConfidenceFactor(
                factor="data quality",
                impact=round(profile.quality_score, 3),
                explanation=f"Higher verified quality supports interpretation ({profile.quality_score:.0%}).",
            ),
            ConfidenceFactor(
                factor="completeness",
                impact=round(profile.completeness_score, 3),
                explanation=f"Baseline completeness is {profile.completeness_score:.0%}.",
            ),
            ConfidenceFactor(
                factor="input uncertainty",
                impact=round(-profile.uncertainty_score, 3),
                explanation=f"Uncertainty reduces confidence by design ({profile.uncertainty_score:.0%}).",
            ),
            ConfidenceFactor(
                factor="agent agreement",
                impact=round(max(-1.0, 0.7 - 0.2 * len(consensus.conflicts)), 3),
                explanation=f"Consensus recorded {len(consensus.conflicts)} conflicts and {len(consensus.abstentions)} abstentions.",
            ),
        ]
        for score in model_scores:
            confidence.append(
                ConfidenceFactor(
                    factor=f"{score.family} coverage",
                    impact=score.coverage,
                    explanation=f"Required feature coverage {score.coverage:.0%}; held-out ROC AUC {score.metrics.get('roc_auc', 0):.3f}.",
                )
            )
        checks = self._checks(consensus, safety, model_scores)
        influence = self._influence_map(decision, blueprint, findings, model_scores)
        limitations = [
            "All outputs are research hypotheses or dataset-specific scores, not diagnoses.",
            "Feature influence is associative and does not explain causal effects.",
            "The rare-case signal is a routing heuristic, not a probability.",
            "The emergency-rule and clinical-knowledge coverage is intentionally incomplete.",
            "Full MIMIC validation requires credentialed data access and a pre-registered cohort protocol.",
        ]
        if provider_warning:
            limitations.append(provider_warning)
        return ExplainabilityReport(
            paradigm_trace=paradigm_trace,
            agent_trace=agent_trace,
            rejected_agent_trace=rejected,
            feature_attributions=attributions,
            confidence_factors=confidence,
            consistency_checks=checks,
            evidence_influence_map=influence,
            limitations=limitations,
        )

    def _checks(
        self, consensus: ConsensusResult, safety: SafetyNotice, model_scores: list[ModelScore]
    ) -> list[ConsistencyCheck]:
        tier_map = {item.tier: item for item in consensus.tier_results}
        prescriptive = tier_map[AnalyticsTier.PRESCRIPTIVE]
        predictive = tier_map[AnalyticsTier.PREDICTIVE]
        actions_safe = all(action_is_safe(action) for action in prescriptive.key_points)
        checks = [
            ConsistencyCheck(
                check="treatment-boundary",
                passed=actions_safe,
                detail="Prescriptive output contains no medication, dose, or treatment-order fragments.",
            ),
            ConsistencyCheck(
                check="predictive-abstention",
                passed=bool(model_scores) or predictive.status == "abstained",
                detail="Prediction abstains whenever no compatible model score exists.",
            ),
            ConsistencyCheck(
                check="emergency-precedence",
                passed=(not safety.emergency_escalation) or prescriptive.status == "escalated",
                detail="Safety escalation must override normal next-step output.",
            ),
            ConsistencyCheck(
                check="four-tier-completeness",
                passed=set(tier_map) == set(AnalyticsTier),
                detail="Every run includes descriptive, diagnostic, predictive, and prescriptive states, including abstentions.",
            ),
        ]
        return checks

    def _influence_map(
        self,
        decision: ParadigmDecision,
        blueprint: AgentBlueprint,
        findings: list[AgentFinding],
        model_scores: list[ModelScore],
    ) -> list[dict[str, object]]:
        edges: list[dict[str, object]] = [
            {
                "from": "data-profile",
                "to": f"paradigm:{decision.selected.value}",
                "weight": decision.scores[decision.selected],
                "label": "routing score",
            }
        ]
        edges.extend(
            {
                "from": f"paradigm:{decision.selected.value}",
                "to": f"agent:{agent.agent_id}",
                "weight": round(agent.priority / 100, 3),
                "label": "selected",
            }
            for agent in blueprint.agents
        )
        edges.extend(
            {
                "from": f"agent:{finding.agent_id}",
                "to": f"tier:{finding.tier.value}",
                "weight": finding.confidence,
                "label": "finding confidence",
            }
            for finding in findings
        )
        for score in model_scores:
            edges.extend(
                {
                    "from": f"feature:{item.feature}",
                    "to": f"model:{score.family}",
                    "weight": item.contribution,
                    "label": item.direction,
                }
                for item in score.attributions[:8]
            )
        return edges

