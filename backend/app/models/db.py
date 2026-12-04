"""数据访问层：默认 SQL Server，保留 SQLite 供单测使用。

为什么保留两套方言：
- 团队开发与演示统一用 SQL Server（这是该课程项目的既定要求）；
- 单元测试与 CI 用 SQLite，做到「不装数据库也能跑 pytest」，
  避免每个新成员（以及未来的 CI runner）都先配一遍 SQL Server。

两套方言的差异集中在 DDL 与分页语法，业务查询保持同一份 SQL。
"""

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator

from app.core.config import get_settings

_lock = threading.Lock()

# ---------- DDL ----------

_SQLITE_DDL = [
    """CREATE TABLE IF NOT EXISTS diagnoses (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        diagnosis_id  TEXT    NOT NULL UNIQUE,
        request_id    TEXT    NOT NULL,
        question_text TEXT    NOT NULL,
        answer_text   TEXT    NOT NULL,
        is_correct    INTEGER NOT NULL,
        error_step_no INTEGER,
        error_type    TEXT,
        summary       TEXT    NOT NULL,
        payload_json  TEXT    NOT NULL,
        created_at    TEXT    NOT NULL,
        deleted_at    TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_diagnoses_created ON diagnoses(created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_diagnoses_request ON diagnoses(request_id)",
]

_MSSQL_DDL = [
    """IF OBJECT_ID('diagnoses', 'U') IS NULL
    CREATE TABLE diagnoses (
        id            INT IDENTITY(1,1) PRIMARY KEY,
        diagnosis_id  NVARCHAR(40)  NOT NULL UNIQUE,
        request_id    NVARCHAR(64)  NOT NULL,
        question_text NVARCHAR(MAX) NOT NULL,
        answer_text   NVARCHAR(MAX) NOT NULL,
        is_correct    BIT           NOT NULL,
        error_step_no INT           NULL,
        error_type    NVARCHAR(32)  NULL,
        summary       NVARCHAR(500) NOT NULL,
        payload_json  NVARCHAR(MAX) NOT NULL,
        created_at    NVARCHAR(32)  NOT NULL,
        deleted_at    NVARCHAR(32)  NULL
    )""",
    """IF NOT EXISTS (SELECT 1 FROM sys.indexes
        WHERE name = 'idx_diagnoses_created' AND object_id = OBJECT_ID('diagnoses'))
    CREATE INDEX idx_diagnoses_created ON diagnoses(created_at DESC)""",
    """IF NOT EXISTS (SELECT 1 FROM sys.indexes
        WHERE name = 'idx_diagnoses_request' AND object_id = OBJECT_ID('diagnoses'))
    CREATE INDEX idx_diagnoses_request ON diagnoses(request_id)""",
]


# ---------- 连接 ----------

def _mssql_connect_string(database: str) -> str:
    c = get_settings().mssql_config()
    parts = [
        "DRIVER={%s}" % c["driver"],
        "SERVER=%s" % c["server"],
        "DATABASE=%s" % database,
    ]
    if c["trusted"]:
        # 注意：SERVER 必须写 localhost / . ，写 127.0.0.1 会因 SPN 缺失导致
        # SSPI 上下文创建失败（"为验证提供的消息顺序不对"）。
        parts.append("Trusted_Connection=yes")
    else:
        parts.append("UID=%s" % c["username"])
        parts.append("PWD=%s" % c["password"])
    parts.append("Encrypt=%s" % c["encrypt"])
    if c["trust_server_certificate"]:
        parts.append("TrustServerCertificate=yes")
    return ";".join(parts)


def _load_pyodbc():
    """按需加载 SQL Server 驱动，并在缺失时给出可执行的修复建议。

    pyodbc 不是核心依赖：单测与 CI 都走 SQLite，不需要它。
    因此缺驱动时报「装什么」比抛一句 ModuleNotFoundError 有用得多。
    """
    try:
        import pyodbc
    except ImportError as exc:
        raise RuntimeError(
            "DATABASE_URL 指向 SQL Server，但当前环境没有 pyodbc。"
            "请执行：pip install -r backend/requirements-mssql.txt"
        ) from exc
    return pyodbc


@contextmanager
def connect(database: str | None = None) -> Iterator[Any]:
    settings = get_settings()
    if settings.db_backend == "sqlite":
        path = settings.sqlite_path
        if path != ":memory:":
            parent = os.path.dirname(os.path.abspath(path))
            if parent:
                os.makedirs(parent, exist_ok=True)
        conn = sqlite3.connect(path, timeout=10)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
        return

    pyodbc = _load_pyodbc()

    target = database or settings.mssql_config()["database"]
    conn = pyodbc.connect(_mssql_connect_string(target), timeout=10)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _ensure_database() -> None:
    """SQL Server 上库不存在时自动建库，省掉手工 CREATE DATABASE。"""
    settings = get_settings()
    # 先判后端再加载驱动：加载放在这份判断之前，会让「只想跑 SQLite 单测」
    # 的机器（以及没装 unixodbc 的 Linux CI）在 import 阶段就崩掉。
    if settings.db_backend != "mssql":
        return

    pyodbc = _load_pyodbc()

    name = settings.mssql_config()["database"]
    conn = pyodbc.connect(_mssql_connect_string("master"), timeout=10, autocommit=True)
    try:
        cur = conn.cursor()
        exists = cur.execute("SELECT DB_ID(?)", (name,)).fetchval()
        if exists is None:
            # 库名来自配置而非用户输入，且已限定为标识符
            safe = name.replace("]", "]]")
            cur.execute("CREATE DATABASE [%s]" % safe)
    finally:
        conn.close()


def init_db() -> None:
    _ensure_database()
    ddl = _SQLITE_DDL if get_settings().db_backend == "sqlite" else _MSSQL_DDL
    with _lock, connect() as conn:
        cur = conn.cursor()
        for statement in ddl:
            cur.execute(statement)


def _limit_one(prefix: str) -> str:
    """同一份查询在两种方言下的写法差异。"""
    if get_settings().db_backend == "sqlite":
        return prefix + " LIMIT 1"
    return prefix.replace("SELECT ", "SELECT TOP 1 ", 1)


def _scalar(cur, sql: str, params: tuple = ()) -> Any:
    """取单值。sqlite3 没有 fetchval，统一用 fetchone 兼容两种驱动。"""
    row = cur.execute(sql, params).fetchone()
    return row[0] if row else None


# ---------- 业务查询 ----------

def save_diagnosis(payload: dict[str, Any], question_text: str, answer_text: str) -> None:
    verdict = payload["verdict"]
    params = (
        payload["diagnosis_id"],
        payload["request_id"],
        question_text,
        answer_text,
        bool(verdict["is_correct"]),
        verdict.get("error_step_no"),
        verdict.get("error_type"),
        verdict["summary"],
        json.dumps(payload, ensure_ascii=False),
        payload["meta"]["created_at"],
    )
    with _lock, connect() as conn:
        conn.cursor().execute(
            """INSERT INTO diagnoses
               (diagnosis_id, request_id, question_text, answer_text, is_correct,
                error_step_no, error_type, summary, payload_json, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            params,
        )


def find_by_request_id(request_id: str, ttl_seconds: int) -> dict[str, Any] | None:
    """幂等：同一 request_id 在 TTL 内返回既有结果（契约 §1）。"""
    since = (datetime.now() - timedelta(seconds=ttl_seconds)).astimezone().isoformat(
        timespec="seconds"
    )
    sql = _limit_one(
        """SELECT payload_json FROM diagnoses
           WHERE request_id = ? AND deleted_at IS NULL AND created_at >= ?
           ORDER BY id DESC"""
    )
    with connect() as conn:
        row = conn.cursor().execute(sql, (request_id, since)).fetchone()
    return json.loads(row[0]) if row else None


def list_diagnoses(page: int, page_size: int) -> tuple[list[dict[str, Any]], int]:
    offset = (page - 1) * page_size
    backend = get_settings().db_backend
    if backend == "sqlite":
        page_sql = """SELECT diagnosis_id, question_text, error_type, is_correct, summary, created_at
                      FROM diagnoses WHERE deleted_at IS NULL
                      ORDER BY id DESC LIMIT ? OFFSET ?"""
        page_params = (page_size, offset)
    else:
        page_sql = """SELECT diagnosis_id, question_text, error_type, is_correct, summary, created_at
                      FROM diagnoses WHERE deleted_at IS NULL
                      ORDER BY id DESC OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"""
        page_params = (offset, page_size)

    with connect() as conn:
        cur = conn.cursor()
        total = _scalar(
            cur, "SELECT COUNT(*) FROM diagnoses WHERE deleted_at IS NULL"
        )
        rows = cur.execute(page_sql, page_params).fetchall()

    items = [
        {
            "diagnosis_id": r[0],
            "question_preview": (r[1] or "")[:80],
            "error_type": r[2],
            "is_correct": bool(r[3]),
            "summary": r[4],
            "created_at": r[5],
        }
        for r in rows
    ]
    return items, int(total or 0)


def get_diagnosis(diagnosis_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.cursor().execute(
            "SELECT payload_json FROM diagnoses WHERE diagnosis_id = ? AND deleted_at IS NULL",
            (diagnosis_id,),
        ).fetchone()
    return json.loads(row[0]) if row else None


def soft_delete(diagnosis_id: str) -> bool:
    with _lock, connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE diagnoses SET deleted_at = ? WHERE diagnosis_id = ? AND deleted_at IS NULL",
            (
                datetime.now().astimezone().isoformat(timespec="seconds"),
                diagnosis_id,
            ),
        )
        return cur.rowcount > 0


def summary() -> dict[str, Any]:
    with connect() as conn:
        cur = conn.cursor()
        total = _scalar(
            cur, "SELECT COUNT(*) FROM diagnoses WHERE deleted_at IS NULL"
        )
        rows = cur.execute(
            """SELECT error_type, COUNT(*) FROM diagnoses
               WHERE deleted_at IS NULL AND error_type IS NOT NULL
               GROUP BY error_type ORDER BY COUNT(*) DESC"""
        ).fetchall()
        payloads = cur.execute(
            "SELECT payload_json FROM diagnoses WHERE deleted_at IS NULL"
        ).fetchall()

    kp_counter: dict[str, int] = {}
    for (raw,) in payloads:
        for kp in json.loads(raw).get("knowledge_points", []):
            kp_counter[kp["name"]] = kp_counter.get(kp["name"], 0) + 1

    return {
        "total": int(total or 0),
        "error_type_distribution": {r[0]: int(r[1]) for r in rows},
        "top_knowledge_points": [
            {"name": k, "count": v}
            for k, v in sorted(kp_counter.items(), key=lambda kv: -kv[1])[:5]
        ],
    }
