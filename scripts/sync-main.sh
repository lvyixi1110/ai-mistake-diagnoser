#!/usr/bin/env bash
# 里程碑同步：把 main 快进到 dev，并在同步到的提交上打 tag。
#
# 用法：bash scripts/sync-main.sh v0.2.0-m2
#       bash scripts/sync-main.sh v0.2.0-m2 "M2 完成：真实诊断链路接通"
#
# 规则见 README 第 12 节「里程碑同步 main」：main 只在里程碑时跟上 dev
# （M2/M3/M4 收尾、演示前、交付前），平时落后是正常状态，进度以 dev 为准。
#
# 方向是 main ← dev。合进 dev 之后 dev 在前，说成「把 dev 快进到 main」
# 会让 dev 后退。

set -euo pipefail

if [ $# -lt 1 ]; then
  echo "用法：bash scripts/sync-main.sh <tag> [说明]" >&2
  echo "  例：bash scripts/sync-main.sh v0.2.0-m2 \"M2 完成：真实诊断链路接通\"" >&2
  exit 2
fi

TAG="$1"
NOTE="${2:-里程碑同步 $(date +%Y-%m-%d)}"

git fetch origin --prune

if ! git merge-base --is-ancestor origin/main origin/dev; then
  echo "✗ main 上有 dev 没有的提交，无法快进：" >&2
  git log --oneline origin/dev..origin/main | sed 's/^/    /' >&2
  echo "" >&2
  echo "  这些改动应该走 PR 合回 dev，再让 main 跟上。" >&2
  exit 1
fi

if [ -z "$(git log --oneline origin/main..origin/dev)" ]; then
  echo "! main 已经和 dev 同点（$(git rev-parse --short origin/main)），没有新提交可同步" >&2
  exit 0
fi

if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
  echo "✗ 本地已存在 tag $TAG，换一个版本号" >&2
  exit 1
fi

echo "→ 快进 main 到 $(git rev-parse --short origin/dev) …"
git push origin origin/dev:refs/heads/main

echo "→ 打 tag $TAG …"
git tag -a "$TAG" -m "$NOTE" origin/dev
git push origin "refs/tags/$TAG"

echo "✓ main 已同步到 $(git rev-parse --short origin/dev)，tag $TAG 已推送"
