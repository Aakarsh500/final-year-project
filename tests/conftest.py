from __future__ import annotations

from pathlib import Path

import pytest

from dasf.config import PROJECT_ROOT, Settings
from dasf.schemas import PatientCase


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        run_store=tmp_path / "runs",
        model_dir=tmp_path / "models",
        llm_provider="deterministic",
        openai_api_key=None,
        persist_runs=True,
    )


@pytest.fixture
def complex_case() -> PatientCase:
    path = PROJECT_ROOT / "data" / "samples" / "complex-cardiometabolic.json"
    return PatientCase.model_validate_json(path.read_text(encoding="utf-8"))


@pytest.fixture
def emergency_case() -> PatientCase:
    path = PROJECT_ROOT / "data" / "samples" / "emergency-escalation.json"
    return PatientCase.model_validate_json(path.read_text(encoding="utf-8"))


@pytest.fixture
def anomaly_case() -> PatientCase:
    path = PROJECT_ROOT / "data" / "samples" / "cohort-anomaly-review.json"
    return PatientCase.model_validate_json(path.read_text(encoding="utf-8"))


@pytest.fixture
def minimal_case() -> PatientCase:
    return PatientCase.model_validate(
        {
            "case_id": "test-minimal",
            "title": "Minimal test case",
            "source": "synthetic",
            "symptoms": ["fatigue"],
            "observations": {"heart_rate": 80},
        }
    )
