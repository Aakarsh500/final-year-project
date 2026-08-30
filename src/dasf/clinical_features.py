from __future__ import annotations

HEART_MODEL_FEATURES = [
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
]

DIABETES_MODEL_FEATURES = [
    "age",
    "gender",
    "polyuria",
    "polydipsia",
    "sudden_weight_loss",
    "weakness",
    "polyphagia",
    "genital_thrush",
    "visual_blurring",
    "itching",
    "irritability",
    "delayed_healing",
    "partial_paresis",
    "muscle_stiffness",
    "alopecia",
    "obesity",
]

DIABETES_SYMPTOMS = set(DIABETES_MODEL_FEATURES[2:])

CARDIAC_TERMS = {
    "chest pain",
    "dyspnea",
    "palpitations",
    "syncope",
    "exercise intolerance",
    "coronary artery disease",
    "heart disease",
    "hypertension",
    "arrhythmia",
}

METABOLIC_TERMS = DIABETES_SYMPTOMS | {
    "diabetes",
    "prediabetes",
    "hyperglycemia",
    "obesity",
    "metabolic syndrome",
}

RARE_SIGNAL_TERMS = {
    "rare disease",
    "undiagnosed",
    "diagnostic odyssey",
    "multisystem",
    "childhood onset",
    "family clustering",
    "progressive neurologic",
    "unexplained recurrent",
    "atypical presentation",
}

EMERGENCY_SYMPTOM_TERMS = {
    "crushing chest pain",
    "severe chest pain",
    "one sided weakness",
    "facial droop",
    "slurred speech",
    "severe difficulty breathing",
    "unresponsive",
    "active seizure",
    "suicidal intent",
}

MODEL_DOIS = {
    "heart-disease-uci": "https://doi.org/10.24432/C52P4X",
    "early-diabetes-uci": "https://doi.org/10.24432/C5VG8H",
}

