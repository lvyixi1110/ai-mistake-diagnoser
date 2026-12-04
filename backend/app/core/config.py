"""配置：环境变量优先，缺省值保证「零配置可启动」。

未配置 LLM_API_KEY 时自动进入假数据模式，直接返回契约中的示例响应，
使前端不必等待 AI 侧完成即可开发。
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 大模型
    llm_api_key: str = ""
    llm_model: str = "stub"
    llm_timeout_seconds: int = 30
    prompt_version: str = "v0.1.0"

    # 存储
    database_url: str = "sqlite:///./data/app.db"

    # 诊断结果幂等缓存（秒）
    idempotency_ttl_seconds: int = 600

    # 显式开关；不设时按 llm_api_key 是否为空自动推断
    fake_mode: bool | None = None

    @property
    def use_fake_data(self) -> bool:
        if self.fake_mode is not None:
            return self.fake_mode
        return not self.llm_api_key.strip()

    @property
    def sqlite_path(self) -> str:
        """从 DATABASE_URL 中取出 sqlite 文件路径。"""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            return self.database_url[len(prefix) :]
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
