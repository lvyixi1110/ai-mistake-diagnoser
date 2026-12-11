"""应用入口：uvicorn app.main:app --reload --port 8000"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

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


# ---------- 前端同源部署（N1） ----------
# 生产形态：`cd frontend && npm run build` 产出 frontend/dist，由后端单端口直接托管。
# 前端路由是 createWebHistory，直接刷新 /history、/report、/history/:id 这类
# 子路由时，浏览器会向后端要对应路径的静态文件；这些路径在 dist 里并不存在，
# 若不回落到 index.html 就会 404（见 docs/manual-test.md 已知问题 K1）。
#
# 开发期 dist 尚未构建时，跳过挂载，仍由 Vite 开发服务器（5173）经 CORS 代理访问。

_DIST_DIR = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

if _DIST_DIR.is_dir() and (_DIST_DIR / "index.html").is_file():
    app.mount(
        "/assets",
        StaticFiles(directory=_DIST_DIR / "assets"),
        name="assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        """SPA fallback：非 /api 的未知路径回落到 index.html，交给前端路由处理。

        已挂载的 /assets 静态资源不会被此路由拦截（mount 优先于普通路由）；
        真正的静态文件缺失时再回落到 index.html，由前端 :pathMatch(.*)* 重定向到 /。
        """
        candidate = _DIST_DIR / full_path
        if candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_DIST_DIR / "index.html")

    logger.info("前端静态资源已挂载：dist=%s（单端口同源部署）", _DIST_DIR)
else:
    logger.info(
        "未找到 frontend/dist（尚未 npm run build），跳过静态托管，"
        "请用 Vite 开发服务器（5173）联调。"
    )
