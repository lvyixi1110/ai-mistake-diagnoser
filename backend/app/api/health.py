from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "fake_mode": settings.use_fake_data,
        "model": settings.llm_model,
        "prompt_version": settings.prompt_version,
        "db_backend": settings.db_backend,
    }
