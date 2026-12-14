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


# ---------- #86：干净 clone 起服务时的「静默 404」告警 ----------
# 干净的 clone 里没有 frontend/dist（在 .gitignore 里），起后端后 /api/health 回 ok，
# 但 / 与 /report 是 404 —— 人会当成「后端没起 / 端口错」排查。所以跳过挂载必须
# 打 WARNING 且带明确的下一步命令，不能只是一行 INFO。


def test_dist_problem_describes_three_states(tmp_path):
    """dist_problem 要能区分「没构建」「构建不完整」「可用」三种状态。"""
    from app.main import dist_problem

    missing = tmp_path / "nope"
    assert "不存在" in (dist_problem(missing) or ""), "目录不存在应说「不存在」"

    stale = tmp_path / "half"
    stale.mkdir()
    assert "不完整" in (dist_problem(stale) or ""), "缺 index.html 应说「不完整」"

    ok = _make_dist(tmp_path)
    assert dist_problem(ok) is None, "完整产物不应报问题"


def test_missing_dist_warns_loudly(tmp_path, caplog):
    """dist 不存在时：WARNING + 告诉人 `npm run build`，并且不挂载（/ 仍是 404）。"""
    import logging

    app = FastAPI()
    with caplog.at_level(logging.WARNING, logger="app.main"):
        mount_spa(app, tmp_path / "no-dist-here")

    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "未找到前端构建产物" in text
    assert "npm run build" in text, "告警必须给出下一步命令，否则等于没说"
    assert "404" in text, "要说清症状，否则人还是会去查后端和端口"

    assert TestClient(app).get("/").status_code == 404


def test_incomplete_dist_warns_about_rebuild(tmp_path, caplog):
    """dist 存在但缺 index.html：告警要说「不完整」，而不是笼统的「没找到」。"""
    import logging

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    # 故意不写 index.html

    app = FastAPI()
    with caplog.at_level(logging.WARNING, logger="app.main"):
        mount_spa(app, dist)

    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "不完整" in text
    assert "index.html" in text

