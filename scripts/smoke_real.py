"""真实模型冒烟：脱离 Web 服务，直接走 `ai/` 包调一次真实模型。

用途
----
验证「配好密钥后，真实 CoT + RAG 诊断链路确实能跑通」，是 M2 收尾时
「真实模型基线」那一步的一键自检脚本。**与 pytest 里的 FakeClient 不同，
这里真的会发请求、真的会产生 token 费用**（一次约几分钱到一毛钱）。

前置
----
在 `backend/.env` 建 `.env`（或直接 export 环境变量），三个变量必填：

    LLM_API_KEY=sk-xxx            # ← 【待 AI 负责人填】真实密钥，空着会在这里直接报错退出
    LLM_BASE_URL=https://api.deepseek.com/v1   # 或豆包 / 通义等 OpenAI 兼容端点
    LLM_MODEL=deepseek-chat       # 与评测基线保持一致，见 Issue #10 决策

可选：
    LLM_JSON_MODE=true            # 端点不认 response_format 时设 false
    LLM_TIMEOUT_SECONDS=30

运行
----
    python scripts/smoke_real.py

脚本会自动读 `backend/.env`（README 约定位置，兜底到仓库根 `.env`），所以只要配好，
一行命令即可。也可以 `--question` / `--answer` 传入自定义题，方便多试几题，
`--save out.json` 把本次诊断结果落盘，便于留档。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

# 让 `import ai` 与 `import app` 都能找到（脚本在 scripts/ 下，包在仓库根）
_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

try:
    from ai import LLMClient, run  # noqa: E402
    from ai.errors import AIError  # noqa: E402
except ImportError as exc:  # 最常见是缺 httpx（ai/client.py 运行时依赖）
    print(f"❌ 缺少依赖，无法加载 ai/ 包：{exc}")
    print("   请先安装后端运行时依赖：pip install -r backend/requirements.txt")
    sys.exit(2)

# 用校准题 calib-01 作默认输入：学生求最值时漏掉左端点 f(-1)=6，
# 正确结论是「最大值 6、最小值 2」，学生只比较了端点 x=2 得「最大值 3」。
# 选它是因为它有明确的对错结论，能一眼看出模型判得对不对。
_DEFAULT_QUESTION = "求 $f(x)=x^2-2x+3$ 在区间 $[-1,2]$ 上的最大值与最小值。"
_DEFAULT_ANSWER = (
    "对称轴为 $x=1$，开口向上，所以 $f(1)=2$ 是最小值；"
    "再算 $f(2)=4-4+3=3$，所以最大值是 3，最小值是 2。"
)


# 按 README/.env.example 约定优先读 backend/.env，根目录 .env 作兼容兜底。
_ENV_CANDIDATES = (_ROOT / "backend" / ".env", _ROOT / ".env")


def _load_env() -> None:
    """读 backend/.env（README 约定位置），兜底到仓库根 .env，再兜底到环境变量。

    直接用 pydantic Settings 会依赖 backend 的配置模型，这里不引入 backend，
    而是手工解析 .env，保持脚本零依赖、可独立运行。
    """
    env_file = next((p for p in _ENV_CANDIDATES if p.exists()), None)
    if env_file is None:
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        # 容错 1：复制 shell 片段时常见的 `export LLM_API_KEY=...` 前缀
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if not key:
            continue
        # 容错 2：行内注释（`LLM_API_KEY=sk-xxx  # 我的 key`）
        value = value.split(" #", 1)[0].rstrip()
        # 容错 3：成对引号包裹的值（`LLM_API_KEY="sk-xxx"`）
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        # 放行全部 LLM_* 配置，不覆盖 shell 里已经 export 的值（命令行优先）
        if not key.startswith("LLM_"):
            continue
        if key not in os.environ:
            os.environ[key] = value


def _build_client() -> LLMClient:
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    base_url = os.environ.get("LLM_BASE_URL", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    timeout = float(os.environ.get("LLM_TIMEOUT_SECONDS", "30"))
    json_mode = os.environ.get("LLM_JSON_MODE", "true").strip().lower() not in {
        "false", "0", "no", "off",
    }
    thinking_disabled = os.environ.get("LLM_THINKING_DISABLED", "false").strip().lower() not in {
        "false", "0", "no", "off",
    }

    missing = []
    if not api_key:
        missing.append("LLM_API_KEY（真实密钥，待 AI 负责人填）")
    if not base_url:
        missing.append("LLM_BASE_URL（如 https://api.deepseek.com/v1）")
    if not model or model == "stub":
        missing.append("LLM_MODEL（如 deepseek-chat，见 Issue #10）")
    if missing:
        print("❌ 缺少配置，无法走真实链路：")
        for item in missing:
            print(f"   - {item}")
        print()
        print("请在 backend/.env 里填好这三个变量后重试，例如：")
        print("   LLM_API_KEY=sk-xxx")
        print("   LLM_BASE_URL=https://api.deepseek.com/v1")
        print("   LLM_MODEL=deepseek-chat")
        sys.exit(2)

    return LLMClient(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout=timeout,
        json_mode=json_mode,
        thinking_disabled=thinking_disabled,
    )


def _render(result) -> None:
    v = result.verdict
    print()
    print("=" * 56)
    print("诊断结果（真实模型产出）")
    print("=" * 56)

    if v["is_correct"]:
        print(f"判定：✅ 全对")
    else:
        print(f"判定：❌ 有错（首个出错步骤 = 第 {v['error_step_no']} 步）")
        print(f"错因：{v['error_type']}" + (
            f"（次因：{'、'.join(v['secondary_types'])}）" if v["secondary_types"] else ""
        ))
    print(f"结论：{v['summary']}")

    print(f"\n知识点（{len(result.knowledge_points)} 个）：")
    for p in result.knowledge_points:
        print(f"  - [{p['role']}] {p['code']} {p['name']}（conf={p['confidence']}）")

    print(f"\n步骤对照（{len(result.steps)} 步）：")
    for s in result.steps:
        mark = {"ok": "✓", "error": "✗", "uncertain": "?"}.get(s["status"], "?")
        print(f"  第{s['step_no']}步 {mark}：{s['student_step'][:40]}")
        if s["status"] == "error" and s.get("difference"):
            print(f"        ↳ 差异：{s['difference'][:60]}")

    print(f"\n相似题（{len(result.similar_questions)} 道）：")
    for q in result.similar_questions:
        print(f"  - [{q['difficulty']}] {q['text'][:40]}（{q['knowledge_point']}）")

    usage = result.usage or {}
    print(f"\n模型：{result.model}")
    print(f"提示词版本：{result.prompt_version}")
    print(f"RAG 命中：{result.rag_hit_count} 道")
    if usage:
        print(f"token 用量：{usage}")
    print("=" * 56)


def _save(path: str, *, question: str, answer: str, result) -> None:
    """把一次诊断结果落盘为 JSON，含题目/错解/判定，供留档或评测对比。"""
    payload = {
        "question": question,
        "student_answer": answer,
        "result": asdict(result),
    }
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n📝 结果已落盘：{out}")


def main() -> int:
    _load_env()

    parser = argparse.ArgumentParser(description="真实模型冒烟：走一次 ai/ 包诊断链路")
    parser.add_argument("--question", default=_DEFAULT_QUESTION)
    parser.add_argument("--answer", default=_DEFAULT_ANSWER)
    parser.add_argument("--similar-count", type=int, default=3)
    parser.add_argument(
        "--save",
        default=None,
        metavar="PATH",
        help="把本次诊断结果（含题目/错解/判定）落盘为 JSON，便于留档",
    )
    args = parser.parse_args()

    print("正在调用真实模型（会消耗少量 token）……")
    print(f"题目：{args.question}")
    print(f"错解：{args.answer[:50]}{'…' if len(args.answer) > 50 else ''}")

    started = time.perf_counter()
    # 注意：_build_client 内部对缺配置直接 sys.exit(2)，不会走到这里抛异常。
    client = _build_client()

    try:
        result = run(
            question=args.question,
            answer=args.answer,
            subject="math",
            similar_count=args.similar_count,
            need_similar=True,
            client=client,
        )
    except AIError as exc:
        elapsed = time.perf_counter() - started
        print()
        print(f"❌ 真实链路失败（{elapsed:.1f}s）：{type(exc).__name__} / {exc.code}")
        print(f"   {exc}")
        print()
        print("常见原因对照：")
        print("   LLM_TIMEOUT    → 模型响应太慢，检查 LLM_TIMEOUT_SECONDS 或网络")
        print("   RATE_LIMITED   → 额度用尽或限流，检查账户余额")
        print("   LLM_ERROR      → 鉴权失败或端点错误，检查 key / LLM_BASE_URL")
        print("   LLMFormatError → 模型返回不合约定，检查 LLM_JSON_MODE 或提示词")
        return 1

    elapsed = time.perf_counter() - started
    print(f"\n耗时 {elapsed:.1f}s")
    _render(result)

    if args.save:
        _save(args.save, question=args.question, answer=args.answer, result=result)

    print("\n✅ 真实链路跑通，基线验证成功。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
