from __future__ import annotations

from dataclasses import dataclass

from dasf.clinical_features import CARDIAC_TERMS, METABOLIC_TERMS
from dasf.schemas import (
    AgentBlueprint,
    AgentSpec,
    DataProfile,
    LLMBlueprintProposal,
    Paradigm,
    ParadigmDecision,
    PatientCase,
)


@dataclass(frozen=True)
class AgentDefinition:
    agent_id: str
    role: str
    objective: str
    tools: tuple[str, ...]
    reasoning_strategy: str
    expected_output: str
    priority: int

    def spec(self, rationale: str, *, dynamic: bool, input_fields: list[str]) -> AgentSpec:
        return AgentSpec(
            agent_id=self.agent_id,
            role=self.role,
            objective=self.objective,
            tools=list(self.tools),
            reasoning_strategy=self.reasoning_strategy,
            input_fields=input_fields,
            expected_output=self.expected_output,
            selection_rationale=rationale,
            dynamic=dynamic,
            priority=self.priority,
        )


AGENT_CATALOG: dict[str, AgentDefinition] = {
    "data-quality": AgentDefinition(
        "data-quality",
        "Data Quality Agent",
        "Verify completeness, units, ranges, temporal coverage, and uncertainty before inference.",
        ("profile.read", "ranges.evaluate"),
        "constraint-first validation with explicit abstention",
        "Validated descriptive findings and data limitations",
        100,
    ),
    "clinical-reasoning": AgentDefinition(
        "clinical-reasoning",
        "Clinical Reasoning Agent",
        "Organize supported hypotheses and contradictions without declaring a diagnosis.",
        ("case.read", "evidence.map"),
        "hypothesis-evidence-contradiction matrix",
        "Diagnostic-tier hypothesis summary",
        90,
    ),
    "prediction": AgentDefinition(
        "prediction",
        "Prediction Agent",
        "Run only compatible benchmark models and expose feature influence and calibration limits.",
        ("models.score", "models.explain"),
        "leakage-safe supervised inference with abstention",
        "Dataset-specific predictive scores",
        85,
    ),
    "recommendation": AgentDefinition(
        "recommendation",
        "Recommendation Agent",
        "Convert uncertainty and evidence gaps into clinician-review and next-data actions.",
        ("evidence.read", "actions.safe"),
        "risk-bounded action planning",
        "Non-treatment prescriptive-tier actions",
        70,
    ),
    "safety-review": AgentDefinition(
        "safety-review",
        "Clinical Safety Agent",
        "Detect escalation signals and prevent unsupported treatment or certainty claims.",
        ("safety.evaluate", "output.guard"),
        "deterministic guardrail verification",
        "Safety escalation and output constraints",
        95,
    ),
    "cardiology": AgentDefinition(
        "cardiology",
        "Cardiology Scout",
        "Review cardiac symptoms and heart-benchmark feature coverage.",
        ("case.read", "models.heart", "evidence.map"),
        "domain-specific evidence reconciliation",
        "Cardiac evidence findings and gaps",
        80,
    ),
    "metabolic": AgentDefinition(
        "metabolic",
        "Metabolic Scout",
        "Review metabolic/diabetes symptom clusters and benchmark coverage.",
        ("case.read", "models.diabetes", "evidence.map"),
        "symptom-cluster and risk-factor reconciliation",
        "Metabolic evidence findings and gaps",
        80,
    ),
    "rare-disease": AgentDefinition(
        "rare-disease",
        "Rare-Case Scout",
        "Identify atypical multisystem patterns and recommend specialist data review without naming a rare disease.",
        ("case.read", "anomaly.compare", "evidence.map"),
        "anomaly and unresolved-pattern review",
        "Rare-case signal explanation and next-data needs",
        78,
    ),
    "temporal": AgentDefinition(
        "temporal",
        "Temporal Analytics Agent",
        "Summarize change, persistence, and sequence from timestamped observations.",
        ("timeline.read", "trends.compute"),
        "time-ordered trend analysis",
        "Temporal findings and limitations",
        75,
    ),
    "causal-review": AgentDefinition(
        "causal-review",
        "Causal Assumption Reviewer",
        "Expose temporal contrast, confounding, and counterfactual assumptions.",
        ("timeline.read", "assumptions.audit"),
        "target-trial-style assumption checklist",
        "Causal contrast with explicit non-identifiability",
        76,
    ),
    "multimorbidity": AgentDefinition(
        "multimorbidity",
        "Multimorbidity Integrator",
        "Surface cross-condition interactions and conflicting evidence.",
        ("case.read", "evidence.reconcile"),
        "condition-interaction matrix",
        "Cross-condition conflicts and review questions",
        74,
    ),
    "statistical": AgentDefinition(
        "statistical",
        "Statistical Analytics Agent",
        "Compute robust summaries and flag observations that cannot support inference.",
        ("statistics.summarize", "ranges.evaluate"),
        "robust descriptive statistics",
        "Statistical summary and uncertainty",
        72,
    ),
    "anomaly": AgentDefinition(
        "anomaly",
        "Anomaly Scout",
        "Identify unusual combinations without converting anomalies into diagnoses.",
        ("anomaly.compare", "evidence.map"),
        "distance and rule-based anomaly review",
        "Atypical combinations and data checks",
        72,
    ),
}


class BlueprintGenerator:
    version = "blueprint-1.0"

    def generate(
        self,
        case: PatientCase,
        profile: DataProfile,
        decision: ParadigmDecision,
        provider_mode: str = "deterministic",
        provider_proposal: LLMBlueprintProposal | None = None,
    ) -> AgentBlueprint:
        agents: list[AgentSpec] = [
            AGENT_CATALOG["data-quality"].spec(
                "Every case must pass data-quality review before interpretation.",
                dynamic=False,
                input_fields=["profile", "observations", "timeline"],
            ),
            AGENT_CATALOG["clinical-reasoning"].spec(
                "A core evidence organizer is required across all analytical paradigms.",
                dynamic=False,
                input_fields=["symptoms", "conditions", "observations", "profile"],
            ),
            AGENT_CATALOG["safety-review"].spec(
                "A deterministic safety reviewer is mandatory for every clinical research output.",
                dynamic=False,
                input_fields=["case", "profile", "draft_findings"],
            ),
            AGENT_CATALOG["recommendation"].spec(
                "Every run must translate evidence gaps into safe clinician-review actions.",
                dynamic=False,
                input_fields=["findings", "profile", "safety"],
            ),
        ]
        rejected: dict[str, str] = {}

        if profile.available_model_families:
            agents.append(
                AGENT_CATALOG["prediction"].spec(
                    f"Supported model feature coverage: {', '.join(profile.available_model_families)}.",
                    dynamic=True,
                    input_fields=["case", "profile", "models"],
                )
            )
        else:
            rejected["prediction"] = "No supported model has at least 75% feature coverage."

        terms = {term.casefold() for term in [*profile.normalized_symptoms, *case.conditions]}
        observation_keys = set(profile.normalized_observations)
        cardiac_signal = bool(terms & CARDIAC_TERMS) or bool(
            observation_keys & {"chest_pain_type", "resting_blood_pressure", "max_heart_rate", "st_depression"}
        )
        metabolic_signal = bool(terms & METABOLIC_TERMS) or bool(
            observation_keys & {"blood_glucose", "fasting_blood_glucose", "bmi"}
        )
        if cardiac_signal:
            agents.append(
                AGENT_CATALOG["cardiology"].spec(
                    "Cardiac symptoms or heart-specific observations are present.",
                    dynamic=True,
                    input_fields=["cardiac_symptoms", "heart_features", "conditions"],
                )
            )
        else:
            rejected["cardiology"] = "No cardiac-domain trigger was present."
        if metabolic_signal:
            agents.append(
                AGENT_CATALOG["metabolic"].spec(
                    "Metabolic symptoms, conditions, or measurements are present.",
                    dynamic=True,
                    input_fields=["metabolic_symptoms", "glucose", "bmi", "conditions"],
                )
            )
        else:
            rejected["metabolic"] = "No metabolic-domain trigger was present."
        if profile.rare_case_signal >= 0.42:
            agents.append(
                AGENT_CATALOG["rare-disease"].spec(
                    f"Rare-case routing signal reached {profile.rare_case_signal:.0%}.",
                    dynamic=True,
                    input_fields=["symptoms", "conditions", "uncertainty", "history"],
                )
            )
        else:
            rejected["rare-disease"] = "Rare-case routing signal did not reach the 42% review threshold."
        if len(case.timeline) >= 3:
            agents.append(
                AGENT_CATALOG["temporal"].spec(
                    f"{len(case.timeline)} timestamped observations support trend review.",
                    dynamic=True,
                    input_fields=["timeline"],
                )
            )
        else:
            rejected["temporal"] = "Fewer than three timestamped observations."
        if len(case.conditions) >= 3:
            agents.append(
                AGENT_CATALOG["multimorbidity"].spec(
                    f"{len(case.conditions)} conditions require cross-condition reconciliation.",
                    dynamic=True,
                    input_fields=["conditions", "medications", "findings"],
                )
            )
        else:
            rejected["multimorbidity"] = "Fewer than three recorded conditions."
        if decision.selected is Paradigm.CAUSAL:
            agents.append(
                AGENT_CATALOG["causal-review"].spec(
                    "The Paradigm Router selected a causal contrast.",
                    dynamic=True,
                    input_fields=["timeline", "clinical_note", "conditions"],
                )
            )
        if decision.selected is Paradigm.STATISTICAL:
            agents.append(
                AGENT_CATALOG["statistical"].spec(
                    "The Paradigm Router selected statistical analysis.",
                    dynamic=True,
                    input_fields=["observations", "timeline"],
                )
            )
        if decision.selected is Paradigm.UNSUPERVISED:
            agents.append(
                AGENT_CATALOG["anomaly"].spec(
                    "The Paradigm Router selected anomaly-oriented analysis.",
                    dynamic=True,
                    input_fields=["observations", "symptoms", "profile"],
                )
            )

        selected_ids = {agent.agent_id for agent in agents}
        if provider_proposal:
            for proposal in provider_proposal.agents:
                if proposal.agent_id in selected_ids:
                    continue
                if self._provider_suggestion_allowed(proposal.agent_id, case, profile, decision, terms, observation_keys):
                    definition = AGENT_CATALOG[proposal.agent_id]
                    agents.append(
                        definition.spec(
                            "Provider suggestion accepted by the local trigger/allowlist: " + proposal.rationale,
                            dynamic=True,
                            input_fields=proposal.evidence_fields or ["profile"],
                        )
                    )
                    selected_ids.add(proposal.agent_id)
                    rejected.pop(proposal.agent_id, None)

        rejected["radiology"] = "No image input or validated imaging model is available in this MVP."
        agents = sorted({agent.agent_id: agent for agent in agents}.values(), key=lambda item: item.priority, reverse=True)
        agents = agents[:10]
        dynamic_count = sum(agent.dynamic for agent in agents)
        return AgentBlueprint(
            coordinator="DASF Coordinator Agent",
            selected_paradigm=decision.selected,
            agents=agents,
            rejected_agents=rejected,
            plan_summary=(
                (provider_proposal.plan_summary + " Local policy result: ") if provider_proposal else ""
            )
            + (
                f"provision {len(agents)} bounded agents ({dynamic_count} case-specific), execute independently, "
                "retire after findings are committed, then reconcile through a separate consensus engine."
            ),
            blueprint_version=self.version,
            provider_mode=provider_mode,
        )

    def _provider_suggestion_allowed(
        self,
        agent_id: str,
        case: PatientCase,
        profile: DataProfile,
        decision: ParadigmDecision,
        terms: set[str],
        observation_keys: set[str],
    ) -> bool:
        if profile.quality_score < 0.35:
            return False
        if agent_id == "cardiology":
            return bool(terms & CARDIAC_TERMS) or bool(
                observation_keys & {"chest_pain_type", "heart_rate", "resting_blood_pressure"}
            )
        if agent_id == "metabolic":
            return bool(terms & METABOLIC_TERMS) or bool(
                observation_keys & {"blood_glucose", "fasting_blood_glucose", "bmi"}
            )
        if agent_id == "rare-disease":
            return profile.rare_case_signal >= 0.30
        if agent_id == "temporal":
            return len(case.timeline) >= 3
        if agent_id == "causal-review":
            return decision.selected is Paradigm.CAUSAL
        if agent_id == "multimorbidity":
            return len(case.conditions) >= 2
        if agent_id == "statistical":
            return bool(profile.normalized_observations)
        if agent_id == "anomaly":
            return decision.selected is Paradigm.UNSUPERVISED or bool(profile.range_issues)
        return False


def catalog_for_api() -> list[dict[str, object]]:
    return [
        {
            "agent_id": agent.agent_id,
            "role": agent.role,
            "objective": agent.objective,
            "tools": list(agent.tools),
            "reasoning_strategy": agent.reasoning_strategy,
        }
        for agent in AGENT_CATALOG.values()
    ]
