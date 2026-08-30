from __future__ import annotations

from datetime import UTC

from dasf.clinical_features import (
    DIABETES_MODEL_FEATURES,
    HEART_MODEL_FEATURES,
    RARE_SIGNAL_TERMS,
)
from dasf.normalization import normalize_case, normalize_term, numeric
from dasf.schemas import DataProfile, PatientCase, RangeIssue, Sex

RANGE_RULES: dict[str, tuple[float, float, float, float, str]] = {
    "systolic_blood_pressure": (50, 260, 70, 220, "50–260 mmHg"),
    "resting_blood_pressure": (50, 260, 70, 220, "50–260 mmHg"),
    "diastolic_blood_pressure": (25, 160, 35, 140, "25–160 mmHg"),
    "heart_rate": (20, 260, 35, 200, "20–260 beats/min"),
    "max_heart_rate": (20, 260, 35, 230, "20–260 beats/min"),
    "oxygen_saturation": (50, 100, 85, 100, "50–100%"),
    "temperature_celsius": (30, 45, 34, 42, "30–45 °C"),
    "blood_glucose": (15, 1000, 30, 700, "15–1000 mg/dL"),
    "fasting_blood_glucose": (15, 1000, 30, 700, "15–1000 mg/dL"),
    "bmi": (8, 100, 12, 75, "8–100 kg/m²"),
    "cholesterol": (50, 800, 80, 650, "50–800 mg/dL"),
    "st_depression": (-5, 10, -2, 8, "-5–10 mm"),
}


class DataProfiler:
    version = "profiler-1.0"

    def profile(self, case: PatientCase) -> DataProfile:
        symptoms, observations = normalize_case(case)
        modalities = self._modalities(case, observations)
        range_issues = self._range_issues(observations)
        temporal_span, temporal_density = self._temporal_metrics(case)
        model_coverage = self._model_coverage(case, symptoms, observations)

        baseline_checks = [
            case.age_years is not None,
            case.sex_at_birth is not Sex.UNKNOWN,
            bool(symptoms or case.conditions),
            bool(observations),
            bool(case.clinical_note or case.timeline),
        ]
        completeness = sum(baseline_checks) / len(baseline_checks)
        missing: list[str] = []
        if case.age_years is None:
            missing.append("age_years")
        if case.sex_at_birth is Sex.UNKNOWN:
            missing.append("sex_at_birth")
        if not symptoms and not case.conditions:
            missing.append("symptoms_or_conditions")
        if not observations:
            missing.append("observations")

        warnings: list[str] = []
        if missing:
            warnings.append(f"Missing baseline context: {', '.join(missing)}.")
        if not case.timeline:
            warnings.append("No timestamped observations; temporal reasoning is limited.")
        if case.clinical_note and self._identifier_signal(case.clinical_note):
            warnings.append("The note may contain a direct identifier; use deidentified research data only.")
        if range_issues:
            warnings.append("One or more values need unit/source verification before interpretation.")

        critical_count = sum(issue.severity == "critical" for issue in range_issues)
        quality = 1.0 - 0.07 * len(missing) - 0.08 * len(range_issues) - 0.12 * critical_count
        quality = max(0.05, min(1.0, quality))

        note = (case.clinical_note or "").casefold()
        uncertainty_terms = sum(term in note for term in ("uncertain", "unknown", "unclear", "possible", "?"))
        uncertainty = 0.08 + 0.10 * len(missing) + 0.08 * len(range_issues) + 0.07 * uncertainty_terms
        uncertainty += 0.12 if not case.timeline else 0
        uncertainty = max(0.02, min(1.0, uncertainty))

        complexity = 0.06 * len(symptoms) + 0.08 * len(case.conditions) + 0.03 * len(case.medications)
        complexity += 0.10 if len(modalities) >= 3 else 0
        complexity += 0.10 if len(case.timeline) >= 5 else 0
        complexity += 0.12 if len(case.conditions) >= 3 else 0
        complexity = max(0.05, min(1.0, complexity))

        rare_signal = self._rare_case_signal(case, symptoms, complexity, uncertainty)
        available = [name for name, coverage in model_coverage.items() if coverage >= 0.75]
        if not available:
            warnings.append("No supervised benchmark model has sufficient feature coverage; prediction may abstain.")

        return DataProfile(
            modalities=modalities,
            quality_score=round(quality, 3),
            completeness_score=round(completeness, 3),
            uncertainty_score=round(uncertainty, 3),
            complexity_score=round(complexity, 3),
            rare_case_signal=round(rare_signal, 3),
            temporal_span_hours=round(temporal_span, 2) if temporal_span is not None else None,
            temporal_density=round(temporal_density, 3),
            available_model_families=available,
            missing_critical_fields=missing,
            range_issues=range_issues,
            normalized_symptoms=symptoms,
            normalized_observations=observations,
            warnings=warnings,
        )

    def _modalities(self, case: PatientCase, observations: dict[str, object]) -> list[str]:
        modalities: list[str] = []
        if observations:
            modalities.append("structured-observations")
        if case.symptoms or case.conditions:
            modalities.append("coded-clinical-context")
        if case.clinical_note:
            modalities.append("free-text-note")
        if case.timeline:
            modalities.append("temporal-series")
        return modalities or ["metadata-only"]

    def _range_issues(self, observations: dict[str, object]) -> list[RangeIssue]:
        issues: list[RangeIssue] = []
        for field, (hard_low, hard_high, soft_low, soft_high, expected) in RANGE_RULES.items():
            if field not in observations:
                continue
            value = numeric(observations[field])
            if value is None:
                issues.append(
                    RangeIssue(field=field, value=observations[field], expected=expected, severity="warning")
                )
            elif value < hard_low or value > hard_high:
                issues.append(RangeIssue(field=field, value=value, expected=expected, severity="critical"))
            elif value < soft_low or value > soft_high:
                issues.append(RangeIssue(field=field, value=value, expected=expected, severity="warning"))
        return issues

    def _temporal_metrics(self, case: PatientCase) -> tuple[float | None, float]:
        if not case.timeline:
            return None, 0.0
        timestamps = [item.recorded_at.astimezone(UTC) for item in case.timeline]
        span = max((max(timestamps) - min(timestamps)).total_seconds() / 3600, 0)
        density = len(case.timeline) / max(span, 1)
        return span, density

    def _model_coverage(
        self, case: PatientCase, symptoms: list[str], observations: dict[str, object]
    ) -> dict[str, float]:
        heart_values = {
            "age": case.age_years,
            "sex": None if case.sex_at_birth is Sex.UNKNOWN else case.sex_at_birth.value,
            **observations,
        }
        heart = sum(heart_values.get(name) is not None for name in HEART_MODEL_FEATURES) / len(HEART_MODEL_FEATURES)

        screening_complete = observations.get("symptom_screen_complete") is True
        diabetes_values: dict[str, object] = {
            "age": case.age_years,
            "gender": None if case.sex_at_birth is Sex.UNKNOWN else case.sex_at_birth.value,
        }
        for name in DIABETES_MODEL_FEATURES[2:]:
            symptom_name = name.replace("_", " ")
            diabetes_values[name] = symptom_name in symptoms if screening_complete else observations.get(name)
        diabetes = sum(diabetes_values.get(name) is not None for name in DIABETES_MODEL_FEATURES) / len(
            DIABETES_MODEL_FEATURES
        )
        return {"heart-disease-uci": heart, "early-diabetes-uci": diabetes}

    def _rare_case_signal(
        self, case: PatientCase, symptoms: list[str], complexity: float, uncertainty: float
    ) -> float:
        text = " ".join([*symptoms, *map(normalize_term, case.conditions), case.clinical_note or ""]).casefold()
        explicit = sum(term in text for term in RARE_SIGNAL_TERMS)
        score = 0.08 + 0.13 * explicit + 0.18 * (complexity >= 0.65) + 0.15 * (uncertainty >= 0.55)
        score += 0.12 if len(symptoms) >= 8 else 0
        score += 0.10 if len(case.conditions) >= 4 else 0
        return max(0.02, min(0.95, score))

    def _identifier_signal(self, note: str) -> bool:
        lowered = note.casefold()
        labels = ("name:", "address:", "phone:", "email:", "mrn:", "medical record number")
        return any(label in lowered for label in labels)

