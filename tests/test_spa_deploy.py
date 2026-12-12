"""同源部署（N1）的 SPA fallback 行为测试。

这些用例用 tmp_path 造一个假 dist，直接测 mount_spa 挂载后的路由行为，
锁住三条此前 CI 覆盖不到、只能人肉验的约定：

1. 子路由（/history、/report、/history/:id）回落到 index.html，返回 200 HTML
2. /api/* 未知路径回落 404 NOT_FOUND JSON，绝不回落 HTML
3. .. 目录穿越逃不出 dist 根目录（防泄露 .env / app.db）
4. dist 不完整（缺 assets）时跳过挂载、不崩溃

背景：dist/ 在 .gitignore 里，CI 永远没有 frontend/dist，
main.py 里 if _DIST_DIR.is_dir() 恒 False，那段挂载代码在 CI 一行都不执行。
所以必须用假 dist 单独测，否则「N1 修好了」没有任何自动化证据。
"""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# 复用 conftest 的环境隔离：强制假数据模式 + 独立 sqlite
os.environ.setdefault("FAKE_MODE", "true")
os.environ.setdefault(
    "DATABASE_URL", f"sqlite:///{(ROOT / '.pytest-data' / 'spa-test.db').as_posix()}"
)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import mount_spa  # noqa: E402


def _make_dist(tmp_path: Path) -> Path:
    """造一个最小可用的假 dist：index.html + assets/app.js。"""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body><div id='app'></div></body></html>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
    return dist


def _app_with_spa(dist: Path) -> FastAPI:
    app = FastAPI()
    mount_spa(app, dist)
    return app


def test_subroute_falls_back_to_index(tmp_path):
    dist = _make_dist(tmp_path)
    client = TestClient(_app_with_spa(dist))

    for path in ("/history", "/report", "/history/dg_abc123"):
        r = client.get(path)
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]
        assert "<div id='app'>" in r.text


def test_root_serves_index(tmp_path):
    dist = _make_dist(tmp_path)
    client = TestClient(_app_with_spa(dist))
    r = client.get("/")
    assert r.status_code == 200
    assert "<div id='app'>" in r.text


def test_assets_served_as_static(tmp_path):
    dist = _make_dist(tmp_path)
    client = TestClient(_app_with_spa(dist))
    r = client.get("/assets/app.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]


def test_api_unknown_path_returns_json_404_not_html(tmp_path):
    """/api 前缀的未知路径必须返回 404 JSON，不能回落到 index.html（HTML 200）。"""
    dist = _make_dist(tmp_path)
    client = TestClient(_app_with_spa(dist))

    r = client.get("/api/foo")
    assert r.status_code == 404
    assert "application/json" in r.headers["content-type"]
    body = r.json()
    assert body["error"]["code"] == "NOT_FOUND"

    # 更深层 /api/x/y 同理
    r2 = client.get("/api/nonexistent/deep")
    assert r2.status_code == 404
    assert r2.json()["error"]["code"] == "NOT_FOUND"


def test_path_traversal_cannot_escape_dist(tmp_path):
    """../ 目录穿越必须被拦下：不能借此读到 dist 之外的文件。"""
    dist = _make_dist(tmp_path)
    # 在 dist 之外放一个「敏感文件」，模拟 backend/.env 或 data/app.db
    secret = tmp_path / "secret.txt"
    secret.write_text("LLM_API_KEY=should-not-leak", encoding="utf-8")

    client = TestClient(_app_with_spa(dist))

    # 编码后的 ../ 绕过浏览器规范化
    r = client.get("/%2e%2e/secret.txt")
    # 无论返回什么，都不能是 secret.txt 的内容
    assert "should-not-leak" not in r.text

    # 纯 ../ 形式
    r2 = client.get("/../secret.txt")
    assert "should-not-leak" not in r2.text


def test_missing_assets_skips_mount(tmp_path):
    """dist 缺 assets 目录时，mount_spa 应跳过挂载而非抛异常。"""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<div id='app'></div>", encoding="utf-8")
    # 没有 assets 子目录

    app = FastAPI()
    mount_spa(app, dist)  # 不应抛异常
    client = TestClient(app)
    # 未挂载任何路由，访问根路径应 404（而非崩溃或回落）
    r = client.get("/history")
    assert r.status_code == 404
