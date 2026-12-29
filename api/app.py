from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ai.config import AISettings
from application.pipeline import AnalysisPipeline

from .routes import create_router

WEB_DIRECTORY = Path(__file__).resolve().parents[1] / "web"


def create_app(
    pipeline: AnalysisPipeline | None = None,
) -> FastAPI:
    if pipeline is None:
        pipeline = AnalysisPipeline(
            ai_analyzer=AISettings.from_env().create_analyzer()
        )

    application = FastAPI(
        title="Integration Copilot",
        description="Analyze Workato recipes and generate documentation.",
        version="0.1.0",
    )
    application.include_router(create_router(pipeline))

    @application.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(WEB_DIRECTORY / "index.html")

    application.mount(
        "/static",
        StaticFiles(directory=WEB_DIRECTORY),
        name="static",
    )
    return application


app = create_app()
