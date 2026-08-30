from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, use_enum_values=False)


class Sex(StrEnum):
    FEMALE = "female"
    MALE = "male"
    INTERSEX = "intersex"
    OTHER = "other"
    UNKNOWN = "unknown"


class CaseSource(StrEnum):
    MANUAL = "manual"
    SYNTHETIC = "synthetic"
    CSV = "csv"
    FHIR = "fhir"
    MIMIC_DEMO = "mimic-demo"


class Paradigm(StrEnum):
    SUPERVISED = "supervised"
    UNSUPERVISED = "unsupervised"
    STATISTICAL = "statistical"
    RULE_BASED = "rule-based"
    CAUSAL = "causal"


class ExecutionMode(StrEnum):
    DETERMINISTIC = "deterministic"
    AI_AGENTS = "ai-agents"


class AnalyticsTier(StrEnum):
    DESCRIPTIVE = "descriptive"
    DIAGNOSTIC = "diagnostic"
    PREDICTIVE = "predictive"
    PRESCRIPTIVE = "prescriptive"


class LifecycleState(StrEnum):
    PLANNED = "planned"
    PROVISIONED = "provisioned"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RETIRED = "retired"


Scalar = float | int | str | bool | None


class TemporalObservation(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    value: Scalar
    unit: str | None = Field(default=None, max_length=32)
    recorded_at: datetime


class PatientCase(StrictModel):
    case_id: str = Field(default_factory=lambda: f"case-{uuid4().hex[:12]}", min_length=3, max_length=80)
    title: str = Field(default="Untitled research case", min_length=1, max_length=120)
    source: CaseSource = CaseSource.MANUAL
    age_years: float | None = Field(default=None, ge=0, le=130)
    sex_at_birth: Sex = Sex.UNKNOWN
    symptoms: list[str] = Field(default_factory=list, max_length=40)
    conditions: list[str] = Field(default_factory=list, max_length=40)
    medications: list[str] = Field(default_factory=list, max_length=40)
    observations: dict[str, Scalar] = Field(default_factory=dict, max_length=100)
    timeline: list[TemporalObservation] = Field(default_factory=list, max_length=500)
    clinical_note: str | None = Field(default=None, max_length=8000)

    @field_validator("symptoms", "conditions", "medications")
    @classmethod
    def clean_terms(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for value in values:
            term = " ".join(value.strip().split())[:120]
            if term and term.casefold() not in seen:
                cleaned.append(term)
                seen.add(term.casefold())
        return cleaned

    @field_validator("observations")
    @classmethod
    def clean_observation_keys(cls, values: dict[str, Scalar]) -> dict[str, Scalar]:
        cleaned: dict[str, Scalar] = {}
        for key, value in values.items():
            normalized = "_".join(key.strip().lower().replace("-", " ").split())[:80]
            if normalized:
                cleaned[normalized] = value
        return cleaned


class RangeIssue(StrictModel):
    field: str
    value: Scalar
    expected: str
    severity: Literal["info", "warning", "critical"]


class DataProfile(StrictModel):
    modalities: list[str]
    quality_score: float = Field(ge=0, le=1)
    completeness_score: float = Field(ge=0, le=1)
    uncertainty_score: float = Field(ge=0, le=1)
    complexity_score: float = Field(ge=0, le=1)
    rare_case_signal: float = Field(ge=0, le=1)
    temporal_span_hours: float | None = Field(default=None, ge=0)
    temporal_density: float = Field(ge=0)
    available_model_families: list[str]
    missing_critical_fields: list[str]
    range_issues: list[RangeIssue]
    normalized_symptoms: list[str]
    normalized_observations: dict[str, Scalar]
    warnings: list[str]


class ParadigmAlternative(StrictModel):
    paradigm: Paradigm
    score: float = Field(ge=0, le=1)
    reason_not_selected: str


class ParadigmDecision(StrictModel):
    selected: Paradigm
    scores: dict[Paradigm, float]
    rationale: list[str]
    alternatives: list[ParadigmAlternative]
    task_definition: str
    decision_version: str


class AgentSpec(StrictModel):
    agent_id: str
    role: str
    objective: str
    tools: list[str]
    reasoning_strategy: str
    input_fields: list[str]
    expected_output: str
    selection_rationale: str
    dynamic: bool
    priority: int = Field(ge=1, le=100)


class AgentBlueprint(StrictModel):
    coordinator: str
    selected_paradigm: Paradigm
    agents: list[AgentSpec]
    rejected_agents: dict[str, str]
    plan_summary: str
    blueprint_version: str
    provider_mode: str


class EvidenceItem(StrictModel):
    feature: str
    value: Scalar
    interpretation: str
    direction: Literal["supports", "opposes", "neutral", "unknown"] = "neutral"
    weight: float = Field(default=0, ge=-1, le=1)
    source: str


class AgentFinding(StrictModel):
    agent_id: str
    role: str
    tier: AnalyticsTier
    summary: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    limitations: list[str] = Field(default_factory=list)
    suggested_actions: list[str] = Field(default_factory=list)
    model_name: str | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    abstained: bool = False
    analysis_source: Literal["deterministic", "openai", "deterministic-fallback"] = "deterministic"
    baseline_summary: str | None = None
    provider_model: str | None = None
    provider_reasoning_effort: str | None = None
    provider_warning: str | None = None


class LifecycleEvent(StrictModel):
    agent_id: str
    state: LifecycleState
    at: datetime = Field(default_factory=utc_now)
    detail: str
    elapsed_ms: float | None = Field(default=None, ge=0)


class RunProgressEvent(StrictModel):
    event: Literal["progress"] = "progress"
    sequence: int = Field(ge=1)
    stage: Literal[
        "intake",
        "profile",
        "safety",
        "route",
        "blueprint",
        "models",
        "agents",
        "consensus",
        "explainability",
        "persistence",
        "complete",
    ]
    status: Literal["started", "planned", "running", "completed", "failed", "fallback", "skipped"]
    title: str
    detail: str
    at: datetime = Field(default_factory=utc_now)
    agent_id: str | None = None
    role: str | None = None
    input_fields: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    output_summary: str | None = None
    elapsed_ms: float | None = Field(default=None, ge=0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TierResult(StrictModel):
    tier: AnalyticsTier
    headline: str
    summary: str
    key_points: list[str]
    evidence: list[EvidenceItem]
    confidence: float = Field(ge=0, le=1)
    status: Literal["complete", "partial", "abstained", "escalated"]
    next_questions: list[str] = Field(default_factory=list)


class ConsensusResult(StrictModel):
    tier_results: list[TierResult]
    overall_confidence: float = Field(ge=0, le=1)
    conflicts: list[str]
    abstentions: list[str]
    summary: str


class FeatureAttribution(StrictModel):
    feature: str
    value: Scalar
    contribution: float = Field(ge=-1, le=1)
    direction: Literal["raises-score", "lowers-score", "neutral"]
    model: str
    interpretation: str


class ConfidenceFactor(StrictModel):
    factor: str
    impact: float = Field(ge=-1, le=1)
    explanation: str


class ConsistencyCheck(StrictModel):
    check: str
    passed: bool
    detail: str


class ExplainabilityReport(StrictModel):
    paradigm_trace: list[str]
    agent_trace: list[str]
    rejected_agent_trace: list[str]
    feature_attributions: list[FeatureAttribution]
    confidence_factors: list[ConfidenceFactor]
    consistency_checks: list[ConsistencyCheck]
    evidence_influence_map: list[dict[str, Any]]
    limitations: list[str]


class SafetyNotice(StrictModel):
    emergency_escalation: bool
    reasons: list[str]
    review_required: bool = True
    data_sharing: str
    disclaimer: str


class Provenance(StrictModel):
    input_sha256: str
    framework_version: str
    decision_version: str
    blueprint_version: str
    provider: str
    model_artifacts: dict[str, str]
    sources: list[str]


class AnalysisResponse(StrictModel):
    run_id: str
    case: PatientCase
    execution_mode: ExecutionMode = ExecutionMode.DETERMINISTIC
    created_at: datetime = Field(default_factory=utc_now)
    profile: DataProfile
    paradigm: ParadigmDecision
    blueprint: AgentBlueprint
    lifecycle: list[LifecycleEvent]
    findings: list[AgentFinding]
    consensus: ConsensusResult
    explainability: ExplainabilityReport
    safety: SafetyNotice
    provenance: Provenance
    provider_warning: str | None = None
    execution_trace: list[RunProgressEvent] = Field(default_factory=list)
    elapsed_ms: float = Field(ge=0)


class HealthResponse(StrictModel):
    status: Literal["ok", "degraded"]
    version: str
    provider: str
    ai_configured: bool
    ai_model: str
    ai_reasoning_effort: str
    models: dict[str, str]
    run_store_writable: bool


class CapabilityResponse(StrictModel):
    execution_modes: list[ExecutionMode]
    paradigms: list[Paradigm]
    tiers: list[AnalyticsTier]
    agent_catalog: list[dict[str, Any]]
    model_status: dict[str, Any]
    safety_boundary: list[str]


class NarrativeSynthesis(StrictModel):
    descriptive: str
    diagnostic: str
    predictive: str
    prescriptive: str
    limitations: list[str]


class LLMProposedAgent(StrictModel):
    agent_id: Literal[
        "cardiology",
        "metabolic",
        "rare-disease",
        "temporal",
        "causal-review",
        "multimorbidity",
        "statistical",
        "anomaly",
    ]
    rationale: str = Field(min_length=8, max_length=300)
    evidence_fields: list[str] = Field(default_factory=list, max_length=8)


class LLMBlueprintProposal(StrictModel):
    agents: list[LLMProposedAgent] = Field(default_factory=list, max_length=4)
    plan_summary: str = Field(min_length=8, max_length=500)


class LLMAgentAnalysis(StrictModel):
    summary: str = Field(min_length=8, max_length=1200)
    limitations: list[str] = Field(default_factory=list, max_length=6)
    suggested_actions: list[str] = Field(default_factory=list, max_length=6)
    uncertainty_statement: str = Field(min_length=8, max_length=500)
