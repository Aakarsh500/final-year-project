from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    log_loss,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
MODELS = ROOT / "data" / "models"
SEED = 42

HEART_COLUMNS = [
    "age",
    "sex",
    "chest_pain_type",
    "resting_blood_pressure",
    "cholesterol",
    "fasting_blood_sugar_gt_120",
    "rest_ecg",
    "max_heart_rate",
    "exercise_induced_angina",
    "st_depression",
    "st_slope",
    "major_vessels",
    "thal",
    "target",
]


def snake(value: str) -> str:
    value = re.sub(r"(?<!^)(?=[A-Z])", "_", value)
    return re.sub(r"[^a-z0-9]+", "_", value.casefold()).strip("_")


def find_one(root: Path, filename: str) -> Path:
    matches = list(root.rglob(filename))
    if not matches:
        raise FileNotFoundError(f"{filename} not found under {root}; run scripts/fetch_benchmarks.py")
    return matches[0]


def heart_data() -> tuple[pd.DataFrame, pd.Series]:
    path = find_one(RAW / "heart-disease-uci", "processed.cleveland.data")
    frame = pd.read_csv(path, names=HEART_COLUMNS, na_values="?")
    frame["target"] = (pd.to_numeric(frame["target"], errors="coerce") > 0).astype(int)
    return frame.drop(columns="target"), frame["target"]


def diabetes_data() -> tuple[pd.DataFrame, pd.Series]:
    path = find_one(RAW / "early-diabetes-uci", "diabetes_data_upload.csv")
    frame = pd.read_csv(path)
    frame.columns = [snake(column) for column in frame.columns]
    target_name = "class"
    frame[target_name] = frame[target_name].astype(str).str.casefold().map({"positive": 1, "negative": 0})
    frame = frame.dropna(subset=[target_name])
    return frame.drop(columns=target_name), frame[target_name].astype(int)


def make_pipeline(numeric: list[str], categorical: list[str]) -> Pipeline:
    numeric_pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    preprocessor = ColumnTransformer(
        [
            ("numeric", numeric_pipeline, numeric),
            ("categorical", categorical_pipeline, categorical),
        ],
        verbose_feature_names_out=True,
    )
    return Pipeline(
        [
            ("preprocessor", preprocessor),
            ("classifier", LogisticRegression(max_iter=3000, class_weight="balanced", random_state=SEED)),
        ]
    )


def metrics(y_true: pd.Series, probability: np.ndarray) -> dict[str, object]:
    prediction = (probability >= 0.5).astype(int)
    matrix = confusion_matrix(y_true, prediction, labels=[0, 1])
    tn, fp, fn, tp = matrix.ravel()
    return {
        "accuracy": round(float(accuracy_score(y_true, prediction)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_true, prediction)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, probability)), 4),
        "average_precision": round(float(average_precision_score(y_true, probability)), 4),
        "precision": round(float(precision_score(y_true, prediction, zero_division=0)), 4),
        "sensitivity": round(float(recall_score(y_true, prediction, zero_division=0)), 4),
        "specificity": round(float(tn / max(tn + fp, 1)), 4),
        "f1": round(float(f1_score(y_true, prediction, zero_division=0)), 4),
        "brier_score": round(float(brier_score_loss(y_true, probability)), 4),
        "log_loss": round(float(log_loss(y_true, np.c_[1 - probability, probability], labels=[0, 1])), 4),
        "confusion_matrix": matrix.tolist(),
        "test_positive_rate": round(float(np.mean(y_true)), 4),
        "test_size": int(len(y_true)),
    }


def train_one(
    *,
    family: str,
    filename: str,
    model_name: str,
    dataset_doi: str,
    frame: pd.DataFrame,
    target: pd.Series,
    numeric: list[str],
    categorical: list[str],
) -> dict[str, object]:
    x_train, x_test, y_train, y_test = train_test_split(
        frame,
        target,
        test_size=0.25,
        random_state=SEED,
        stratify=target,
    )
    pipeline = make_pipeline(numeric, categorical)
    pipeline.fit(x_train, y_train)
    probability = pipeline.predict_proba(x_test)[:, 1]
    report = metrics(y_test, probability)
    timestamp = datetime.now(UTC).replace(microsecond=0).isoformat()
    version = f"{family}-logistic-v1-seed{SEED}"
    bundle = {
        "family": family,
        "model_name": model_name,
        "version": version,
        "trained_at": timestamp,
        "dataset_doi": dataset_doi,
        "features": list(frame.columns),
        "pipeline": pipeline,
        "metrics": report,
        "sklearn_version": sklearn.__version__,
    }
    joblib.dump(bundle, MODELS / filename)
    model_card = {
        **{key: value for key, value in bundle.items() if key != "pipeline"},
        "training_size": int(len(x_train)),
        "cohort_size": int(len(frame)),
        "positive_rate": round(float(target.mean()), 4),
        "split": "fixed stratified 75/25 holdout",
        "seed": SEED,
        "numeric_features": numeric,
        "categorical_features": categorical,
        "missingness": "median numeric imputation; most-frequent categorical imputation fitted on training only",
        "intended_use": "software/research demonstration only",
        "limitations": [
            "Historical single-cohort benchmark with substantial domain-shift risk.",
            "No prospective, external, subgroup-fairness, or clinical-impact validation.",
            "Probabilities are not calibrated for individual clinical use.",
            "Feature contributions are associative logistic terms, not causal effects.",
        ],
    }
    card_path = MODELS / f"{Path(filename).stem}.model-card.json"
    card_path.write_text(json.dumps(model_card, indent=2), encoding="utf-8")
    return model_card


def main() -> int:
    MODELS.mkdir(parents=True, exist_ok=True)
    heart_x, heart_y = heart_data()
    diabetes_x, diabetes_y = diabetes_data()
    heart_card = train_one(
        family="heart-disease-uci",
        filename="heart_disease.joblib",
        model_name="UCI Heart Disease logistic baseline",
        dataset_doi="https://doi.org/10.24432/C52P4X",
        frame=heart_x,
        target=heart_y,
        numeric=["age", "resting_blood_pressure", "cholesterol", "max_heart_rate", "st_depression"],
        categorical=[column for column in heart_x.columns if column not in {
            "age", "resting_blood_pressure", "cholesterol", "max_heart_rate", "st_depression"
        }],
    )
    diabetes_card = train_one(
        family="early-diabetes-uci",
        filename="early_diabetes.joblib",
        model_name="UCI Early Stage Diabetes logistic baseline",
        dataset_doi="https://doi.org/10.24432/C5VG8H",
        frame=diabetes_x,
        target=diabetes_y,
        numeric=["age"],
        categorical=[column for column in diabetes_x.columns if column != "age"],
    )
    print(json.dumps({
        "heart-disease-uci": heart_card["metrics"],
        "early-diabetes-uci": diabetes_card["metrics"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

