"""应用入口：uvicorn app.main:app --reload --port 8000"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.api import diagnose, health, history
from app.core.config import get_settings
from app.core.errors import (
    PipelineNotReadyError,
    ai_exception_handler,
    pipeline_not_ready_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.models import db
from app.services.diagnosis import PIPELINE_READY

from ai.errors import AIError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    settings = get_settings()
    if settings.use_fake_data:
        logger.warning(
            "未配置 LLM_API_KEY，服务以【假数据模式】启动：诊断结果固定为契约示例，仅供联调。"
        )
    else:
        if PIPELINE_READY:
            logger.info(
                "模型 %s 已配置，真实诊断链路已接通：/api/diagnose 将调用 %s。",
                settings.llm_model,
                settings.llm_base_url or "（未配置 LLM_BASE_URL）",
            )
        else:
            logger.warning(
                "模型 %s 已配置，但真实链路尚未接入（PIPELINE_READY=False）："
                "诊断接口将返回 501 PIPELINE_NOT_READY，而不是演示数据。",
                settings.llm_model,
            )
    yield


app = FastAPI(
    title="AI 错题·解题诊断器 API",
    version="0.1.0",
    description="接口口径见仓库 docs/api-contract.md",
    lifespan=lifespan,
)

# 开发期前端跑在 5173；生产部署同源后可移除
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(PipelineNotReadyError, pipeline_not_ready_handler)
app.add_exception_handler(AIError, ai_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

app.include_router(health.router, prefix="/api")
app.include_router(diagnose.router, prefix="/api")
app.include_router(history.router, prefix="/api")
