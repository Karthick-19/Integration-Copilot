from fastapi import APIRouter, HTTPException

from ai.errors import AIProviderError
from application.pipeline import AnalysisPipeline

from .models import AnalyzeRequest, AnalyzeResponse, HealthResponse


def create_router(pipeline: AnalysisPipeline) -> APIRouter:
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse()

    @router.post("/analyze", response_model=AnalyzeResponse)
    def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
        try:
            return pipeline.analyze(
                request.recipe,
                include_ai=request.include_ai,
            )
        except AIProviderError as error:
            raise HTTPException(
                status_code=error.status_code,
                detail=str(error),
            ) from error

    return router
