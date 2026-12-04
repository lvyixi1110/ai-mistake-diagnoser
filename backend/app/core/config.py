"""配置：环境变量优先，缺省值保证「零配置可启动」。

存储统一走 SQLite（单个文件 `data/app.db`，标准库 `sqlite3` 即可，无需安装
任何数据库服务）；未配置 LLM_API_KEY 时自动进入假数据模式，直接返回契约中的
示例响应，使前端不必等待 AI 侧完成即可开发。
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = "sqlite:///./data/app.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 大模型：三个变量填上就切到真实链路，缺一个都会在请求时给出明确报错
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = "stub"
    llm_timeout_seconds: int = 30
    # 部分 OpenAI 兼容端点不认 response_format，关掉后由提示词约束 JSON
    llm_json_mode: bool = True
    prompt_version: str = "v0.2.0"

    # 存储：SQLite 文件路径，形如 sqlite:///./data/app.db
    database_url: str = DEFAULT_DATABASE_URL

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
        """从 sqlite:///... 连接串里取出文件路径。"""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            return self.database_url[len(prefix):]
        return ":memory:"


@lru_cache
def get_settings() -> Settings:
    return Settings()
