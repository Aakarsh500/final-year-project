from __future__ import annotations

import pytest

from dasf.agents import AgentContext, AgentExecutor
from dasf.blueprint import BlueprintGenerator
from dasf.profiler import DataProfiler
from dasf.router import ParadigmRouter
from dasf.safety import SafetyEngine
from dasf.schemas import AnalyticsTier, PatientCase


def test_blueprint_contains_core_and_dynamic_specialists(complex_case: PatientCase) -> None:
    profile = DataProfiler().profile(complex_case)
    decision = ParadigmRouter().route(complex_case, profile)
    blueprint = BlueprintGenerator().generate(complex_case, profile, decision)
    ids = {agent.agent_id for agent in blueprint.agents}
    assert {"data-quality", "clinical-reasoning", "safety-review", "recommendation"} <= ids
    assert {"prediction", "cardiology", "metabolic", "temporal", "multimorbidity"} <= ids
    assert "radiology" in blueprint.rejected_agents


@pytest.mark.asyncio
async def test_unknown_generated_agent_abstains(complex_case: PatientCase) -> None:
    profile = DataProfiler().profile(complex_case)
    decision = ParadigmRouter().route(complex_case, profile)
    blueprint = BlueprintGenerator().generate(complex_case, profile, decision)
    spec = blueprint.agents[0].model_copy(update={"agent_id": "nonexistent"})
    context = AgentContext(
        case=complex_case,
        profile=profile,
        decision=decision,
        safety=SafetyEngine().evaluate(complex_case, profile, "deterministic"),
        model_scores=[],
    )
    finding = await AgentExecutor().execute(spec, context)
    assert finding.abstained
    assert finding.tier is AnalyticsTier.DIAGNOSTIC

