from __future__ import annotations

from dasf.profiler import DataProfiler
from dasf.router import ParadigmRouter
from dasf.schemas import Paradigm, PatientCase


def test_profiler_normalizes_and_scores_complex_case(complex_case: PatientCase) -> None:
    profile = DataProfiler().profile(complex_case)
    assert profile.quality_score > 0.7
    assert "structured-observations" in profile.modalities
    assert "heart-disease-uci" in profile.available_model_families
    assert "early-diabetes-uci" in profile.available_model_families
    assert profile.temporal_span_hours and profile.temporal_span_hours > 100


def test_router_uses_rule_based_route_for_emergency(emergency_case: PatientCase) -> None:
    profiler = DataProfiler()
    profile = profiler.profile(emergency_case)
    decision = ParadigmRouter().route(emergency_case, profile, emergency=True)
    assert decision.selected is Paradigm.RULE_BASED
    assert any("safety" in reason.casefold() for reason in decision.rationale)
    assert len(decision.alternatives) == 4


def test_router_uses_unsupervised_route_for_anomaly_case(anomaly_case: PatientCase) -> None:
    profile = DataProfiler().profile(anomaly_case)
    decision = ParadigmRouter().route(anomaly_case, profile)
    assert decision.selected is Paradigm.UNSUPERVISED
    assert profile.rare_case_signal >= 0.42


def test_causal_route_requires_temporal_contrast() -> None:
    case = PatientCase.model_validate(
        {
            "case_id": "causal-test",
            "title": "Causal test",
            "source": "synthetic",
            "age_years": 40,
            "sex_at_birth": "female",
            "symptoms": ["palpitations"],
            "observations": {"heart_rate": 76},
            "timeline": [
                {"name": "heart_rate", "value": value, "recorded_at": f"2026-08-0{index}T08:00:00Z"}
                for index, value in enumerate([95, 90, 86, 81, 76], start=1)
            ],
            "clinical_note": "Compare heart rate before and after starting an exposure; confounding is unknown."
        }
    )
    profile = DataProfiler().profile(case)
    decision = ParadigmRouter().route(case, profile)
    assert decision.selected is Paradigm.CAUSAL
