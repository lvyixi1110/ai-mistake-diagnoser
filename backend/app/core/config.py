"""配置：环境变量优先，缺省值保证「零配置可启动」。

存储默认走 SQL Server；未配置 LLM_API_KEY 时自动进入假数据模式，
直接返回契约中的示例响应，使前端不必等待 AI 侧完成即可开发。
"""

from functools import lru_cache
from urllib.parse import parse_qs, unquote, urlparse

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = (
    "mssql+pyodbc://localhost/aimd"
    "?driver=ODBC+Driver+18+for+SQL+Server"
    "&trusted_connection=yes"
    "&TrustServerCertificate=yes"
)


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

    # 存储：mssql+pyodbc://... 或 sqlite:///./data/app.db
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
    def db_backend(self) -> str:
        """`mssql` 或 `sqlite`，由 DATABASE_URL 的协议头决定。"""
        return "sqlite" if self.database_url.startswith("sqlite") else "mssql"

    @property
    def sqlite_path(self) -> str:
        prefix = "sqlite:///"
        return self.database_url[len(prefix) :] if self.database_url.startswith(prefix) else ":memory:"

    def mssql_config(self) -> dict:
        """把 SQLAlchemy 风格的 URL 拆成 pyodbc 所需参数。

        形如 mssql+pyodbc://user:pass@localhost:1433/aimd?driver=...&trusted_connection=yes
        未给用户名时使用 Windows 身份验证。
        """
        parsed = urlparse(self.database_url)
        query = {k.lower(): v[-1] for k, v in parse_qs(parsed.query).items()}

        server = parsed.hostname or "localhost"
        if parsed.port:
            server = f"{server},{parsed.port}"

        trusted = str(query.get("trusted_connection", "")).lower() in {"yes", "true", "1", "sspi"}

        return {
            "driver": unquote(query.get("driver", "ODBC Driver 18 for SQL Server")),
            "server": server,
            "database": (parsed.path or "/aimd").lstrip("/") or "aimd",
            "trusted": trusted,
            "username": unquote(parsed.username) if parsed.username else "",
            "password": unquote(parsed.password) if parsed.password else "",
            "encrypt": query.get("encrypt", "yes"),
            "trust_server_certificate": str(
                query.get("trustservercertificate", "yes")
            ).lower() in {"yes", "true", "1"},
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
