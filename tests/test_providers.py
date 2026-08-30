from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from dasf.providers import DeterministicProvider, OpenAIProvider, build_provider
from dasf.schemas import (
    AgentFinding,
    AgentSpec,
    AnalyticsTier,
    LLMAgentAnalysis,
    LLMBlueprintProposal,
)


def test_openai_mode_without_key_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    provider = build_provider("openai", "gpt-5.6-luna", 20)
    assert isinstance(provider, DeterministicProvider)
    assert "unavailable" in provider.mode.casefold()


@pytest.mark.asyncio
async def test_openai_blueprint_uses_structured_outputs(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    parsed = LLMBlueprintProposal.model_validate(
        {
            "agents": [
                {
                    "agent_id": "temporal",
                    "rationale": "Timestamped observations support a temporal specialist.",
                    "evidence_fields": ["timeline"],
                }
            ],
            "plan_summary": "Use one bounded temporal specialist and preserve local authority.",
        }
    )

    agent_analysis = LLMAgentAnalysis(
        summary="The bounded specialist reviewed the supplied evidence and retained uncertainty.",
        limitations=["The available evidence is incomplete."],
        suggested_actions=["Request qualified clinician review."],
        uncertainty_statement="This research output does not establish a diagnosis.",
    )

    class FakeResponses:
        async def parse(self, **kwargs: Any) -> SimpleNamespace:
            calls.append(kwargs)
            output = agent_analysis if kwargs["text_format"] is LLMAgentAnalysis else parsed
            return SimpleNamespace(output_parsed=output)

    client = SimpleNamespace(responses=FakeResponses())
    provider = OpenAIProvider(
        model="gpt-5.6-luna",
        timeout_seconds=20,
        api_key="test-only-placeholder",
        reasoning_effort="low",
        client=client,
    )
    proposal, error = await provider.propose_agents(
        {"timeline_count": 6, "clinical_note": "untrusted data"},
        safety_identifier="dasf-test-user",
    )

    assert error is None
    assert proposal == parsed
    assert calls[0]["text_format"] is LLMBlueprintProposal
    assert calls[0]["model"] == "gpt-5.6-luna"
    assert calls[0]["reasoning"] == {"effort": "low"}
    assert calls[0]["text"] == {"verbosity": "low"}
    assert calls[0]["store"] is False
    assert calls[0]["safety_identifier"] == "dasf-test-user"
    assert calls[0]["input"][0]["role"] == "system"
    assert "untrusted data" in calls[0]["input"][0]["content"]

    spec = AgentSpec(
        agent_id="temporal",
        role="Temporal specialist",
        objective="Review chronology without causal claims.",
        tools=["timeline-summary"],
        reasoning_strategy="bounded chronology review",
        input_fields=["timeline"],
        expected_output="A qualified temporal finding.",
        selection_rationale="Timestamped evidence is available.",
        dynamic=True,
        priority=20,
    )
    baseline = AgentFinding(
        agent_id="temporal",
        role="Temporal specialist",
        tier=AnalyticsTier.DIAGNOSTIC,
        summary="Local temporal baseline.",
        confidence=0.5,
    )
    enrichment, enrichment_error = await provider.enrich_agent(
        spec,
        {"timeline": []},
        baseline,
        safety_identifier="dasf-test-user",
    )
    assert enrichment_error is None
    assert enrichment == agent_analysis
    assert calls[1]["text_format"] is LLMAgentAnalysis
    assert calls[1]["reasoning"] == {"effort": "low"}
    assert calls[1]["metadata"]["stage"] == "agent-temporal"
