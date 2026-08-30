from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from dasf.clinical_features import DIABETES_MODEL_FEATURES
from dasf.normalization import boolean, numeric
from dasf.schemas import DataProfile, FeatureAttribution, PatientCase, Sex


@dataclass
class ModelScore:
    family: str
    model_name: str
    version: str
    probability: float
    confidence: float
    coverage: float
    attributions: list[FeatureAttribution]
    metrics: dict[str, float]
    warning: str


class ModelRegistry:
    artifact_names = {
        "heart-disease-uci": "heart_disease.joblib",
        "early-diabetes-uci": "early_diabetes.joblib",
    }

    def __init__(self, model_dir: Path):
        self.model_dir = model_dir
        self._bundles: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        self._bundles = {}
        for family, filename in self.artifact_names.items():
            path = self.model_dir / filename
            if not path.exists():
                continue
            try:
                bundle = joblib.load(path)
                if isinstance(bundle, dict) and "pipeline" in bundle:
                    self._bundles[family] = bundle
            except Exception:
                # The health endpoint exposes invalid artifacts as unavailable.
                continue

    def status(self) -> dict[str, str]:
        return {
            family: (
                f"ready ({self._bundles[family].get('version', 'unversioned')})"
                if family in self._bundles
                else "missing — run scripts/train_models.py"
            )
            for family in self.artifact_names
        }

    def metadata(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for family in self.artifact_names:
            bundle = self._bundles.get(family)
            result[family] = {
                "status": "ready" if bundle else "missing",
                "version": bundle.get("version") if bundle else None,
                "metrics": bundle.get("metrics", {}) if bundle else {},
                "dataset_doi": bundle.get("dataset_doi") if bundle else None,
            }
        return result

    def score_available(self, case: PatientCase, profile: DataProfile) -> list[ModelScore]:
        scores: list[ModelScore] = []
        for family in profile.available_model_families:
            score = self.score(family, case, profile)
            if score is not None:
                scores.append(score)
        return scores

    def score(self, family: str, case: PatientCase, profile: DataProfile) -> ModelScore | None:
        bundle = self._bundles.get(family)
        if not bundle:
            return None
        row = self._heart_row(case, profile) if family == "heart-disease-uci" else self._diabetes_row(case, profile)
        features: list[str] = bundle["features"]
        coverage = sum(row.get(name) is not None for name in features) / len(features)
        if coverage < 0.75:
            return None
        frame = pd.DataFrame([{name: row.get(name) for name in features}])
        pipeline = bundle["pipeline"]
        probability = float(pipeline.predict_proba(frame)[0, 1])
        attributions = self._explain(bundle, frame, family)
        metrics = {key: float(value) for key, value in bundle.get("metrics", {}).items() if _number(value)}
        auc = metrics.get("roc_auc", 0.5)
        quality_factor = 0.55 + 0.45 * profile.quality_score
        uncertainty_factor = 1 - 0.45 * profile.uncertainty_score
        model_factor = max(0.35, min(1.0, auc))
        confidence = max(0.05, min(0.95, coverage * quality_factor * uncertainty_factor * model_factor))
        return ModelScore(
            family=family,
            model_name=bundle.get("model_name", family),
            version=bundle.get("version", "unversioned"),
            probability=round(probability, 4),
            confidence=round(confidence, 3),
            coverage=round(coverage, 3),
            attributions=attributions,
            metrics=metrics,
            warning="Research score from a historical benchmark; not an individual diagnosis or calibrated clinical risk.",
        )

    def artifact_versions(self) -> dict[str, str]:
        return {
            family: str(bundle.get("version", "unversioned")) for family, bundle in self._bundles.items()
        }

    def _heart_row(self, case: PatientCase, profile: DataProfile) -> dict[str, Any]:
        observations = profile.normalized_observations
        sex = 1 if case.sex_at_birth is Sex.MALE else 0 if case.sex_at_birth is Sex.FEMALE else None
        return {
            "age": case.age_years,
            "sex": sex,
            "chest_pain_type": numeric(observations.get("chest_pain_type")),
            "resting_blood_pressure": numeric(observations.get("resting_blood_pressure")),
            "cholesterol": numeric(observations.get("cholesterol")),
            "fasting_blood_sugar_gt_120": _binary(observations.get("fasting_blood_sugar_gt_120")),
            "rest_ecg": numeric(observations.get("rest_ecg")),
            "max_heart_rate": numeric(observations.get("max_heart_rate")),
            "exercise_induced_angina": _binary(observations.get("exercise_induced_angina")),
            "st_depression": numeric(observations.get("st_depression")),
            "st_slope": numeric(observations.get("st_slope")),
            "major_vessels": numeric(observations.get("major_vessels")),
            "thal": numeric(observations.get("thal")),
        }

    def _diabetes_row(self, case: PatientCase, profile: DataProfile) -> dict[str, Any]:
        observations = profile.normalized_observations
        symptoms = set(profile.normalized_symptoms)
        screen_complete = observations.get("symptom_screen_complete") is True
        gender = "Male" if case.sex_at_birth is Sex.MALE else "Female" if case.sex_at_birth is Sex.FEMALE else None
        row: dict[str, Any] = {"age": case.age_years, "gender": gender}
        for feature in DIABETES_MODEL_FEATURES[2:]:
            phrase = feature.replace("_", " ")
            if screen_complete:
                row[feature] = "Yes" if phrase in symptoms else "No"
            else:
                parsed = boolean(observations.get(feature))
                row[feature] = "Yes" if parsed is True else "No" if parsed is False else None
        return row

    def _explain(
        self, bundle: dict[str, Any], frame: pd.DataFrame, family: str
    ) -> list[FeatureAttribution]:
        pipeline = bundle["pipeline"]
        try:
            preprocessor = pipeline.named_steps["preprocessor"]
            classifier = pipeline.named_steps["classifier"]
            transformed = preprocessor.transform(frame)
            values = np.asarray(transformed).reshape(-1)
            coefficients = np.asarray(classifier.coef_[0]).reshape(-1)
            names = list(preprocessor.get_feature_names_out())
            raw = values * coefficients
            scale = max(float(np.max(np.abs(raw))), 1e-9)
            ranked = sorted(zip(names, values, raw, strict=True), key=lambda item: abs(item[2]), reverse=True)[:10]
            attributions: list[FeatureAttribution] = []
            for name, value, contribution in ranked:
                normalized = float(contribution / scale)
                label = _clean_feature_name(name)
                direction = "raises-score" if normalized > 0.03 else "lowers-score" if normalized < -0.03 else "neutral"
                attributions.append(
                    FeatureAttribution(
                        feature=label,
                        value=round(float(value), 3),
                        contribution=round(normalized, 4),
                        direction=direction,
                        model=family,
                        interpretation=(
                            f"This encoded feature {direction.replace('-', ' ')} within the fitted logistic baseline; "
                            "it is associative, not causal."
                        ),
                    )
                )
            return attributions
        except Exception:
            return []


def _clean_feature_name(name: str) -> str:
    value = name.split("__", 1)[-1]
    return value.replace("_", " ")


def _binary(value: Any) -> int | None:
    parsed = boolean(value)
    return int(parsed) if parsed is not None else None


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def read_model_card(model_dir: Path, name: str) -> dict[str, Any]:
    path = model_dir / f"{name}.model-card.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

