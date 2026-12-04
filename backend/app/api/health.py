from fastapi import APIRouter

from app.core.config import get_settings
from app.services.diagnosis import PIPELINE_READY

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    # 三个字段合起来才能判断服务到底处在哪个状态：
    #   pipeline_ready=false + fake_mode=true  → 演示模式，可联调
    #   pipeline_ready=false + fake_mode=false → 配了密钥但链路没接，/api/diagnose 返回 501
    #   pipeline_ready=true                    → 真实链路
    return {
        "status": "ok",
        "pipeline_ready": PIPELINE_READY,
        "fake_mode": settings.use_fake_data and not PIPELINE_READY,
        "model": settings.llm_model,
        "prompt_version": settings.prompt_version,
        "db_backend": settings.db_backend,
    }
