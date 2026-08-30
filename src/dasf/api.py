from __future__ import annotations

import asyncio
import io
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import pandas as pd
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from dasf import __version__
from dasf.blueprint import catalog_for_api
from dasf.config import Settings, get_settings
from dasf.orchestrator import AIDataSafetyError, AIProviderUnavailableError, DASFService
from dasf.schemas import (
    AnalysisResponse,
    AnalyticsTier,
    CapabilityResponse,
    CaseSource,
    ExecutionMode,
    HealthResponse,
    Paradigm,
    PatientCase,
    Sex,
)


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = DASFService(resolved)
        yield

    app = FastAPI(
        title="Dynamic Agentic Scout Framework",
        version=__version__,
        description="Explainable dynamic multi-agent clinical analytics research prototype.",
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    def service(request: Request) -> DASFService:
        return request.app.state.service

    @app.get("/api/health", response_model=HealthResponse)
    async def health(request: Request) -> HealthResponse:
        active = service(request)
        models = active.models.status()
        degraded = not active.repository.writable
        return HealthResponse(
            status="degraded" if degraded else "ok",
            version=__version__,
            provider=active.provider.mode,
            ai_configured=active.ai_configured,
            ai_model=resolved.openai_model,
            ai_reasoning_effort=resolved.openai_reasoning_effort,
            models=models,
            run_store_writable=active.repository.writable,
        )

    @app.get("/api/v1/capabilities", response_model=CapabilityResponse)
    async def capabilities(request: Request) -> CapabilityResponse:
        active = service(request)
        return CapabilityResponse(
            execution_modes=list(ExecutionMode),
            paradigms=list(Paradigm),
            tiers=list(AnalyticsTier),
            agent_catalog=catalog_for_api(),
            model_status=active.models.metadata(),
            safety_boundary=[
                "Research and education only",
                "No diagnosis, treatment, dosage, or autonomous clinical action",
                "Emergency signals require immediate local escalation",
                "AI mode uses bounded external agent calls; local safety, scores, confidence and tool policy remain authoritative",
            ],
        )

    @app.post("/api/v1/analyze", response_model=AnalysisResponse)
    async def analyze(
        case: PatientCase,
        request: Request,
        mode: ExecutionMode = ExecutionMode.DETERMINISTIC,
    ) -> AnalysisResponse:
        try:
            return await service(request).analyze(case, execution_mode=mode)
        except AIProviderUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except AIDataSafetyError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.post("/api/v1/analyze/stream")
    async def analyze_stream(
        case: PatientCase,
        request: Request,
        mode: ExecutionMode = ExecutionMode.DETERMINISTIC,
    ) -> StreamingResponse:
        async def stream() -> AsyncIterator[str]:
            queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

            async def publish(event) -> None:
                await queue.put(event.model_dump(mode="json"))

            async def run() -> None:
                try:
                    result = await service(request).analyze(case, execution_mode=mode, progress=publish)
                    await queue.put({"event": "result", "result": result.model_dump(mode="json")})
                except AIProviderUnavailableError as error:
                    await queue.put({"event": "error", "code": "ai_unavailable", "detail": str(error)})
                except AIDataSafetyError as error:
                    await queue.put({"event": "error", "code": "data_safety", "detail": str(error)})
                except Exception as error:
                    await queue.put(
                        {
                            "event": "error",
                            "code": "analysis_failed",
                            "detail": f"The analysis failed safely ({type(error).__name__}).",
                        }
                    )
                finally:
                    await queue.put(None)

            task = asyncio.create_task(run())
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    yield json.dumps(item, ensure_ascii=True, separators=(",", ":")) + "\n"
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(
            stream(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/v1/runs")
    async def runs(request: Request, limit: int = 20) -> list[dict[str, Any]]:
        return service(request).repository.list(limit=max(1, min(limit, 100)))

    @app.get("/api/v1/runs/{run_id}", response_model=AnalysisResponse)
    async def run(run_id: str, request: Request) -> AnalysisResponse:
        result = service(request).repository.get(run_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return result

    @app.get("/api/v1/models")
    async def models(request: Request) -> dict[str, Any]:
        return service(request).models.metadata()

    @app.get("/api/v1/samples")
    async def samples() -> list[dict[str, str]]:
        results: list[dict[str, str]] = []
        for path in sorted(resolved.samples_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                results.append({"slug": path.stem, "title": payload["title"], "case_id": payload["case_id"]})
            except (OSError, KeyError, json.JSONDecodeError):
                continue
        return results

    @app.get("/api/v1/samples/{slug}", response_model=PatientCase)
    async def sample(slug: str) -> PatientCase:
        if not slug.replace("-", "").isalnum():
            raise HTTPException(status_code=404, detail="Sample not found")
        path = resolved.samples_dir / f"{slug}.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="Sample not found")
        return PatientCase.model_validate_json(path.read_text(encoding="utf-8"))

    @app.post("/api/v1/cases/from-csv", response_model=list[PatientCase])
    async def cases_from_csv(file: Annotated[UploadFile, File()]) -> list[PatientCase]:
        if not (file.filename or "").casefold().endswith(".csv"):
            raise HTTPException(status_code=415, detail="A .csv file is required")
        content = await file.read(1_000_001)
        if len(content) > 1_000_000:
            raise HTTPException(status_code=413, detail="CSV must be 1 MB or smaller")
        try:
            frame = pd.read_csv(io.BytesIO(content)).head(50)
        except Exception as error:
            raise HTTPException(status_code=422, detail=f"Could not parse CSV: {type(error).__name__}") from error
        cases: list[PatientCase] = []
        reserved = {"case_id", "title", "age_years", "sex_at_birth", "symptoms", "conditions", "clinical_note"}
        for index, row in frame.iterrows():
            values = {str(key): _json_value(value) for key, value in row.items()}
            symptoms = _split_list(values.pop("symptoms", ""))
            conditions = _split_list(values.pop("conditions", ""))
            observations = {key: value for key, value in values.items() if key not in reserved and value is not None}
            sex_value = str(values.get("sex_at_birth") or "unknown").casefold()
            try:
                sex = Sex(sex_value)
            except ValueError:
                sex = Sex.UNKNOWN
            cases.append(
                PatientCase(
                    case_id=str(values.get("case_id") or f"csv-{index + 1}"),
                    title=str(values.get("title") or f"CSV case {index + 1}"),
                    source=CaseSource.CSV,
                    age_years=_float_or_none(values.get("age_years")),
                    sex_at_birth=sex,
                    symptoms=symptoms,
                    conditions=conditions,
                    clinical_note=str(values.get("clinical_note")) if values.get("clinical_note") else None,
                    observations=observations,
                )
            )
        return cases

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        if isinstance(error, HTTPException):
            return JSONResponse(status_code=error.status_code, content={"detail": error.detail})
        return JSONResponse(
            status_code=500,
            content={"detail": "The analysis failed safely. Check server logs for the isolated error."},
        )

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(resolved.frontend_dir / "index.html")

    app.mount("/static", StaticFiles(directory=resolved.frontend_dir), name="static")
    return app


def _split_list(value: object) -> list[str]:
    if value is None:
        return []
    return [item.strip() for item in str(value).replace("|", ";").split(";") if item.strip()]


def _float_or_none(value: object) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _json_value(value: object) -> object:
    return None if pd.isna(value) else value


app = create_app()
