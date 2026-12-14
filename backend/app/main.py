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

from app import __version__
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
from app.services.diagnosis import PIPELINE_READY, close_llm_client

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

    # 退出时关掉复用的模型连接池（#99）：uvicorn 重新加载 / 停机时别把 socket 留在
    # TIME_WAIT 里，也别让 reload 反复攒连接。
    close_llm_client()


app = FastAPI(
    title="AI 错题·解题诊断器 API",
    version=__version__,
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

# 判定 dist 是否落后于源码时看这些文件（vite 入口、配置、锁文件都可能影响产物）
_FRONTEND_ENTRY_FILES = ("package.json", "vite.config.js", "index.html")
# 构建与拷贝常常落在同一秒，留 1s 容差避免误报
_STALE_TOLERANCE_SECONDS = 1.0


def _dist_stale_seconds(dist_dir: Path) -> float | None:
    """dist/index.html 比前端源码旧多少秒；不过期或无法判断时返回 None。"""
    try:
        built_at = (dist_dir / "index.html").stat().st_mtime
    except OSError:
        return None

    frontend = dist_dir.parent
    newest = 0.0
    candidates = [frontend / name for name in _FRONTEND_ENTRY_FILES]
    src = frontend / "src"
    if src.is_dir():
        candidates.extend(src.rglob("*"))
    for path in candidates:
        try:
            if path.is_file():
                newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue

    lag = newest - built_at
    return lag if lag > _STALE_TOLERANCE_SECONDS else None


def mount_spa(app: FastAPI, dist_dir: Path) -> None:
    """挂载 SPA 静态资源并注册 fallback 路由。

    约束：
    - 仅当 dist 目录及其 index.html、assets 子目录都存在时才挂载，否则直接跳过
      （开发期 dist 未构建 / 构建产物不完整时，退回 Vite 5173 联调，不阻塞启动）。
    - fallback 只处理**非 /api** 的路径；/api 前缀未知路径返回 404 NOT_FOUND，
      绝不回落 HTML（前端 fetch 拿到的必须是 JSON）。
    - 静态文件路径经 resolve + is_relative_to 校验，杜绝 .. 目录穿越
      （否则 /../../backend/.env 会泄露密钥、/../../data/app.db 会泄露错题记录）。

    dist 缺失或过期都用 WARNING 报出来（#86）：这两种情况下 /api/health 仍然
    ok，但 / 与 /report 会 404，演示机上极易误判成「后端没起、端口错」。
    """
    if not (dist_dir.is_dir() and (dist_dir / "index.html").is_file() and (dist_dir / "assets").is_dir()):
        logger.warning(
            "前端未构建：%s 缺 index.html 或 assets —— / 与 /report 会返回 404（/api 不受影响）。"
            "单端口演示前先执行 `cd frontend && npm run build`；开发期请用 Vite :5173 联调。",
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

    lag = _dist_stale_seconds(dist_dir)
    if lag is not None:
        logger.warning(
            "frontend/dist 可能过期：index.html 比前端源码旧约 %.0f 秒，"
            "页面可能是旧版本，演示前请重新 `cd frontend && npm run build`。dist=%s",
            lag,
            dist_root,
        )


# 统一走 mount_spa：它会自己判断完整性并给出可执行的告警（#86）。
# 之前这里先判断一次 is_dir、失败时另打一条 info，文案偏「开发期联调」，
# 单端口演示场景下看不出「页面会 404」这个后果。
mount_spa(app, _DIST_DIR)

