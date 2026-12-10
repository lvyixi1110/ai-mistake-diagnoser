"""配置：环境变量优先，缺省值保证「零配置可启动」。

存储统一走 SQLite（单个文件 `data/app.db`，标准库 `sqlite3` 即可，无需安装
任何数据库服务）；未配置 LLM_API_KEY 时自动进入假数据模式，直接返回契约中的
示例响应，使前端不必等待 AI 侧完成即可开发。
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from ai.prompts import PROMPT_VERSION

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
    # reasoning 模型默认关思考链，把 token 配额留给 JSON；需要思考链的端点设 false
    # 默认 False：不注入 thinking 参数，保持对任意 OpenAI 兼容端点的兼容性。
    llm_thinking_disabled: bool = False
    # 与真实链路共用同一个版本号，避免 health / 演示数据落后于提示词文件
    prompt_version: str = PROMPT_VERSION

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
        """从 sqlite:///... 连接串里取出文件路径。

        非 SQLite 连接串一律报错，**不回落到 `:memory:`**。

        回落一次的真实后果（实测过）：队友本地的 `.env` 还是早期那份
        `DATABASE_URL=mssql+pyodbc://localhost/aimd?...`，切到 SQLite 之后
        `sqlite_path` 变成 `:memory:` → `init_db()` 在一条连接里建完表、连接一关
        表就没了 → `/api/health` 依旧返回 200 `status: ok`，而 `/api/diagnose`
        直接 500 `sqlite3.OperationalError: no such table: diagnoses`，
        错误信息里没有一个字指向 `.env`。宁可启动就崩，也不要这种「看起来健康」的失败。
        """
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            if self.database_url.startswith("sqlite://"):
                # 只写了两条斜杠，多为手误
                raise ValueError(
                    "DATABASE_URL 的 SQLite 写法需要三条斜杠："
                    f"{self.database_url!r} → 应为 sqlite:///./data/app.db"
                )
            raise ValueError(
                "当前版本只支持 SQLite 存储（SQL Server 支持已移除）。"
                f"检测到 DATABASE_URL={self.database_url!r}，"
                "请改为 sqlite:///./data/app.db —— 如果你本地 .env 是早期版本复制来的，"
                "沿用旧连接串会让服务启动即失败，这是有意的。"
            )
        path = self.database_url[len(prefix):]
        if not path:
            raise ValueError(
                "DATABASE_URL 缺少 SQLite 文件路径。正确写法形如 "
                "sqlite:///./data/app.db（sqlite:// 之后是三条斜杠 + 相对路径）"
            )
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
