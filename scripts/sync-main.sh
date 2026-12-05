#!/usr/bin/env bash
# 把 main 快进到 dev —— 不是合并，不产生新提交。
#
# 用法：bash scripts/sync-main.sh
#
# 规则见 README 第 12 节「同步 main」：所有 PR 的 base 都是 dev，PR 合入 dev 之后
# 立刻把 main 快进过去。这样 main 恒等于 dev，随时可交付。
#
# 为什么要这层检查：如果有人在 main 上直接推了提交（哪怕是自己），main 就不再是
# dev 的祖先，快进会失败——而 git 的原始报错是 "non-fast-forward"，看不出到底
# 哪边多了东西。这里提前列出来，省掉一次排查。

set -euo pipefail

git fetch origin --prune

if ! git merge-base --is-ancestor origin/main origin/dev; then
  echo "✗ main 上有 dev 没有的提交，无法快进：" >&2
  git log --oneline origin/dev..origin/main | sed 's/^/    /' >&2
  echo "" >&2
  echo "  这些改动应该走 PR 合回 dev，再让 main 跟上。" >&2
  exit 1
fi

if [ "$(git rev-parse origin/main)" = "$(git rev-parse origin/dev)" ]; then
  echo "✓ main 已与 dev 同点（$(git rev-parse --short origin/main)），无需操作"
  exit 0
fi

git push origin origin/dev:refs/heads/main
echo "✓ main 已快进到 dev（$(git rev-parse --short origin/dev)）"
