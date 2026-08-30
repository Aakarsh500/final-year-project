from __future__ import annotations

from dasf.clinical_features import EMERGENCY_SYMPTOM_TERMS
from dasf.normalization import normalize_case, numeric
from dasf.schemas import DataProfile, PatientCase, SafetyNotice


class SafetyEngine:
    version = "safety-1.0"

    def evaluate(self, case: PatientCase, profile: DataProfile, provider_mode: str) -> SafetyNotice:
        symptoms, observations = normalize_case(case)
        text = " ".join([*symptoms, case.clinical_note or ""]).casefold()
        reasons: list[str] = []
        for term in EMERGENCY_SYMPTOM_TERMS:
            if term in text:
                reasons.append(f"Emergency-language signal: {term}.")

        thresholds = {
            "oxygen_saturation": (lambda value: value < 88, "oxygen saturation below 88%"),
            "systolic_blood_pressure": (lambda value: value < 80 or value > 220, "extreme systolic pressure"),
            "resting_blood_pressure": (lambda value: value < 80 or value > 220, "extreme resting pressure"),
            "heart_rate": (lambda value: value < 35 or value > 180, "extreme heart rate"),
            "blood_glucose": (lambda value: value < 50 or value > 500, "extreme blood glucose"),
            "fasting_blood_glucose": (lambda value: value < 50 or value > 500, "extreme fasting glucose"),
            "temperature_celsius": (lambda value: value < 34 or value > 41, "extreme body temperature"),
        }
        for field, (test, label) in thresholds.items():
            value = numeric(observations.get(field))
            if value is not None and test(value):
                reasons.append(f"Deterministic safety threshold: {label} ({value:g}).")

        if any(issue.severity == "critical" for issue in profile.range_issues):
            reasons.append("At least one observation is outside the hard plausibility range; verify units/source urgently.")

        sharing = (
            "Structured, deidentified evidence may be sent to the configured OpenAI provider for narrative-only enrichment."
            if provider_mode.startswith("openai:")
            else "All analysis remains local; no external LLM provider is enabled."
        )
        return SafetyNotice(
            emergency_escalation=bool(reasons),
            reasons=reasons,
            data_sharing=sharing,
            disclaimer=(
                "Research prototype only—not a diagnosis, medical device, treatment recommendation, or substitute for "
                "a qualified clinician. If this may be an emergency, contact local emergency services immediately."
            ),
        )


FORBIDDEN_ACTION_FRAGMENTS = (
    " mg",
    "milligram",
    "start taking",
    "stop taking",
    "discontinue",
    "prescribe",
    "administer",
    "increase the dose",
    "decrease the dose",
)


def action_is_safe(action: str) -> bool:
    lowered = action.casefold()
    return not any(fragment in lowered for fragment in FORBIDDEN_ACTION_FRAGMENTS)
