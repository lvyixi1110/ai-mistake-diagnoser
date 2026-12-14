#!/usr/bin/env python3
"""校验 README 里写死的数字与仓库实测是否一致（#101）。

为什么需要这个：同一类「代码变了、文档数字没跟着变」已经发生过四次——
用例数 94 → 95 → 107 → 108，每次都是评审或 rebase 时才被人肉抓到。
人肉抓的成本不高，但漏抓的代价很高：README 是交付时唯一会被照着做的文档，
数字对不上等于让验收者怀疑全部结论。

查什么
------
1. **用例数**（四处）：§9 目录树、§10 合计、§10 分项、§11 快照
2. **评测指标**（默认缓存，零模型调用）：错因 / 误报 / 漏报 / 对错 /
   知识点 primary（精确 / 含上位）/ Top-3 / 相似题 / 零覆盖 / UNMAPPED
3. **题库道数**

怎么取实测值
------------
- 用例数：`pytest --collect-only`（分项）+ `pytest`（passed / skipped）
- 指标、题库：`scripts/eval_kp_metrics.py`（一次跑全，0.3 秒，不调模型）

用法
----
    python scripts/check_doc_numbers.py            # 全查，有不一致则退出码 1
    python scripts/check_doc_numbers.py --only tests
    python scripts/check_doc_numbers.py --only metrics
    python scripts/check_doc_numbers.py -v         # 连通过项也逐条打印

不查什么：正文里的历史叙述（例如「当时是 58.54%」）——那些是证据，不该随现状改。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"


# ---------------------------------------------------------------- 实测值


def _run(args: list[str]) -> str:
    result = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise SystemExit(
            f"跑 {' '.join(args)} 失败（退出码 {result.returncode}）：\n"
            f"{result.stdout[-2000:]}\n{result.stderr[-2000:]}"
        )
    return result.stdout


def collect_per_file() -> tuple[dict[str, int], int]:
    """每个测试文件多少个用例，以及合计。"""
    per_file: dict[str, int] = {}
    for line in _run(["-m", "pytest", "--collect-only", "-q", "-o", "addopts="]).splitlines():
        if "::" not in line:
            continue
        path = line.split("::", 1)[0].strip()
        if not path.startswith("tests/"):
            continue
        per_file[path] = per_file.get(path, 0) + 1
    return per_file, sum(per_file.values())


def run_tests() -> tuple[int, int]:
    """(passed, skipped)。为了让脚本自包含，这里再跑一遍；CI 里只有几秒。"""
    out = _run(["-m", "pytest", "-o", "addopts="])
    tail = out.strip().splitlines()[-1] if out.strip() else ""
    passed = int(m.group(1)) if (m := re.search(r"(\d+) passed", tail)) else 0
    skipped = int(m.group(1)) if (m := re.search(r"(\d+) skipped", tail)) else 0
    return passed, skipped


def eval_metrics() -> dict[str, str]:
    """从 eval_kp_metrics.py 的输出里取指标，返回 {标签: 要出现在 README 里的串}。"""
    out = _run(["scripts/eval_kp_metrics.py"])
    metrics: dict[str, str] = {}

    def grab(label: str, pattern: str, index: int = 0) -> None:
        m = re.search(pattern, out)
        if not m:
            raise SystemExit(f"eval_kp_metrics.py 的输出里找不到「{label}」（正则 {pattern}）")
        metrics[label] = m.group(index + 1)

    grab("错因一致率", r"错因: (\d+/\d+ = [\d.]+%)")
    grab("误报率", r"全对误报: (\d+/\d+ = [\d.]+%)")
    grab("漏报", r"漏报: (\d+/\d+)")
    grab("对错准确率", r"对错: (\d+/\d+ = [\d.]+%)")
    grab("primary 精确", r"primary 精确: (\d+/\d+ = [\d.]+%)")
    grab("primary 含上位", r"含上位: (\d+/\d+ = [\d.]+%)")
    grab("Top-3 精确", r"Top-3 精确: (\d+/\d+ = [\d.]+%)")
    grab("相似题平均", r"相似题: 平均 ([\d.]+) 道")
    grab("满 3 道", r"满 3 道 (\d+/\d+)")
    # 零覆盖那行输出的是「零覆盖 0 []」「零覆盖 2 [id...]」，分母要自己拼
    grab("零覆盖数", r"零覆盖 (\d+) \[")
    grab("题数", r"分母 (\d+)")
    grab("UNMAPPED", r"UNMAPPED / 空知识点: (\d+/\d+)")
    grab("题库道数", r"题库 (\d+) 道")
    return metrics


# ---------------------------------------------------------------- README 解析


def read_readme() -> list[tuple[int, str]]:
    lines = README.read_text(encoding="utf-8").splitlines()
    return list(enumerate(lines, start=1))


def check_tests(lines: list[tuple[int, str]], per_file: dict[str, int], total: int,
                passed: int, skipped: int) -> list[str]:
    problems: list[str] = []

    if passed + skipped != total:
        problems.append(
            f"⚠️ 实测自相矛盾：collect {total} 条，但跑出 {passed} passed + {skipped} skipped "
            f"= {passed + skipped} 条（多半是有用例被 skip 掉且没计入 collect）"
        )

    # 1. §9 目录树
    tree_hit = False
    for no, line in lines:
        if m := re.search(r"tests/\s+#\s*单元测试与用例（(\d+) 个）", line):
            tree_hit = True
            if int(m.group(1)) != total:
                problems.append(f"README:{no} 目录树写 {m.group(1)} 个用例，实测 {total}")
    if not tree_hit:
        problems.append("README 里找不到「tests/ # 单元测试与用例（N 个）」这一行")

    # 2. §10 合计 + 分项（同一行）
    total_hit = False
    for no, line in lines:
        m = re.search(r"共 \*\*(\d+) 个用例（(\d+) passed / (\d+) skipped）\*\*", line)
        if not m:
            continue
        total_hit = True
        if int(m.group(1)) != total or int(m.group(2)) != passed or int(m.group(3)) != skipped:
            problems.append(
                f"README:{no} 合计写 {m.group(1)} 个（{m.group(2)} passed / {m.group(3)} skipped），"
                f"实测 {total} 个（{passed} passed / {skipped} skipped）"
            )
        listed = dict(re.findall(r"`(tests/[\w.]+)`\s*(\d+)", line))
        listed_counts: dict[str, int] = {}
        for name, count in re.findall(r"`([\w.]+)`\s+(\d+)(?:、|。|$)", line):
            key = next((f for f in per_file if f.endswith(f"{name}.py")), None)
            if key:
                listed_counts[key] = int(count)
        missing = set(per_file) - set(listed_counts)
        extra = set(listed_counts) - set(per_file)
        if missing:
            problems.append(f"README:{no} 分项漏了：{sorted(missing)}")
        if extra:
            problems.append(f"README:{no} 分项多了（文件已不存在）：{sorted(extra)}")
        for key, count in sorted(listed_counts.items()):
            if key in per_file and count != per_file[key]:
                problems.append(f"README:{no} 分项 {key} 写 {count}，实测 {per_file[key]}")
        if listed and not listed_counts:
            problems.append(f"README:{no} 分项表存在但一个文件都没解析出来（格式变了？）")
        # 分项相加必须等于合计——漏改一项时靠这条兜住
        if listed_counts and sum(listed_counts.values()) != int(m.group(1)):
            problems.append(
                f"README:{no} 分项相加 {sum(listed_counts.values())} ≠ 合计 {m.group(1)}"
            )
    if not total_hit:
        problems.append("README 里找不到「共 **N 个用例（P passed / S skipped）**」这一行")

    # 3. §11 快照
    snap_hit = False
    for no, line in lines:
        m = re.search(r"(\d+) 个用例全绿（(\d+) passed / (\d+) skipped）", line)
        if not m:
            continue
        snap_hit = True
        if (int(m.group(1)), int(m.group(2)), int(m.group(3))) != (total, passed, skipped):
            problems.append(
                f"README:{no} 快照写 {m.group(1)} 个全绿（{m.group(2)} passed / {m.group(3)} skipped），"
                f"实测 {total} 个（{passed} passed / {skipped} skipped）"
            )
    if not snap_hit:
        problems.append("README 里找不到「N 个用例全绿（P passed / S skipped）」这一行")

    return problems


def check_metrics(lines: list[tuple[int, str]], metrics: dict[str, str]) -> list[str]:
    text = "\n".join(line for _, line in lines)
    problems: list[str] = []

    # 指标串：README 里必须出现同一份数值
    for label in (
        "错因一致率", "误报率", "对错准确率",
        "primary 精确", "primary 含上位", "Top-3 精确",
        "相似题平均", "UNMAPPED",
    ):
        if metrics[label] not in text:
            problems.append(f"README 里没有「{metrics[label]}」（实测 {label}），数字已漂移")

    # 这两项要带上下文匹配：单看「50/50」在别处也会出现，松了会漏
    for expected in (
        f"满 3 道 {metrics['满 3 道']}",
        f"零覆盖 {metrics['零覆盖数']}/{metrics['题数']}",
    ):
        if expected not in text:
            problems.append(f"README 里没有「{expected}」，数字已漂移")

    # 漏报：README 写成「漏报 1/41」，没有百分比，单独匹配
    if f"漏报 {metrics['漏报']}" not in text:
        problems.append(f"README 里没有「漏报 {metrics['漏报']}」，数字已漂移")

    # 题库道数：允许写成「题库 57 道」「题库补至 57 道」，但数字必须一致
    found = {
        int(m.group(1))
        for line in text.splitlines()
        for near in re.findall(r"题库[^，。；\n]{0,10}?(\d+) 道", line)
        for m in [re.match(r"(\d+)", near)]
        if m
    }
    for value in sorted(found):
        if value != int(metrics["题库道数"]):
            problems.append(f"README 写「题库 {value} 道」，实测 {metrics['题库道数']} 道")
    if not found:
        problems.append("README 里找不到「题库 N 道」")

    # 基线那一行是唯一会被人整段引用的声明，四项必须齐
    baseline = [line for _, line in lines if "真实基线" in line]
    if not baseline:
        problems.append("README 里找不到「真实基线」那一行")
    else:
        for label in ("错因一致率", "误报率", "对错准确率"):
            if metrics[label] not in baseline[0]:
                problems.append(
                    f"基线那一行没写「{metrics[label]}」（实测 {label}），数字已漂移"
                )

    # 所有「a/b = p%」的算术自洽：32/41 写成 73.17% 这种单纯抄错也会被这条抓住
    # 只比数值不比写法——README 里「50/50 = 100%」与「= 100.00%」都算对。
    for no, line in lines:
        for num, den, pct in re.findall(r"(\d+)/(\d+) = ([\d.]+)%", line):
            if int(den) == 0:
                continue
            expected = int(num) / int(den) * 100
            if abs(round(expected, 2) - float(pct)) > 0.005:
                problems.append(
                    f"README:{no} 「{num}/{den} = {pct}%」算不平，应为 {expected:.2f}%"
                )

    return problems


# ---------------------------------------------------------------- 入口


def main() -> int:
    parser = argparse.ArgumentParser(description="校验 README 数字与实测一致（#101）")
    parser.add_argument("--only", choices=["tests", "metrics"], help="只查其中一组")
    parser.add_argument("-v", "--verbose", action="store_true", help="连通过项也打印")
    args = parser.parse_args()

    lines = read_readme()
    problems: list[str] = []
    summary: list[str] = []

    if args.only in (None, "tests"):
        per_file, total = collect_per_file()
        passed, skipped = run_tests()
        problems += check_tests(lines, per_file, total, passed, skipped)
        summary.append(
            f"用例数：实测 {total}（{passed} passed / {skipped} skipped），"
            f"{len(per_file)} 个文件"
        )

    if args.only in (None, "metrics"):
        metrics = eval_metrics()
        problems += check_metrics(lines, metrics)
        summary.append(
            f"评测：错因 {metrics['错因一致率']}、对错 {metrics['对错准确率']}、"
            f"题库 {metrics['题库道数']} 道"
        )

    for line in summary:
        print(line)

    if problems:
        print(f"\n发现 {len(problems)} 处不一致：")
        for problem in problems:
            print(f"  ❌ {problem}")
        print("\n数字以实测为准。改 README 的那一行，别改这里的期望值。")
        return 1

    print("\n✅ README 的数字与实测一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
