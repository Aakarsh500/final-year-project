from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

from dasf import __version__
from dasf.agents import AgentContext, AgentExecutor
from dasf.blueprint import BlueprintGenerator
from dasf.config import Settings
from dasf.consensus import ConsensusEngine
from dasf.explainability import ExplainabilityEngine
from dasf.model_registry import ModelRegistry, ModelScore
from dasf.profiler import DataProfiler
from dasf.providers import DeterministicProvider, NarrativeProvider, build_provider
from dasf.repository import RunRepository
from dasf.router import ParadigmRouter
from dasf.safety import FORBIDDEN_ACTION_FRAGMENTS, SafetyEngine, action_is_safe
from dasf.schemas import (
    AgentFinding,
    AnalysisResponse,
    AnalyticsTier,
    ExecutionMode,
    LifecycleEvent,
    LifecycleState,
    PatientCase,
    Provenance,
    RunProgressEvent,
)

ProgressSink = Callable[[RunProgressEvent], Awaitable[None]]


class AIProviderUnavailableError(RuntimeError):
    pass


class AIDataSafetyError(RuntimeError):
    pass


class DASFService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.profiler = DataProfiler()
        self.router = ParadigmRouter()
        self.blueprints = BlueprintGenerator()
        self.models = ModelRegistry(settings.resolved_model_dir)
        self.safety = SafetyEngine()
        self.agents = AgentExecutor()
        self.consensus = ConsensusEngine()
        self.explainability = ExplainabilityEngine()
        self.repository = RunRepository(settings.resolved_run_store)
        self.deterministic_provider = DeterministicProvider()
        self.provider: NarrativeProvider = self.deterministic_provider
        key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
        candidate = build_provider(
            "ai-agents",
            settings.openai_model,
            settings.openai_timeout_seconds,
            api_key=key,
            reasoning_effort=settings.openai_reasoning_effort,
            max_output_tokens=settings.openai_max_output_tokens,
        )
        self.ai_provider: NarrativeProvider | None = None if isinstance(candidate, DeterministicProvider) else candidate

    @property
    def ai_configured(self) -> bool:
        return self.ai_provider is not None

    def provider_for(self, execution_mode: ExecutionMode) -> NarrativeProvider:
        if execution_mode is ExecutionMode.AI_AGENTS:
            if self.ai_provider is None:
                raise AIProviderUnavailableError(
                    "AI agent mode is unavailable until a server-side OPENAI_API_KEY is configured."
                )
            return self.ai_provider
        return self.deterministic_provider

    async def analyze(
        self,
        case: PatientCase,
        execution_mode: ExecutionMode = ExecutionMode.DETERMINISTIC,
        progress: ProgressSink | None = None,
    ) -> AnalysisResponse:
        execution_mode = ExecutionMode(execution_mode)
        provider = self.provider_for(execution_mode)
        started = time.perf_counter()
        created_at = datetime.now(UTC)
        run_id = f"run-{created_at.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
        case_hash = self._case_hash(case)
        safety_identifier = f"dasf-{case_hash[:24]}"
        sequence = 0
        execution_trace: list[RunProgressEvent] = []

        async def emit(
            stage: str,
            status: str,
            title: str,
            detail: str,
            **fields: object,
        ) -> None:
            nonlocal sequence
            sequence += 1
            event = RunProgressEvent(
                sequence=sequence,
                stage=stage,
                status=status,
                title=title,
                detail=detail,
                **fields,
            )
            execution_trace.append(event)
            if progress is not None:
                await progress(event)

        await emit(
            "intake",
            "started",
            "Case accepted",
            f"Validated a bounded request in {execution_mode.value} mode.",
            input_fields=self._available_case_fields(case),
            metadata={"execution_mode": execution_mode.value, "provider": provider.mode},
        )

        profile = self.profiler.profile(case)
        await emit(
            "profile",
            "completed",
            "Evidence profiled",
            "Measured completeness, uncertainty, modalities, ranges and temporal coverage.",
            input_fields=sorted(profile.normalized_observations),
            metadata={
                "quality_score": profile.quality_score,
                "completeness_score": profile.completeness_score,
                "uncertainty_score": profile.uncertainty_score,
                "modalities": profile.modalities,
                "warning_count": len(profile.warnings),
            },
        )
        if execution_mode is ExecutionMode.AI_AGENTS and any(
            "direct identifier" in warning.casefold() for warning in profile.warnings
        ):
            await emit(
                "intake",
                "failed",
                "AI transmission blocked",
                "The clinical note may contain a direct identifier. Remove it before using AI agent mode.",
            )
            raise AIDataSafetyError(
                "AI agent mode was blocked because the clinical note may contain a direct identifier."
            )

        safety = self.safety.evaluate(case, profile, provider.mode)
        await emit(
            "safety",
            "completed",
            "Safety rules evaluated",
            "Deterministic emergency and treatment-boundary rules ran before any AI agent.",
            metadata={"emergency_escalation": safety.emergency_escalation, "trigger_count": len(safety.reasons)},
        )
        decision = self.router.route(case, profile, emergency=safety.emergency_escalation)
        await emit(
            "route",
            "completed",
            f"{decision.selected.value.title()} route selected",
            decision.task_definition,
            metadata={
                "selected": decision.selected.value,
                "scores": {key.value: value for key, value in decision.scores.items()},
            },
        )

        proposal_payload = {
            "modalities": profile.modalities,
            "normalized_symptoms": profile.normalized_symptoms,
            "condition_count": len(case.conditions),
            "conditions": case.conditions,
            "observation_fields": sorted(profile.normalized_observations),
            "timeline_count": len(case.timeline),
            "quality_score": profile.quality_score,
            "uncertainty_score": profile.uncertainty_score,
            "complexity_score": profile.complexity_score,
            "rare_case_signal": profile.rare_case_signal,
            "selected_paradigm": decision.selected.value,
        }
        await emit(
            "blueprint",
            "started",
            "Designing the agent team",
            (
                f"Calling {provider.model} with {provider.reasoning_effort} reasoning, then validating its suggestions."
                if execution_mode is ExecutionMode.AI_AGENTS
                else "Applying deterministic roster triggers and the local agent allowlist."
            ),
            input_fields=sorted(proposal_payload),
            metadata={"model": provider.model, "reasoning_effort": provider.reasoning_effort},
        )
        provider_proposal, blueprint_warning = await provider.propose_agents(
            proposal_payload, safety_identifier=safety_identifier
        )
        blueprint = self.blueprints.generate(
            case,
            profile,
            decision,
            provider_mode=provider.mode,
            provider_proposal=provider_proposal,
        )
        await emit(
            "blueprint",
            "fallback" if blueprint_warning else "completed",
            f"Team approved: {len(blueprint.agents)} agents",
            blueprint_warning or "Every selected role and tool passed the local allowlist.",
            metadata={
                "agents": [
                    {"agent_id": agent.agent_id, "role": agent.role, "dynamic": agent.dynamic}
                    for agent in blueprint.agents
                ],
                "rejected_agent_count": len(blueprint.rejected_agents),
            },
        )
        model_scores = self.models.score_available(case, profile)
        await emit(
            "models",
            "completed" if model_scores else "skipped",
            "Benchmark models checked",
            (
                f"Produced {len(model_scores)} cohort-specific score(s); they remain non-diagnostic."
                if model_scores
                else "No compatible benchmark model had sufficient feature coverage; prediction may abstain."
            ),
            metadata={"model_families": [score.family for score in model_scores]},
        )
        context = AgentContext(
            case=case,
            profile=profile,
            decision=decision,
            safety=safety,
            model_scores=model_scores,
        )
        provider_warnings: list[str] = [warning for warning in [blueprint_warning] if warning]
        lifecycle: list[LifecycleEvent] = []
        for agent in blueprint.agents:
            lifecycle.append(
                LifecycleEvent(
                    agent_id=agent.agent_id,
                    state=LifecycleState.PLANNED,
                    detail=agent.selection_rationale,
                )
            )
            await emit(
                "agents",
                "planned",
                f"Planned: {agent.role}",
                agent.selection_rationale,
                agent_id=agent.agent_id,
                role=agent.role,
                input_fields=agent.input_fields,
                tools=agent.tools,
                metadata={"dynamic": agent.dynamic},
            )

        semaphore = asyncio.Semaphore(self.settings.max_concurrent_agents)
        ai_context_payload = self._ai_context(case, profile, decision, safety, model_scores)

        async def run_agent(spec) -> AgentFinding:
            visible_input_fields = list(spec.input_fields)
            if execution_mode is ExecutionMode.AI_AGENTS:
                visible_input_fields.extend(["agent_specification", "deterministic_baseline"])
            lifecycle.append(
                LifecycleEvent(agent_id=spec.agent_id, state=LifecycleState.PROVISIONED, detail="Bounded tools allowlisted.")
            )
            await emit(
                "agents",
                "running",
                f"Running: {spec.role}",
                (
                    f"Independent {provider.model} call with {provider.reasoning_effort} reasoning."
                    if execution_mode is ExecutionMode.AI_AGENTS
                    else "Executing its deterministic local reasoning function."
                ),
                agent_id=spec.agent_id,
                role=spec.role,
                input_fields=visible_input_fields,
                tools=spec.tools,
                metadata={"model": provider.model, "reasoning_effort": provider.reasoning_effort},
            )
            async with semaphore:
                agent_started = time.perf_counter()
                lifecycle.append(
                    LifecycleEvent(agent_id=spec.agent_id, state=LifecycleState.RUNNING, detail="Execution started.")
                )
                try:
                    baseline = await self.agents.execute(spec, context)
                    finding = baseline
                    warning: str | None = None
                    if execution_mode is ExecutionMode.AI_AGENTS:
                        ai_result, warning = await provider.enrich_agent(
                            spec,
                            self._agent_ai_context(spec, ai_context_payload),
                            baseline,
                            safety_identifier=safety_identifier,
                        )
                        if ai_result and self._narrative_safe(ai_result.model_dump(mode="json")):
                            finding = self._merge_ai_finding(baseline, ai_result, provider)
                        else:
                            if ai_result and not warning:
                                warning = "Luna output crossed a safety boundary; the deterministic baseline was retained."
                            finding = baseline.model_copy(
                                update={
                                    "analysis_source": "deterministic-fallback",
                                    "provider_model": provider.model,
                                    "provider_reasoning_effort": provider.reasoning_effort,
                                    "provider_warning": warning,
                                }
                            )
                        if warning:
                            provider_warnings.append(f"{spec.agent_id}: {warning}")
                    elapsed = (time.perf_counter() - agent_started) * 1000
                    lifecycle.append(
                        LifecycleEvent(
                            agent_id=spec.agent_id,
                            state=LifecycleState.COMPLETED,
                            detail=(
                                "Luna finding committed to the coordinator."
                                if finding.analysis_source == "openai"
                                else "Deterministic finding committed to the coordinator."
                            ),
                            elapsed_ms=round(elapsed, 2),
                        )
                    )
                    await emit(
                        "agents",
                        "fallback" if finding.analysis_source == "deterministic-fallback" else "completed",
                        f"Completed: {spec.role}",
                        finding.provider_warning or f"Finding source: {finding.analysis_source}.",
                        agent_id=spec.agent_id,
                        role=spec.role,
                        input_fields=visible_input_fields,
                        tools=spec.tools,
                        output_summary=finding.summary,
                        elapsed_ms=round(elapsed, 2),
                        metadata={
                            "analysis_source": finding.analysis_source,
                            "abstained": finding.abstained,
                            "model": finding.provider_model or "local-rules",
                        },
                    )
                    return finding
                except Exception as error:
                    elapsed = (time.perf_counter() - agent_started) * 1000
                    lifecycle.append(
                        LifecycleEvent(
                            agent_id=spec.agent_id,
                            state=LifecycleState.FAILED,
                            detail=f"Failure isolated: {type(error).__name__}.",
                            elapsed_ms=round(elapsed, 2),
                        )
                    )
                    await emit(
                        "agents",
                        "failed",
                        f"Failed safely: {spec.role}",
                        f"The failure was isolated ({type(error).__name__}); no result was inferred from it.",
                        agent_id=spec.agent_id,
                        role=spec.role,
                        elapsed_ms=round(elapsed, 2),
                    )
                    return AgentFinding(
                        agent_id=spec.agent_id,
                        role=spec.role,
                        tier=AnalyticsTier.DIAGNOSTIC,
                        summary="The agent failed and abstained; no output was inferred from the failure.",
                        confidence=0.01,
                        limitations=[f"Isolated runtime failure: {type(error).__name__}."],
                        abstained=True,
                    )
                finally:
                    lifecycle.append(
                        LifecycleEvent(
                            agent_id=spec.agent_id,
                            state=LifecycleState.RETIRED,
                            detail="Agent state released after the run.",
                        )
                    )

        findings = list(await asyncio.gather(*(run_agent(spec) for spec in blueprint.agents)))
        await emit(
            "consensus",
            "started",
            "Reconciling agent findings",
            "The local consensus engine is resolving conflicts, abstentions and the four analytics tiers.",
            metadata={"finding_count": len(findings)},
        )
        consensus = self.consensus.build(findings, profile, decision, safety)
        if execution_mode is ExecutionMode.AI_AGENTS:
            await emit(
                "consensus",
                "running",
                "Luna consensus writer running",
                f"Calling {provider.model} with {provider.reasoning_effort} reasoning to rewrite only bounded tier narratives.",
                input_fields=["tier_results", "conflicts", "abstentions"],
                metadata={"model": provider.model, "reasoning_effort": provider.reasoning_effort},
            )
        narrative, narrative_warning = await provider.synthesize(consensus, safety_identifier=safety_identifier)
        if narrative and self._narrative_safe(narrative.model_dump(mode="json")):
            narrative_map = {
                AnalyticsTier.DESCRIPTIVE: narrative.descriptive,
                AnalyticsTier.DIAGNOSTIC: narrative.diagnostic,
                AnalyticsTier.PREDICTIVE: narrative.predictive,
                AnalyticsTier.PRESCRIPTIVE: narrative.prescriptive,
            }
            for tier in consensus.tier_results:
                tier.summary = narrative_map[tier.tier]
        elif narrative:
            narrative_warning = "Luna consensus crossed the treatment/certainty boundary and was discarded."
        if narrative_warning:
            provider_warnings.append(narrative_warning)
        await emit(
            "consensus",
            "fallback" if narrative_warning else "completed",
            "Four-tier consensus complete",
            narrative_warning
            or (
                "Local consensus remained authoritative; Luna rewrote only the bounded tier narratives."
                if narrative and execution_mode is ExecutionMode.AI_AGENTS
                else "Findings were reconciled without hiding conflicts or abstentions."
            ),
            output_summary=consensus.summary,
            metadata={
                "confidence": consensus.overall_confidence,
                "conflict_count": len(consensus.conflicts),
                "abstention_count": len(consensus.abstentions),
            },
        )

        provider_warning = "; ".join(dict.fromkeys(provider_warnings)) or None
        explainability = self.explainability.build(
            profile,
            decision,
            blueprint,
            findings,
            consensus,
            safety,
            model_scores,
            provider_warning=provider_warning,
        )
        await emit(
            "explainability",
            "completed",
            "Audit and consistency checks complete",
            "Exposed the route, selected/rejected agents, feature influence, confidence factors and safety gates.",
            metadata={
                "checks_passed": sum(check.passed for check in explainability.consistency_checks),
                "checks_total": len(explainability.consistency_checks),
            },
        )

        elapsed_ms = (time.perf_counter() - started) * 1000
        response = AnalysisResponse(
            run_id=run_id,
            case=case,
            execution_mode=execution_mode,
            created_at=created_at,
            profile=profile,
            paradigm=decision,
            blueprint=blueprint,
            lifecycle=lifecycle,
            findings=findings,
            consensus=consensus,
            explainability=explainability,
            safety=safety,
            provenance=Provenance(
                input_sha256=case_hash,
                framework_version=__version__,
                decision_version=decision.decision_version,
                blueprint_version=blueprint.blueprint_version,
                provider=provider.mode,
                model_artifacts=self.models.artifact_versions(),
                sources=[
                    "Project1_Review0_v1.2(Final)pptx.pptx (requirements source)",
                    "https://doi.org/10.24432/C52P4X",
                    "https://doi.org/10.24432/C5VG8H",
                    "https://doi.org/10.13026/jzz5-vs76",
                ],
            ),
            provider_warning=provider_warning,
            execution_trace=[],
            elapsed_ms=round(elapsed_ms, 2),
        )
        if self.settings.persist_runs:
            self.repository.save(response)
            await emit(
                "persistence",
                "completed",
                "Local audit record saved",
                "The complete decision trace was written atomically to the local run store.",
                metadata={"run_id": run_id},
            )
        else:
            await emit(
                "persistence",
                "skipped",
                "Persistence disabled",
                "This verification run was intentionally not written to disk.",
            )
        await emit(
            "complete",
            "completed",
            "Analysis complete",
            "The structured result is ready. Visible traces explain what ran and what was retained as authoritative.",
            output_summary=consensus.summary,
            elapsed_ms=round(elapsed_ms, 2),
            metadata={"run_id": run_id, "execution_mode": execution_mode.value},
        )
        response.execution_trace = list(execution_trace)
        if self.settings.persist_runs:
            self.repository.save(response)
        return response

    def _case_hash(self, case: PatientCase) -> str:
        payload = json.dumps(case.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _available_case_fields(self, case: PatientCase) -> list[str]:
        fields = ["age_years", "sex_at_birth"]
        if case.symptoms:
            fields.append("symptoms")
        if case.conditions:
            fields.append("conditions")
        if case.medications:
            fields.append("medications")
        fields.extend(sorted(case.observations))
        if case.timeline:
            fields.append("timeline")
        if case.clinical_note:
            fields.append("clinical_note")
        return fields

    def _ai_context(self, case, profile, decision, safety, model_scores: list[ModelScore]) -> dict[str, object]:
        return {
            "case": {
                "age_years": case.age_years,
                "sex_at_birth": case.sex_at_birth.value,
                "symptoms": case.symptoms,
                "conditions": case.conditions,
                "medications": case.medications,
                "observations": case.observations,
                "timeline": [item.model_dump(mode="json") for item in case.timeline],
                "clinical_note": case.clinical_note,
            },
            "profile": profile.model_dump(mode="json"),
            "paradigm": decision.model_dump(mode="json"),
            "safety": safety.model_dump(mode="json"),
            "model_scores": [
                {
                    "family": score.family,
                    "model_name": score.model_name,
                    "version": score.version,
                    "probability": score.probability,
                    "confidence": score.confidence,
                    "coverage": score.coverage,
                    "warning": score.warning,
                    "attributions": [item.model_dump(mode="json") for item in score.attributions],
                }
                for score in model_scores
            ],
        }

    def _agent_ai_context(self, spec, context_payload: dict[str, object]) -> dict[str, object]:
        case_payload = context_payload.get("case")
        profile_payload = context_payload.get("profile")
        if not isinstance(case_payload, dict) or not isinstance(profile_payload, dict):
            return {"permitted_inputs": {}}

        observations = case_payload.get("observations")
        observations = observations if isinstance(observations, dict) else {}
        symptoms = case_payload.get("symptoms")
        symptoms = symptoms if isinstance(symptoms, list) else []

        def matching_symptoms(terms: tuple[str, ...]) -> list[object]:
            return [
                symptom
                for symptom in symptoms
                if isinstance(symptom, str) and any(term in symptom.casefold() for term in terms)
            ]

        heart_terms = ("chest", "heart", "cardiac", "dyspnea", "palpitation", "syncope", "exercise")
        metabolic_terms = ("glucose", "diabetes", "poly", "weight", "obesity", "thirst", "hunger")
        resolvers: dict[str, object] = {
            "case": case_payload,
            "profile": profile_payload,
            "observations": observations,
            "timeline": case_payload.get("timeline"),
            "symptoms": symptoms,
            "conditions": case_payload.get("conditions"),
            "medications": case_payload.get("medications"),
            "clinical_note": case_payload.get("clinical_note"),
            "safety": context_payload.get("safety"),
            "models": context_payload.get("model_scores"),
            "cardiac_symptoms": matching_symptoms(heart_terms),
            "metabolic_symptoms": matching_symptoms(metabolic_terms),
            "heart_features": {
                key: value
                for key, value in observations.items()
                if any(
                    token in key
                    for token in (
                        "heart",
                        "blood_pressure",
                        "cholesterol",
                        "chest_pain",
                        "ecg",
                        "angina",
                        "st_",
                        "vessels",
                        "thal",
                    )
                )
            },
            "glucose": {key: value for key, value in observations.items() if "glucose" in key or "sugar" in key},
            "bmi": observations.get("bmi"),
            "uncertainty": {
                "uncertainty_score": profile_payload.get("uncertainty_score"),
                "missing_critical_fields": profile_payload.get("missing_critical_fields"),
                "warnings": profile_payload.get("warnings"),
            },
            "history": {
                "conditions": case_payload.get("conditions"),
                "timeline": case_payload.get("timeline"),
                "clinical_note": case_payload.get("clinical_note"),
            },
            "findings": {"authoritative_baseline_supplied_separately": True},
            "draft_findings": {"authoritative_baseline_supplied_separately": True},
        }
        return {
            "permitted_inputs": {
                field: resolvers.get(field, {"unavailable": True}) for field in spec.input_fields
            }
        }

    def _merge_ai_finding(self, baseline, ai_result, provider: NarrativeProvider) -> AgentFinding:
        actions = list(baseline.suggested_actions)
        actions.extend(action for action in ai_result.suggested_actions if action_is_safe(action))
        limitations = [*baseline.limitations, *ai_result.limitations, ai_result.uncertainty_statement]
        return baseline.model_copy(
            update={
                "summary": ai_result.summary,
                "baseline_summary": baseline.summary,
                "limitations": list(dict.fromkeys(limitations)),
                "suggested_actions": list(dict.fromkeys(actions)),
                "analysis_source": "openai",
                "provider_model": provider.model,
                "provider_reasoning_effort": provider.reasoning_effort,
                "provider_warning": None,
            }
        )

    def _narrative_safe(self, payload: dict[str, object]) -> bool:
        text = json.dumps(payload, ensure_ascii=True).casefold()
        forbidden = (*FORBIDDEN_ACTION_FRAGMENTS, "is diagnosed with", "definitively has", "confirmed diagnosis")
        return not any(fragment in text for fragment in forbidden)
