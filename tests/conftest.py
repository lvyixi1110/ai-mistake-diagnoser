"""测试环境隔离：使用独立 sqlite 文件并强制假数据模式，避免污染本地数据。"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("FAKE_MODE", "true")
os.environ.setdefault("DATABASE_URL", "sqlite:///./.pytest-data/test.db")

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
