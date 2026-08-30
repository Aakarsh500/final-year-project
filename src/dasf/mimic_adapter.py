from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from dasf.schemas import CaseSource, PatientCase, Sex, TemporalObservation


class MimicEdDemoAdapter:
    """Read-only adapter for the open MIMIC-IV-ED demo, never restricted MIMIC files."""

    def __init__(self, root: Path):
        self.root = root

    def status(self) -> dict[str, Any]:
        triage = self._find("triage.csv.gz") or self._find("triage.csv")
        vitals = self._find("vitalsign.csv.gz") or self._find("vitalsign.csv")
        return {
            "ready": bool(triage and vitals),
            "triage": str(triage) if triage else None,
            "vitalsign": str(vitals) if vitals else None,
            "source": "MIMIC-IV-ED Demo v2.2",
            "doi": "https://doi.org/10.13026/jzz5-vs76",
        }

    def profile(self) -> dict[str, Any]:
        status = self.status()
        if not status["ready"]:
            return {**status, "message": "Run scripts/fetch_benchmarks.py to download the open demo."}
        triage = pd.read_csv(status["triage"])
        vitals = pd.read_csv(status["vitalsign"])
        return {
            **status,
            "triage_rows": int(len(triage)),
            "vitalsign_rows": int(len(vitals)),
            "subject_count": int(triage["subject_id"].nunique()) if "subject_id" in triage else None,
            "stay_count": int(triage["stay_id"].nunique()) if "stay_id" in triage else None,
            "triage_columns": list(triage.columns),
            "vitalsign_columns": list(vitals.columns),
            "triage_missing_fraction": round(float(triage.isna().mean().mean()), 4),
            "vitalsign_missing_fraction": round(float(vitals.isna().mean().mean()), 4),
        }

    def sample_case(self) -> PatientCase:
        status = self.status()
        if not status["ready"]:
            raise FileNotFoundError("MIMIC-IV-ED demo is unavailable; run scripts/fetch_benchmarks.py")
        triage = pd.read_csv(status["triage"])
        vitals = pd.read_csv(status["vitalsign"])
        row = triage.iloc[0]
        stay_id = row.get("stay_id")
        observations: dict[str, float | int | str | bool | None] = {}
        mapping = {
            "heartrate": "heart_rate",
            "resprate": "respiratory_rate",
            "o2sat": "oxygen_saturation",
            "sbp": "systolic_blood_pressure",
            "dbp": "diastolic_blood_pressure",
            "temperature": "temperature_fahrenheit",
            "acuity": "triage_acuity",
        }
        for source, target in mapping.items():
            if source in row and pd.notna(row[source]):
                observations[target] = _python_value(row[source])
        timeline: list[TemporalObservation] = []
        if stay_id is not None and "stay_id" in vitals:
            stay_vitals = vitals[vitals["stay_id"] == stay_id].head(100)
            for _, item in stay_vitals.iterrows():
                recorded_at = pd.to_datetime(item.get("charttime"), utc=True, errors="coerce")
                if pd.isna(recorded_at):
                    continue
                for source, target in mapping.items():
                    if source in item and pd.notna(item[source]) and source != "acuity":
                        timeline.append(
                            TemporalObservation(
                                name=target,
                                value=_python_value(item[source]),
                                recorded_at=recorded_at.to_pydatetime(),
                            )
                        )
        chief = str(row.get("chiefcomplaint") or "").strip()
        symptoms = [chief] if chief and chief.casefold() != "nan" else []
        return PatientCase(
            case_id=f"mimic-ed-demo-{int(stay_id) if pd.notna(stay_id) else 'sample'}",
            title="MIMIC-IV-ED open demo ingestion sample",
            source=CaseSource.MIMIC_DEMO,
            sex_at_birth=Sex.UNKNOWN,
            symptoms=symptoms,
            observations=observations,
            timeline=timeline,
            clinical_note="Open deidentified MIMIC-IV-ED demo record used for schema/temporal smoke testing.",
        )

    def _find(self, filename: str) -> Path | None:
        matches = list(self.root.rglob(filename)) if self.root.exists() else []
        return matches[0] if matches else None


def _python_value(value: Any) -> float | int | str:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if hasattr(value, "item"):
        return value.item()
    return value

