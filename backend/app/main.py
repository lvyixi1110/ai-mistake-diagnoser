"""应用入口：uvicorn app.main:app --reload --port 8000"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import diagnose, health, history
from app.core.config import get_settings
from app.core.errors import (
    PipelineNotReadyError,
    ai_exception_handler,
    error_body,
    http_exception_handler,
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
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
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


def dist_problem(dist_dir: Path) -> str | None:
    """检查前端构建产物是否完整，返回问题描述（None = 可以挂载）。

    单独抽成函数是为了能被测试直接断言，不必去抓 import 期打的日志。
    三种情形要分开说，因为排查动作不同：
    - 目录不存在 → 干净 clone 的默认状态，最可能是**忘了 `npm run build`**；
    - 有目录但缺 `index.html` / `assets` → 构建中途失败或产物被删了一半；
    - 都齐了 → 没问题。
    """
    if not dist_dir.is_dir():
        return f"未找到前端构建产物：{dist_dir} 不存在"
    if not (dist_dir / "index.html").is_file():
        return f"前端构建产物不完整：{dist_dir / 'index.html'} 不存在"
    if not (dist_dir / "assets").is_dir():
        return f"前端构建产物不完整：{dist_dir / 'assets'} 不存在"
    return None


def mount_spa(app: FastAPI, dist_dir: Path) -> None:
    """挂载 SPA 静态资源并注册 fallback 路由。

    约束：
    - 仅当 dist 目录及其 index.html、assets 子目录都存在时才挂载，否则直接跳过
      （开发期 dist 未构建 / 构建产物不完整时，退回 Vite 5173 联调，不阻塞启动）。
      **跳过时要打 WARNING 而不是 INFO**：这条路走错时 `/api/health` 仍然回 ok，
      只有 `/` 与 `/report` 是 404，人第一反应会是「后端没起 / 端口错」（#86）。
    - fallback 只处理**非 /api** 的路径；/api 前缀未知路径返回 404 NOT_FOUND，
      绝不回落 HTML（前端 fetch 拿到的必须是 JSON）。
    - 静态文件路径经 resolve + is_relative_to 校验，杜绝 .. 目录穿越
      （否则 /../../backend/.env 会泄露密钥、/../../data/app.db 会泄露错题记录）。
    """
    problem = dist_problem(dist_dir)
    if problem:
        logger.warning(
            "%s；本次**不托管前端**：/api/health 仍会回 ok，但 / 与 /report 是 404。"
            "如果要单端口演示，先执行 `cd frontend && npm run build` 再重启；"
            "如果只是联调前端，用 Vite 开发服务器（5173）。dist=%s",
            problem,
            dist_dir,
        )
        return

    dist_root = dist_dir.resolve()

    app.mount(
        "/assets",
        StaticFiles(directory=dist_root / "assets", check_dir=False),
        name="assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        # API 命名空间永不回落 HTML：前端 fetch 拿到 200+HTML 会抛 SyntaxError，
        # 且契约 §3 的 NOT_FOUND 在 API 路径上永远拿不到。
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse(
                status_code=404,
                content=error_body("unknown", "NOT_FOUND", "接口不存在。", False),
            )

        # 目录穿越防护：规范化后必须仍落在 dist 根目录内。
        candidate = (dist_root / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(dist_root):
            return FileResponse(candidate)
        return FileResponse(dist_root / "index.html")

    logger.info("前端静态资源已挂载：dist=%s（单端口同源部署）", dist_root)


if _DIST_DIR.is_dir() and (_DIST_DIR / "index.html").is_file():
    mount_spa(app, _DIST_DIR)
else:
    _problem = dist_problem(_DIST_DIR)
    logger.warning(
        "%s。当前服务**只提供 /api**（/api/health 会回 ok），/ 与 /report 是 404。"
        "要跑单端口演示：`cd frontend && npm run build` 后重启后端；"
        "只联调前端：用 Vite 开发服务器（5173）。dist=%s",
        _problem,
        _DIST_DIR,
    )
