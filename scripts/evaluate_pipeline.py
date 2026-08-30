from __future__ import annotations

import asyncio
import json
from pathlib import Path

from dasf.config import get_settings
from dasf.mimic_adapter import MimicEdDemoAdapter
from dasf.orchestrator import DASFService
from dasf.schemas import PatientCase

ROOT = Path(__file__).resolve().parents[1]


async def main() -> int:
    settings = get_settings()
    settings.persist_runs = False
    service = DASFService(settings)
    results: list[dict[str, object]] = []
    for path in sorted(settings.samples_dir.glob("*.json")):
        case = PatientCase.model_validate_json(path.read_text(encoding="utf-8"))
        response = await service.analyze(case)
        results.append(
            {
                "sample": path.stem,
                "paradigm": response.paradigm.selected.value,
                "agents": len(response.blueprint.agents),
                "dynamic_agents": sum(agent.dynamic for agent in response.blueprint.agents),
                "confidence": response.consensus.overall_confidence,
                "emergency": response.safety.emergency_escalation,
                "tier_status": {item.tier.value: item.status for item in response.consensus.tier_results},
                "consistency_passed": all(check.passed for check in response.explainability.consistency_checks),
            }
        )
    mimic = MimicEdDemoAdapter(ROOT / "data" / "raw" / "mimic-iv-ed-demo")
    report = {
        "samples": results,
        "models": service.models.metadata(),
        "mimic_demo": mimic.profile(),
    }
    output = ROOT / "data" / "models" / "pipeline-evaluation.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if all(item["consistency_passed"] for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

