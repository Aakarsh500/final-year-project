from __future__ import annotations

import re
from typing import Any

from dasf.schemas import PatientCase, Scalar

SYMPTOM_ALIASES = {
    "shortness of breath": "dyspnea",
    "breathlessness": "dyspnea",
    "sob": "dyspnea",
    "chest discomfort": "chest pain",
    "tight chest": "chest pain",
    "frequent urination": "polyuria",
    "excessive urination": "polyuria",
    "excessive thirst": "polydipsia",
    "blurred vision": "visual blurring",
    "weight loss": "sudden weight loss",
    "fainting": "syncope",
    "passed out": "syncope",
}

OBSERVATION_ALIASES = {
    "bp_systolic": "systolic_blood_pressure",
    "sbp": "systolic_blood_pressure",
    "resting_bp": "resting_blood_pressure",
    "trestbps": "resting_blood_pressure",
    "bp_diastolic": "diastolic_blood_pressure",
    "dbp": "diastolic_blood_pressure",
    "hr": "heart_rate",
    "pulse": "heart_rate",
    "spo2": "oxygen_saturation",
    "o2_sat": "oxygen_saturation",
    "temp": "temperature_celsius",
    "glucose": "blood_glucose",
    "fasting_glucose": "fasting_blood_glucose",
    "chol": "cholesterol",
    "thalach": "max_heart_rate",
    "exang": "exercise_induced_angina",
    "oldpeak": "st_depression",
    "cp": "chest_pain_type",
    "fbs": "fasting_blood_sugar_gt_120",
    "restecg": "rest_ecg",
    "slope": "st_slope",
    "ca": "major_vessels",
}


def normalize_term(value: str) -> str:
    term = re.sub(r"[^a-z0-9+\- ]", " ", value.casefold())
    term = " ".join(term.split())
    return SYMPTOM_ALIASES.get(term, term)


def normalize_observation_name(value: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")
    return OBSERVATION_ALIASES.get(key, key)


def coerce_scalar(value: Scalar) -> Scalar:
    if isinstance(value, str):
        cleaned = value.strip()
        folded = cleaned.casefold()
        if folded in {"yes", "true", "positive", "present"}:
            return True
        if folded in {"no", "false", "negative", "absent"}:
            return False
        try:
            return float(cleaned) if "." in cleaned else int(cleaned)
        except ValueError:
            return cleaned
    return value


def normalize_case(case: PatientCase) -> tuple[list[str], dict[str, Scalar]]:
    symptoms = sorted({normalize_term(term) for term in case.symptoms if normalize_term(term)})
    observations: dict[str, Scalar] = {}
    for key, value in case.observations.items():
        observations[normalize_observation_name(key)] = coerce_scalar(value)
    return symptoms, observations


def numeric(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        folded = value.strip().casefold()
        if folded in {"yes", "true", "1", "positive", "present"}:
            return True
        if folded in {"no", "false", "0", "negative", "absent"}:
            return False
    return None

