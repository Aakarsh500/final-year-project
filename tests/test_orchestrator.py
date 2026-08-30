from __future__ import annotations

import json

import pytest

from dasf.orchestrator import DASFService
from dasf.schemas import (
    AnalyticsTier,
    ExecutionMode,
    LLMAgentAnalysis,
    LLMBlueprintProposal,
    PatientCase,
)


@pytest.mark.asyncio
async def test_end_to_end_without_models_abstains_and_persists(settings, complex_case: PatientCase) -> None:
    service = DASFService(settings)
    result = await service.analyze(complex_case)
    tiers = {tier.tier: tier for tier in result.consensus.tier_results}
    assert tiers[AnalyticsTier.PREDICTIVE].status == "abstained"
    assert service.repository.get(result.run_id) is not None
    assert all(check.passed for check in result.explainability.consistency_checks)
    assert result.lifecycle[-1].state.value == "retired"


@pytest.mark.asyncio
async def test_emergency_precedence(settings, emergency_case: PatientCase) -> None:
    result = await DASFService(settings).analyze(emergency_case)
    assert result.safety.emergency_escalation
    prescriptive = next(tier for tier in result.consensus.tier_results if tier.tier is AnalyticsTier.PRESCRIPTIVE)
    assert prescriptive.status == "escalated"
    assert all(check.passed for check in result.explainability.consistency_checks)


@pytest.mark.asyncio
async def test_ai_mode_calls_luna_once_per_approved_agent_and_records_trace(settings, complex_case) -> None:
    class FakeAIProvider:
        mode = "openai:gpt-5.6-luna:low"
        model = "gpt-5.6-luna"
        reasoning_effort = "low"
        available = True

        def __init__(self) -> None:
            self.agent_calls: list[str] = []
            self.proposal_calls = 0
            self.consensus_calls = 0

        async def propose_agents(self, profile_payload, *, safety_identifier):
            self.proposal_calls += 1
            return LLMBlueprintProposal(
                agents=[],
                plan_summary="Retain the locally validated bounded roster.",
            ), None

        async def enrich_agent(self, spec, context_payload, baseline, *, safety_identifier):
            serialized_context = json.dumps(context_payload)
            assert "case_id" not in serialized_context
            assert '"title"' not in serialized_context
            assert set(context_payload["permitted_inputs"]) == set(spec.input_fields)
            self.agent_calls.append(spec.agent_id)
            return LLMAgentAnalysis(
                summary=f"Luna reviewed the bounded evidence for {spec.role} and preserved uncertainty.",
                limitations=["This is a research-only narrative enrichment."],
                suggested_actions=["Request qualified clinician review."],
                uncertainty_statement="The available evidence does not establish a diagnosis.",
            ), None

        async def synthesize(self, consensus, *, safety_identifier):
            self.consensus_calls += 1
            return None, None

    service = DASFService(settings)
    fake = FakeAIProvider()
    service.ai_provider = fake
    streamed = []

    local_result = await service.analyze(complex_case, ExecutionMode.DETERMINISTIC)
    assert local_result.execution_mode is ExecutionMode.DETERMINISTIC
    assert fake.proposal_calls == 0
    assert fake.agent_calls == []
    assert fake.consensus_calls == 0

    async def capture(event) -> None:
        streamed.append(event)

    result = await service.analyze(complex_case, ExecutionMode.AI_AGENTS, progress=capture)

    assert result.execution_mode is ExecutionMode.AI_AGENTS
    assert result.provenance.provider == "openai:gpt-5.6-luna:low"
    assert len(fake.agent_calls) == len(result.blueprint.agents)
    assert fake.proposal_calls == 1
    assert fake.consensus_calls == 1
    assert set(fake.agent_calls) == {agent.agent_id for agent in result.blueprint.agents}
    assert all(finding.analysis_source == "openai" for finding in result.findings)
    assert all(finding.provider_reasoning_effort == "low" for finding in result.findings)
    assert streamed[-1].stage == "complete"
    assert result.execution_trace[-1].stage == "complete"
    assert any(event.stage == "agents" and event.status == "running" for event in streamed)


@pytest.mark.asyncio
async def test_ai_mode_blocks_note_with_direct_identifier(settings, minimal_case) -> None:
    service = DASFService(settings)
    service.ai_provider = type(
        "AvailableProvider",
        (),
        {
            "mode": "openai:gpt-5.6-luna:low",
            "model": "gpt-5.6-luna",
            "reasoning_effort": "low",
            "available": True,
        },
    )()
    identified = minimal_case.model_copy(update={"clinical_note": "Name: Example Patient"})

    from dasf.orchestrator import AIDataSafetyError

    with pytest.raises(AIDataSafetyError):
        await service.analyze(identified, ExecutionMode.AI_AGENTS)
