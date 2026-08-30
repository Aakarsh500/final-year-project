from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

import uvicorn

from dasf.api import create_app
from dasf.config import get_settings
from dasf.orchestrator import DASFService
from dasf.schemas import ExecutionMode, PatientCase


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="dasf", description="Dynamic Agentic Scout Framework")
    commands = root.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="Run the API and web interface")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument("--reload", action="store_true")
    analyze = commands.add_parser("analyze", help="Analyze a JSON case or bundled sample")
    source = analyze.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path)
    source.add_argument("--sample")
    analyze.add_argument("--mode", choices=[mode.value for mode in ExecutionMode], default="deterministic")
    commands.add_parser("doctor", help="Show provider, model, and persistence readiness")
    return root


def main() -> int:
    args = parser().parse_args()
    settings = get_settings()
    if args.command == "serve":
        uvicorn.run(
            "dasf.api:app" if args.reload else create_app(settings),
            host=args.host or settings.host,
            port=args.port or settings.port,
            reload=args.reload,
            log_level=settings.log_level.casefold(),
        )
        return 0
    service = DASFService(settings)
    if args.command == "doctor":
        print(
            json.dumps(
                {
                    "provider": service.provider.mode,
                    "ai_configured": service.ai_configured,
                    "ai_model": settings.openai_model,
                    "ai_reasoning_effort": settings.openai_reasoning_effort,
                    "models": service.models.metadata(),
                    "run_store": str(service.repository.directory),
                    "run_store_writable": service.repository.writable,
                    "frontend": str(settings.frontend_dir),
                },
                indent=2,
            )
        )
        return 0
    source = args.file or settings.samples_dir / f"{args.sample}.json"
    case = PatientCase.model_validate_json(source.read_text(encoding="utf-8"))
    result = asyncio.run(service.analyze(case, execution_mode=ExecutionMode(args.mode)))
    print(json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
