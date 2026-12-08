"""测试环境隔离：强制假数据模式与独立 sqlite，避免污染本地数据。

这里**必须覆盖**环境变量，不能沿用 `setdefault`。两条都是实际会踩到的：

1. 本机 `export FAKE_MODE=false`（或 IDE 运行配置里带着）时，`setdefault`
   不会覆盖 → 测试切到真实链路：配了 key 就真的调模型（花钱、慢、结果不稳定），
   没配 key 就是一片 501/500。而 CI 环境干净，于是这些现象只在本地出现，
   表现成「明明 CI 绿，我这儿跑不过」。
2. 本机按 README 配过 `DATABASE_URL`（写进 `.env`，或 shell 里 source 过）时，
   `setdefault` 同样不覆盖 → 测试直接写进开发库 `data/app.db`，
   本地错题本被测试数据污染，而且事后看不出是谁写进去的。

另外每次会话开始前清掉上次的 `test.db`：不清的话本地第二次运行带着上次的数据，
`/api/history/summary` 这类聚合断言会时红时绿，而 CI 每次都是干净 checkout，
永远看不到这个现象。
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

_TEST_DATA_DIR = ROOT / ".pytest-data"
_TEST_DATA_DIR.mkdir(exist_ok=True)
# 清库要赶在 app 启动之前：本文件先于测试模块被导入，位置刚好。
# （若将来用 xdist 并行跑，这里会互相删库，那时需要按 worker 分文件名。）
(_TEST_DATA_DIR / "test.db").unlink(missing_ok=True)

os.environ["FAKE_MODE"] = "true"
# 用绝对路径，免得「在哪个目录跑 pytest，库就建在哪里」
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_DATA_DIR / 'test.db').as_posix()}"

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
