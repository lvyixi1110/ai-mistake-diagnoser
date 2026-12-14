from fastapi import APIRouter

from app import __version__
from app.core.config import get_settings
from app.services.diagnosis import PIPELINE_READY

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    settings = get_settings()
    # 三个字段合起来才能判断服务处在哪个状态：
    #   fake_mode=true                        → 此刻返回演示数据（没配密钥，或显式 FAKE_MODE=true）
    #   fake_mode=false + pipeline_ready=false → 配了密钥但真链路没接，/api/diagnose 返回 501
    #   fake_mode=false + pipeline_ready=true  → 真实链路
    #
    # fake_mode 只回答「此刻会不会返回演示数据」，必须与 /api/diagnose 响应里的
    # meta.fake_mode 一致——两处说法不一致时，人会先信 health。
    # 不要再写成 `use_fake_data and not PIPELINE_READY`：PIPELINE_READY 是常量 True 之后
    # 这个表达式恒为 False，于是没配密钥的机器 health 说「不是假数据」，
    # 而 diagnose 返回的恰恰是演示数据。
    return {
        "status": "ok",
        # 交付版本号：验版本不用开 /docs，一条 curl 就够（#97）
        "version": __version__,
        "pipeline_ready": PIPELINE_READY,
        "fake_mode": settings.use_fake_data,
        "model": settings.llm_model,
        "prompt_version": settings.prompt_version,
    }
